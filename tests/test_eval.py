"""Tests for eval/compare_runs.py: honest aggregation, loud failures, no zero-filling.

Hand-built synthetic run directories only; no real runs/, no model calls, no credentials.
"""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import compare_runs as cr  # noqa: E402


def make_run(tmp_path: Path, name: str, *, source="aaa", model_calls=2, tool_calls=2,
             resumed=0, compacted=0, read_context=0, state="COMPLETED", passed=True,
             drop_prompt_field=False, summary_model_calls=None, missing_file=None):
    run = tmp_path / name
    run.mkdir(parents=True)
    tools = []
    for i in range(tool_calls - read_context):
        tools.append({"type": "tool_started", "seq": 100 + len(tools), "call_id": f"c{i}", "tool": "read_file"})
        tools.append({"type": "tool_result", "seq": 200 + len(tools), "call_id": f"c{i}", "tool": "read_file", "dispatched": True})
    for i in range(read_context):
        tools.append({"type": "tool_started", "seq": 300 + len(tools), "call_id": f"rc{i}", "tool": "read_context"})
        tools.append({"type": "tool_result", "seq": 400 + len(tools), "call_id": f"rc{i}", "tool": "read_context", "dispatched": True})
    events = [{"type": "state", "seq": 1, "state": "RUNNING"}]
    for _ in range(compacted):
        events.append({"type": "context_estimate", "seq": 50, "tokens": 5, "compacted": True, "spilled": ["x"]})
    for i in range(model_calls):
        events.append({"type": "model_request", "seq": 60 + i, "call": i + 1})
        events.append({"type": "model_response", "seq": 70 + i, "call": i + 1})
    events += tools
    for _ in range(resumed):
        events.append({"type": "resumed", "seq": 900})
    calls = []
    for i in range(model_calls):
        usage = {"completion_tokens": 10 + i, "total_tokens": 100 + i}
        if not (drop_prompt_field and i == 0):
            usage["prompt_tokens"] = 90 + i
        calls.append({"call": i + 1, "requested_model": "m", "returned_model": "m", "seconds": 1.0, "usage": usage})
    files = {
        "config.json": {
            "task_id": "inventory", "live": True, "task": "fixed inventory task",
            "limits": {"max_model_calls": 12}, "policy": {"allowed_tools": ["read_file"]},
            "model": {"model": "deepseek-flash", "base_url": "https://api.deepseek.com"},
            "source_sha256": {"runtime.py": hashlib.sha256(source.encode()).hexdigest(), "tools.py": hashlib.sha256(source.encode()).hexdigest(), "checker.py": hashlib.sha256(b"fixed independent checker").hexdigest()},
        },
        "summary.json": {
            "state": state, "reason": "model_finished_and_verified", "task_id": "inventory",
            "live": "RUN", "model_calls": summary_model_calls if summary_model_calls is not None else model_calls,
            "tool_calls": tool_calls, "elapsed_seconds": 12.5, "resume_count": resumed,
            "verification": {"passed": passed, "errors": [] if passed else ["fact_or_citation_mismatch:project"], "scope": "test"},
        },
        "usage.json": {"calls": calls, "cost": None, "cost_note": "Unknown; no assumed price"},
        "events.jsonl": "\n".join(json.dumps(e) for e in events) + "\n",
        "input_hashes.json": {"inputs/README.md": "a" * 64},
    }
    if missing_file:
        del files[missing_file]
    for filename, payload in files.items():
        (run / filename).write_text(
            payload if filename.endswith(".jsonl") else json.dumps(payload, indent=1), encoding="utf-8")
    return run


def test_metrics_extraction_happy_path(tmp_path):
    run = make_run(tmp_path, "run-a", model_calls=2, tool_calls=3, resumed=1, compacted=2, read_context=1)
    record = cr.load_run(run)
    assert record["metrics"]["model_calls"] == 2
    assert record["metrics"]["tool_dispatched"] == 3
    assert record["metrics"]["read_context_calls"] == 1
    assert record["metrics"]["compactions"] == 2
    assert record["metrics"]["recoveries"] == 1
    assert record["metrics"]["prompt_tokens"] == 90 + 91
    assert record["metrics"]["completion_tokens"] == 10 + 11
    assert record["cost"] is None
    assert record["checker"]["passed"] is True
    assert record["profile"] == "deepseek"


def test_missing_file_fails_loud(tmp_path):
    run = make_run(tmp_path, "run-b", missing_file="usage.json")
    with pytest.raises(cr.EvalError, match="missing usage.json"):
        cr.load_run(run)


def test_contradictory_call_counts_fail_loud(tmp_path):
    run = make_run(tmp_path, "run-c", model_calls=2, summary_model_calls=5)
    with pytest.raises(cr.EvalError, match="model call counts disagree"):
        cr.load_run(run)


def test_missing_token_field_is_null_not_zero(tmp_path):
    run = make_run(tmp_path, "run-d", model_calls=2, drop_prompt_field=True)
    record = cr.load_run(run)
    assert record["metrics"]["prompt_tokens"] is None
    assert any("null, not zero" in note for note in record["notes"])


def test_checker_fail_is_not_flipped(tmp_path):
    run = make_run(tmp_path, "run-e", passed=False, state="FAILED")
    record = cr.load_run(run)
    assert record["checker"]["passed"] is False
    assert record["checker"]["errors"] == ["fact_or_citation_mismatch:project"]


def test_cross_version_gate(tmp_path):
    runs = [make_run(tmp_path, "v1", source="aaa"), make_run(tmp_path, "v2", source="bbb")]
    records = [cr.load_run(r) for r in runs]
    valid, reasons, _ = cr.comparison_gates(records, allow_cross_version=False)
    assert not valid and any("same-version" in r for r in reasons)
    valid, reasons, warnings = cr.comparison_gates(records, allow_cross_version=True)
    assert valid and warnings and reasons == []


def test_different_task_always_rejected(tmp_path):
    runs = [make_run(tmp_path, "t1"), make_run(tmp_path, "t2")]
    records = [cr.load_run(r) for r in runs]
    records[1]["task_id"] = "release-audit"
    valid, reasons, _ = cr.comparison_gates(records, allow_cross_version=True)
    assert not valid and any("task_id" in r for r in reasons)


def test_main_end_to_end_writes_outputs(tmp_path, capsys):
    runs = [make_run(tmp_path, "run-x"), make_run(tmp_path, "run-y")]
    out = tmp_path / "eval-out"
    code = cr.main([*[str(r) for r in runs], "--name", "pair", "--out", str(out)])
    assert code == 0
    made = sorted(p.name for p in out.iterdir())
    assert made == ["pair-" + made[0].split("-", 1)[1]]  # timestamped dir present
    pair_dir = next(out.iterdir())
    assert {p.name for p in pair_dir.iterdir()} == {"score-records", "comparison.md", "index.json"}
    markdown = (pair_dir / "comparison.md").read_text(encoding="utf-8")
    assert "run-x" in markdown and "run-y" in markdown
    assert "unknown (null)" in markdown
    index = json.loads((pair_dir / "index.json").read_text(encoding="utf-8"))
    record = json.loads((pair_dir / index["record_files"][index["runs"][0]]).read_text(encoding="utf-8"))
    assert record["judge"]["enabled"] is False
    assert record["human"]["observed"] is None


def test_main_refuses_cross_version_without_flag(tmp_path, capsys):
    runs = [make_run(tmp_path, "v1", source="aaa"), make_run(tmp_path, "v2", source="bbb")]
    code = cr.main([*[str(r) for r in runs], "--name", "bad", "--out", str(tmp_path / "o")])
    assert code == 3
    assert not (tmp_path / "o").exists()


def test_main_single_run_rejected(tmp_path):
    with pytest.raises(SystemExit):
        cr.main([str(make_run(tmp_path, "only")), "--name", "solo", "--out", str(tmp_path)])


# Regression contract: these tests were added before changing the evaluator.
def rewrite_json(run, filename, change):
    path = run / filename
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("field,value", [
    ("model", {"model": "other-model", "base_url": "https://api.deepseek.com"}),
    ("limits", {"max_model_calls": 1}),
    ("task", "a different task with the same task_id"),
    ("live", False),
    ("policy", {"allowed_tools": ["other_tool"]}),
])
def test_fixed_conditions_not_bypassed_by_source_flag(tmp_path, field, value):
    a, b = [make_run(tmp_path, n) for n in ("fixed-a", "fixed-b")]
    rewrite_json(b, "config.json", lambda d: d.update({field: value}))
    if field == "live":
        rewrite_json(b, "summary.json", lambda d: d.update(live="NOT_RUN"))
    valid, reasons, _ = cr.comparison_gates([cr.load_run(a), cr.load_run(b)], True)
    assert not valid and reasons


def test_same_task_id_different_input_hashes_rejected(tmp_path):
    a, b = [make_run(tmp_path, n) for n in ("inputs-a", "inputs-b")]
    rewrite_json(b, "input_hashes.json", lambda d: d.update({"inputs/README.md": "b" * 64}))
    assert not cr.comparison_gates([cr.load_run(a), cr.load_run(b)], True)[0]


def test_missing_input_hash_evidence_is_error(tmp_path):
    run = make_run(tmp_path, "missing-hashes", missing_file="input_hashes.json")
    with pytest.raises(cr.EvalError, match="input_hashes"):
        cr.load_run(run)


@pytest.mark.parametrize("value", ["false", None, 0, 1, [], {}])
def test_checker_requires_boolean(tmp_path, value):
    run = make_run(tmp_path, "bad-checker")
    rewrite_json(run, "summary.json", lambda d: d["verification"].update(passed=value))
    with pytest.raises(cr.EvalError, match="passed"):
        cr.load_run(run)


def test_explicit_null_cached_usage_stays_unknown(tmp_path):
    run = make_run(tmp_path, "null-cache")
    rewrite_json(run, "usage.json", lambda d: [c["usage"].update(prompt_cache_hit_tokens=None) for c in d["calls"]])
    assert cr.load_run(run)["metrics"]["cached_tokens"] is None


@pytest.mark.parametrize("value", [-1, True, "12", 1.5])
def test_bad_token_types_rejected(tmp_path, value):
    run = make_run(tmp_path, "bad-tokens")
    rewrite_json(run, "usage.json", lambda d: d["calls"][0]["usage"].update(prompt_tokens=value))
    with pytest.raises(cr.EvalError, match="prompt_tokens"):
        cr.load_run(run)


def test_duplicate_basenames_keep_both_records(tmp_path):
    runs = [make_run(tmp_path / parent, "same-name") for parent in ("a", "b")]
    out = tmp_path / "collision"
    assert cr.main([*[str(r) for r in runs], "--name", "collision", "--out", str(out)]) == 0
    pair = next(out.iterdir())
    files = list((pair / "score-records").glob("*.json"))
    assert len(files) == 2
    assert len({json.loads(f.read_text(encoding="utf-8"))["run_id"] for f in files}) == 2


def test_chat_scope_not_presented_as_independent_pass(tmp_path):
    run = make_run(tmp_path, "chat-scope")
    rewrite_json(run, "config.json", lambda d: d.update(task_id="chat"))
    rewrite_json(run, "summary.json", lambda d: d.update(task_id="chat"))
    record = cr.load_run(run)
    report = cr.render_markdown([record], True, [], [], "chat-scope")
    assert record["checker"]["kind"] == "execution_only"
    assert record["checker"]["scope"] in report
    assert "非回答质量验收" in report


def test_chat_turns_not_claimed_as_same_task_by_generic_task_id(tmp_path):
    runs = [make_run(tmp_path, name) for name in ("chat-a", "chat-b")]
    for r in runs:
        rewrite_json(r, "config.json", lambda d: d.update(task_id="chat"))
        rewrite_json(r, "summary.json", lambda d: d.update(task_id="chat"))
    assert not cr.comparison_gates([cr.load_run(r) for r in runs], True)[0]


@pytest.mark.parametrize("field,value", [("base_url", "https://other.example/v1"), ("model", "different-model")])
def test_model_endpoint_and_name_remain_fixed(tmp_path, field, value):
    a, b = [make_run(tmp_path, n) for n in ("model-a", "model-b")]
    rewrite_json(b, "config.json", lambda d: d["model"].update({field: value}))
    assert not cr.comparison_gates([cr.load_run(a), cr.load_run(b)], True)[0]


def test_source_only_change_can_be_compared_explicitly(tmp_path):
    a = make_run(tmp_path, "baseline", source="before")
    b = make_run(tmp_path, "variant", source="after")
    records = [cr.load_run(a), cr.load_run(b)]
    assert not cr.comparison_gates(records, False)[0]
    valid, reasons, warnings = cr.comparison_gates(records, True)
    assert valid and not reasons and any("cross-version" in w for w in warnings)


def test_failure_is_comparable_observation_not_quality_improvement(tmp_path):
    a = make_run(tmp_path, "pass")
    b = make_run(tmp_path, "fail", state="FAILED", passed=False)
    valid, _, warnings = cr.comparison_gates([cr.load_run(a), cr.load_run(b)], False)
    assert valid and any("not a successful quality improvement" in w for w in warnings)


def test_actual_response_model_differences_rejected(tmp_path):
    a, b = [make_run(tmp_path, n) for n in ("response-a", "response-b")]
    rewrite_json(b, "usage.json", lambda d: d["calls"][0].update(returned_model="unexpected-model"))
    assert not cr.comparison_gates([cr.load_run(a), cr.load_run(b)], True)[0]


@pytest.mark.parametrize("field,value", [("model_calls", True), ("tool_calls", 2.0), ("elapsed_seconds", -1), ("elapsed_seconds", float("nan"))])
def test_invalid_summary_numbers_are_errors(tmp_path, field, value):
    run = make_run(tmp_path, "numbers")
    rewrite_json(run, "summary.json", lambda d: d.update({field: value}))
    with pytest.raises(cr.EvalError):
        cr.load_run(run)


def test_unknown_usage_does_not_hide_later_invalid_value(tmp_path):
    run = make_run(tmp_path, "mixed-tokens", drop_prompt_field=True)
    rewrite_json(run, "usage.json", lambda d: d["calls"][1]["usage"].update(prompt_tokens=-1))
    with pytest.raises(cr.EvalError, match="prompt_tokens"):
        cr.load_run(run)


def test_explicit_zero_cached_usage_is_zero(tmp_path):
    run = make_run(tmp_path, "zero-cache")
    rewrite_json(run, "usage.json", lambda d: [c["usage"].update(prompt_cache_hit_tokens=0) for c in d["calls"]])
    assert cr.load_run(run)["metrics"]["cached_tokens"] == 0


def test_checker_cannot_pass_with_recorded_errors(tmp_path):
    run = make_run(tmp_path, "contradictory-checker")
    rewrite_json(run, "summary.json", lambda d: d["verification"].update(errors=["recorded failure"]))
    with pytest.raises(cr.EvalError, match="contradicts"):
        cr.load_run(run)


def test_summary_must_agree_with_final_event(tmp_path):
    run = make_run(tmp_path, "final-event")
    with (run / "events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"type": "run_finished", "state": "FAILED", "verification": {"passed": False, "errors": ["failure"]}}) + "\n")
    with pytest.raises(cr.EvalError, match="run_finished"):
        cr.load_run(run)


def test_tool_result_identity_checked_not_only_count(tmp_path):
    run = make_run(tmp_path, "tool-identity")
    path = run / "events.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    next(e for e in events if e["type"] == "tool_result")["call_id"] = "wrong-call"
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    with pytest.raises(cr.EvalError, match="identities"):
        cr.load_run(run)


def test_duplicate_same_run_rejected(tmp_path):
    run = make_run(tmp_path, "same-run")
    assert cr.main([str(run), str(run), "--name", "duplicate", "--out", str(tmp_path / "o")]) == 3
    assert not (tmp_path / "o").exists()


def test_run_outside_project_can_be_loaded(tmp_path, monkeypatch):
    run = make_run(tmp_path, "external")
    monkeypatch.setattr(cr, "PROJECT_ROOT", tmp_path / "other-project")
    assert cr.load_run(run)["run_id"] == run.resolve().as_posix()


def test_output_cannot_be_written_into_historical_run(tmp_path):
    a, b = [make_run(tmp_path, n) for n in ("historical-a", "historical-b")]
    out = a / "forbidden"
    assert cr.main([str(a), str(b), "--name", "bad", "--out", str(out)]) == 2
    assert not out.exists()


def test_output_inside_runs_must_stay_under_eval(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "PROJECT_ROOT", tmp_path)
    a, b = [make_run(tmp_path / "runs", n) for n in ("historic-a", "historic-b")]
    out = tmp_path / "runs" / "unrelated-history"
    assert cr.main([str(a), str(b), "--name", "bad", "--out", str(out)]) == 2
    assert not out.exists()


def test_output_does_not_collide_with_prior_comparison(tmp_path):
    a, b = [make_run(tmp_path, n) for n in ("a", "b")]
    out = tmp_path / "output"
    args = [str(a), str(b), "--name", "repeat", "--out", str(out), "--change", "one declared change"]
    assert cr.main(args) == cr.main(args) == 0
    assert len(list(out.iterdir())) == 2
    for pair in out.iterdir():
        index = json.loads((pair / "index.json").read_text(encoding="utf-8"))
        assert index["declared_change"] == "one declared change"
        assert index["conclusion"] is None


@pytest.mark.parametrize("name", ["../escape", "a/b", "a\\b", "/absolute", ".."])
def test_comparison_name_is_not_path(tmp_path, name):
    a, b = [make_run(tmp_path, n) for n in ("slug-a", "slug-b")]
    with pytest.raises(SystemExit):
        cr.main([str(a), str(b), "--name", name, "--out", str(tmp_path / "o")])
    assert not (tmp_path / "o").exists()


def test_timeline_preserves_log_order_and_pause_resume(tmp_path):
    run = make_run(tmp_path, "timeline", resumed=1, compacted=1)
    record = cr.load_run(run)
    timeline = record["timeline"]
    assert [e["position"] for e in timeline] == sorted(e["position"] for e in timeline)
    assert any(e["type"] == "resumed" for e in timeline)
    assert any(e.get("compacted") is True for e in timeline)
    assert [e["tool"] for e in timeline if e["type"] == "tool_started"] == ["read_file", "read_file"]


def registry_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "PROJECT_ROOT", tmp_path)
    run = make_run(tmp_path / "runs", "registry-run")
    inputs = tmp_path / "demos" / "inputs"
    inputs.mkdir(parents=True)
    (inputs / "README.md").write_text("fixture facts\n", encoding="utf-8")
    digest = hashlib.sha256((inputs / "README.md").read_bytes()).hexdigest()
    rewrite_json(run, "input_hashes.json", lambda d: (d.clear(), d.update({"README.md": digest})))
    checker = tmp_path / "src" / "checker.py"
    checker.parent.mkdir()
    checker.write_text("# registry pointer only\n", encoding="utf-8")
    registry = {"schema_version": 2, "datasets": [{
        "dataset_id": "fixture", "task_id": "inventory", "inputs": "demos/inputs",
        "input_hashes_ref": "runs/registry-run/input_hashes.json",
        "checker": {"kind": "independent_checker", "path": "src/checker.py"},
        "known_runs": [{"path": "runs/registry-run", "input_hashes_ref": "runs/registry-run/input_hashes.json", "note": "fixture"}],
    }]}
    path = tmp_path / "datasets.json"
    path.write_text(json.dumps(registry), encoding="utf-8")
    return path, inputs, run


def test_registry_validates_paths_and_actual_hashes(tmp_path, monkeypatch):
    path, _, _ = registry_fixture(tmp_path, monkeypatch)
    result = cr.validate_datasets(path)
    assert result[0]["run_count"] == 1 and result[0]["input_snapshot_verified"]


def test_registry_input_drift_is_not_silently_accepted(tmp_path, monkeypatch):
    path, inputs, _ = registry_fixture(tmp_path, monkeypatch)
    (inputs / "README.md").write_text("changed facts", encoding="utf-8")
    with pytest.raises(cr.EvalError, match="differ"):
        cr.validate_datasets(path)


def test_registry_legacy_missing_task_id_not_inferred(tmp_path, monkeypatch):
    path, _, run = registry_fixture(tmp_path, monkeypatch)
    rewrite_json(run, "summary.json", lambda d: d.pop("task_id"))
    assert cr.validate_datasets(path)[0]["legacy_runs_without_task_id"] == 1


@pytest.mark.parametrize("field,value", [("inputs", "missing-directory"), ("inputs", "../escape"), ("input_hashes_ref", "src/checker.py")])
def test_registry_bad_references_rejected(tmp_path, monkeypatch, field, value):
    path, _, _ = registry_fixture(tmp_path, monkeypatch)
    rewrite_json(tmp_path, "datasets.json", lambda d: d["datasets"][0].update({field: value}))
    with pytest.raises(cr.EvalError):
        cr.validate_datasets(path)


def test_registry_duplicate_dataset_rejected(tmp_path, monkeypatch):
    path, _, _ = registry_fixture(tmp_path, monkeypatch)
    rewrite_json(tmp_path, "datasets.json", lambda d: d["datasets"].append(d["datasets"][0]))
    with pytest.raises(cr.EvalError, match="duplicate"):
        cr.validate_datasets(path)


def test_registry_mode_does_not_require_runs_or_name(tmp_path, monkeypatch, capsys):
    path, _, _ = registry_fixture(tmp_path, monkeypatch)
    target = tmp_path / "eval"
    target.mkdir()
    (target / "datasets.json").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    assert cr.main(["--validate-datasets"]) == 0
    assert "fixture" in capsys.readouterr().out


@pytest.mark.parametrize("payload", [[], None, {"calls": "bad"}])
def test_bad_usage_json_shapes_fail_loud(tmp_path, payload):
    run = make_run(tmp_path, "usage-shape")
    (run / "usage.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(cr.EvalError):
        cr.load_run(run)


def test_chat_registry_is_indexed_but_explicitly_not_frozen(tmp_path, monkeypatch):
    monkeypatch.setattr(cr, "PROJECT_ROOT", tmp_path)
    run = make_run(tmp_path / "runs/chat/turns", "turn-1")
    rewrite_json(run, "summary.json", lambda d: d.update(task_id="chat"))
    rewrite_json(run, "input_hashes.json", lambda d: d.clear())
    manifest = {"live_final_session": "session-1", "live_final_turns": [{"id": "turn-1"}]}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    registry = {"schema_version": 2, "datasets": [{
        "dataset_id": "chat", "task_id": "chat", "inputs": None, "input_hashes_ref": None,
        "comparison_ready": False, "checker": {"kind": "execution_only", "path": None},
        "evidence_manifest": "manifest.json", "session_id": "session-1",
        "known_runs": [{"path": "runs/chat/turns/turn-1", "input_hashes_ref": "runs/chat/turns/turn-1/input_hashes.json"}],
    }]}
    path = tmp_path / "datasets.json"
    path.write_text(json.dumps(registry), encoding="utf-8")
    result = cr.validate_datasets(path)[0]
    assert result["comparison_status"] == "not_frozen_chat"
    rewrite_json(tmp_path, "manifest.json", lambda d: d.update(live_final_turns=[]))
    with pytest.raises(cr.EvalError, match="live_final_turns"):
        cr.validate_datasets(path)


def test_readonly_run_evidence_after_comparison(tmp_path):
    runs = [make_run(tmp_path, n) for n in ("readonly-a", "readonly-b")]
    def digests():
        return {str(f): hashlib.sha256(f.read_bytes()).hexdigest() for r in runs for f in r.rglob("*") if f.is_file()}
    before = digests()
    assert cr.main([*[str(r) for r in runs], "--name", "readonly", "--out", str(tmp_path / "o")]) == 0
    assert before == digests()


@pytest.mark.parametrize("change", ["different", "missing"])
def test_source_flag_does_not_allow_changed_or_unknown_independent_checker(tmp_path, change):
    a, b = [make_run(tmp_path, n) for n in ("checker-a", "checker-b")]
    def modify(data):
        if change == "different":
            data["source_sha256"]["checker.py"] = "b" * 64
        else:
            data["source_sha256"].pop("checker.py")
    rewrite_json(b, "config.json", modify)
    valid, reasons, _ = cr.comparison_gates([cr.load_run(a), cr.load_run(b)], True)
    assert not valid and any("checker" in reason for reason in reasons)

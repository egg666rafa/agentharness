"""Read-only result contracts and source-rendered UI. No live models, sockets or Git."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import uuid

import pytest

from agentharness.runview import result_view, turn_progress

ROOT = Path(__file__).resolve().parents[1]


def turn(**overrides):
    return {"id": "a" * 32, "state": "COMPLETED", "reason": "model_finished_and_verified",
            "response": "答复", "message": "问题", "model_calls": 1, "tool_calls": 0,
            "output_charged": 10, "resume_count": 0, "artifacts": [], "events": [], **overrides}


def progress(tmp_path, value=None, events=None, checkpoint=None):
    return turn_progress(value or turn(), events or [], checkpoint or {}, tmp_path)


@pytest.mark.parametrize("receipt", [None, {"status": "PASS", "passed": True}])
def test_plain_chat_does_not_promote_chain_completion(tmp_path, receipt):
    value = turn(verification=receipt)
    original = copy.deepcopy(value)
    p = progress(tmp_path, value)
    assert p["result"]["label"] == "未独立验证"
    assert p["result"]["status"] == "NOT_RUN"
    assert "内容事实已核实" in p["reason"]
    assert "执行检查通过" not in p["reason"]
    assert value == original  # All existing raw state/reason/receipt fields survive unchanged.
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind,prefix,scope", [
    ("markdown", "指定文件格式检查", "不核验事实"),
    ("python_unittest", "指定程序测试验收", "冻结 Python unittest"),
    ("reviewed_markdown", "格式检查＋模型评审", "不是外部事实核验"),
    ("learning", "学习记录检查", "不认证教学事实"),
])
@pytest.mark.parametrize("status,suffix", [("PASS", "通过"), ("FAIL", "未通过"), ("NOT_RUN", "未执行")])
def test_verification_categories_keep_their_scope(kind, prefix, scope, status, suffix):
    spec = {"kind": kind, "path": "outputs/result.md", "test_dir": "tests"}
    receipt = {"status": status, "review": {"status": status}}
    value = result_view(turn(delivery=spec, verification=receipt))
    assert value["status"] == status
    assert value["label"] == prefix + suffix
    assert scope in value["scope"]


@pytest.mark.parametrize("state", ["CANCELLED", "FAILED", "PAUSED", "INTERRUPTED", "LIMITED", "WAITING_USER"])
def test_missing_verification_is_not_passed_after_stop(tmp_path, state):
    value = turn(state=state, reason="user_cancelled", delivery={"path": "outputs/report.md"})
    assert progress(tmp_path, value)["result"]["status"] == "NOT_RUN"
    assert value["state"] == state
    assert value["reason"] == "user_cancelled"


@pytest.mark.parametrize("review_status,expected", [("STALE", "STALE"), ("FAIL", "FAIL"), ("NOT_RUN", "NOT_RUN"), (None, "NOT_RUN")])
def test_model_review_requires_current_review_receipt(review_status, expected):
    receipt = {"status": "PASS", "review": {"status": review_status, "candidate_path": "outputs/v2.md"}}
    value = turn(delivery={"kind": "reviewed_markdown", "path": "outputs/v1.md"}, verification=receipt)
    view = result_view(value)
    assert view["status"] == expected
    assert view["target"] == "outputs/v2.md"
    assert value["verification"]["status"] == "PASS"  # Projection is not a state rewrite.


@pytest.mark.parametrize("spec,receipt", [({"kind": "future"}, {"status": "PASS"}), ({"path": "x"}, {"status": "UNKNOWN_FUTURE"})])
def test_unknown_contract_or_status_cannot_be_promoted(spec, receipt):
    view = result_view(turn(delivery=spec, verification=receipt))
    assert view["status"] == "UNKNOWN"
    assert "通过" not in view["label"]


def test_committed_transition_without_receipt_waits_for_final_evidence(tmp_path):
    p = progress(tmp_path, turn(state="RUNNING", delivery={"kind": "reviewed_markdown"}),
                 [{"type": "delivery_transition", "stage": "committed"}])
    assert "等待最终验证记录" in p["label"]
    assert "通过" not in p["label"]
    assert p["result"]["status"] == "NOT_RUN"


@pytest.mark.parametrize("kind,expected", [("markdown", "文件格式"), ("reviewed_markdown", "模型评审"), ("python_unittest", "程序测试")])
def test_running_phase_names_actual_check_scope(tmp_path, kind, expected):
    p = progress(tmp_path, turn(state="RUNNING", delivery={"kind": kind}),
                 [{"type": "delivery_transition", "stage": "verifying"}])
    assert expected in p["label"]
    assert "独立验收" not in p["label"]


@pytest.mark.parametrize("passed,expected", [(True, "PASS"), (False, "FAIL")])
def test_skill_checker_is_a_bounded_check_not_task_acceptance(tmp_path, passed, expected):
    data = {"path": "outputs/report.json", "passed": passed, "semantic_truth_verified": False}
    events = [{"type": "tool_result", "tool": "check_skill_output", "call_id": "c1", "result": {"ok": True, "data": data}}]
    p = progress(tmp_path, events=events)
    assert p["counts"]["succeeded"] == 1  # Successful tool transport is not a passed checker.
    assert p["skill_checks"][0]["status"] == expected
    assert "不认证事实正确性" in p["skill_checks"][0]["scope"]
    assert p["result"]["label"] == "未独立验证"


def test_paired_skill_receipts_override_audit_and_do_not_duplicate(tmp_path):
    events = [{"type": "tool_result", "tool": "check_skill_output", "call_id": "c1", "result": {"ok": True, "data": {"passed": True}}}]
    checkpoint = {"messages": [
        {"role": "assistant", "tool_calls": [{"id": "c1", "function": {"name": "check_skill_output"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": json.dumps({"ok": True, "data": {"passed": False}})},
    ]}
    p = progress(tmp_path, events=events, checkpoint=checkpoint)
    assert p["skill_checks_total"] == 1
    assert p["skill_checks"][0]["status"] == "FAIL"


def test_skill_errors_and_bounded_history(tmp_path):
    events = [{"type": "tool_result", "tool": "check_skill_output", "call_id": str(i),
               "result": {"ok": False, "error": {"code": "invalid_arguments"}}} for i in range(12)]
    p = progress(tmp_path, events=events)
    assert p["skill_checks_total"] == 12
    assert len(p["skill_checks"]) == 10
    assert p["skill_checks"][0]["call_id"] == "2"
    assert {c["status"] for c in p["skill_checks"]} == {"ERROR"}


# Transpile in memory, then SSR the actual source components. No dist/web_assets output.
NODE_RENDER = r"""
const fs=require('fs'),path=require('path');
const root=process.cwd(),base=path.join(root,'frontend/node_modules');
const ts=require(path.join(base,'typescript'));
for(const ext of ['.ts','.tsx'])require.extensions[ext]=(mod,file)=>{
 const js=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{
  target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true
 }}).outputText;mod._compile(js,file);
};
require.extensions['.css']=()=>{};
const React=require(path.join(base,'react'));
const {renderToStaticMarkup}=require(path.join(base,'react-dom/server'));
const {DeliveryResult,AuxiliaryWarnings,auxiliaryWarnings}=require(path.join(root,'frontend/src/Delivery.tsx'));
const {RunProgress}=require(path.join(root,'frontend/src/RunProgress.tsx'));
const {ToolTrace}=require(path.join(root,'frontend/src/ToolTrace.tsx'));
const {labels}=require(path.join(root,'frontend/src/types.ts'));
const t=JSON.parse(fs.readFileSync(0,'utf8'));
const before=JSON.stringify(t);
const html=renderToStaticMarkup(React.createElement(React.Fragment,null,
 React.createElement('span',null,labels[t.state]),React.createElement(DeliveryResult,{turn:t}),
 React.createElement(AuxiliaryWarnings,{turn:t}),React.createElement(RunProgress,{progress:t.progress,stopped:true,onReuse:()=>{}}),
 React.createElement(ToolTrace,{turn:t})));
console.log(JSON.stringify({html,warnings:auxiliaryWarnings(t),unchanged:before===JSON.stringify(t)}));
"""


@pytest.fixture
def render(tmp_path):
    node = shutil.which("node")
    assert node and (ROOT / "frontend/node_modules/typescript").is_dir(), "UI source-render tests require installed frontend dependencies"

    def invoke(value, events=None):
        value = copy.deepcopy(value)
        value["progress"] = progress(tmp_path, value, events)
        proc = subprocess.run([node, "-e", NODE_RENDER], cwd=ROOT, input=json.dumps(value),
                              capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert proc.returncode == 0, proc.stderr
        result = json.loads(proc.stdout)
        assert result["unchanged"]
        return result
    return invoke


def test_render_plain_chat_and_empty_auxiliary_errors(render):
    rendered = render(turn(auxiliary_errors={}, verification={"status": "PASS"}))
    assert "已回复" in rendered["html"] and "未独立验证" in rendered["html"]
    assert "role=\"alert\"" not in rendered["html"]
    assert "验收通过" not in rendered["html"]


def test_render_file_format_not_content_acceptance(render):
    html = render(turn(delivery={"path": "outputs/a.md", "headings": []},
                       verification={"status": "PASS", "checks": [{"name": "文件存在", "status": "PASS"}]}))["html"]
    assert "指定文件格式检查通过" in html
    assert "不核验事实或内容质量" in html
    assert "outputs/a.md" in html


def test_render_real_program_receipt_scope_and_output(render):
    # Synthetic persisted receipt, not a claim that this test ran Docker/unittest.
    html = render(turn(delivery={"kind": "python_unittest", "test_dir": "tests/frozen"},
                       verification={"status": "PASS", "tests": 3, "exit_code": 0, "output": "Ran 3 tests\nOK",
                                     "output_truncated": True, "candidate_version": "version-2", "scope": "原始冻结测试范围"}))["html"]
    for text in ["指定程序测试验收通过", "tests/frozen", "实际测试数：3", "退出码：0", "Ran 3 tests", "已截断", "version-2", "原始冻结测试范围", "不代表通用业务"]:
        assert text in html


def test_render_model_review_and_stale_rating(render):
    value = turn(delivery={"kind": "reviewed_markdown", "path": "outputs/a.md"},
                 verification={"status": "FAIL", "review": {"status": "STALE", "summary": "旧评分"},
                               "checks": [{"name": "文件存在", "status": "PASS"}]})
    html = render(value)["html"]
    for text in ["格式检查＋模型评审已失效", "模型评审：已失效", "旧评分不可用于放行", "不是外部事实核验", "文件存在"]:
        assert text in html
    assert "评审通过" not in html


def test_render_skill_check_transport_is_not_fact_acceptance(render):
    events = [{"type": "tool_result", "tool": "check_skill_output", "call_id": "c1", "result": {"ok": True, "data": {"passed": False}}}]
    html = render(turn(), events)["html"]
    assert "结构与引用检查未通过" in html
    assert "不认证事实正确性或整个任务通过" in html
    assert "未独立验证" in html


def test_render_passed_model_review_keeps_model_and_program_evidence_distinct(render):
    html = render(turn(delivery={"kind": "reviewed_markdown", "path": "outputs/a.md"},
                       verification={"status": "PASS", "review": {"status": "PASS"},
                                     "checks": [{"name": "文件存在", "status": "PASS"},
                                                {"name": "C1 结论明确（3/4，需≥3）", "status": "PASS"}]}))["html"]
    assert "格式检查＋模型评审通过" in html
    assert "分数来自模型，不是程序事实验收" in html
    assert "包含文件格式项与模型评分项" in html
    assert "不是外部事实核验" in html


@pytest.mark.parametrize("passed,expected", [(True, "结构与引用通过（非事实核验）"), (False, "结构与引用未通过")])
def test_tool_trace_names_checker_verdict_not_just_transport_success(render, passed, expected):
    events = [{"seq": 1, "type": "tool_started", "tool": "check_skill_output", "call_id": "c1", "arguments": "{}"},
              {"seq": 2, "type": "tool_result", "tool": "check_skill_output", "call_id": "c1", "result": {"ok": True, "data": {
                  "passed": passed, "scope": "structure_and_exact_source_citations_only"}}}]
    html = render(turn(events=events), events)["html"]
    assert "技能结构与引用检查" in html
    assert expected in html


def test_render_new_db_warnings_win_per_component_with_legacy_fallback(render):
    value = turn(auxiliary_errors={"versions": {"code": "db_versions", "error_type": "OSError", "note": "版本文件写入失败"},
                                   "knowledge": {"code": "db_knowledge", "note": "知识写入失败"}},
                 git_capture_error={"error": "legacy_git_should_not_appear"},
                 project_memory_error={"code": "old_memory", "note": "经验尚未写入"},
                 knowledge_error={"code": "old_knowledge", "note": "legacy_knowledge_should_not_appear"})
    rendered = render(value)
    assert [w["code"] for w in rendered["warnings"]] == ["db_versions", "old_memory", "db_knowledge"]
    assert rendered["html"].count('role="alert"') == 3
    assert "should_not_appear" not in rendered["html"]
    assert "不改变主任务的执行状态" in rendered["html"]
    assert "OSError" in rendered["html"]
    assert "已回复" in rendered["html"]


def test_render_all_legacy_warnings_without_new_field(render):
    rendered = render(turn(git_capture_error={"error": "version legacy"},
                           project_memory_error={"code": "pm", "note": "memory legacy"},
                           knowledge_error={"code": "kn", "note": "knowledge legacy"}))
    assert len(rendered["warnings"]) == 3
    for text in ["version legacy", "memory legacy", "knowledge legacy"]:
        assert text in rendered["html"]


def test_auxiliary_failure_does_not_reverse_verified_main_result(render):
    value = turn(delivery={"path": "outputs/a.md", "headings": []}, verification={"status": "PASS"},
                 auxiliary_errors={"knowledge": {"code": "failed", "note": "写入失败"}})
    html = render(value)["html"]
    assert "指定文件格式检查通过" in html and "已回复" in html and "写入失败" in html


def test_frontend_wiring_keeps_opt_in_defaults_and_scheduler_warning():
    main = (ROOT / "frontend/src/main.tsx").read_text(encoding="utf-8")
    options = (ROOT / "frontend/src/TaskOptions.tsx").read_text(encoding="utf-8")
    assert '<AuxiliaryWarnings turn={turn}/>' in main
    assert 'index.scheduler?.error' in main and '调度已暂停' in main
    assert '任务后提取事实' not in main
    assert 'observer:false,review:false,versions:false' in options


def test_chat_and_task_http_read_the_same_real_detail_projection(tmp_path, monkeypatch):
    """In-process ASGI only: no listener, worker, model, service or repository operation."""
    from fastapi.testclient import TestClient
    from agentharness.chat_web import create_app
    from agentharness.sessions import ChatManager

    def forbidden(*args, **kwargs):
        raise AssertionError("No model or Git operations are allowed")

    monkeypatch.setattr(ChatManager, "config", lambda *args, **kwargs: None)
    manager = ChatManager(tmp_path / "chat", provider_factory=forbidden)
    monkeypatch.setattr(manager.git_history, "capture", forbidden)
    try:
        task = manager.create_task("结果视图契约")
        session_id = task["session_id"]
        key = uuid.uuid4().hex
        folder = manager.path(key)
        folder.mkdir()
        (folder / "summary.json").write_text(json.dumps({"verification": {"status": "PASS"}}), encoding="utf-8")
        manager.store.write("INSERT INTO turns(id,session_id,request_id,message,profile,model_config,state,response,reason,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (key, session_id, "receipt-only", "hello", "deepseek", "{}", "COMPLETED", "answer", "model_finished_and_verified", "now"))
        client = TestClient(create_app(manager, port=8499), base_url="http://127.0.0.1:8499")
        try:
            client.get("/")  # Establish only the ASGI loopback-origin cookie.
            chat = client.get("/api/sessions/" + session_id)
            task_result = client.get("/api/tasks/" + session_id)
            assert chat.status_code == task_result.status_code == 200
            a, b = chat.json()["turns"][0], task_result.json()["turns"][0]
            assert a["progress"] == b["progress"]
            assert a["progress"]["result"]["label"] == "未独立验证"
            assert a["state"] == "COMPLETED" and a["reason"] == "model_finished_and_verified"
            assert a["verification"]["status"] == "PASS"  # Generic checker remains raw, not content certification.
            assert manager.worker is None
        finally:
            client.close()
    finally:
        manager.store.close()


def test_render_new_version_warning_file_without_db_projection(render):
    rendered=render(turn(git_capture_error={'code':'version_capture_failed','error_type':'OSError','note':'新版本保存失败，主结果保留。'}))
    assert '新版本保存失败，主结果保留。' in rendered['html']
    assert len(rendered['warnings'])==1
    assert rendered['warnings'][0]['error_type']=='OSError'

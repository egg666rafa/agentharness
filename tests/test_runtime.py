import asyncio
import copy
import json
import os
from pathlib import Path
import shutil
import pytest
from agentharness.config import Limits
from agentharness.provider import ProviderFailure, Reply
from agentharness.runtime import Runtime
from agentharness.tools import snapshot
from conftest import GOLDEN_A, GOLDEN_B, ROOT, ScriptedProvider, call, tool_reply, final, script


def run(provider, inputs, path, limits=None):
    return asyncio.run(Runtime(provider, inputs, path, limits=limits, live=False,
                               model_config={"model": "offline-scripted-model"}).run())


def test_full_loop_correct_multi_tool_pairs_and_evidence(inputs, tmp_path):
    before = snapshot(inputs)
    provider = ScriptedProvider(script(GOLDEN_A))
    result = run(provider, inputs, tmp_path/'run')
    assert result['state'] == 'COMPLETED'
    assert result['verification']['passed'] and result['live'] == 'OFFLINE_TEST_DOUBLE'
    assert result['model_calls'] == 4 and result['tool_calls'] == 7
    assert snapshot(inputs) == before
    events = [json.loads(l) for l in (tmp_path/'run/events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert [e['seq'] for e in events] == list(range(1, len(events)+1))
    assert len([e for e in events if e['type'] == 'tool_result']) == 7
    assert (tmp_path/'run/config.json').is_file()
    assert (tmp_path/'run/input_snapshot/README.md').is_file()


def test_final_without_artifact_is_failure(inputs, tmp_path):
    result = run(ScriptedProvider([final('Task done.')]), inputs, tmp_path/'run')
    assert result['state'] == 'FAILED' and result['reason'] == 'artifact_verification_failed'
    assert result['model_final'] == 'Task done.'


def test_truncated_tool_response_never_executes(inputs, tmp_path):
    provider = ScriptedProvider([tool_reply(call('x', 'write_file', path='outputs/bad.txt', content='do not write'), finish='length')])
    result = run(provider, inputs, tmp_path/'run')
    assert result['state'] == 'LIMITED' and result['reason'] == 'model_output_truncated'
    assert not list((tmp_path/'run/artifacts').iterdir())
    assert len(provider.requests) == 1


def test_invalid_arguments_can_be_corrected_within_budget(inputs, tmp_path):
    bad = call('bad', 'read_file', path='inputs/README.md', start_line=0, max_lines=10)
    provider = ScriptedProvider([tool_reply(bad), *script(GOLDEN_A)])
    result = run(provider, inputs, tmp_path/'run')
    assert result['state'] == 'COMPLETED'
    assert 'invalid_arguments' in provider.requests[1][-1]['content']


def test_policy_failure_stops_rest_of_same_round_and_keeps_pairs(inputs, tmp_path):
    provider = ScriptedProvider([tool_reply(call('deny', 'write_file', path='inputs/README.md', content='bad'),
                                          call('must-not-run', 'write_file', path='outputs/bad.txt', content='bad'))])
    result = run(provider, inputs, tmp_path/'run')
    assert result['state'] == 'FAILED' and result['tool_calls'] == 1
    messages = json.loads((tmp_path/'run/messages.json').read_text(encoding='utf-8'))
    assert [m['tool_call_id'] for m in messages if m['role'] == 'tool'] == ['deny', 'must-not-run']
    assert json.loads(messages[-1]['content'])['error']['code'] == 'not_started'
    assert not (tmp_path/'run/artifacts/bad.txt').exists()


def test_repeated_errors_are_bounded(inputs, tmp_path):
    provider = ScriptedProvider([tool_reply(call(str(i), 'unknown')) for i in range(3)])
    result = run(provider, inputs, tmp_path/'run')
    assert result['reason'] == 'repeated_tool_errors' and len(provider.requests) == 3


@pytest.mark.parametrize('limits,reason', [
    (Limits(max_steps=1), 'step_budget'),
    (Limits(max_model_calls=1), 'model_call_budget'),
    (Limits(total_output_tokens=100), 'output_token_budget'),
    (Limits(max_context_estimated_tokens=10), 'context_budget'),
    (Limits(max_tool_calls=1), 'tool_call_budget'),
])
def test_limits_not_falsely_completed(inputs, tmp_path, limits, reason):
    provider = ScriptedProvider([tool_reply(call('a', 'list_directory', path='inputs'), call('b', 'search_text', query='issue'))])
    result = run(provider, inputs, tmp_path/'run', limits)
    assert result['state'] == 'LIMITED' and result['reason'] == reason
    assert len(provider.requests) <= 1


def test_unknown_usage_remains_null_but_reserves_budget(inputs, tmp_path):
    provider = ScriptedProvider([tool_reply(call('a', 'list_directory', path='inputs'), usage=False)])
    result = run(provider, inputs, tmp_path/'run', Limits(total_output_tokens=4000))
    usage = json.loads((tmp_path/'run/usage.json').read_text())
    assert result['reason'] == 'output_token_budget'
    assert usage['calls'][0]['usage'] is None and usage['cost'] is None
    assert usage['output_budget_charged'] == 4000


def test_provider_failure_has_no_retry(inputs, tmp_path):
    provider = ScriptedProvider([ProviderFailure('authentication')])
    result = run(provider, inputs, tmp_path/'run')
    assert result['reason'] == 'authentication' and result['state'] == 'FAILED'
    assert len(provider.requests) == 1


def test_absolute_async_timeout_stops_new_actions(inputs, tmp_path):
    class Slow:
        calls = 0
        async def complete(self, *args):
            self.calls += 1
            await asyncio.sleep(1)
            raise AssertionError('should be cancelled')
    provider = Slow()
    result = run(provider, inputs, tmp_path/'run', Limits(max_seconds=3, request_timeout=0.05))
    assert result['reason'] == 'provider_timeout' and provider.calls == 1
    assert result['elapsed_seconds'] < 2.5 and result['tool_calls'] == 0


def test_process_interrupt_keeps_checkpoint_without_claiming_completion(inputs, tmp_path):
    class Interrupt:
        async def complete(self, *args):
            raise asyncio.CancelledError()
    result = run(Interrupt(), inputs, tmp_path/'run')
    assert result['state'] == 'INTERRUPTED' and 'checkpoint' in result['reason']
    checkpoint=json.loads((tmp_path/'run/checkpoint.json').read_text(encoding='utf-8'))
    assert checkpoint['phase']=='model_inflight' and checkpoint['calls']==1


@pytest.mark.parametrize('failure', ['duplicate', 'finish', 'empty', 'filter', 'malformed'])
def test_bad_protocol_fails(inputs, tmp_path, failure):
    if failure == 'duplicate': reply = tool_reply(call('a', 'list_directory', path='inputs'), call('a', 'list_directory', path='inputs'))
    if failure == 'finish': reply = tool_reply(call('a', 'list_directory', path='inputs'), finish='stop')
    if failure == 'empty': reply = final('')
    if failure == 'filter': reply = Reply({"role": "assistant", "content": "blocked"}, 'content_filter', 'test', None)
    if failure == 'malformed': reply = Reply({"role": "user", "content": "bad"}, 'stop', 'test', None)
    result = run(ScriptedProvider([reply]), inputs, tmp_path/'run')
    assert result['state'] == 'FAILED' and result['tool_calls'] == 0


def test_cannot_reuse_run_directory(inputs, tmp_path):
    directory = tmp_path/'run'; directory.mkdir()
    with pytest.raises(FileExistsError):
        run(ScriptedProvider([]), inputs, directory)


@pytest.mark.parametrize('value', [0, -1, float('nan'), float('inf'), True])
def test_invalid_limits_rejected(value):
    with pytest.raises(ValueError):
        Limits(max_seconds=value)


def test_export_explicitly_offline_demo_evidence(tmp_path):
    # Optional persistent audit export; test double use is explicit in each summary.
    evidence = Path(os.environ.get('AGENTHARNESS_EVIDENCE_DIR', tmp_path/'evidence'))
    evidence.mkdir(parents=True, exist_ok=True)
    manifest = {"type": "OFFLINE_TEST_DOUBLE", "live": "NOT_RUN", "runs": []}
    for case, expected in [('a', GOLDEN_A), ('b', GOLDEN_B), ('a-mutated', GOLDEN_A)]:
        inputs = evidence/'cases'/case/'inputs'
        shutil.copytree(ROOT/'demos'/('b' if case == 'b' else 'a')/'inputs', inputs)
        report = copy.deepcopy(expected)
        if case == 'a-mutated':
            path = inputs/'issues.md'
            path.write_text(path.read_text().replace('ISSUE-102 | high', 'ISSUE-102 | critical'))
            report['issues'][1]['severity'] = 'critical'
            report['issues'][1]['source']['quote'] = report['issues'][1]['source']['quote'].replace(' | high | ', ' | critical | ')
        result = run(ScriptedProvider(script(report)), inputs, evidence/case)
        assert result['state'] == 'COMPLETED'
        manifest['runs'].append({"case": case, "run_dir": result['run_dir'], "state": result['state'], "verification": result['verification']})
    # Failure trace with an over-boundary write followed by a write that must not run.
    result = run(ScriptedProvider([tool_reply(call('denied', 'write_file', path='inputs/README.md', content='forbidden'), call('skip', 'write_file', path='outputs/bad.txt', content='forbidden'))]),
                 evidence/'cases/a/inputs', evidence/'denied')
    assert result['state'] == 'FAILED' and not (evidence/'denied/artifacts/bad.txt').exists()
    manifest['runs'].append({"case": 'denied', "run_dir": result['run_dir'], "state": result['state'], "reason": result['reason']})
    (evidence/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')


def test_run_directory_cannot_modify_inputs_during_setup(inputs):
    before = snapshot(inputs)
    with pytest.raises(ValueError, match='disjoint'):
        run(ScriptedProvider([]), inputs, inputs/'forbidden-run')
    assert snapshot(inputs) == before
    assert not (inputs/'forbidden-run').exists()


def test_failed_call_records_unknown_usage_and_elapsed_time(inputs, tmp_path):
    result = run(ScriptedProvider([ProviderFailure('rate_limit')]), inputs, tmp_path/'run')
    usage = json.loads((tmp_path/'run/usage.json').read_text())
    assert usage['calls'][0]['usage'] is None
    assert usage['calls'][0]['seconds'] >= 0
    assert usage['calls'][0]['error'] == 'rate_limit'
    assert result['model_calls'] == 1


def test_output_usage_above_request_is_explicit_failure(inputs, tmp_path):
    reply = final()
    reply.usage['completion_tokens'] = 1000000
    result = run(ScriptedProvider([reply]), inputs, tmp_path/'run')
    assert result['reason'] == 'provider_exceeded_output_limit'


def test_wall_time_exceeded_between_tools_stops_next_action(inputs, tmp_path, monkeypatch):
    from agentharness.tools import FileTools
    import time
    execute = FileTools.execute
    def slow(self, name, args):
        result = execute(self, name, args)
        time.sleep(0.03)
        return result
    monkeypatch.setattr(FileTools, 'execute', slow)
    provider = ScriptedProvider([tool_reply(call('first', 'list_directory', path='inputs'),
                                          call('skip', 'write_file', path='outputs/bad.txt', content='bad'))])
    result = run(provider, inputs, tmp_path/'run', Limits(max_seconds=0.02))
    assert result['state'] == 'LIMITED' and result['reason'] == 'wall_time_budget'
    assert result['tool_calls'] <= 1
    assert not (tmp_path/'run/artifacts/bad.txt').exists()

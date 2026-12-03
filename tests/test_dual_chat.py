import asyncio
import json
from types import SimpleNamespace

import pytest

pytest.importorskip('pydantic_ai')

from agentharness.cli import main
from agentharness.dual_chat import run_dual
from test_pai_chat import IsolatedPort, fake_keys, fixture_client, stream


PLAN = {'objective': 'test objective', 'steps': ['Inspect the fixture'], 'checks': ['Verify output']}


@pytest.fixture(autouse=True)
def isolate_wiki(monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_WIKI_DIR', '')


def args(root, **values):
    return SimpleNamespace(**{'run_dir': root, 'task': 'Initial task', 'resume': False, 'workspace': None,
                              'execution_image': None, 'planner_profile': None, 'executor_profile': None,
                              'planner_config': None, 'executor_config': None, **values})


def run(options, handler, **kwargs):
    return asyncio.run(run_dual(options, client_factory=fixture_client(handler), **kwargs))


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def test_paired_sse_and_executor_resume_use_same_plan_prefix(tmp_path, monkeypatch):
    from agentharness import terminal_ledger as ledger_module

    backend = IsolatedPort()

    async def prepare(_):
        backend.ready = True

    monkeypatch.setattr(backend, 'prepare', prepare)
    monkeypatch.setattr(ledger_module, 'DockerWorkBackend', lambda _: backend)
    wiki = tmp_path / 'wiki'
    wiki.mkdir()
    (wiki / 'note.md').write_text('# offline fixture\nlocal material', encoding='utf-8')
    monkeypatch.setenv('AGENTHARNESS_WIKI_DIR', str(wiki))
    root = tmp_path / 'dual'
    calls = []
    approved = []

    async def approve(event):
        assert event['tool'] == 'bash'
        approved.append(event['request_id'])
        assert not backend.commands
        return True

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        tools = {tool['function']['name'] for tool in body['tools']}
        if request.url.host != 'api.deepseek.com':
            assert not (root / 'executor').exists()
            assert tools == {'wiki_search', 'wiki_read', 'read_context'}
            if len(calls) == 1:
                return stream('read', tool_name='wiki_search', text='{"query":"fixture"}', usage=None)
            assert 'local material' in json.dumps(body['messages'])
            return stream(text=json.dumps(PLAN), usage=None)
        assert read(root / 'plan.json') == PLAN and 'bash' in tools
        if len(calls) == 3:
            return stream('read', model='deepseek-flash', tool_name='bash', text='{"command":"fixture-only"}')
        return stream(text='worked', model='deepseek-flash')

    status, receipt = run(args(root, execution_image='local-fixture'), handler, approval=approve)
    assert status == 'COMPLETED' and len(calls) == 4 and len(approved) == 1
    result = read(receipt)
    assert result['models'] == [{'role':'planner','provider':'relay','model':'gpt-6.1-sol'},
                                {'role':'executor','provider':'deepseek','model':'deepseek-flash'}]
    assert result['provider_profile'] == 'dual-planner-executor' and result['billing_mode'] == 'estimated_or_relay'
    assert result['score'] == {'scheduled':1,'valid':0,'passed':0} and result['cost_usd'] is None
    assert result['stages']['planner']['estimated_requests'] == 2
    assert result['stages']['executor']['reported_tokens']['input_tokens'] == 80
    old_receipt, old_plan = receipt.read_bytes(), (root / 'plan.json').read_bytes()
    status, next_receipt = run(args(root, resume=True, task='Explicit next task'), handler)
    assert status == 'COMPLETED' and len(calls) == 5 and receipt != next_receipt
    initial, continued = calls[2]['messages'], calls[-1]['messages']
    assert initial[0] == continued[0] and 'test objective' in json.dumps(initial[0])
    assert initial == continued[:len(initial)] and 'Explicit next task' in json.dumps(continued)
    assert read(next_receipt)['executor_session'] == result['executor_session']
    assert read(next_receipt)['stages']['planner']['reused'] is True
    assert receipt.read_bytes() == old_receipt and (root / 'plan.json').read_bytes() == old_plan


@pytest.mark.parametrize('failure', ['invalid-plan', 'duplicate-field', 'planner-bash', 'missing-usage'])
def test_fails_closed_before_executor(tmp_path, failure):
    root = tmp_path / 'dual'
    calls = []

    def handler(request):
        calls.append(request.url)
        if failure == 'planner-bash':
            return stream('read', tool_name='bash', text='{"command":"fixture-only"}')
        if failure == 'missing-usage':
            return stream(text=json.dumps(PLAN), model='deepseek-flash', usage=None)
        return stream(text=('not a plan' if failure == 'invalid-plan' else
                            '{"objective":"old",' + json.dumps(PLAN)[1:]))

    status, receipt = run(args(root, planner_profile='eval' if failure == 'missing-usage' else 'daily'), handler)
    assert status == ('INVALID_PLAN' if failure in {'invalid-plan','duplicate-field'} else 'PLANNER_STOPPED')
    assert len(calls) == 1 and not (root / 'executor').exists() and not (root / 'plan.json').exists()
    assert read(receipt)['stages']['executor']['state'] == 'NOT_STARTED'
    with pytest.raises(ValueError, match='no resumable executor'):
        run(args(root, resume=True), handler)
    assert len(calls) == 1


def test_frozen_checkpoint_rejects_route_drift_and_edited_plan(tmp_path, monkeypatch):
    root = tmp_path / 'dual'
    calls = []

    def handler(request):
        calls.append(request.url)
        if len(calls) == 1:
            return stream(text=json.dumps(PLAN))
        assert len(calls) == 2
        return stream(model='deepseek-flash')

    assert run(args(root), handler)[0] == 'COMPLETED'
    from agentharness.sessions import ChatManager
    from dataclasses import replace
    config = ChatManager.config
    monkeypatch.setattr(ChatManager, 'config', lambda self, profile:
                        replace(config(self, profile), reasoning_effort='low'))
    with pytest.raises(ValueError, match='Frozen dual-model route changed'):
        run(args(root, resume=True), handler)
    (root / 'plan.json').write_text(json.dumps({**PLAN, 'objective':'tampered'}), encoding='utf-8')
    with pytest.raises(ValueError, match='Frozen plan digest mismatch'):
        run(args(root, resume=True), handler)
    assert len(calls) == 2


def test_cli_help_does_not_require_credentials(capsys):
    with pytest.raises(SystemExit) as done:
        main(['dual-chat','--help'])
    assert done.value.code == 0 and '--resume' in capsys.readouterr().out


def test_duplicate_fields_in_frozen_plan_rejected_before_resume(tmp_path):
    root = tmp_path / 'dual'
    calls = []

    def handler(request):
        calls.append(request.url)
        return stream(text=json.dumps(PLAN)) if len(calls) == 1 else stream(model='deepseek-flash')

    assert run(args(root), handler)[0] == 'COMPLETED'
    (root / 'plan.json').write_text('{"objective":"duplicate",' + json.dumps(PLAN)[1:], encoding='utf-8')
    with pytest.raises(ValueError):
        run(args(root, resume=True), handler)
    assert len(calls) == 2


@pytest.mark.parametrize('trigger', ['failures', 'deviation', 'denied', 'wallet', 'observer_error'])
def test_observer_is_one_budgeted_advisory_call(tmp_path, monkeypatch, trigger):
    import httpx
    from agentharness import terminal_ledger

    failed = {'exit_code': 1, 'output': 'raw fixture output must stay local',
              'truncated': False, 'seconds': 0.01}
    backend = IsolatedPort(results=[dict(failed) for _ in range(3)])
    monkeypatch.setattr(terminal_ledger, 'DockerWorkBackend', lambda _: backend)
    root = tmp_path / 'dual'
    calls, approvals = [], []

    async def approve(event):
        approvals.append(event['command'])
        return trigger != 'denied'

    def executor_request(kind, **kwargs):
        return stream(kind, model='deepseek-flash', **kwargs)

    def handler(request):
        body = json.loads(request.content)
        tools = {tool['function']['name'] for tool in body.get('tools', [])}
        row = read(root / 'wallet.json')['requests'][-1]
        calls.append(row['role'])
        assert row['status'] == 'reserved_unknown_usage'
        if row['role'] == 'planner':
            assert 'bash' not in tools and 'report_plan_deviation' not in tools
            return stream(text=json.dumps(PLAN))
        if row['role'] == 'observer':
            assert request.url.host != 'api.deepseek.com' and tools == set()
            assert not (root / 'observer' / 'work' / 'source.py').exists()
            wire = json.dumps(body)
            assert 'raw fixture output' not in wire and 'fixture-only' not in wire
            assert ('reported_plan_deviation' if trigger == 'deviation' else 'consecutive_command_failures') in wire
            if trigger == 'observer_error':
                return httpx.Response(502, json={'error': {'message': 'fixture outage'}})
            return stream(text='Verify the frozen check before continuing.')
        assert request.url.host == 'api.deepseek.com'
        assert 'bash' in tools and 'report_plan_deviation' in tools
        n = calls.count('executor')
        if trigger == 'deviation' and n <= 2:
            return executor_request('read', tool_name='report_plan_deviation',
                                    text=json.dumps({'step': 2 if n == 1 else 1, 'reason': 'missing_prerequisite'}))
        if trigger != 'deviation' and n <= 3:
            if n == 3 and trigger == 'failures':
                assert 'Verify the frozen check' in json.dumps(body)
            if trigger == 'wallet' and n == 2:
                return executor_request('tool', usage={'prompt_tokens': 60000, 'completion_tokens': 15000})
            return executor_request('tool')
        if trigger == 'deviation':
            assert 'Verify the frozen check' in json.dumps(body)
        return executor_request('text', text='finished')

    state, receipt = run(args(root, budget_usd='.05' if trigger == 'wallet' else '.35',
                              execution_image='local-fixture', observer=True), handler, approval=approve)
    result = read(receipt)
    observer = result['stages']['observer']
    if trigger == 'denied':
        assert state == 'EXECUTOR_STOPPED' and observer == {'state': 'NOT_STARTED'}
        assert not backend.commands and len(approvals) == 1
    elif trigger == 'wallet':
        assert state == 'EXECUTOR_STOPPED' and observer['reason'] == 'usd_budget'
        assert observer['model_attempts'] == [] and 'observer' not in calls
    else:
        assert state == 'COMPLETED' and calls.count('observer') == 1
        assert len(observer['model_attempts']) == 1
        if trigger == 'observer_error':
            assert observer['reason'] == 'provider_or_protocol_error' and 'advice' not in observer
            assert observer['error_detail_code'] == 'provider_http_error'
        else:
            assert observer['reported_requests'] == 1 and observer['advice'].startswith('Verify')
        assert len(backend.commands) == len(approvals) == (0 if trigger == 'deviation' else 3)
    assert [row['role'] for row in result['wallet']['requests']] == calls
    assert result['wallet']['charged_nano'] <= 350000000


@pytest.mark.parametrize('bad_args', [{}, {'budget_usd': '.35', 'executor_only': True},
                                     {'budget_usd': '.35', 'resume': True}])
def test_observer_requires_new_budgeted_dual_trial(tmp_path, bad_args):
    root = tmp_path / 'dual'

    def forbidden(_):
        pytest.fail('Observer misconfiguration must not contact any provider')

    with pytest.raises(ValueError, match='new budgeted dual trial'):
        run(args(root, observer=True, **bad_args), forbidden)
    assert not root.exists()


def test_observer_rejects_returned_tool_call_and_respects_explicit_routes(tmp_path):
    from test_pai_chat import USAGE
    planner = tmp_path / 'planner.json'
    official = tmp_path / 'official.json'
    planner.write_text(json.dumps({'base_url': 'https://api.yunsuisui.top/v1', 'model': 'gpt-6.2-sol',
                                   'api_key': 'fixture-relay'}), encoding='utf-8')
    official.write_text(json.dumps({'base_url': 'https://api.deepseek.com', 'model': 'deepseek-flash',
                                    'reasoning_protocol': 'deepseek', 'reasoning_effort': 'low',
                                    'api_key': 'fixture-official'}), encoding='utf-8')
    root = tmp_path / 'trial'
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if len(calls) == 1:
            return stream(text=json.dumps(PLAN), model='gpt-6.2-sol', usage=USAGE)
        if len(calls) == 2:
            return stream('read', model='deepseek-flash', tool_name='report_plan_deviation',
                          text='{"step":1,"reason":"check_cannot_be_run"}')
        if len(calls) == 3:
            return stream('tool', model='gpt-6.2-sol')  # malicious provider response; never registered
        assert len(calls) == 4
        return stream(model='deepseek-flash')

    status, receipt = run(args(root, budget_usd='.35', observer=True, planner_config=planner,
                               executor_config=official), handler)
    assert status == 'COMPLETED'
    assert calls == ['api.yunsuisui.top', 'api.deepseek.com', 'api.yunsuisui.top', 'api.deepseek.com']
    observer = read(receipt)['stages']['observer']
    assert observer['reason'] == 'observer_tool_forbidden' and 'advice' not in observer
    assert not list((root / 'observer' / 'turns').glob('*/execution-state.json'))

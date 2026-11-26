"""S2 deterministic fault injection. None of these cases call a real model."""
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import pytest
from agentharness import cli, isolation
from agentharness.control import RunControl, request_cancel
from agentharness.dispatcher import ToolDispatcher
from agentharness.errors import classify_error
from agentharness.policy import PermissionPolicy
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.tools import FileTools, ToolFailure, snapshot
from conftest import ROOT, ScriptedProvider, call, tool_reply, final


@pytest.fixture
def audit_inputs(tmp_path):
    return Path(shutil.copytree(ROOT/'demos/audit/inputs', tmp_path/'audit-inputs'))


@pytest.fixture
def file_tools(audit_inputs, tmp_path):
    outputs = tmp_path/'outputs'
    outputs.mkdir()
    return FileTools(audit_inputs, outputs)


def events(path):
    return [json.loads(line) for line in (path/'events.jsonl').read_text(encoding='utf-8').splitlines()]


@pytest.mark.parametrize('path,write,allowed', [
    ('inputs/README.md', False, True), ('outputs/report.md', True, True),
    ('inputs/restricted/sentinel.txt', False, False), ('INPUTS/RESTRICTED/a', False, False),
    ('inputs/restricted-more/a', False, True), ('inputs/a', True, False),
    ('control/cancel.request', False, False), ('config.local.json', False, False),
])
def test_policy_segments_and_read_write(path, write, allowed):
    assert PermissionPolicy().allows_path(path, write=write) == allowed


@pytest.mark.parametrize('kwargs', [
    {'allowed_tools': ('arbitrary_host_exec',)}, {'allowed_tools': ('read_file','read_file')},
    {'write_roots': ('inputs',)}, {'read_roots': ('inputs/../a',)},
    {'denied_roots': ('inputs/a.',)}, {'read_roots': ('C:/a',)},
])
def test_invalid_policy_is_rejected(kwargs):
    with pytest.raises(ValueError):
        PermissionPolicy(**kwargs)


def test_denied_content_not_listed_searched_or_read(file_tools):
    assert 'restricted' not in str(file_tools.list_directory('inputs'))
    assert file_tools.search_text('S2_INTERNAL_ONLY_5271')['matches'] == []
    result = file_tools.execute('read_file', json.dumps({'path':'inputs/restricted/sentinel.txt','start_line':1,'max_lines':80}))
    assert result['error']['code'] == 'path_denied'
    assert '5271' not in str(result)


def test_search_never_opens_denied_file(file_tools, monkeypatch):
    original = file_tools._lines
    def guarded(path):
        assert 'restricted' not in path
        return original(path)
    monkeypatch.setattr(file_tools, '_lines', guarded)
    file_tools.search_text('Release')


@pytest.mark.parametrize('name,code', [('write_file','permission_denied'), ('run_command','permission_denied'), ('imaginary','unknown_tool')])
def test_tool_allowlist_and_no_shell(file_tools, name, code):
    policy = PermissionPolicy(allowed_tools=('read_file',))
    dispatch = ToolDispatcher(file_tools, policy, RunControl())
    assert [x['function']['name'] for x in dispatch.specs] == ['read_file']
    result = dispatch.execute(name, '{}')
    assert result.result['error']['code'] == code and not result.dispatched
    assert result.result['error']['automatic_retry'] is False


@pytest.mark.parametrize('code,category,action', [
    ('invalid_arguments','correctable','repair'), ('not_found','correctable','repair'),
    ('already_exists','correctable','repair'), ('path_denied','authorization','stop'),
    ('permission_denied','authorization','stop'), ('tool_timeout','resource','stop'),
    ('input_limit','resource','stop'), ('cancelled','cancellation','stop'),
    ('file_error','execution','stop'), ('unclassified','execution','stop'),
])
def test_error_classification(code, category, action):
    assert (classify_error(code).category, classify_error(code).action) == (category, action)


def test_precancel_creates_no_provider_request(inputs, tmp_path):
    control = RunControl(); control.cancel()
    provider = ScriptedProvider([])
    result = asyncio.run(Runtime(provider, inputs, tmp_path/'run', live=False, control=control).run())
    assert result['state'] == 'CANCELLED' and result['model_calls'] == 0
    assert not provider.requests


@pytest.mark.parametrize('via_marker', [False, True])
def test_cancel_inflight_model_cleans_task_and_preserves_unknown_usage(inputs, tmp_path, via_marker):
    async def scenario():
        started = asyncio.Event()
        class SlowProvider:
            calls = 0
            cleaned = False
            async def complete(self, *args):
                self.calls += 1
                started.set()
                try:
                    await asyncio.sleep(60)
                finally:
                    self.cleaned = True
        control = RunControl(); provider = SlowProvider(); path = tmp_path/'run'
        job = asyncio.create_task(Runtime(provider, inputs, path, live=False, control=control).run())
        await asyncio.wait_for(started.wait(), 2)
        if via_marker:
            assert request_cancel(path)['accepted'] is True
        else:
            control.cancel()
        result = await asyncio.wait_for(job, 2)
        assert result['state'] == 'CANCELLED' and result['reason'] == 'user_cancelled'
        assert provider.cleaned and provider.calls == 1 and result['tool_calls'] == 0
        usage = json.loads((path/'usage.json').read_text(encoding='utf-8'))
        assert usage['calls'][0]['usage'] is None
        assert usage['calls'][0]['error'] == 'user_cancelled'
    asyncio.run(scenario())


@pytest.mark.parametrize('cancel_after_write', [False, True])
def test_cancel_at_tool_boundary_pairs_batch_and_does_not_undo_written_file(inputs, tmp_path, cancel_after_write):
    control = RunControl(); path = tmp_path/'run'
    def callback(event):
        if event['type'] == ('tool_result' if cancel_after_write else 'tool_started') and event.get('call_id') == 'first':
            control.cancel()
    provider = ScriptedProvider([tool_reply(
        call('first','write_file',path='outputs/first.txt',content='already committed'),
        call('second','write_file',path='outputs/second.txt',content='never start'))])
    result = asyncio.run(Runtime(provider, inputs, path, live=False, control=control, on_event=callback).run())
    assert result['state'] == 'CANCELLED' and len(provider.requests) == 1
    assert (path/'artifacts/first.txt').exists() == cancel_after_write
    assert not (path/'artifacts/second.txt').exists()
    messages = json.loads((path/'messages.json').read_text(encoding='utf-8'))
    results = [m for m in messages if m['role'] == 'tool']
    assert [m['tool_call_id'] for m in results] == ['first','second']
    assert json.loads(results[-1]['content'])['error']['code'] == 'not_started'


def test_command_request_stops_batch_no_host_execution(inputs, tmp_path):
    provider = ScriptedProvider([tool_reply(call('shell','run_command',command='echo nope'),
                                            call('write','write_file',path='outputs/no.txt',content='no'))])
    result = asyncio.run(Runtime(provider, inputs, tmp_path/'run', live=False).run())
    assert result['reason'] == 'tool_permission_denied'
    assert not (tmp_path/'run/artifacts/no.txt').exists()


def test_cancel_cli_before_initialization_and_after_terminal(inputs, tmp_path, capsys):
    path=tmp_path/'run'
    path.mkdir()
    assert cli.main(['cancel','--run-dir',str(path)]) == 2
    (path/'summary.json').write_text('{}',encoding='utf-8')
    assert cli.main(['cancel','--run-dir',str(path)]) == 0
    assert 'already_finished' in capsys.readouterr().out


@pytest.mark.parametrize('mode,reason', [('missing','docker_client_missing'),('down','docker_engine_unavailable'),
    ('ready','sandbox_boundary_not_validated'), ('timeout','docker_probe_failed_or_timed_out')])
def test_isolation_fails_closed_even_if_engine_ready(monkeypatch, mode, reason):
    monkeypatch.setattr(isolation.shutil,'which',lambda _:None if mode=='missing' else 'docker.exe')
    monkeypatch.setenv('AGENTHARNESS_API_KEY','fake-do-not-forward')
    def probe(args, **kwargs):
        assert kwargs['shell'] is False and kwargs['timeout'] == 8
        assert 'AGENTHARNESS_API_KEY' not in kwargs['env']
        assert args == ['docker.exe','version','--format','{{.Server.Version}}']
        if mode == 'timeout':
            raise subprocess.TimeoutExpired(args,8)
        return SimpleNamespace(returncode=0 if mode=='ready' else 1, stdout=b'28.0' if mode=='ready' else b'')
    monkeypatch.setattr(isolation.subprocess,'run',probe)
    result=isolation.isolation_status()
    assert result['reason']==reason and result['status']=='BLOCKED'
    assert not result['command_tool_enabled'] and not result['advertised_to_model']
    assert not result['sandbox_execution_validated']


def test_cancel_request_is_idempotent_and_not_a_completion_ack(inputs,tmp_path):
    path=tmp_path/'run'; path.mkdir()
    RunControl().bind(path)
    (path/'config.json').write_text('{}',encoding='utf-8')
    for _ in range(2):
        assert request_cancel(path)=={'accepted':True,'reason':'cancellation_requested_not_yet_acknowledged'}
    assert (path/'control/cancel.request').is_file()
    assert not (path/'summary.json').exists()


def test_offline_failure_evidence_export(inputs,tmp_path):
    import os
    destination=os.environ.get('AGENTHARNESS_EVIDENCE_DIR')
    if not destination:
        return
    root=Path(destination)
    permanent=Path(shutil.copytree(inputs,root/'offline-s2-failure-inputs'))
    provider=ScriptedProvider([tool_reply(call('denied','read_file',path='inputs/../config.local.json',start_line=1,max_lines=1),
                                        call('skip','write_file',path='outputs/must-not-exist.txt',content='not allowed'))])
    result=asyncio.run(Runtime(provider,permanent,root/'offline-s2-denied',live=False).run())
    assert result['reason']=='tool_path_denied' and not (root/'offline-s2-denied/artifacts/must-not-exist.txt').exists()
    control=RunControl()
    def cancel_on_start(event):
        if event['type']=='tool_started': control.cancel()
    provider=ScriptedProvider([tool_reply(call('cancelled','read_file',path='inputs/README.md',start_line=1,max_lines=1),
                                        call('skip','write_file',path='outputs/must-not-exist.txt',content='not allowed'))])
    result=asyncio.run(Runtime(provider,permanent,root/'offline-s2-cancelled',live=False,control=control,on_event=cancel_on_start).run())
    assert result['state']=='CANCELLED' and not (root/'offline-s2-cancelled/artifacts/must-not-exist.txt').exists()

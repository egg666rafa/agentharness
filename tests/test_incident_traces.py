import asyncio
from copy import deepcopy
import json
from threading import Event

from fastapi.testclient import TestClient
import pytest

from agentharness import incident_traces as trace
from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.provider import ProviderFailure, Reply
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider, call, final, tool_reply
from test_model_workbench import post, terminal
from test_workbench_relay_pilot import CONFIG


RAW = r'Bearer sk-fixture-SENSITIVEsecret-000000 D:\private\token.env \\server\confidential /home/private/token'
USAGE = {'prompt_tokens': 8, 'completion_tokens': 7, 'total_tokens': 15}


def incidents():
    trace.RECORDER.queue.join()
    return [p.read_text(encoding='ascii') for p in trace.DEFAULT_ROOT.glob('*/*.jsonl')]


def signals():
    return {json.loads(f.splitlines()[0])['case_id'] for f in incidents()}


@pytest.mark.parametrize('code,transport,tracked', [
    ('http_error', None, False), ('provider_timeout', None, False), ('connection', None, False),
    ('malformed_stream_response', None, True), ('connection', 'StreamEndedBeforeTerminal', True),
])
def test_runtime_channel_noise_is_not_a_capability_incident(inputs, tmp_path, code, transport, tracked):
    class Provider:
        async def complete(self, *_):
            raise ProviderFailure(code, http_status=502 if code == 'http_error' else None,
                                  transport=transport, diagnostic=RAW)
    out = asyncio.run(Runtime(Provider(), inputs, tmp_path/'run', live=False).run())
    assert out['state'] == 'FAILED' and out['reason'] == code
    saved = incidents()
    assert len(saved) == int(tracked)
    if tracked:
        meta, event, terminal_row = [json.loads(row) for row in saved[0].splitlines()]
        assert (meta['schema'], meta['split'], meta['sanitized']) == ('evalharness-trace-v1', 'dev_expansion', True)
        assert event['code'] == 'observed_context' and terminal_row['code'] == 'PROVIDER_ERROR'
        assert 'SENSITIVEsecret' not in saved[0]


def test_runtime_tool_gate_and_delivery_export_fixed_templates(inputs, tmp_path):
    provider = ScriptedProvider([tool_reply(call('bad', 'read_file', path=RAW, start_line=0, max_lines=10)), final(RAW)])
    asyncio.run(Runtime(provider, inputs, tmp_path/'run', live=False).run())
    assert signals() == {'runtime-tool_policy', 'runtime-missing_artifact'}
    for saved in incidents():
        for value in ('Bearer', 'SENSITIVEsecret', 'private', 'confidential', 'token.env'):
            assert value not in saved
        assert '<WORKSPACE>' in saved


def test_bounded_writer_never_waits_for_io_and_does_not_accept_arbitrary_fields(monkeypatch):
    started, release = Event(), Event()
    records = []
    original = trace.write_trace

    def stalled(*args):
        started.set()
        assert release.wait(5)
        records.append(original(*args))

    monkeypatch.setattr(trace, 'write_trace', stalled)
    rec = trace.Recorder(capacity=1)
    assert not rec.submit('runtime', RAW)
    assert rec.submit('runtime', 'tool') and started.wait(5)
    try:
        assert rec.submit('runtime', 'tool')
        assert not rec.submit('runtime', 'tool') and rec.dropped == 1
    finally:
        release.set()
    rec.queue.join()
    assert len(set(records)) == 2 and all(p.is_file() for p in records)
    assert not list(trace.DEFAULT_ROOT.rglob('*.pending'))


def test_storage_failure_does_not_break_the_worker(monkeypatch):
    calls = []
    def write(*_):
        calls.append(1)
        if len(calls) == 1:
            raise OSError(RAW)
    monkeypatch.setattr(trace, 'write_trace', write)
    rec = trace.Recorder()
    assert rec.submit('runtime', 'tool') and rec.submit('runtime', 'tool')
    rec.queue.join()
    assert rec.errors == 1 and len(calls) == 2


def test_node_downgrade_and_explicit_user_correction_are_not_turn_failures(monkeypatch, tmp_path):
    monkeypatch.setenv('AH_WORKBENCH_SIDECAR_KEY', 'loopback-fixture-only')
    cfg = {**deepcopy(CONFIG), 'sidecar':{'daily_output_tokens':200_000}}

    class Provider:
        async def complete(self, messages, *_):
            text = RAW
            if messages[0]['content'].startswith('You are the turn controller'):
                text = '[{"handle":"deepseek","goal":"fixture","read_paths":[],"write_paths":[]}]'
            return Reply({'role':'assistant','content':text}, 'stop', 'fixture', USAGE)

        complete_stream = complete

    manager = ChatManager(tmp_path/'service', provider_factory=lambda *_:Provider(),
                          limits=Limits(max_model_calls=16, max_output_tokens=512, total_output_tokens=6000))
    with TestClient(create_app(manager, workbench_config=cfg), base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        sid = post(client, 'sessions', {}).json()['id']
        url = f'sessions/{sid}/messages'
        body = {'message':'/纠偏 @deepseek '+RAW, 'request_id':'fix-incident-001',
                'orchestration':{'mentions':['deepseek']}}
        created = post(client, url, body)
        assert created.status_code == 200, created.text
        turn_id = created.json()['id']
        turn = terminal(client, sid, turn_id)
        [node] = turn['workbench']['delegations']
        assert node['state'] == 'COMPLETED' and node['summary'] == RAW and node['output_mode'] == 'plain_text'
        action = {'node_id':node['id'], 'expected_attempt':node['attempt'],
                  'action':'collect_bad_case','request_id':'collect-incident-001'}
        endpoint = f'turns/{turn_id}/workbench-actions'
        assert post(client, endpoint, action).json()['accepted'] is True
        assert post(client, endpoint, action).json()['accepted'] is True
        assert post(client, url, body).status_code == 200
        assert terminal(client, sid, turn_id)['workbench']['delegations'][0]['attempt'] == 1
    saved = incidents()
    assert len(saved) == 3
    assert signals() == {'workbench-node-plain_text','workbench-user-manual_collect','workbench-user-manual_correction'}
    assert all('SENSITIVEsecret' not in row for row in saved)

@pytest.mark.parametrize('response_kind,expected', [('502', None), ('partial_sse', 'stream')])
def test_actual_openai_stream_boundary_offline(response_kind,expected):
    import httpx
    from openai import AsyncOpenAI
    from agentharness.config import ModelConfig
    from agentharness.provider import ChatCompletionsProvider

    def fake(_):
        if response_kind == '502':
            return httpx.Response(502, json={'error':{'message':RAW}})
        # A data frame with model text but transport EOF before a finish reason.
        chunk = {'id':'fixture', 'object':'chat.completion.chunk','created':1,'model':'fixture',
                 'choices':[{'index':0,'delta':{'content':RAW},'finish_reason':None}]}
        return httpx.Response(200, headers={'Content-Type':'text/event-stream'},
                              content='data: '+json.dumps(chunk)+'\n\n')

    async def run():
        cfg = ModelConfig(model='deepseek-chat')
        async with AsyncOpenAI(api_key='fixture-only', base_url='https://fixture.invalid/v1', max_retries=0,
                              http_client=httpx.AsyncClient(transport=httpx.MockTransport(fake))) as client:
            p = ChatCompletionsProvider(cfg, 'fixture-only', client=client)
            with pytest.raises(ProviderFailure) as raised:
                await p.complete_stream([{'role':'user','content':'test'}],[],16,5,lambda _: None)
        assert trace.provider_signal(raised.value.code, transport=raised.value.transport) == expected
        assert raised.value.http_status == (502 if response_kind == '502' else None)

    asyncio.run(run())

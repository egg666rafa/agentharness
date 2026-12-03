"""HTTP transport acceptance: synthetic data, real ledger, no live requests."""
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from agentharness.chat_api import create_app
from test_pai_chat import fixture_client, stream, USAGE

TOKEN = 'offline-api-token-' + 'x'*32
BASE = 'http://127.0.0.1:8781'
HEADERS = {'Authorization': 'Bearer ' + TOKEN}


@pytest.fixture(autouse=True)
def offline_credentials(monkeypatch, tmp_path):
    from agentharness import config
    monkeypatch.setattr(config, 'CHAT_CONFIG_PATH', tmp_path/'no-chat-config.json')
    monkeypatch.delenv('AGENTHARNESS_WIKI_DIR', raising=False)
    monkeypatch.setenv('AGENTHARNESS_RELAY_API_KEY', 'fixture-relay')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'fixture-official')


def decode(response):
    assert response.status_code == 200, response.text
    assert response.headers['content-type'].startswith('text/event-stream')
    assert response.headers['cache-control'] == 'no-store'
    output = []
    for frame in response.text.strip().split('\n\n'):
        event, data = frame.split('\n', 1)
        payload = json.loads(data.removeprefix('data: '))
        assert event == 'event: ' + payload['type']
        output.append(payload)
    return output


def no_http(*args):
    pytest.fail('Model client created before an authorized turn')


def test_health_auth_and_request_contract(tmp_path):
    app = create_app(tmp_path/'api', token=TOKEN, client_factory=no_http)
    with TestClient(app, base_url=BASE) as client:
        assert client.get('/health').json() == {'status': 'ready', 'wiki_available': False, 'execution_enabled': False}
        assert client.post('/api/chat/stream', json={'message':'hello'}).status_code == 401
        assert client.post('/api/chat/stream', json={'message':'hello'}, headers={**HEADERS, 'Origin':'https://other.example'}).status_code == 403
        assert client.post('/api/chat/stream', json={'message':'hello'}, headers={**HEADERS, 'Host':'other.example'}).status_code == 403
        assert client.post('/api/chat/stream', content='hello', headers=HEADERS).status_code == 415
        assert client.post('/api/chat/stream', content='{', headers={**HEADERS, 'Content-Type':'application/json'}).status_code == 400
        for body in ({'message':''}, {'message':'a'*4001}, {'message':'hi','wiki_dir':'arbitrary'},
                     {'message':'hi','workspace':'other'}, {'message':'hi','profile':'eval'}, {'message':'hi','session_id':''}):
            assert client.post('/api/chat/stream', json=body, headers=HEADERS).status_code == 422
        assert client.post('/api/chat/stream', json={'message':'x','session_id':'0'*32}, headers=HEADERS).status_code == 404
        assert client.post('/api/chat/stream', content='x'*64001, headers={**HEADERS, 'Content-Type':'application/json'}).status_code == 413
        assert not app.state.ledger.manager.store.rows('SELECT * FROM turns')
    with pytest.raises(ValueError):
        create_app(tmp_path/'other', token='short')


def test_sse_actual_ledger_and_resume(tmp_path):
    model_requests = []

    def handler(req):
        body = json.loads(req.content)
        model_requests.append(body)
        assert 'bash' not in {t['function']['name'] for t in body['tools']}
        return stream(text='hello fixture')

    storage = tmp_path/'api'
    app = create_app(storage, token=TOKEN, client_factory=fixture_client(handler))
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        first = decode(client.post('/api/chat/stream', json={'message':'first user'}))
        assert [e['type'] for e in first] == ['session','text_delta','turn_summary']
        assert first[-1]['summary']['state'] == 'COMPLETED'
        assert first[1]['text'] == 'hello fixture'
        key = first[0]['session_id']
        second = decode(client.post('/api/chat/stream', json={'message':'second user','session_id':key}))
        assert second[0]['session_id'] == key
        assert len(model_requests) == 2
        assert any(m['role']=='user' and m['content']=='first user' for m in model_requests[1]['messages'])
        rows = app.state.ledger.manager.store.rows('SELECT state FROM turns')
        assert [r['state'] for r in rows] == ['COMPLETED','COMPLETED']
    assert len(list((storage/'turns').glob('*/terminal-summary.json'))) == 2


def test_wiki_progressive_disclosure_and_no_bash(tmp_path):
    vault = tmp_path/'vault'
    vault.mkdir()
    (vault/'notes.md').write_text('# WAL\n## Recovery\nRead the journal.\n' + 'x'*310 + '\nTAIL', encoding='utf-8')
    calls = []

    def handler(req):
        body = json.loads(req.content)
        calls.append(body)
        assert {t['function']['name'] for t in body['tools']} == {'wiki_search','wiki_read','read_context'}
        results = [m for m in body['messages'] if m['role']=='tool']
        if len(calls)==1:
            return stream('read', tool_name='wiki_search', text='{"query":"WAL Recovery", "limit":1}')
        if len(calls)==2:
            hit = json.loads(results[-1]['content'])['chunks'][0]
            assert 'TAIL' not in hit['snippet']
            return stream('read', tool_name='wiki_read', text=json.dumps({'file_path':hit['file_path'],
                'start_line':hit['line_range'][0], 'end_line':hit['line_range'][1]}))
        assert json.loads(results[-1]['content'])['note']['content'].endswith('TAIL')
        return stream(text='done')

    app = create_app(tmp_path/'api', token=TOKEN, wiki_dir=vault, client_factory=fixture_client(handler))
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        assert client.get('/health').json()['wiki_available'] is True
        rows = decode(client.post('/api/chat/stream', json={'message':'WAL recovery'}))
        assert [e['tool'] for e in rows if e['type']=='tool_started'] == ['wiki_search','wiki_read']
        assert rows[-1]['summary']['state'] == 'COMPLETED'
        assert len(calls)==3
        assert not any(e['type']=='approval_requested' for e in rows)


def test_unadvertised_command_cannot_execute(tmp_path, monkeypatch):
    from agentharness.harness_deps import HarnessDeps
    calls = []

    async def forbidden(*args, **kwargs):
        pytest.fail('HTTP service invoked bash')

    monkeypatch.setattr(HarnessDeps, 'bash', forbidden)

    def handler(req):
        body = json.loads(req.content)
        calls.append(body)
        assert 'bash' not in {t['function']['name'] for t in body['tools']}
        return stream('tool') if len(calls)==1 else stream(text='unavailable')

    storage = tmp_path/'api'
    app = create_app(storage, token=TOKEN, client_factory=fixture_client(handler))
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        rows = decode(client.post('/api/chat/stream', json={'message':'fixture'}))
        assert rows[-1]['type']=='turn_summary'
        assert not any(e['type']=='approval_requested' for e in rows)
        assert not list((storage/'turns').glob('*/execution-state.json'))


def test_eval_missing_usage_stops_before_wiki(tmp_path, monkeypatch):
    from agentharness.wiki_index import WikiIndex
    vault = tmp_path/'vault'
    vault.mkdir()
    def forbidden(*args):
        pytest.fail('Strict usage rejected response must not read Wiki')
    monkeypatch.setattr(WikiIndex,'search',forbidden)
    app = create_app(tmp_path/'api', token=TOKEN, wiki_dir=vault, profile='eval',
        client_factory=fixture_client(lambda req: stream('read', model='deepseek-flash', usage=None,
            tool_name='wiki_search', text='{"query":"fixture"}')))
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        rows = decode(client.post('/api/chat/stream', json={'message':'fixture'}))
        assert rows[-1]['summary']['reason']=='missing_reported_usage'


def test_disconnect_closes_ledger_turn_and_releases_lock(tmp_path, monkeypatch):
    from agentharness import pai_chat
    started = asyncio.Event()
    disconnected = asyncio.Event()
    closed = []

    async def fake_turn(*args, **kwargs):
        try:
            yield {'type':'text_delta','text':'partial'}
            started.set()
            await asyncio.Event().wait()
        finally:
            closed.append(True)

    monkeypatch.setattr(pai_chat, 'stream_turn', fake_turn)
    storage = tmp_path/'api'
    app = create_app(storage, token=TOKEN, client_factory=no_http)
    body = b'{"message":"interrupt fixture"}'
    scope = {'type':'http','asgi':{'version':'3.0','spec_version':'2.4'},'method':'POST',
             'scheme':'http','path':'/api/chat/stream','raw_path':b'/api/chat/stream','query_string':b'',
             'root_path':'','headers':[(b'host',b'127.0.0.1:8781'),(b'authorization',HEADERS['Authorization'].encode()),
             (b'content-type',b'application/json'),(b'content-length',str(len(body)).encode())],
             'client':('127.0.0.1',1),'server':('127.0.0.1',8781),'http_version':'1.1'}
    incoming = False
    sent = []

    async def receive():
        nonlocal incoming
        if not incoming:
            incoming = True
            return {'type':'http.request','body':body,'more_body':False}
        await disconnected.wait()
        return {'type':'http.disconnect'}

    async def send(message):
        sent.append(message)

    async def scenario():
        async with app.router.lifespan_context(app):
            connection = asyncio.create_task(app(scope, receive, send))
            try:
                await asyncio.wait_for(started.wait(),5)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=BASE,headers=HEADERS) as client:
                    assert (await client.post('/api/chat/stream',json={'message':'concurrent'})).status_code == 409
                disconnected.set()
                await asyncio.wait_for(connection,5)
                rows = app.state.ledger.manager.store.rows('SELECT id,session_id,state,reason FROM turns')
                assert len(rows)==1 and rows[0]['state']=='INTERRUPTED'
                assert rows[0]['reason']=='process_interrupted_no_replay'
                assert closed == [True] and not app.state.turn_lock.locked()
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url=BASE,headers=HEADERS) as client:
                    result = await client.post('/api/chat/stream',json={'message':'resume','session_id':rows[0]['session_id']})
                    assert decode(result)[-1] == {'type':'error','code':'turn_rejected'}
                assert len(app.state.ledger.manager.store.rows('SELECT * FROM turns'))==1
            finally:
                disconnected.set()
                if not connection.done():
                    connection.cancel()
                    await asyncio.gather(connection,return_exceptions=True)
    asyncio.run(asyncio.wait_for(scenario(),15))
    assert any(b'partial' in x.get('body',b'') for x in sent)


def test_cli_does_not_import_web_dependencies_for_batch(tmp_path):
    # Block imports instead of uninstalling dependencies or changing the machine.
    code = '''
import sys
from importlib.abc import MetaPathFinder
class Block(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'fastapi','uvicorn','starlette'}:
            raise ModuleNotFoundError(fullname, name=fullname)
sys.meta_path.insert(0, Block())
from agentharness.cli import main
try:
    main(['run','--help'])
except SystemExit as exc:
    assert exc.code == 0
assert not {'fastapi','uvicorn','starlette'} & sys.modules.keys()
from agentharness.chat_api import serve
try:
    serve('unused')
except ValueError as exc:
    assert 'requires' in str(exc)
else:
    raise AssertionError('missing web dependencies must fail only on API launch')
'''
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable,'-X','utf8','-B','-c',code],cwd=tmp_path,
                            env={**os.environ,'PYTHONPATH':str(root/'src')},capture_output=True,timeout=20)
    assert result.returncode==0,result.stderr.decode('utf-8',errors='replace')


def test_mismatched_request_length_rejected_before_turn(tmp_path):
    storage = tmp_path / 'api'
    app = create_app(storage, token=TOKEN, client_factory=no_http)
    with TestClient(app, base_url=BASE, headers=HEADERS) as client:
        response = client.post('/api/chat/stream', content=b'{"message":"offline"}',
                               headers={'Content-Type': 'application/json', 'Content-Length': '1'})
        assert response.status_code == 400 and response.json()['error'] == 'invalid_length'
        assert app.state.ledger.manager.store.rows('SELECT id FROM turns') == []

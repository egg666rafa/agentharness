import asyncio
import json
import socket
import time

import httpx2
import pytest
from fastapi.testclient import TestClient

from agentharness import chat_models
from agentharness.chat_web import create_app
from agentharness.config import ModelConfig
from agentharness.sessions import ChatManager

BASE = 'https://vendor.example/v1'
KEY = 'sk-offline-fixture-not-real'
HEADERS = {'X-AgentHarness': 'local'}


@pytest.fixture
def upstream(monkeypatch):
    calls = []
    result = {'ids': ['alpha-tools', 'beta-chat', 'alpha-tools', KEY]}

    async def dns(self, host, port, **options):
        assert host == 'vendor.example' and port == 443 and options['type'] == socket.SOCK_STREAM
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, port))
                for ip in result.get('addresses', ['1.1.1.1'])]

    async def handle(self, request):
        assert request.url.host == '1.1.1.1'
        assert request.headers['host'] == 'vendor.example'
        assert request.extensions['sni_hostname'] == 'vendor.example'
        assert request.headers['authorization'] == f'Bearer {KEY}'
        assert request.headers['user-agent'] == chat_models.RELAY_USER_AGENT
        assert 'x-unrelated-secret' not in request.headers
        assert 'openai-organization' not in request.headers
        calls.append((request.method, request.url.path))
        if request.method == 'GET':
            if 'error' in result:
                return httpx2.Response(result['error'], text=KEY, headers={'Location': 'https://wrong.example/v1/models'})
            if 'body' in result:
                return httpx2.Response(200, content=result['body'])
            assert request.url.path == '/v1/models'
            return httpx2.Response(200, json={'data': [{'id': model} for model in result['ids']]})
        assert request.method == 'POST' and request.url.path == '/v1/chat/completions'
        data = json.loads(await request.aread())
        assert data['model'] == 'beta-chat' and data['stream'] is True
        assert KEY not in json.dumps(data)
        chunk = {'id': 'fixture-1', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'beta-chat',
                 'choices': [{'index': 0, 'delta': {'content': 'offline reply'}, 'finish_reason': 'stop'}],
                 'usage': {'prompt_tokens': 50, 'completion_tokens': 10, 'total_tokens': 60}}
        return httpx2.Response(200, text=f'data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n',
                               headers={'Content-Type': 'text/event-stream'})

    monkeypatch.setattr(asyncio.BaseEventLoop, 'getaddrinfo', dns)
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, 'handle_async_request', handle)
    monkeypatch.setenv('OPENAI_CUSTOM_HEADERS', 'X-Unrelated-Secret: never-forward')
    monkeypatch.setenv('OPENAI_ORG_ID', 'never-forward')
    return calls, result


def post(client, path, data):
    return client.post('/api/' + path, json=data, headers=HEADERS)


def discover(client, url=BASE):
    return post(client, 'chat-models/discover', {'base_url': url, 'api_key': KEY})


def add(client, result, *models):
    return post(client, 'chat-models/add', {'discovery_id': result['discovery_id'], 'models': list(models)})


def test_catalog_add_only_selected_and_routes_real_sdk_offline(tmp_path, upstream):
    calls, _ = upstream
    storage = tmp_path/'chat'
    manager = ChatManager(storage)
    with TestClient(create_app(manager), base_url='http://127.0.0.1:8765') as client:
        assert discover(client).status_code == 403
        assert client.get('/').status_code == 200
        before = client.get('/api/index').json()
        assert calls == []
        assert {p['name'] for p in before['profiles']} == {'relay', 'deepseek'}
        response = discover(client, BASE + '/chat/completions')
        assert response.status_code == 200, response.text
        assert KEY not in response.text
        result = response.json()
        assert result['base_url'] == BASE
        assert result['models'] == [{'id': 'alpha-tools', 'added': False}, {'id': 'beta-chat', 'added': False}]
        assert not manager.model_catalog.path.exists()
        assert calls == [('GET', '/v1/models')]
        assert add(client, result, 'unlisted').status_code == 400
        saved = add(client, result, 'beta-chat')
        assert saved.status_code == 200 and saved.json()['added'] == 1 and KEY not in saved.text
        profile, = saved.json()['profiles']
        assert add(client, result, 'alpha-tools').status_code == 400
        assert calls == [('GET', '/v1/models')]
        index = client.get('/api/index')
        assert KEY not in index.text
        assert index.json()['default_profile'] == before['default_profile']
        assert index.json()['profiles'][:-1] == before['profiles']
        assert index.json()['profiles'][-1]['model'] == 'beta-chat'
        assert index.json()['profiles'][-1]['provider_label'] == 'vendor.example'
        session = post(client, 'sessions', {'profile': profile}).json()
        turn = post(client, f"sessions/{session['id']}/messages", {'message': 'offline task', 'request_id': 'offline-model-test'}).json()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            detail = client.get('/api/sessions/'+session['id'])
            assert KEY not in detail.text
            row, = detail.json()['turns']
            if row['state'] in {'FAILED', 'COMPLETED'}:
                break
            time.sleep(.02)
        assert row['state'] == 'COMPLETED', row.get('reason')
        assert row['response'] == 'offline reply'
        assert calls == [('GET', '/v1/models'), ('POST', '/v1/chat/completions')]
        assert KEY not in (manager.path(turn['id'])/'checkpoint.json').read_text(encoding='utf-8')
        config, _ = manager.model_catalog.route(profile)
        from agentharness.runtime import Runtime
        from conftest import ScriptedProvider
        with pytest.raises(ValueError, match='same endpoint and model'):
            Runtime.from_checkpoint(ScriptedProvider([]), manager.path(turn['id']),
                                    model_config=chat_models.CustomChatConfig('different', BASE))
        assert Runtime.from_checkpoint(ScriptedProvider([]), manager.path(turn['id']), model_config=config).model_config['model'] == 'beta-chat'
    with TestClient(create_app(ChatManager(storage)), base_url='http://127.0.0.1:8765') as reopened:
        reopened.get('/')
        assert any(p['name'] == profile for p in reopened.get('/api/index').json()['profiles'])
        rediscovered = discover(reopened).json()
        assert rediscovered['models'][1] == {'id': 'beta-chat', 'added': True}
        assert add(reopened, rediscovered, 'beta-chat').json()['added'] == 0


@pytest.mark.parametrize('url', ['http://vendor.example', 'https://127.0.0.1', 'https://[::1]',
                                  'https://sub.local', 'https://user:secret@vendor.example/v1',
                                  'https://vendor.example/v1?token=secret', BASE + '/' + KEY])
def test_invalid_destination_never_connects(url, tmp_path, upstream):
    manager = ChatManager(tmp_path/'chat')
    with TestClient(create_app(manager), base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        failure = discover(client, url)
        assert failure.status_code == 400 and KEY not in failure.text
        assert upstream[0] == []
        assert not manager.model_catalog.path.exists()


@pytest.mark.parametrize('settings', [{'addresses': ['1.1.1.1', '192.168.5.2']}, {'error': 302},
                                      {'error': 401}, {'body': b'incomplete'}, {'body': b'{}'},
                                      {'body': b' ' * (chat_models.MAX_BODY + 1)}])
def test_failed_discovery_does_not_save_or_expose_upstream(settings, tmp_path, upstream):
    calls, result = upstream
    result.update(settings)
    manager = ChatManager(tmp_path/'chat')
    with TestClient(create_app(manager), base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        failure = discover(client)
        assert failure.status_code == 400 and KEY not in failure.text
        assert calls == ([] if 'addresses' in settings else [('GET', '/v1/models')])
        assert not manager.model_catalog.pending and not manager.model_catalog.path.exists()


def test_expired_selection_and_route_tampering_fail_closed(tmp_path, upstream, monkeypatch):
    catalog = chat_models.ModelCatalog(tmp_path)
    result = asyncio.run(catalog.discover(BASE, KEY))
    with monkeypatch.context() as m:
        m.setattr(chat_models.time, 'monotonic', lambda: float('inf'))
        with pytest.raises(ValueError, match='已过期'):
            catalog.add(result['discovery_id'], ['alpha-tools'])
    manager = ChatManager(tmp_path/'chat')
    create_app(manager)
    result = asyncio.run(manager.model_catalog.discover(BASE, KEY))
    name, = manager.model_catalog.add(result['discovery_id'], ['alpha-tools'])['profiles']
    with pytest.raises(ValueError, match='与提交时不一致'):
        manager._turn_route(name, {'base_url': BASE, 'model': 'different'})
    with pytest.raises(ValueError):
        ModelConfig(base_url=BASE, model='alpha-tools')


@pytest.mark.parametrize('env,expected', [
    ({}, None),
    ({'HTTP_PROXY': 'localhost:7897'}, 'http://localhost:7897'),
    ({'HTTPS_PROXY': 'https://localhost:7897', 'HTTP_PROXY': 'http://192.0.2.2:8080'}, 'http://localhost:7897'),
    ({'RELAY_PROXY_URL': 'https://127.0.0.1:7897', 'HTTPS_PROXY': 'http://192.0.2.2:8080',
      'NO_PROXY': 'vendor.example'}, 'http://127.0.0.1:7897'),
    ({'HTTPS_PROXY': 'https://proxy.example:8443'}, 'https://proxy.example:8443'),
    ({'HTTPS_PROXY': 'https://localhost:7897', 'NO_PROXY': '.example'}, None),
])
def test_relay_proxy_precedence_and_normalization(monkeypatch, env, expected):
    for name in ('RELAY_PROXY_URL', 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY'):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    proxy = chat_models.relay_proxy_for(BASE)
    assert (str(proxy) if proxy else None) == expected


def test_bad_proxy_error_does_not_include_credentials(monkeypatch):
    monkeypatch.setenv('RELAY_PROXY_URL', 'https://user:synthetic-proxy-secret@localhost:wrong')
    with pytest.raises(ValueError, match='中转代理配置无效') as result:
        chat_models.BoundModelTransport(BASE, KEY, discovery=True)
    assert 'synthetic-proxy-secret' not in str(result.value)
    assert result.value.__cause__ is None


def test_proxy_does_not_unbind_upstream_or_override_tls(monkeypatch, upstream):
    monkeypatch.setenv('RELAY_PROXY_URL', 'https://127.0.0.1:7897')
    calls, _ = upstream

    async def check():
        async with httpx2.AsyncClient(transport=chat_models.BoundModelTransport(BASE, KEY, discovery=True),
                                      trust_env=False, follow_redirects=False) as c:
            with pytest.raises(httpx2.ConnectError, match='Unapproved model request destination'):
                await c.get('https://wrong.example/v1/models')
            assert calls == []
            result = await c.get(BASE + '/models', headers={'User-Agent': 'untrusted'})
            assert result.status_code == 200
    asyncio.run(check())
    assert calls == [('GET', '/v1/models')]

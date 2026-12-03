import asyncio
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from openai import AsyncOpenAI
import pytest
from agentharness.cli import main
from agentharness.config import ModelConfig
from agentharness.provider import ChatCompletionsProvider, ProviderFailure
from agentharness.tools import SPECS


@pytest.fixture
def server(monkeypatch):
    # The SDK fixture must actually reach this process, never a Windows proxy.
    monkeypatch.setenv('NO_PROXY', '127.0.0.1,localhost,::1')
    class Handler(BaseHTTPRequestHandler):
        status = 200
        requests = []
        responses = []
        model_ids = ['fixture-model-a', 'fixture-model-b']
        get_requests = []
        response = {"id": "chatcmpl-local-test", "object": "chat.completion", "created": 1, "model": "local-protocol-fixture",
                    "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {"role": "assistant", "content": None,
                       "tool_calls": [{"id": "local-call", "type": "function", "function": {"name": "list_directory", "arguments": "{\"path\":\"inputs\"}"}}]}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}}
        def do_GET(self):
            self.get_requests.append(self.path)
            self.send_response(self.status)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            body = {"object": "list", "data": [{"id": name, "object": "model", "created": 1, "owned_by": "local-fixture"} for name in self.model_ids]}
            if self.status != 200:
                body = {"error": {"message": "DO-NOT-LOG-THIS-FAKE-SECRET"}}
            self.wfile.write(json.dumps(body).encode())
        def do_POST(self):
            self.requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(self.status)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            selected = self.responses[len(self.requests)-1] if self.responses else self.response
            body = selected if self.status == 200 else {"error": {"message": "DO-NOT-LOG-THIS-FAKE-SECRET", "type": "test_error"}}
            if self.status==200 and self.requests[-1].get('thinking',{}).get('type')=='enabled':
                body=copy.deepcopy(body)
                body['choices'][0]['message'].setdefault('reasoning_content','Local protocol fixture, not model reasoning.')
            self.wfile.write(json.dumps(body).encode())
        def log_message(self, *args):
            pass
    http = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=http.serve_forever, daemon=True); thread.start()
    yield http, Handler
    http.shutdown(); http.server_close(); thread.join(timeout=2)


def request(server, config=None):
    http, handler = server
    async def go():
        client = AsyncOpenAI(api_key='not-a-real-key', base_url=f'http://127.0.0.1:{http.server_port}/v1', max_retries=0)
        provider = ChatCompletionsProvider(config or ModelConfig(), 'not-a-real-key', client=client)
        try:
            return await provider.complete([{"role": "user", "content": "protocol fixture"}], SPECS, 100, 2)
        finally:
            await provider.close()
    return asyncio.run(go())


def test_real_sdk_http_serialization_not_real_model(server):
    response = request(server)
    assert response.message['tool_calls'][0]['id'] == 'local-call'
    assert response.usage['total_tokens'] == 30
    sent = server[1].requests[0]
    assert sent['thinking'] == {"type": "disabled"}
    assert sent['tools'] == SPECS and sent['max_tokens'] == 100


@pytest.mark.parametrize('status,code', [(401, 'authentication'), (403, 'authorization'), (429, 'rate_limit'), (500, 'http_error')])
def test_sdk_http_error_no_retry_no_secret_body(server, status, code):
    server[1].status = status
    with pytest.raises(ProviderFailure) as error:
        request(server)
    assert str(error.value) == code
    assert 'FAKE-SECRET' not in str(error.value)
    assert len(server[1].requests) == 1


def test_unexpected_reasoning_field_not_collected(server):
    server[1].response['choices'][0]['message']['reasoning_content'] = 'DO-NOT-COLLECT'
    with pytest.raises(ProviderFailure, match='malformed_response'):
        request(server)


def test_cli_missing_credentials_no_run_or_silent_mock(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv('AGENTHARNESS_API_KEY', raising=False)
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    run = tmp_path/'should-not-exist'
    assert main(['demo', '--case', 'a', '--run-dir', str(run)]) == 2
    assert 'Live NOT_RUN' in capsys.readouterr().err and not run.exists()
    assert main(['doctor']) == 2


def test_config_rejects_arbitrary_endpoint():
    with pytest.raises(ValueError):
        ModelConfig(base_url='http://example.invalid')


def test_cli_end_to_end_over_real_sdk_local_http(server, monkeypatch, tmp_path):
    import agentharness.cli as cli
    from conftest import GOLDEN_A, script
    http, handler = server
    for reply in script(GOLDEN_A):
        handler.responses.append({"id": "local-e2e", "object": "chat.completion", "created": 1,
             "model": "local-http-fixture-not-a-model", "choices": [{"index": 0,
             "finish_reason": reply.finish_reason, "message": reply.message}], "usage": reply.usage})
    def local_provider(config, key):
        assert key == 'not-a-real-key'
        client = AsyncOpenAI(api_key=key, base_url=f'http://127.0.0.1:{http.server_port}/v1', max_retries=0)
        return ChatCompletionsProvider(config, key, client=client)
    monkeypatch.setenv('AGENTHARNESS_API_KEY', 'not-a-real-key')
    monkeypatch.setattr(cli, 'ChatCompletionsProvider', local_provider)
    from agentharness.runtime import Runtime
    def offline_runtime(*args, **kwargs):
        kwargs['live'] = False
        return Runtime(*args, **kwargs)
    monkeypatch.setattr(cli, 'Runtime', offline_runtime)
    output = tmp_path/'cli-run'
    assert main(['demo', '--case', 'a', '--run-dir', str(output)]) == 0
    assert len(handler.requests) == 4
    assert all(body['thinking']=={'type':'enabled'} and body['reasoning_effort']=='high' for body in handler.requests)
    summary = json.loads((output/'summary.json').read_text(encoding='utf-8'))
    assert summary['verification']['passed'] and summary['live'] == 'OFFLINE_TEST_DOUBLE'
    assert main(['check', '--run-dir', str(output)]) == 0
    # Assert actual serialized tool-call IDs survived every round trip.
    for request_body in handler.requests[1:]:
        pending = set()
        for m in request_body['messages']:
            if m['role'] == 'assistant':
                assert not pending
                pending = {c['id'] for c in m.get('tool_calls', [])}
            elif m['role'] == 'tool':
                assert m['tool_call_id'] in pending
                pending.remove(m['tool_call_id'])
        assert not pending


@pytest.mark.parametrize('endpoint', ['https://api.yunsuisui.top', 'https://api.yunsuisui.top/', 'https://api.yunsuisui.top/v1', 'https://api.yunsuisui.top/v1/'])
def test_authorized_relay_endpoint_normalization(endpoint):
    config = ModelConfig(base_url=endpoint, model='6.1sol')
    assert config.base_url == 'https://api.yunsuisui.top/v1'
    assert config.model == '6.1sol'  # User-provided string, NOT a claim of actual availability.


@pytest.mark.parametrize('endpoint', ['http://api.yunsuisui.top', 'https://api.yunsuisui.top.evil.example/v1',
    'https://key@api.yunsuisui.top/v1', 'https://api.yunsuisui.top/v1?key=secret',
    'https://api.yunsuisui.top/v1#key', 'https://api.yunsuisui.top:444/v1', 'https://other.example/v1'])
def test_unapproved_destinations_and_url_credentials_denied(endpoint):
    with pytest.raises(ValueError):
        ModelConfig(base_url=endpoint)


def test_relay_sdk_does_not_send_deepseek_specific_options(server):
    response = request(server, ModelConfig(base_url='https://api.yunsuisui.top/v1', model='6.1sol'))
    sent = server[1].requests[0]
    assert sent['model'] == '6.1sol'
    assert 'thinking' not in sent and 'reasoning_effort' not in sent
    assert sent['tools'] == SPECS and response.message['tool_calls'][0]['id'] == 'local-call'


def test_relay_cannot_fall_back_to_official_provider_secret(monkeypatch):
    monkeypatch.delenv('AGENTHARNESS_API_KEY', raising=False)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'not-a-real-official-key')
    with pytest.raises(ValueError, match='Missing AGENTHARNESS_API_KEY'):
        ModelConfig(base_url='https://api.yunsuisui.top').key()
    assert ModelConfig().key() == 'not-a-real-official-key'


def test_doctor_shows_selected_endpoint_model_not_key(monkeypatch, capsys):
    monkeypatch.setenv('AGENTHARNESS_BASE_URL', 'https://api.yunsuisui.top')
    monkeypatch.setenv('AGENTHARNESS_MODEL', '6.1sol')
    monkeypatch.setenv('AGENTHARNESS_API_KEY', 'DO-NOT-PRINT-FAKE-TOKEN')
    assert main(['doctor']) == 0
    output = capsys.readouterr().out
    assert 'DO-NOT-PRINT' not in output
    data = json.loads(output)
    assert data['provider'] == {'base_url': 'https://api.yunsuisui.top/v1', 'model': '6.1sol',
                                'reasoning_effort':'off','reasoning_protocol':'none'}
    assert data['live'] == 'NOT_RUN'


def test_models_cli_metadata_only_and_reports_exact_ids(server, monkeypatch, capsys):
    import agentharness.cli as cli
    http, handler = server
    def local_provider(config, key):
        client = AsyncOpenAI(api_key=key, base_url=f'http://127.0.0.1:{http.server_port}/v1', max_retries=0)
        return ChatCompletionsProvider(config, key, client=client)
    monkeypatch.setenv('AGENTHARNESS_BASE_URL', 'https://api.yunsuisui.top')
    monkeypatch.setenv('AGENTHARNESS_MODEL', 'fixture-model-a')
    monkeypatch.setenv('AGENTHARNESS_API_KEY', 'not-a-real-key')
    monkeypatch.setattr(cli, 'ChatCompletionsProvider', local_provider)
    assert main(['models']) == 0
    data = json.loads(capsys.readouterr().out)
    assert data['configured_model_in_list'] and data['models'] == handler.model_ids
    assert handler.get_requests == ['/v1/models']
    assert not handler.requests  # No completion was sent.


def test_models_cli_error_redacted_and_no_retry(server, monkeypatch, capsys):
    import agentharness.cli as cli
    http, handler = server
    handler.status = 401
    def local_provider(config, key):
        client = AsyncOpenAI(api_key=key, base_url=f'http://127.0.0.1:{http.server_port}/v1', max_retries=0)
        return ChatCompletionsProvider(config, key, client=client)
    monkeypatch.setenv('AGENTHARNESS_API_KEY', 'not-a-real-key')
    monkeypatch.setattr(cli, 'ChatCompletionsProvider', local_provider)
    assert main(['models']) == 1
    err = capsys.readouterr().err
    assert 'authentication' in err and 'FAKE-SECRET' not in err
    assert handler.get_requests == ['/v1/models'] and not handler.requests


def test_real_client_does_not_follow_endpoint_redirects():
    async def go():
        provider = ChatCompletionsProvider(ModelConfig(base_url='https://api.yunsuisui.top'), 'not-a-real-key')
        try:
            assert not provider.client._client.follow_redirects
            assert provider.client.max_retries == 0
        finally:
            await provider.close()
    asyncio.run(go())


def test_switch_profiles_back_and_forth_over_sdk_http_fixture(server,monkeypatch,tmp_path):
    from agentharness.config import save_profile, PROFILE_DEFAULTS
    import agentharness.cli as cli
    from agentharness.runtime import Runtime
    from conftest import GOLDEN_A, script
    http,handler=server
    save_profile('relay','fake-relay-profile-key')
    save_profile('deepseek','fake-official-profile-key')
    selected=[]
    def factory(config,key):
        selected.append((config.base_url,key))
        client=AsyncOpenAI(api_key=key,base_url=f'http://127.0.0.1:{http.server_port}/v1',max_retries=0)
        return ChatCompletionsProvider(config,key,client=client)
    def offline_runtime(*args,**kwargs):
        kwargs['live']=False
        return Runtime(*args,**kwargs)
    monkeypatch.setattr(cli,'ChatCompletionsProvider',factory)
    monkeypatch.setattr(cli,'Runtime',offline_runtime)
    for index,name in enumerate(('relay','deepseek','relay')):
        handler.requests.clear(); handler.responses.clear()
        for reply in script(GOLDEN_A):
            handler.responses.append({'id':'switch-fixture','object':'chat.completion','created':1,
                'model':'local-http-fixture-not-a-real-model','choices':[{'index':0,
                'finish_reason':reply.finish_reason,'message':reply.message}],'usage':reply.usage})
        run=tmp_path/f'profile-{index}'
        assert main(['demo','--case','a','--profile',name,'--run-dir',str(run)])==0
        assert len(handler.requests)==4
        assert selected[-1]==(PROFILE_DEFAULTS[name]['base_url'],'fake-'+('relay' if name=='relay' else 'official')+'-profile-key')
        assert all(body['model']==PROFILE_DEFAULTS[name]['model'] for body in handler.requests)
        assert all(('thinking' in body)==(name=='deepseek') for body in handler.requests)
        if name=='deepseek':
            assert all(body['thinking']=={'type':'enabled'} and body['reasoning_effort']=='high' for body in handler.requests)
        summary=json.loads((run/'summary.json').read_text(encoding='utf-8'))
        assert summary['state']=='COMPLETED' and summary['live']=='OFFLINE_TEST_DOUBLE'

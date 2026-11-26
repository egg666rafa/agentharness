"""No model/API requests in this file. Real network checks live under tmp evidence."""
import asyncio
import json
from pathlib import Path
import httpx
import pytest
from fastapi.testclient import TestClient
from agentharness import search, public_web
from agentharness.control import RunControl
from agentharness.dispatcher import ToolDispatcher
from agentharness.errors import classify_error
from agentharness.tools import ToolFailure
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from agentharness.chat_web import create_app
from conftest import ScriptedProvider, call, tool_reply, final


def configured(monkeypatch, provider='exa', endpoint=None):
    data={'provider':provider}
    if endpoint is not None:data['endpoint']=endpoint
    search.CONFIG_PATH.write_text(json.dumps(data),encoding='utf8')


def test_missing_disabled_invalid_config_never_infers_provider(monkeypatch):
    assert search.configuration()['configured'] is False
    configured(monkeypatch)
    assert search.configuration()['provider']=='exa'
    monkeypatch.setenv('AGENTHARNESS_SEARCH_PROVIDER','disabled')
    assert not search.configuration()['configured']
    monkeypatch.setenv('AGENTHARNESS_SEARCH_PROVIDER','unknown')
    assert search.configuration()['provider']=='invalid'


@pytest.mark.parametrize('config',[
    {'provider':'exa','endpoint':'https://evil.example/'},
    {'provider':'searxng','endpoint':'http://127.0.0.1/search'},
    {'provider':'searxng','endpoint':'https://example.com/search?key=secret'},
    {'provider':'searxng','endpoint':'https://user:secret@example.com/search'},
    {'provider':'exa','api_key':'DO_NOT_LOG'},[],None,
])
def test_invalid_configuration_closed(config):
    search.CONFIG_PATH.write_text(json.dumps(config),encoding='utf8')
    result=search.configuration()
    assert not result['configured'] and result['provider']=='invalid'
    assert 'DO_NOT_LOG' not in json.dumps(result)


def test_environment_searx_compatibility_and_explicit_override(monkeypatch):
    configured(monkeypatch)
    monkeypatch.setenv('AGENTHARNESS_SEARCH_URL','https://example.com/search')
    assert search.configuration()['provider']=='searxng'
    monkeypatch.setenv('AGENTHARNESS_SEARCH_PROVIDER','disabled')
    assert not search.configuration()['configured']


@pytest.mark.parametrize('raw,media',[
    (b'{"jsonrpc":"2.0","id":2,"result":{"content":[]}}','application/json'),
    (b': heartbeat\r\nevent: message\r\ndata: {"jsonrpc":"2.0","id":2,\r\ndata: "result":{"content":[]}}\r\n\r\n','text/event-stream; charset=utf-8'),
])
def test_rpc_json_and_multiline_sse(raw,media):
    assert search.parse_rpc(raw,media,2)=={'content':[]}


@pytest.mark.parametrize('raw,media',[
    (b'{"jsonrpc":"2.0","id":1,"result":{}}','application/json'),
    (b'{"jsonrpc":"2.0","id":2,"error":{"message":"SECRET"}}','application/json'),
    (b'{"id":2,"result":{}}','application/json'),
    (b'{"jsonrpc":"2.0","id":true,"result":{}}','application/json'),
    (b'<html>captcha</html>','text/html'),
    (b'data: not json\n\n','text/event-stream'),
    (b'data: {"jsonrpc":"2.0","id":2,"result":{}}\n\ndata: {"jsonrpc":"2.0","id":2,"result":{}}\n\n','text/event-stream'),
    pytest.param(b'x'*(search.MAX_RESPONSE+1),'application/json',id='oversize-response'),
])
def test_rpc_rejects_unmatched_duplicate_oversize_or_unstructured(raw,media):
    with pytest.raises(ValueError):search.parse_rpc(raw,media,2)


class Body(httpx.AsyncByteStream):
    def __init__(self,raw):self.raw=raw;self.closed=False
    async def __aiter__(self):yield self.raw
    async def aclose(self):self.closed=True


def exa_mock(monkeypatch, *, content=None, status=200, media='text/event-stream', overflow=False, hold=False):
    requests=[];bodies=[]
    async def resolve(url):
        assert str(url)==search.EXA_ENDPOINT
        return '93.184.216.34'
    def handler(request):
        requests.append(request)
        if request.method=='DELETE':
            assert request.headers['mcp-session-id']=='ephemeral-session'
            return httpx.Response(204,stream=Body(b''))
        payload=json.loads(request.content)
        if payload['method']=='initialize':
            result={'protocolVersion':'2025-03-26'}
            headers={'mcp-session-id':'ephemeral-session'}
        elif payload['method']=='notifications/initialized':
            assert request.headers['mcp-session-id']=='ephemeral-session'
            return httpx.Response(202,stream=Body(b''))
        else:
            assert payload['method']=='tools/call'
            assert payload['params']['name']=='web_search_exa'
            assert set(payload['params']['arguments'])=={'query','numResults','objective'}
            assert payload['params']['arguments']['objective']==search.OBJECTIVE
            result=content or {'content':[{'type':'text','text':
                'Title: Official source\nURL: https://docs.python.org/\nPublished: 2026-10-01\nAuthor: Test\nHighlights:\nReal excerpt\n\n'
                'Title: Private rejected\nURL: http://127.0.0.1/admin\nPublished: N/A\nHighlights:\nsecret\n\n'
                'Title: Duplicate\nURL: https://docs.python.org/\nPublished: N/A\nHighlights:\nduplicate'}]}
            headers={}
            if status!=200:return httpx.Response(status,headers={'Location':'https://evil.example/'},stream=Body(b'PRIVATE_RAW_ERROR'))
        raw=json.dumps({'jsonrpc':'2.0','id':payload['id'],'result':result}).encode()
        if media=='text/event-stream':raw=b'event: message\ndata: '+raw+b'\n\n'
        if overflow and payload['method']=='tools/call':raw=b'x'*(search.MAX_RESPONSE+1)
        class Blocking(Body):
            async def __aiter__(self):
                await asyncio.Event().wait()
                yield self.raw
        body=Blocking(raw) if hold and payload['method']=='tools/call' else Body(raw)
        bodies.append(body)
        return httpx.Response(200,headers={**headers,'Content-Type':media},stream=body)
    monkeypatch.setattr(public_web,'resolve_public',resolve)
    monkeypatch.setattr(search.httpx,'AsyncHTTPTransport',lambda **kw:httpx.MockTransport(handler))
    return requests,bodies


def test_exa_fixed_tool_real_protocol_no_context_credentials_or_proxy(monkeypatch):
    configured(monkeypatch);requests,bodies=exa_mock(monkeypatch)
    service=search.SearchService();r=asyncio.run(service.search('Python documentation',3))
    assert r['service']=='Exa' and len(r['results'])==1
    assert r['results'][0]['url']=='https://docs.python.org/'
    assert r['results'][0]['published_at']=='2026-10-01'
    assert r['source_untrusted'] and r['retrieved_at']
    assert len(requests)==4 and all(b.closed for b in bodies)
    assert all(r.url.host=='93.184.216.34' and r.headers['host']=='mcp.exa.ai' for r in requests)
    assert all('authorization' not in r.headers and 'cookie' not in r.headers for r in requests)
    assert all(r.extensions['sni_hostname']=='mcp.exa.ai' for r in requests)


@pytest.mark.parametrize('status',[302,401,403,429,500])
def test_exa_service_failures_are_readonly_repair_no_redirect_retry_fallback(monkeypatch,status):
    configured(monkeypatch);requests,bodies=exa_mock(monkeypatch,status=status)
    service=search.SearchService()
    with pytest.raises(ToolFailure) as exc:asyncio.run(service.search('public terms'))
    assert exc.value.code=='search_unavailable' and 'PRIVATE_RAW_ERROR' not in exc.value.message
    assert classify_error(exc.value.code).action=='repair'
    assert not service.available and len(requests)==4
    with pytest.raises(ToolFailure):asyncio.run(service.search('again'))
    assert len(requests)==4


@pytest.mark.parametrize('kwargs',[{'overflow':True},{'content':{'isError':True,'content':[{'type':'text','text':'PRIVATE_ERROR'}]}},
                                  {'content':{'content':[{'type':'text','text':'Not a search result with real URLs'}]}}])
def test_exa_invalid_response_never_becomes_results(monkeypatch,kwargs):
    configured(monkeypatch);exa_mock(monkeypatch,**kwargs)
    with pytest.raises(ToolFailure) as e:asyncio.run(search.SearchService().search('terms'))
    assert e.value.code=='search_unavailable'
    assert 'PRIVATE_ERROR' not in e.value.message


@pytest.mark.parametrize('query',['x\nprivate','bearer token','api_key=private','sk-abcdef','', 'x'*301])
def test_query_guard_precedes_network(monkeypatch,query):
    configured(monkeypatch);requests,_=exa_mock(monkeypatch)
    with pytest.raises(ToolFailure) as e:asyncio.run(search.SearchService().search(query))
    assert e.value.code=='invalid_arguments' and not requests


def test_exa_private_dns_denied_without_network(monkeypatch):
    configured(monkeypatch)
    async def resolve(url):raise ToolFailure('path_denied','Private DNS target denied')
    monkeypatch.setattr(public_web,'resolve_public',resolve)
    with pytest.raises(ToolFailure) as e:asyncio.run(search.SearchService().search('terms'))
    assert e.value.code=='path_denied' and classify_error(e.value.code).action=='stop'


def test_specs_missing_and_runtime_explanation_no_network(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir();root=tmp_path/'project';root.mkdir()
    provider=ScriptedProvider([final('联网搜索未配置，请提供公开来源链接。')])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='请联网查找').run())
    assert r['state']=='COMPLETED'
    assert '当前联网搜索不可用' in provider.requests[0][0]['content']
    assert '不能声称已联网核实' in provider.requests[0][0]['content']


def test_failure_returns_to_model_with_tool_hidden_and_paired_receipt(tmp_path,monkeypatch):
    configured(monkeypatch);requests,_=exa_mock(monkeypatch,status=429)
    inputs=tmp_path/'inputs';inputs.mkdir();root=tmp_path/'project';root.mkdir()
    class Recording(ScriptedProvider):
        def __init__(self,replies):super().__init__(replies);self.specs=[]
        async def complete(self,messages,tools,*a,**kw):
            self.specs.append([s['function']['name'] for s in tools])
            return await super().complete(messages,tools,*a,**kw)
    provider=Recording([tool_reply(call('search','web_search',query='public terms')),final('搜索服务限流，本轮不能提供已核实排名。')])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='请搜索').run())
    assert r['state']=='COMPLETED' and len(provider.requests)==2 and len(requests)==4
    assert 'web_search' in provider.specs[0] and 'web_search' not in provider.specs[1]
    tool=next(m for m in provider.requests[1] if m['role']=='tool')
    value=json.loads(tool['content']);assert not value['ok'] and value['error']['action']=='repair'
    assert '当前联网搜索不可用' in provider.requests[1][0]['content']
    cp=json.loads((tmp_path/'run/checkpoint.json').read_text(encoding='utf8'))
    assert all('当前联网搜索不可用' not in m.get('content','') for m in cp['messages'] if m['role']=='system')


def test_search_check_endpoint_explicit_cookie_json_and_no_model(tmp_path,monkeypatch):
    configured(monkeypatch);requests,_=exa_mock(monkeypatch)
    manager=ChatManager(tmp_path/'chat')
    with TestClient(create_app(manager),base_url='http://127.0.0.1:8765') as c:
        assert c.post('/api/search/check',json={}).status_code==403
        c.get('/')
        i=c.get('/api/index').json();assert i['search']['configured'] and not requests
        h={'X-AgentHarness':'local'}
        assert c.post('/api/search/check',json={'query':'PRIVATE'},headers=h).status_code==400
        assert not requests
        r=c.post('/api/search/check',json={},headers=h)
        assert r.status_code==200 and r.json()['status']=='PASS' and len(requests)==4
        assert not manager.index()['sessions']


def test_search_deadline_closes_stream_no_retry(monkeypatch):
    configured(monkeypatch);requests,bodies=exa_mock(monkeypatch,hold=True)
    monkeypatch.setattr(search,'SEARCH_DEADLINE',0.03)
    service=search.SearchService()
    with pytest.raises(ToolFailure) as e:asyncio.run(service.search('public terms'))
    assert e.value.code=='search_unavailable' and not service.available
    assert len(requests)==4 and all(b.closed for b in bodies)


def test_caller_cancellation_closes_stream_not_converted_to_success(monkeypatch):
    configured(monkeypatch);requests,bodies=exa_mock(monkeypatch,hold=True)
    async def run():
        task=asyncio.create_task(search.SearchService().search('public terms'))
        await asyncio.sleep(0.03);task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
    asyncio.run(run())
    assert len(requests)==4 and all(b.closed for b in bodies)


def test_no_results_is_not_network_error_or_fabricated_source(monkeypatch):
    configured(monkeypatch);exa_mock(monkeypatch,content={'content':[{'type':'text','text':'No results found.'}]})
    r=asyncio.run(search.SearchService().search('public terms'))
    assert r['results']==[] and r['service']=='Exa'


def test_private_search_config_not_workspace_readable_or_imported(tmp_path,monkeypatch):
    configured(monkeypatch)
    root=tmp_path/'project';root.mkdir();(root/'config.local.search.json').write_text('{"provider":"exa"}',encoding='utf8')
    (root/'README.md').write_text('public file',encoding='utf8')
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,root)
    r=tools.execute('read_file',json.dumps({'path':'workspace/config.local.search.json','start_line':1,'max_lines':20}))
    assert not r['ok'] and r['error']['code']=='path_denied'

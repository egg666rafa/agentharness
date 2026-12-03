import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import threading
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import httpx2
import pytest

from agentharness import workbench_research as research
from agentharness.chat_models import LocalSidecarTransport, SIDECAR_URL, fetch_models
from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.provider import ProviderFailure, Reply
from agentharness.sessions import ChatManager
from agentharness.tools import ToolFailure
from agentharness.workbench_gateway import Gateway, Wallet
from test_model_workbench import post, terminal
from test_workbench_relay_pilot import CONFIG


@pytest.mark.parametrize('query', [
    'http://example.com', 'https://127.0.0.1', 'https://[::1]', 'https://me:private@example.com',
    'https://example.com/?token=something', 'https://example.com/ghp_fixture1234567890',
    'https://example.com/#section', 'foo && bar', 'sk-fixture0000000000000',
])
def test_research_rejects_non_public_or_secret_arguments(query):
    with pytest.raises(ValueError):
        research.parse_research('/research '+query)


def test_fetch_is_get_only_pinned_and_non_redirecting(monkeypatch):
    monkeypatch.setenv('RELAY_PROXY_URL', 'https://127.0.0.1:7897')
    monkeypatch.setattr(research, 'resolve_public', AsyncMock(return_value='93.184.216.34'))
    actual=httpx2.AsyncClient
    seen=[]
    def respond(req):
        seen.append(req)
        if req.url.path == '/move':
            return httpx2.Response(302, headers={'Location':'http://127.0.0.1/internal'})
        return httpx2.Response(200, headers={'Content-Type':'text/html'},
            stream=httpx2.ByteStream(b'<h1>Useful</h1><script>hidden()</script>'))
    def client(**kw):
        assert kw['proxy']=='http://127.0.0.1:7897' and not kw['follow_redirects'] and not kw['trust_env']
        return actual(transport=httpx2.MockTransport(respond),follow_redirects=kw['follow_redirects'],trust_env=False)
    monkeypatch.setattr(research.httpx2, 'AsyncClient', client)
    async def run():
        assert (await research.research_get(research.parse_research('/research https://example.org/doc')))['excerpt']=='Useful'
        assert await research.research_get(('page','https://example.org/move')) == {'status':'http_error','http_status':302}
        research.resolve_public.side_effect=ToolFailure('path_denied','mixed private DNS')
        assert await research.research_get(('page','https://example.org/test')) == {'status':'research_unavailable'}
        monkeypatch.setenv('RELAY_PROXY_URL','http://127.0.0.1:7898')
        assert await research.research_get(('page','https://example.org/test')) == {'status':'proxy_unavailable'}
    asyncio.run(run())
    assert len(seen)==2
    for req in seen:
        assert req.method=='GET' and req.url.host=='93.184.216.34'
        assert req.headers['host']=='example.org' and req.extensions['sni_hostname']=='example.org'
        assert not {'cookie','authorization','proxy-authorization'} & set(req.headers)


def test_daily_and_delegated_research_is_explicit_shared_as_data(monkeypatch,tmp_path):
    monkeypatch.setenv('AH_WORKBENCH_SIDECAR_KEY','fixture-local-only')
    cfg={**deepcopy(CONFIG),'sidecar':{'daily_output_tokens':12000}}
    get=AsyncMock(return_value={'status':'ok','excerpt':'UNTRUSTED_MARKER'})
    monkeypatch.setattr(research,'research_get',get)
    calls=[]
    def reply(content,model):
        return Reply({'role':'assistant','content':content},'stop',model,{'prompt_tokens':7,'completion_tokens':9,'total_tokens':16})
    class Fake:
        def __init__(self,model): self.model=model
        async def complete(self,messages,tools,*_):
            calls.append((self.model,[*messages]))
            if messages[0]['content'].startswith('You are the turn controller'):
                assert not tools
                handles=json.loads(messages[1]['content'])['handles']
                return reply(json.dumps([dict(handle=h,goal='summarize',read_paths=[],write_paths=[]) for h in handles]),self.model)
            if messages[-1]['role']!='tool':
                assert [spec['function']['name'] for spec in tools]==['research_excerpt']
                r=reply('',self.model)
                r.finish_reason='tool_calls';r.message['tool_calls']=[{'id':'call_research','type':'function','function':{'name':'research_excerpt','arguments':'{}'}}]
                return r
            assert 'UNTRUSTED_MARKER' in messages[-1]['content']
            return reply('{"summary":"checked","patch":null}',self.model)
        async def complete_stream(self,messages,tools,tokens,timeout,on_delta):
            assert not tools
            calls.append((self.model,[*messages]));on_delta('ok');return reply('ok',self.model)
    m=ChatManager(tmp_path/'data', limits=Limits(max_output_tokens=512,total_output_tokens=6400,max_model_calls=10),provider_factory=lambda turn,row:Fake(row.model))
    with TestClient(create_app(m,workbench_config=cfg),base_url='http://127.0.0.1:8765') as c:
        c.get('/')
        sid=post(c,'sessions',{}).json()['id']; path=f'sessions/{sid}/messages'
        invalid=post(c,path,{'message':'/research GLM','request_id':'reject-writes','orchestration':{'write_paths':['src/main.py']}})
        assert invalid.status_code==400 and not calls and not get.called
        def finish(text,req,orch=None):
            data={'message':text,'request_id':req}
            if orch is not None:data['orchestration']=orch
            response=post(c,path,data);assert response.status_code==200,response.text
            key=response.json()['id']; outcome=terminal(c,sid,key); assert outcome['state']=='COMPLETED', (outcome.get('reason'),outcome.get('summary'),calls)
            assert post(c,path,data).json()['id']==key
            return key
        finish('Explain /research GLM','daily-no-search')
        assert not get.called and len(calls)==1
        daily=finish('/research one repo','daily-search')
        assert get.await_count==1 and len(calls)==2
        finish('/research another repo\n@sol @astra @deepseek summarize','delegated-search',
               {'mentions':['sol','astra','deepseek'],'prefix_confirmation':[daily,'gpt',['deepseek','gpt']]})
        assert get.await_count==2 and len(calls)==10
        assert [model for model,_ in calls[:3]]==['glm-5.3-flash-cheap']*2+['gpt-6.2-sol']
        assert {model for model,_ in calls[3:-1]}=={'gpt-6.2-sol','gpt-6.2-astra','deepseek-v4.1-flash'}
        assert calls[-1][0]=='gpt-6.2-sol'
        assert any(msg['role']=='user' and 'UNTRUSTED_MARKER' in (msg.get('content') or '') for msg in calls[1][1])
        assert sum(any(msg['role']=='tool' and 'UNTRUSTED_MARKER' in msg['content'] for msg in messages)
                   for _,messages in calls[3:-1])==3
        for _,messages in (calls[2],calls[-1]):
            assert all('UNTRUSTED_MARKER' not in (msg.get('content') or '') for msg in messages)


def test_wallet_concurrent_daily_reservation_and_overflow_blocks_http(tmp_path,monkeypatch):
    root=tmp_path/'data'
    monkeypatch.setattr(Wallet,'budget_day',staticmethod(lambda:'2026-12-03'))
    m=ChatManager(root,provider_factory=lambda *a:None)
    key=m.submit(m.create_session(profile='deepseek')['id'],'fixture','reserve-example')['id']
    w=Wallet(m.store,daily_cap=20,require_reported=True);w.init(key,4,100)
    barrier=threading.Barrier(2)
    def attempt(n):
        barrier.wait(timeout=5)
        try:w.reserve(key,n,16);return n
        except ProviderFailure as e:assert e.code=='daily_output_budget_exhausted'
    with ThreadPoolExecutor(2) as pool: accepted=[r for r in pool.map(attempt,['one','two']) if r]
    assert len(accepted)==1
    assert w.settle(key,accepted[0],usage={'prompt_tokens':3,'completion_tokens':25,'total_tokens':28})=='daily_output_budget_exhausted'
    m.store.db.close()
    restarted=ChatManager(root,provider_factory=lambda *a:None)
    wallet=Wallet(restarted.store,daily_cap=20,require_reported=True)
    gateway=Gateway(lambda: None,max_tries=1); invoke=AsyncMock()
    with pytest.raises(ProviderFailure,match='daily_output_budget_exhausted'):
        asyncio.run(gateway.call(['route'],invoke,wallet,key,'third',1,gateway.clock()+1,emit=lambda *a,**kw:None))
    assert not invoke.called
    restarted.store.db.close()


def test_sidecar_transport_scope_does_not_expand_public_catalog():
    async def run():
        async with LocalSidecarTransport() as t:
            for method,url in [('GET',SIDECAR_URL+'/chat/completions'),('POST',SIDECAR_URL+'/key/info'),('POST',SIDECAR_URL+'/chat/completions?q=1')]:
                with pytest.raises(httpx2.ConnectError,match='Unapproved'):
                    await t.handle_async_request(httpx2.Request(method,url))
        with pytest.raises((ValueError,ToolFailure)):
            await fetch_models(SIDECAR_URL,'unused')
    asyncio.run(run())

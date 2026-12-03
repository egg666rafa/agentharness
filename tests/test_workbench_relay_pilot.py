import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentharness.chat_web import create_app
from agentharness.provider import ProviderFailure, Reply
from agentharness.sessions import ChatManager
from agentharness.workbench_gateway import Gateway, Wallet
from test_model_workbench import post, terminal


CONFIG = json.loads((Path(__file__).parents[1]/'deploy/workbench-sidecar/workbench.example.json').read_text(encoding='utf-8'))
CONFIG.pop('sidecar',None)


def test_daily_write_rejected_prefix_confirmed_and_foreign_history_not_sent(tmp_path,monkeypatch):
    monkeypatch.setenv('RELAY_PROBE_GUOMO_KEY','fixture-guomo-in-memory')
    monkeypatch.setenv('RELAY_PROBE_GPT_KEY','fixture-gpt-in-memory')
    seen=[]
    class Fake:
        def __init__(self,cfg): self.model=cfg.model
        async def complete(self,messages,tools,tokens,timeout):
            assert not tools
            if messages[0]['content'].startswith('You are the turn controller'):
                content=json.dumps([{'handle':'sol','goal':'Summarize synthetic question','read_paths':[],'write_paths':[]}])
            else:
                content='{"summary":"checked","patch":null}'
            seen.append((self.model,messages,tools))
            return Reply({'role':'assistant','content':content},'stop',self.model,{'prompt_tokens':7,'completion_tokens':9,'total_tokens':16})
        async def complete_stream(self,messages,tools,tokens,timeout,on_delta):
            assert set(t['function']['name'] for t in tools)<={'read_context'}
            seen.append((self.model,messages,tools))
            on_delta('ok')
            return Reply({'role':'assistant','content':'ok'},'stop',self.model,{'prompt_tokens':7,'completion_tokens':4,'total_tokens':11})
    m=ChatManager(tmp_path/'data',provider_factory=lambda turn,cfg:Fake(cfg))
    with TestClient(create_app(m,workbench_config=CONFIG),base_url='http://127.0.0.1:8765') as c:
        c.get('/')
        index=c.get('/api/index').json()
        assert index['default_profile']==CONFIG['daily']['profile']
        assert {h['id'] for h in index['workbench']['handles']}=={'sol','astra','deepseek'}
        for k,row in CONFIG['relay_profiles'].items():
            assert m.config(k).base_url == ('https://api.yunsuisui.top/v1' if row['group']=='gpt' else 'https://ai.m-hao.com/v1')
        sid=post(c,'sessions',{}).json()['id']; route=f'sessions/{sid}/messages'
        blocked=post(c,route,{'message':'create file','request_id':'blocked-write-1','orchestration':{'write_paths':['test.md']}})
        assert blocked.status_code==400 and not seen
        daily=post(c,route,{'message':'Never carry foreign prefix marker','request_id':'01-daily'}).json()['id']
        td=terminal(c,sid,daily)
        assert td['state']=='COMPLETED' and td['model_family']=='glm',td
        data={'message':'@sol summarize this new request','request_id':'02-switch','orchestration':{'mentions':['sol']}}
        no_proof=post(c,route,data)
        assert no_proof.status_code==400 and len(seen)==1
        data['orchestration']['prefix_confirmation']=[daily,'gpt',['gpt']]
        started=post(c,route,data);assert started.status_code==200,started.text
        key=started.json()['id']; finished=terminal(c,sid,key)
        assert finished['state']=='COMPLETED',finished
        assert [n['state'] for n in finished['workbench']['delegations']]==['COMPLETED']
        assert all('Never carry foreign prefix marker' not in str(msgs) for _,msgs,_ in seen[1:])
        assert [model for model,_,_ in seen]==['glm-5.3-flash-cheap']+['gpt-6.2-sol']*3
        assert post(c,route,data).json()['id']==key
        charges=m.store.rows('SELECT charged,status,reported_usage FROM wb_charges ORDER BY rowid')
        assert [q['charged'] for q in charges]==[4,9,9,4]
        assert all(q['status']=='reported' and json.loads(q['reported_usage'])['prompt_tokens']==7 for q in charges)
        assert not (m.storage/'config.local.chat-models.json').exists()


def test_reported_overflow_is_charged_and_next_attempt_blocked_before_http(tmp_path):
    m=ChatManager(tmp_path/'data',provider_factory=lambda *a:None)
    s=m.create_session(profile='deepseek')['id']
    turn=m.submit(s,'sample','wallet-live-case')['id']
    w=Wallet(m.store,require_reported=True); w.init(turn,8,20)
    g=Gateway(lambda:None); requests=[]
    async def invoke(chan,timeout):
        requests.append(chan)
        return Reply({'role':'assistant','content':'ok'},'stop','test',{'completion_tokens':25,'prompt_tokens':4,'total_tokens':29})
    async def run():
        for attempt in ('one','two'):
            with pytest.raises(ProviderFailure,match='shared_budget_exhausted'):
                await g.call(['route'],invoke,w,turn,attempt,16,g.clock()+2,emit=lambda *a,**k:None)
    try:
        asyncio.run(run())
        assert requests==['route']
        assert m.store.one('SELECT charged FROM wb_charges')['charged']==25
    finally:
        m.store.close()

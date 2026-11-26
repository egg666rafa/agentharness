"""S4 host-control and projection tests. Protocol doubles, not LLM-quality evidence."""
import asyncio
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.control import RunPaused, instruction_records, queue_instruction
from agentharness.persistence import load_checkpoint
from agentharness.runview import turn_progress
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from conftest import ScriptedProvider, call, tool_reply, final

async def settle(m,key,state=None):
    for _ in range(1500):
        t=m.turn(key)
        if t['state']==state if state else t['state'] not in {'RUNNING','QUEUED'}:return t
        await asyncio.sleep(.005)
    raise AssertionError('turn did not settle')

@pytest.fixture
def inputs(tmp_path):
    path=tmp_path/'inputs';path.mkdir();return path


def test_supplement_at_batch_boundary_not_inflight(inputs,tmp_path):
    run=tmp_path/'run';sent=[]
    def event(e):
        if e['type']=='tool_started' and not sent:
            sent.append(queue_instruction(run,'之后只回答新的口令。',request_id='boundary-request'))
    provider=ScriptedProvider([tool_reply(call('a','write_file',path='outputs/a.md',content='a'),call('b','write_file',path='outputs/b.md',content='b')),final('new')])
    result=asyncio.run(Runtime(provider,inputs,run,task=get_task('chat'),live=False,on_event=event).run())
    assert result['state']=='COMPLETED'
    assert not any(m.get('content')=='之后只回答新的口令。' for m in provider.requests[0])
    assert sum(m.get('content')=='之后只回答新的口令。' for m in provider.requests[1])==1
    events=[json.loads(line) for line in (run/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    applied=next(e for e in events if e['type']=='instruction_applied')
    assert all(e['seq']<applied['seq'] for e in events if e['type']=='tool_result')
    assert [e for e in events if e['type']=='model_request'][-1]['instruction_ids']==sent


def test_checkpoint_is_written_before_receipt_event(inputs,tmp_path):
    run=tmp_path/'run'
    def event(e):
        if e['type']=='tool_started':queue_instruction(run,'checkpoint proof')
        if e['type']=='instruction_applied':
            cp=load_checkpoint(run)
            assert e['instruction_id'] in cp['applied_instructions']
    result=asyncio.run(Runtime(ScriptedProvider([tool_reply(call('a','list_directory',path='outputs')),final()]),inputs,run,
        task=get_task('chat'),live=False,on_event=event).run())
    assert result['state']=='COMPLETED'


def test_manager_supplement_does_not_create_turn_or_change_profile(tmp_path):
    started=asyncio.Event();release=asyncio.Event();providers=[]
    class Gated(ScriptedProvider):
        async def complete(self,*args):
            if not self.requests:started.set();await release.wait()
            return await super().complete(*args)
    def factory(turn,cfg):
        p=Gated([tool_reply(call('find','list_directory',path='outputs')),final('done')]);providers.append(p);return p
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session();t=m.submit(s['id'],'initial','initial-request')
        await started.wait()
        a=m.supplement(t['id'],'改为中文说明','supplement-request')
        b=m.supplement(t['id'],'改为中文说明','supplement-request');assert a['id']==b['id'] and b['duplicate']
        with pytest.raises(ValueError,match='不同内容'):m.supplement(t['id'],'other','supplement-request')
        detail=m.detail(s['id']);assert len(detail['turns'])==1
        assert detail['turns'][0]['progress']['supplements'][0]['status']=='queued'
        assert detail['turns'][0]['progress']['phase']=='model_wait'
        queued=m.submit(s['id'],'next turn','followup-request')
        assert m.turn(queued['id'])['state']=='QUEUED'
        release.set();assert (await settle(m,t['id']))['state']=='COMPLETED';await settle(m,queued['id'])
        detail=m.detail(s['id']);p=detail['turns'][0]['progress']
        assert len(detail['turns'])==2 and p['supplements'][0]['status']=='in_request'
        assert p['supplements'][0]['first_call']==2 and p['model_calls']==2
        assert m.supplement(t['id'],'改为中文说明','supplement-request')['duplicate']
        assert len(instruction_records(m.path(t['id'])))==1
        with pytest.raises(ValueError,match='结束'):m.supplement(t['id'],'late','late-request')
        await m.close()
    asyncio.run(scenario())


def test_final_reply_arrives_before_supplement_not_applied(tmp_path):
    started=asyncio.Event();release=asyncio.Event()
    class Gated(ScriptedProvider):
        async def complete(self,*args):started.set();await release.wait();return await super().complete(*args)
    async def scenario():
        m=ChatManager(tmp_path/'chat',lambda *_:Gated([final('already final')]))
        await m.start();s=m.create_session();t=m.submit(s['id'],'initial','initial-request');await started.wait()
        m.supplement(t['id'],'不应自动重开任务','late-final-request');release.set();await settle(m,t['id'])
        d=m.detail(s['id']);assert len(d['turns'])==1 and d['totals']['model_calls']==1
        p=d['turns'][0]['progress'];assert p['supplements'][0]['status']=='not_applied' and not p['can_supplement']
        await m.close();m=ChatManager(tmp_path/'chat',lambda *_:pytest.fail('no idle call'));await m.start()
        assert m.detail(s['id'])['turns'][0]['progress']['supplements'][0]['status']=='not_applied'
        await asyncio.sleep(.02);await m.close()
    asyncio.run(scenario())


def test_paused_supplement_survives_restart_and_resume_budget(tmp_path):
    paused=False
    def event(key,e):
        nonlocal paused
        if e['type']=='tool_result' and not paused:paused=True;raise RunPaused()
    def factory(turn,cfg):return ScriptedProvider([final('resumed')]) if turn['resume'] else ScriptedProvider([tool_reply(call('ls','list_directory',path='outputs'))])
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory,on_event=event);await m.start();s=m.create_session();t=m.submit(s['id'],'initial','initial-request')
        assert (await settle(m,t['id']))['state']=='PAUSED'
        m.supplement(t['id'],'恢复后保留这个限制','paused-request')
        p=m.detail(s['id'])['turns'][0]['progress'];assert p['resume']['available'] and p['model_calls']==1
        await m.close();m=ChatManager(tmp_path/'chat',factory);await m.start();await asyncio.sleep(.02)
        assert m.turn(t['id'])['state']=='PAUSED'
        assert m.detail(s['id'])['turns'][0]['progress']['supplements'][0]['status']=='queued'
        m.resume(t['id']);assert (await settle(m,t['id']))['model_calls']==2
        p=m.detail(s['id'])['turns'][0]['progress'];assert p['resume_count']==1 and p['supplements'][0]['status']=='in_request'
        cp=load_checkpoint(m.path(t['id']));assert sum(x.get('content')=='恢复后保留这个限制' for x in cp['messages'])==1
        await m.close()
    asyncio.run(scenario())


def test_cancel_rejects_supplement_and_retains_existing_artifact(tmp_path):
    started=asyncio.Event()
    class Provider(ScriptedProvider):
        async def complete(self,*args):
            if len(self.requests)==1:started.set();await asyncio.sleep(20)
            return await super().complete(*args)
    async def scenario():
        m=ChatManager(tmp_path/'chat',lambda *_:Provider([tool_reply(call('w','write_file',path='outputs/keep.md',content='keep'))]));await m.start()
        s=m.create_session();t=m.submit(s['id'],'initial','initial-request');await started.wait()
        assert m.cancel(t['id'])['accepted']
        with pytest.raises(ValueError,match='取消'):m.supplement(t['id'],'too late','cancel-request')
        assert m.detail(s['id'])['turns'][0]['progress']['phase']=='cancelling'
        await settle(m,t['id']);assert (m.path(t['id'])/'artifacts/keep.md').read_text()=='keep'
        p=m.detail(s['id'])['turns'][0]['progress'];assert p['counts']['succeeded']==1 and not p['can_supplement']
        await m.close()
    asyncio.run(scenario())

@pytest.mark.parametrize('text,request_id',[('', 'valid-id-123'),('x'*4001,'valid-id-123'),('x','short'),('x','../escape-request')])
def test_invalid_supplements_do_not_persist(tmp_path,text,request_id):
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([]));s=m.create_session();t=m.submit(s['id'],'initial','initial-request')
    with pytest.raises(ValueError):m.supplement(t['id'],text,request_id)
    assert not instruction_records(m.path(t['id']));m.store.close()


def test_projection_context_retry_and_partial_success(tmp_path):
    cp={'turn_start':0,'messages':[], 'limits':{'max_model_calls':5},'context_refs':{'ctx_a':1},'calls':3,'tool_calls':2}
    events=[{'type':'context_estimate','before':3000,'after':1200,'compacted':True,'spilled':['ctx_a']},
      {'type':'tool_result','call_id':'a','tool':'read_file','result':{'ok':True,'data':{'path':'workspace/a.md'}}},
      {'type':'tool_result','call_id':'b','tool':'edit_file','result':{'ok':False,'error':{'code':'edit_ambiguous'}}},
      {'type':'model_retry_scheduled','retry':1,'max_retries':3,'delay_seconds':2,'error':'connection'}]
    p=turn_progress({'id':'a'*32,'state':'RUNNING'},events,cp,tmp_path)
    assert p['phase']=='retry_wait' and p['counts']=={'succeeded':1,'failed':1,'not_started':0}
    assert p['reads']==['workspace/a.md'] and not p['writes']
    assert p['context']['after']==1200 and p['context']['compactions']==1 and p['context']['archives']==1
    assert p['last_retry']['retry']==1 and p['model_calls']==3


def test_source_changed_resume_disabled_and_rejected(tmp_path,monkeypatch):
    def event(key,e):
        if e['type']=='tool_result':raise RunPaused()
    async def scenario():
        m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([tool_reply(call('l','list_directory',path='outputs'))]),on_event=event)
        await m.start();s=m.create_session();t=m.submit(s['id'],'initial','initial-request');await settle(m,t['id'])
        monkeypatch.setattr('agentharness.runtime.source_version',lambda:{'changed.py':'new'})
        p=m.detail(s['id'])['turns'][0]['progress'];assert not p['resume']['available'] and '源码' in p['resume']['note']
        with pytest.raises(ValueError,match='源码'):m.resume(t['id'])
        assert m.turn(t['id'])['state']=='PAUSED';await m.close()
    asyncio.run(scenario())


def test_http_supplement_boundary_csrf_duplicate_and_validation(tmp_path):
    # No network/provider work in the fixture: create a paused, durable run first.
    def event(key,e):
        if e['type']=='tool_result':raise RunPaused()
    storage=tmp_path/'chat'
    async def prepare():
        m=ChatManager(storage,lambda *_:ScriptedProvider([tool_reply(call('l','list_directory',path='outputs'))]),on_event=event)
        await m.start();s=m.create_session();t=m.submit(s['id'],'initial','initial-request');await settle(m,t['id']);await m.close();return s['id'],t['id']
    session,key=asyncio.run(prepare());m=ChatManager(storage,lambda *_:pytest.fail('must not call model'))
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as client:
        url=f'/api/turns/{key}/supplements';body={'text':'API补充','request_id':'http-supplement'}
        assert client.post(url,json=body,headers={'X-AgentHarness':'local'}).status_code==403
        client.get('/')
        assert client.post(url,json=body).status_code==403
        h={'X-AgentHarness':'local'}
        a=client.post(url,json=body,headers=h);assert a.status_code==200
        assert client.post(url,json=body,headers=h).json()['duplicate']
        assert client.post(url,json={**body,'text':'changed'},headers=h).status_code==400
        d=client.get('/api/sessions/'+session).json();assert len(d['turns'])==1
        assert d['turns'][0]['progress']['supplements'][0]['text']=='API补充'
        assert 'model_config' not in d['turns'][0]



def test_received_supplement_without_budget_is_not_claimed_used(inputs,tmp_path):
    run=tmp_path/'budget-run'
    def event(e):
        if e['type']=='tool_started':queue_instruction(run,'only after budget',request_id='budget-request')
    result=asyncio.run(Runtime(ScriptedProvider([tool_reply(call('l','list_directory',path='outputs'))]),inputs,run,
       task=get_task('chat'),live=False,limits=Limits(max_model_calls=1,max_steps=1),on_event=event).run())
    assert result['state']=='LIMITED'
    events=[json.loads(x) for x in (run/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    p=turn_progress({'state':'LIMITED','reason':result['reason']},events,load_checkpoint(run),run)
    assert p['supplements'][0]['status']=='received_not_sent'
    assert p['supplements'][0]['first_call'] is None


def test_progress_not_inherited_by_followup(tmp_path):
    def factory(turn,cfg):
        return ScriptedProvider([tool_reply(call('w','write_file',path='outputs/one.md',content='one')),final()]) if turn['message']=='first' else ScriptedProvider([final()])
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session()
        a=m.submit(s['id'],'first','first-request');await settle(m,a['id'])
        b=m.submit(s['id'],'followup','next-request');await settle(m,b['id'])
        p=m.detail(s['id'])['turns'][1]['progress']
        assert p['counts']['succeeded']==0 and p['writes']==[] and p['reads']==[] and p['model_calls']==1
        await m.close()
    asyncio.run(scenario())


def test_queue_limit_and_idempotent_retry_at_limit(inputs,tmp_path):
    root=tmp_path/'run';(root/'control').mkdir(parents=True)
    ids=[queue_instruction(root,str(n),request_id=f'limit-request-{n}') for n in range(20)]
    assert len(set(ids))==20
    assert queue_instruction(root,'0',request_id='limit-request-0')==ids[0]
    with pytest.raises(ValueError,match='20'):queue_instruction(root,'one too many',request_id='limit-request-more')
    assert [r['text'] for r in instruction_records(root)]==[str(n) for n in range(20)]


def test_final_received_checkpoint_rejects_new_instruction(tmp_path):
    from agentharness.persistence import atomic_json
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([]));s=m.create_session();t=m.submit(s['id'],'initial','initial-request')
    folder=m.path(t['id']);folder.mkdir();(folder/'control').mkdir()
    m.store.write("UPDATE turns SET state='RUNNING' WHERE id=?",(t['id'],))
    atomic_json(folder/'checkpoint.json',{'format':1,'phase':'final_received','state':'RUNNING'})
    with pytest.raises(ValueError,match='最终回复'):m.supplement(t['id'],'late','late-final-request')
    assert instruction_records(folder)==[];m.store.close()

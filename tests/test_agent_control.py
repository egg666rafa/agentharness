"""Persistent control tools: plan, pause, answer, retry and recovery."""
import asyncio,json
import pytest
from pathlib import Path
from agentharness.sessions import ChatManager
from agentharness.agent_control import AgentControls,answer_turn
from agentharness.control import RunPaused
from conftest import ScriptedProvider,tool_reply,call,final

async def wait(m,key,state=None):
    for _ in range(600):
        row=m.turn(key)
        if row['state']==state if state else row['state'] not in {'QUEUED','RUNNING'}:return row
        await asyncio.sleep(.01)
    raise AssertionError(m.turn(key)['state'])

def test_plan_persists_and_duplicate_call_not_replayed(tmp_path):
    c=AgentControls(tmp_path);args={'steps':[{'step':'inspect','status':'in_progress'},{'step':'verify','status':'pending'}]}
    a=c.execute('update_plan',args,'call-one')
    assert AgentControls(tmp_path).view()['plan']==args['steps']
    assert c.execute('update_plan',args,'call-one')==a
    with pytest.raises(ValueError):c.execute('update_plan',{'steps':[{'step':'changed','status':'pending'}]},'call-one')

@pytest.mark.parametrize('steps',[[{'step':'a','status':'in_progress'},{'step':'b','status':'in_progress'}],[{'step':'a','status':'invalid'}],[],[{'step':'a','status':'pending'}]*13])
def test_plan_rejects_invalid_state(tmp_path,steps):
    c=AgentControls(tmp_path)
    with pytest.raises(ValueError):c.execute('update_plan',{'steps':steps},'invalid')
    assert not c.view()['plan']

def test_ask_then_answer_resumes_same_budget_and_skips_rest_of_batch(tmp_path):
    providers=[]
    def factory(turn,cfg):
        p=ScriptedProvider([final('answer received')]) if turn['resume'] else ScriptedProvider([
            tool_reply(call('plan','update_plan',steps=[{'step':'confirm scope','status':'in_progress'}])),
            tool_reply(call('question','ask_user',question='Which output?',choices=['A','B']),call('must-not-write','write_file',path='work/late.py',content='not authorized yet'))])
        providers.append(p);return p
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session()['id'];t=m.submit(s,'ask first','ask-first')['id']
        stopped=await wait(m,t,'WAITING_USER');assert stopped['reason']=='awaiting_user_answer'
        assert not (m.work_root(s)/'late.py').exists()
        view=AgentControls(m.path(t)).view();q=view['questions'][0];assert q['status']=='pending'
        with pytest.raises(ValueError,match='answer'):m.resume(t)
        before=m.turn(t)['model_calls'];r=answer_turn(m,t,q['id'],'A','answer-request-one');assert r['accepted']
        done=await wait(m,t,'COMPLETED');assert done['resume_count']==1 and done['model_calls']==before+1
        assert not (m.work_root(s)/'late.py').exists()
        assert answer_turn(m,t,q['id'],'A','answer-request-one')['accepted']
        with pytest.raises(ValueError):answer_turn(m,t,q['id'],'B','answer-request-one')
        last=providers[-1].requests[0];assert any(x['role']=='user' and 'A' in (x.get('content') or '') and q['id'] in x.get('content','') for x in last)
        assert len(AgentControls(m.path(t)).view()['questions'])==1
        await m.close()
    asyncio.run(scenario())

def test_restart_waits_for_answer_and_never_auto_calls_provider(tmp_path):
    count=[]
    def factory(turn,cfg):
        count.append(turn['id']);return ScriptedProvider([final()]) if turn['resume'] else ScriptedProvider([tool_reply(call('question','ask_user',question='Continue?',choices=[]))])
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session()['id'];t=m.submit(s,'ask','restart-question')['id'];await wait(m,t,'WAITING_USER');await m.close()
        m=ChatManager(tmp_path/'chat',factory);await m.start();await asyncio.sleep(.05);assert len(count)==1
        q=AgentControls(m.path(t)).view()['questions'][0]
        answer_turn(m,t,q['id'],'yes','answer-after-restart');await wait(m,t,'COMPLETED');assert len(count)==2
        await m.close()
    asyncio.run(scenario())

def test_cancelled_question_cannot_be_resurrected(tmp_path):
    async def scenario():
        m=ChatManager(tmp_path/'chat',lambda *a:ScriptedProvider([tool_reply(call('q','ask_user',question='confirm?',choices=['yes','no']))]));await m.start();s=m.create_session()['id'];t=m.submit(s,'ask','cancel-question')['id'];await wait(m,t,'WAITING_USER')
        q=AgentControls(m.path(t)).view()['questions'][0];m.cancel(t)
        with pytest.raises(ValueError):answer_turn(m,t,q['id'],'yes','late-answer')
        assert m.turn(t)['state']=='CANCELLED'
        await m.close()
    asyncio.run(scenario())

def test_control_tools_not_advertised_to_file_task(tmp_path):
    from agentharness.dispatcher import ToolDispatcher
    from agentharness.tools import FileTools
    from agentharness.tasks import get_task
    from agentharness.control import RunControl
    (tmp_path/'in').mkdir();(tmp_path/'out').mkdir();task=get_task('inventory')
    d=ToolDispatcher(FileTools(tmp_path/'in',tmp_path/'out',task.policy),task.policy,RunControl(),agent_control=AgentControls(tmp_path))
    assert not {'ask_user','update_plan'}&{x['function']['name'] for x in d.specs}

def test_question_persisted_before_result_can_recover_without_deadlock(tmp_path,monkeypatch):
    from agentharness.dispatcher import ToolDispatcher
    real=ToolDispatcher.execute_async;once=False
    async def pause(self,name,arguments,remaining):
        nonlocal once
        result=await real(self,name,arguments,remaining)
        if name=='ask_user' and not once:once=True;raise RunPaused()
        return result
    monkeypatch.setattr(ToolDispatcher,'execute_async',pause)
    def factory(turn,cfg):
        return ScriptedProvider([final('resumed')]) if turn['resume'] else ScriptedProvider([tool_reply(call('q','ask_user',question='recover this question?',choices=[]))])
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session()['id'];t=m.submit(s,'ask','receipt-before-result')['id'];await wait(m,t,'PAUSED')
        q=AgentControls(m.path(t)).view()['questions'][0]
        answer_turn(m,t,q['id'],'continue','recover-answer');row=await wait(m,t,'COMPLETED');assert row['resume_count']==1
        assert len(AgentControls(m.path(t)).view()['questions'])==1
        events=m.events(t);assert any(e['type']=='recovery_control_retry' for e in events)
        await m.close()
    asyncio.run(scenario())

def test_duplicate_tool_call_cannot_change_question(tmp_path):
    c=AgentControls(tmp_path);args={'question':'Which one?','choices':['a','b']}
    first=c.execute('ask_user',args,'question-id');second=c.execute('ask_user',args,'question-id')
    assert first['question_id']==second['question_id'] and len(c.view()['questions'])==1
    with pytest.raises(ValueError):c.execute('ask_user',{'question':'Different?'},'question-id')

def test_answer_endpoint_is_csrf_guarded(tmp_path):
    from fastapi.testclient import TestClient
    from agentharness.chat_web import create_app
    m=ChatManager(tmp_path/'chat',lambda *a:ScriptedProvider([tool_reply(call('q','ask_user',question='confirm?'))]))
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as client:
        client.get('/');s=m.create_session()['id'];response=client.post('/api/sessions/'+s+'/messages',json={'message':'ask','request_id':'http-question'},headers={'X-AgentHarness':'local'});assert response.status_code==200;t=response.json()['id']
        import time
        for _ in range(200):
            if m.turn(t)['state']=='WAITING_USER':break
            time.sleep(.01)
        q=AgentControls(m.path(t)).view()['questions'][0]
        body={'question_id':q['id'],'answer':'yes','request_id':'csrf-answer'}
        assert client.post('/api/turns/'+t+'/answer',json=body).status_code==403
        assert m.turn(t)['state']=='WAITING_USER'

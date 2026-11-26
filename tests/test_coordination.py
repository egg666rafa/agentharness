"""Local coordination tests: real Runtime/SQLite, scripted model protocol only."""
import asyncio,json,copy
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.sessions import ChatManager
from agentharness.chat_web import create_app
from agentharness.control import RunPaused
from agentharness.persistence import load_checkpoint
from agentharness.execution import DockerWorkBackend
from conftest import ScriptedProvider,call,tool_reply,final

async def until(check):
    async with asyncio.timeout(6):
        while not check():await asyncio.sleep(.01)

async def settled(m,key):
    await until(lambda:m.turn(key)['state'] not in {'QUEUED','RUNNING'})
    return m.turn(key)

class Gate(ScriptedProvider):
    def __init__(self,started,release,replies):
        super().__init__(replies);self.started=started;self.release=release
    async def complete(self,*args):
        if not self.requests:self.started.set();await self.release.wait()
        return await super().complete(*args)

@pytest.mark.parametrize('bad',[0,5,True,'2',None])
def test_bounded_parallelism_validation(tmp_path,bad):
    with pytest.raises(ValueError,match='1至4'):ChatManager(tmp_path/'chat',max_concurrent_tasks=bad)

def test_slow_a_does_not_block_fast_b_and_same_task_stays_serial(tmp_path):
    async def run():
        started=asyncio.Event();release=asyncio.Event();providers={}
        def factory(turn,cfg):
            p=Gate(started,release,[final('slow result')]) if turn['message']=='A slow' else ScriptedProvider([final('fast result')])
            providers[turn['id']]=p;return p
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        try:
            a=m.create_session();b=m.create_session()
            ta=m.submit(a['id'],'A slow','slow-request');await started.wait()
            assert m.task(a['id'])['status']=='RUNNING'
            follow=m.submit(a['id'],'A followup','followup-request')
            tb=m.submit(b['id'],'B fast','fast-request')
            assert (await settled(m,tb['id']))['state']=='COMPLETED'
            assert m.turn(ta['id'])['state']=='RUNNING' and m.turn(follow['id'])['state']=='QUEUED'
            assert m.detail(b['id'])['active'] is None
            assert m.detail(a['id'])['active']==ta['id']
            assert m.task(a['id'])['status']=='RUNNING'
            assert not m.turn(ta['id'])['response']
            assert all('A slow' not in json.dumps(x,ensure_ascii=False) for x in providers[tb['id']].requests)
            receipts=m.task_events()['events'];assert any(e['turn_id']==tb['id'] and e['kind']=='finished' for e in receipts)
            release.set();await settled(m,ta['id']);await settled(m,follow['id'])
            assert m.index()['scheduler']['running']==0
        finally:release.set();await m.close()
    asyncio.run(run())

def test_capacity_backpressure_and_cancel_queued_receipt(tmp_path):
    async def run():
        entered=[asyncio.Event() for _ in range(3)];release=asyncio.Event();count=0
        def factory(turn,cfg):
            nonlocal count
            p=Gate(entered[count],release,[final()]);count+=1;return p
        m=ChatManager(tmp_path/'chat',factory,max_concurrent_tasks=2);await m.start()
        try:
            turns=[m.submit(m.create_session()['id'],str(i),'capacity-request-'+str(i)) for i in range(3)]
            await entered[0].wait();await entered[1].wait()
            assert m.index()['scheduler']['running']==2 and not entered[2].is_set()
            assert m.turn(turns[2]['id'])['state']=='QUEUED'
            m.cancel(turns[2]['id']);assert m.task_events()['events'][-1]['state']=='CANCELLED'
            assert count==2
        finally:release.set();await m.close()
    asyncio.run(run())

def test_exact_cancel_of_second_active_turn_does_not_cancel_first(tmp_path):
    async def run():
        ready={};release=asyncio.Event()
        def factory(turn,cfg):
            e=asyncio.Event();ready[turn['id']]=e;return Gate(e,release,[final()])
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        try:
            a=m.submit(m.create_session()['id'],'A','cancel-request-a')
            b=m.submit(m.create_session()['id'],'B','cancel-request-b')
            await until(lambda:len(ready)==2);await asyncio.gather(*(e.wait() for e in ready.values()))
            assert m.active==a['id'] and len(m.running)==2
            assert m.cancel(b['id'])['accepted']
            assert (await settled(m,b['id']))['state']=='CANCELLED'
            assert m.turn(a['id'])['state']=='RUNNING' and not m.controls[a['id']].requested()
            with pytest.raises(ValueError):m.supplement(b['id'],'late','late-request')
            release.set();assert (await settled(m,a['id']))['state']=='COMPLETED'
        finally:release.set();await m.close()
    asyncio.run(run())

def test_supplement_only_reaches_addressed_worker_with_both_active(tmp_path):
    async def run():
        ready={};release=asyncio.Event();ps={}
        def factory(turn,cfg):
            e=asyncio.Event();ready[turn['id']]=e
            p=Gate(e,release,[tool_reply(call('read','list_directory',path='outputs')),final()]);ps[turn['id']]=p;return p
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        try:
            a=m.submit(m.create_session()['id'],'A original','supplement-a')
            b=m.submit(m.create_session()['id'],'B original','supplement-b')
            await until(lambda:len(ready)==2);await asyncio.gather(*(e.wait() for e in ready.values()))
            m.supplement(b['id'],'B unique clarification','supplement-only-b')
            m.supplement(b['id'],'B unique clarification','supplement-only-b')
            release.set();await settled(m,a['id']);await settled(m,b['id'])
            assert 'B unique clarification' not in json.dumps(ps[a['id']].requests)
            assert any(x.get('content')=='B unique clarification' for x in ps[b['id']].requests[-1])
            events=m.task_events()['events'];assert len([e for e in events if e['kind']=='supplement'])==1
        finally:release.set();await m.close()
    asyncio.run(run())

def test_work_and_outputs_are_isolated_for_same_authorized_source(tmp_path):
    async def run():
        root=tmp_path/'source';root.mkdir();(root/'original.md').write_text('immutable')
        def factory(turn,cfg):
            return ScriptedProvider([tool_reply(call('work','write_file',path='work/same.txt',content=turn['message']),call('out','write_file',path='outputs/same.txt',content=turn['message'])),final()])
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        try:
            w=m.bind_workspace(str(root));a=m.create_session(w['id']);b=m.create_session(w['id'])
            ta=m.submit(a['id'],'alpha','isolation-alpha');tb=m.submit(b['id'],'beta','isolation-beta')
            await settled(m,ta['id']);await settled(m,tb['id'])
            for s,t,value in [(a,ta,'alpha'),(b,tb,'beta')]:
                assert m.turn(t['id'])['state']=='COMPLETED'
                assert (m.work_root(s['id'])/'same.txt').read_text()==value
                assert (m.path(t['id'])/'artifacts/same.txt').read_text()==value
            assert (root/'original.md').read_text()=='immutable' and list(root.iterdir())==[root/'original.md']
        finally:await m.close()
    asyncio.run(run())

def test_failure_of_one_worker_frees_slot_and_preserves_other(tmp_path):
    async def run():
        e=asyncio.Event();release=asyncio.Event()
        def factory(turn,cfg):
            if turn['message']=='bad':raise RuntimeError('private details not exposed')
            return Gate(e,release,[final()]) if turn['message']=='slow' else ScriptedProvider([final()])
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        try:
            slow=m.submit(m.create_session()['id'],'slow','failure-slow');await e.wait()
            bad=m.submit(m.create_session()['id'],'bad','failure-bad');fast=m.submit(m.create_session()['id'],'fast','failure-fast')
            assert (await settled(m,bad['id']))['state']=='FAILED'
            assert 'private' not in m.turn(bad['id'])['reason']
            assert (await settled(m,fast['id']))['state']=='COMPLETED'
            assert m.turn(slow['id'])['state']=='RUNNING'
        finally:release.set();await m.close()
    asyncio.run(run())

def test_durable_cursor_receipts_no_duplicates_after_reopen(tmp_path):
    async def run():
        m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final('done')]))
        await m.start();s=m.create_session();t=m.submit(s['id'],'hi','events-request')
        await settled(m,t['id']);summary=json.loads((m.path(t['id'])/'summary.json').read_text())
        m._finish(t['id'],summary);ev=m.task_events(limit=2);assert ev['has_more']
        rest=m.task_events(after=ev['cursor']);all_events=ev['events']+rest['events']
        assert [e['kind'] for e in all_events]==['queued','started','finished']
        cursor=rest['cursor'];await m.close()
        m=ChatManager(tmp_path/'chat',lambda *_:pytest.fail('No automatic model replay'))
        await m.start()
        try:
            assert m.task_events(after=cursor)['events']==[]
            assert m.task_events(latest=True,limit=2)['events'][-1]['state']=='COMPLETED'
            assert m.task_events(session_id=s['id'])['cursor']==cursor
            assert not m.running
        finally:await m.close()
    asyncio.run(run())

def test_shutdown_two_inflight_resume_only_one_preserves_other_and_budgets(tmp_path):
    async def run():
        entered=[];release=asyncio.Event()
        def factory(turn,cfg):
            e=asyncio.Event();entered.append(e);return Gate(e,release,[final()])
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        a=m.submit(m.create_session()['id'],'A','shutdown-a');b=m.submit(m.create_session()['id'],'B','shutdown-b')
        await until(lambda:len(entered)==2);await asyncio.gather(*(e.wait() for e in entered))
        await m.close()
        m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final('resumed')]))
        await m.start()
        try:
            assert all(m.turn(t['id'])['state']=='INTERRUPTED' for t in [a,b])
            assert not m.running
            old=load_checkpoint(m.path(a['id']));m.resume(a['id']);done=await settled(m,a['id'])
            assert done['state']=='COMPLETED' and done['model_calls']==old['calls']+1
            assert done['resume_count']==1 and done['output_charged']>=old['output_charged']
            assert m.turn(b['id'])['state']=='INTERRUPTED'
            assert len([e for e in m.task_events()['events'] if e['turn_id']==a['id'] and e['kind']=='started'])==2
        finally:await m.close()
    asyncio.run(run())

def test_terminal_row_and_receipt_roll_back_together(tmp_path,monkeypatch):
    m=ChatManager(tmp_path/'chat',lambda *_:None);s=m.create_session();t=m.submit(s['id'],'x','transaction-request')
    m.store.write("UPDATE turns SET state='RUNNING' WHERE id=?",(t['id'],))
    def broken(*a,**k):raise RuntimeError('receipt persistence failure')
    monkeypatch.setattr(m,'_publish',broken)
    with pytest.raises(RuntimeError):m._finish(t['id'],{'state':'COMPLETED','model_final':'x','reason':'done','model_calls':1,'tool_calls':0})
    assert m.turn(t['id'])['state']=='RUNNING'
    assert [e['kind'] for e in m.task_events()['events']]==['queued']
    m.store.close()

@pytest.mark.parametrize('after,limit',[(-1,20),(True,20),(0,101),(0,False),(2**64,20)])
def test_event_bounds(tmp_path,after,limit):
    m=ChatManager(tmp_path/'chat',lambda *_:None)
    try:
        with pytest.raises(ValueError):m.task_events(after,limit)
    finally:m.store.close()

def test_receipt_http_boundary_and_wrong_task_supplement(tmp_path):
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final()]))
    a=m.create_session();b=m.create_session();t=m.submit(a['id'],'x','http-events-request')
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as c:
        assert c.get('/api/task-events').status_code==403;c.get('/')
        assert c.get('/api/task-events').status_code==200
        assert c.get('/api/task-events?limit=101').status_code==400
        assert c.get('/api/task-events',headers={'Origin':'https://example.com'}).status_code==403
        payload={'turn_id':t['id'],'message':'wrong','request_id':'wrong-task-request'}
        assert c.post('/api/tasks/'+b['id']+'/supplements',json=payload,headers={'X-AgentHarness':'local'}).status_code==400

def test_validated_execution_forks_do_not_share_cleanup_receipts(tmp_path):
    parent=DockerWorkBackend();parent.ready=True;parent.image_id='sha256:'+'a'*64
    a=parent.fork();b=parent.fork()
    assert a.image_id==b.image_id==parent.image_id and a.last_cleanup_confirmed is None
    a.last_cleanup_confirmed=False
    assert b.last_cleanup_confirmed is None and parent.last_cleanup_confirmed is None
    parent.ready=False
    with pytest.raises(Exception,match='revoked'):asyncio.run(b.run('true',tmp_path,1))


def test_single_slot_serializes_sessions_and_task_cancel_targets_running(tmp_path):
    async def run():
        started=asyncio.Event();release=asyncio.Event();requests=[]
        def factory(turn,cfg):
            requests.append(turn['message'])
            return Gate(started,release,[final()]) if turn['message']=='slow' else ScriptedProvider([final()])
        m=ChatManager(tmp_path/'chat',factory,max_concurrent_tasks=1);await m.start()
        try:
            a=m.create_session();b=m.create_session()
            first=m.submit(a['id'],'slow','serial-slow-request');await started.wait()
            follow=m.submit(a['id'],'followup','serial-follow-request')
            other=m.submit(b['id'],'other','serial-other-request')
            duplicate=m.submit(a['id'],'slow','serial-slow-request')
            assert duplicate['id']==first['id']
            await asyncio.sleep(.05)
            assert requests==['slow'] and m.turn(other['id'])['state']=='QUEUED'
            assert m.task_cancel(a['id'])['accepted']
            assert (await settled(m,first['id']))['state']=='CANCELLED'
            assert (await settled(m,follow['id']))['state']=='COMPLETED'
            assert (await settled(m,other['id']))['state']=='COMPLETED'
            assert len([e for e in m.task_events()['events'] if e['turn_id']==first['id'] and e['kind']=='queued'])==1
        finally:release.set();await m.close()
    asyncio.run(run())


def test_failed_scheduler_claim_is_atomic_visible_and_rejects_new_work(tmp_path,monkeypatch):
    async def run():
        calls=[]
        m=ChatManager(tmp_path/'chat',lambda *args:calls.append(args))
        session=m.create_session();turn=m.submit(session['id'],'x','failed-claim-request')
        publish=m._publish
        def broken(key,kind,*args):
            if kind=='started':raise RuntimeError('private raw storage error')
            return publish(key,kind,*args)
        monkeypatch.setattr(m,'_publish',broken)
        await m.start()
        try:
            await until(lambda:m.scheduler_error is not None)
            assert m.worker.done() and m.worker.exception() is None
            assert m.turn(turn['id'])['state']=='QUEUED' and not calls
            assert m.task(session['id'])['status']=='QUEUED'
            assert [e['kind'] for e in m.task_events()['events']]==['queued']
            assert 'private raw' not in m.index()['scheduler']['error']
            with pytest.raises(ValueError,match='调度已暂停'):m.submit(session['id'],'next','failed-claim-next')
            with pytest.raises(ValueError,match='调度已暂停'):m.resume(turn['id'])
            assert m.cancel(turn['id'])['accepted']
        finally:await m.close()
    asyncio.run(run())

"""E2 protocol/fault tests: real durable Runtime state, NO host-shell fallback."""
import asyncio
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.control import RunPaused
from agentharness.execution import DockerWorkBackend,ProcessRegistry
from agentharness.execution_journal import ExecutionJournal,RECORD
from agentharness.persistence import load_checkpoint,read_atomic_json
from agentharness.run_storage import LocalRunStateStore
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure
from conftest import ScriptedProvider,call,tool_reply,final


class Backend:
    """No subprocesses: only controlled file mutations and synthetic receipts."""
    ready=True
    image_id='sha256:'+'0'*64
    image='fixture-only'
    last_cleanup_confirmed=None
    def __init__(self,mode='ok'):
        self.mode=mode;self.calls=[];self.removed=[];self.probes=[];self.cleanup=True
    def public(self):return {'backend':'protocol-fixture','validated':self.ready}
    async def prepare(self,path):
        self.probes.append(str(path))
        if self.mode=='unavailable':raise ToolFailure('isolation_unavailable','fixture engine unavailable')
        self.ready=True
        return self.public()
    def _remove(self,name):self.removed.append(name);return self.cleanup
    async def run_named(self,command,work_root,timeout,name):
        self.calls.append((command,name));Path(work_root).mkdir(parents=True,exist_ok=True)
        (Path(work_root)/'partial.md').write_text('partial' if self.mode=='crash' else 'done',encoding='utf8')
        if self.mode=='crash':raise asyncio.CancelledError()
        self.last_cleanup_confirmed=self.cleanup
        if not self.cleanup:raise ToolFailure('sandbox_cleanup_failed','fixture cleanup uncertain')
        if self.mode=='timeout':raise ToolFailure('tool_timeout','fixture timeout')
        return {'exit_code':1 if self.mode=='nonzero' else 0,'output':'fixture output','container_cleanup_confirmed':True}


def setup(tmp_path):
    inp=tmp_path/'inputs';inp.mkdir()
    return inp,tmp_path/'state/run',tmp_path/'work'


def run_command(tmp_path,backend=None,event=None,store=None):
    inp,root,work=setup(tmp_path);backend=backend or Backend()
    provider=ScriptedProvider([tool_reply(call('cmd','run_command',command='fixture',timeout_seconds=10)),final('done')])
    result=asyncio.run(Runtime(provider,inp,root,task=get_task('chat'),work_root=work,
                             execution=backend,session_id='session-A',on_event=event,state_store=store,live=False).run())
    return result,root,work,backend


def journal(root,work,backend=None):return ExecutionJournal(LocalRunStateStore(root),work,'session-A',backend)


class PauseBeforeConsumption(LocalRunStateStore):
    def save_json(self,relative,data):
        if relative=='checkpoint.json' and data['phase']=='model_received' and data['pending_index']==1 and not getattr(self,'paused',False):
            self.paused=True
            raise RunPaused()
        super().save_json(relative,data)


def test_completed_receipt_closes_result_checkpoint_crash_gap(tmp_path):
    root=tmp_path/'state/run'
    first,root,work,old=run_command(tmp_path,store=PauseBeforeConsumption(root))
    assert first['state']=='PAUSED' and load_checkpoint(root)['phase']=='tool_inflight'
    before=(work/'partial.md').stat().st_mtime_ns
    op=journal(root,work).operation('cmd')
    assert op['status']=='completed' and op['result']['ok']
    new=Backend();j=journal(root,work,new)
    receipt=asyncio.run(j.replace(new,None,'replace-completed-1'))
    assert receipt['to_generation']==2 and not receipt['interrupted_calls']
    p=ScriptedProvider([final('continued')])
    after=asyncio.run(Runtime.from_checkpoint(p,root,execution=new).run())
    cp=load_checkpoint(root)
    assert after['state']=='COMPLETED' and after['tool_calls']==1 and after['model_calls']==2
    assert not new.calls and len(old.calls)==1 and (work/'partial.md').stat().st_mtime_ns==before
    assert cp['elapsed_seconds']>=first['elapsed_seconds']-0.05
    assert len([m for m in cp['messages'] if m.get('tool_call_id')=='cmd'])==1


def test_prepared_intent_not_spawned_executes_once_without_double_charge(tmp_path):
    def pause(e):
        if e['type']=='tool_started':raise RunPaused()
    first,root,work,old=run_command(tmp_path,event=pause)
    assert first['state']=='PAUSED' and not old.calls
    assert journal(root,work).operation('cmd')['status']=='prepared'
    new=Backend()
    after=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),root,execution=new).run())
    assert after['state']=='COMPLETED' and after['tool_calls']==1 and len(new.calls)==1


def test_interrupted_command_cleanup_then_same_task_inspects_partial_work(tmp_path):
    first,root,work,old=run_command(tmp_path,Backend('crash'))
    assert first['state']=='INTERRUPTED' and (work/'partial.md').read_text()=='partial'
    cp=load_checkpoint(root);new=Backend()
    wait=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([]),root,execution=new).run())
    assert wait['state']=='WAITING_USER' and wait['reason']=='execution_cleanup_required' and not new.calls
    j=journal(root,work,new);r=asyncio.run(j.replace(new,None,'replace-interrupted-1'))
    assert r['interrupted_calls']==['cmd'] and len(new.removed)==1 and r['cleanup_confirmed']
    p=ScriptedProvider([tool_reply(call('inspect','read_file',path='work/partial.md',start_line=1,max_lines=8)),final('partial inspected')])
    after=asyncio.run(Runtime.from_checkpoint(p,root,execution=new).run())
    assert after['state']=='COMPLETED' and after['tool_calls']==cp['tool_calls']+1 and not new.calls
    msgs=load_checkpoint(root)['messages'];failed=json.loads(next(m['content'] for m in msgs if m.get('tool_call_id')=='cmd'))
    assert not failed['ok'] and failed['error']['cause']=='execution_interrupted' and failed['error']['automatic_retry'] is False
    assert load_checkpoint(root)['repair_guard']!=cp['repair_guard']  # Interrupted attempt enters the existing repair ledger.
    assert load_checkpoint(root)['usage'][:len(cp['usage'])]==cp['usage']


@pytest.mark.parametrize('mode',['timeout','nonzero'])
def test_known_command_failure_is_repairable_and_receipted(tmp_path,mode):
    first,root,work,b=run_command(tmp_path,Backend(mode))
    assert first['state']=='COMPLETED'
    result=journal(root,work).operation('cmd')['result']
    assert result['error']['action']=='repair' and result['error']['automatic_retry'] is False
    assert len(b.calls)==1


def test_cleanup_failure_preserves_pending_cursor_for_explicit_replacement(tmp_path):
    b=Backend();b.cleanup=False
    first,root,work,b=run_command(tmp_path,b)
    assert first['state']=='WAITING_USER' and load_checkpoint(root)['pending_index']==0
    assert load_checkpoint(root)['phase']=='tool_inflight' and journal(root,work).operation('cmd')['status']=='uncertain'
    new=Backend();asyncio.run(journal(root,work,new).replace(new,None,'replace-cleanup-1'))
    after=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),root,execution=new).run())
    assert after['state']=='COMPLETED' and after['tool_calls']==1 and not new.calls


@pytest.mark.parametrize('stage',['prepared','running','raw_received','completed'])
def test_journal_recover_distinguishes_execution_knowledge(tmp_path,stage):
    root=tmp_path/'run';root.mkdir();b=Backend();j=journal(root,tmp_path/'work',b)
    args={'command':'fixture','timeout_seconds':1};op=j.prepare('a','run_command',args)
    if stage!='prepared':j.running(op)
    if stage=='raw_received':op.update(status=stage,raw_result={'exit_code':0,'container_cleanup_confirmed':True});j.save()
    if stage=='completed':j.complete(op,{'ok':True,'data':{'exit_code':0,'container_cleanup_confirmed':True}},True)
    mode,result=journal(root,tmp_path/'work',b).recover('a','run_command',args)
    assert mode=={'prepared':'not_started','running':'unknown','raw_received':'receipt','completed':'receipt'}[stage]
    if result:assert result['ok']


def test_replacement_idempotency_survives_controller_restart(tmp_path):
    root=tmp_path/'run';root.mkdir();b=Backend();j=journal(root,tmp_path/'work',b)
    first=asyncio.run(j.replace(b,None,'replacement-unique-1'))
    again=asyncio.run(journal(root,tmp_path/'work',b).replace(b,None,'replacement-unique-1'))
    assert again['duplicate'] and first['to_generation']==again['to_generation']==2 and len(b.probes)==1
    third=asyncio.run(journal(root,tmp_path/'work',b).replace(b,None,'replacement-unique-2'))
    assert third['to_generation']==3


@pytest.mark.parametrize('fault',['cleanup','engine','cancel'])
def test_replacement_failure_is_durable_and_retryable(tmp_path,fault):
    root=tmp_path/'run';root.mkdir();b=Backend();j=journal(root,tmp_path/'work',b)
    op=j.prepare('a','run_command',{'command':'fixture'});j.running(op)
    if fault=='cleanup':b.cleanup=False
    elif fault=='engine':b.mode='unavailable'
    else:
        async def cancel(_):raise asyncio.CancelledError()
        b.prepare=cancel
    with pytest.raises((ToolFailure,asyncio.CancelledError)):
        asyncio.run(j.replace(b,None,'failed-replacement-1'))
    restored=journal(root,tmp_path/'work',b)
    assert restored.data['status']=='blocked' and restored.data['generation']==1
    with pytest.raises(ToolFailure):restored.prepare('new','run_command',{'command':'no'})
    good=Backend();r=asyncio.run(restored.replace(good,None,'failed-replacement-1'))
    assert r['to_generation']==2 and r['interrupted_calls']==['a']


@pytest.mark.parametrize('field,value',[('work_root','elsewhere'),('session_id','B'),('turn_id','other'),('generation',0),('status','pretend')])
def test_journal_rejects_identity_or_state_drift(tmp_path,field,value):
    root=tmp_path/'run';root.mkdir();j=journal(root,tmp_path/'work',Backend());j.data[field]=value;j.save()
    with pytest.raises(ValueError):journal(root,tmp_path/'work',Backend())


def test_image_pinning_and_argument_identity(tmp_path):
    root=tmp_path/'run';root.mkdir();b=Backend();j=journal(root,tmp_path/'work',b)
    j.prepare('a','run_command',{'command':'one'})
    with pytest.raises(ValueError):j.prepare('a','run_command',{'command':'two'})
    other=Backend();other.image_id='sha256:'+'1'*64
    with pytest.raises(ValueError):journal(root,tmp_path/'work',other)
    with pytest.raises(ValueError):asyncio.run(j.replace(other,None,'replace-image-1'))
    assert not other.probes and not other.removed


def test_only_owned_container_names_can_be_removed(tmp_path):
    root=tmp_path/'run';root.mkdir();j=journal(root,tmp_path/'work',Backend())
    op=j.prepare('a','run_command',{'command':'fixture'});op['container']='unrelated-database';j.save()
    with pytest.raises(ValueError):journal(root,tmp_path/'work',Backend())


def test_replacement_stops_only_target_session_processes_and_retains_logs(tmp_path):
    root=tmp_path/'run';root.mkdir();b=Backend();registry=ProcessRegistry(tmp_path/'registry');registry.bind(b)
    for session,n in [('session-A','a'),('session-B','b')]:
        pid='proc-'+n*16
        registry.items[pid]={'session_id':session,'process_id':pid,'container':'agentharness-work-'+n*32,
                             'state':'unknown_after_restart','container_cleanup_confirmed':None}
        (registry.ledger.parent/f'process-{pid}.log').write_text(session)
    registry._save();j=journal(root,tmp_path/'work',b)
    asyncio.run(j.replace(b,registry,'replace-processes-1'))
    assert registry.items['proc-'+'a'*16]['state']=='stopped'
    assert registry.items['proc-'+'b'*16]['state']=='unknown_after_restart'
    assert b.removed==['agentharness-work-'+'a'*32]
    assert (registry.ledger.parent/('process-proc-'+'a'*16+'.log')).read_text()=='session-A'


def test_named_docker_execution_preserves_isolation_boundary(tmp_path):
    b=DockerWorkBackend();b.ready=True;b.image_id='sha256:'+'0'*64;b.docker='docker-fixture'
    args=b.argv('agentharness-work-'+'a'*32,tmp_path,'echo fixture')
    assert args.count('--volume')==1 and '--network=none' in args and '--read-only' in args
    assert args[args.index('--entrypoint=/usr/bin/env')+1]==b.image_id
    with pytest.raises(ValueError):asyncio.run(b.run_named('x',tmp_path,1,'arbitrary-container'))


def test_replace_api_rejects_untrusted_control_and_scope_arguments(tmp_path):
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final()]))
    with TestClient(create_app(m,port=8765),base_url='http://127.0.0.1:8765') as c:
        c.get('/');url='/api/turns/'+'a'*32+'/replace-execution'
        assert c.post(url,json={'request_id':'replace-http-1'}).status_code==403
        assert c.post(url,headers={'x-agentharness':'local'},json={'request_id':'replace-http-1','work_root':'C:/'}).status_code==400


async def wait(m,key):
    for _ in range(300):
        t=m.turn(key)
        if t['state'] not in {'QUEUED','RUNNING'}:return t
        await asyncio.sleep(.01)
    raise AssertionError('fixture turn did not settle')


def test_manager_replace_and_resume_same_turn_with_durable_cumulative_budget(tmp_path):
    async def scenario():
        b=Backend()
        def event(key,e):
            if e['type']=='tool_started' and e.get('tool')=='run_command':raise RunPaused()
        def factory(t,_):return ScriptedProvider([final('continued')]) if t['resume'] else ScriptedProvider([tool_reply(call('cmd','run_command',command='fixture',timeout_seconds=10))])
        m=ChatManager(tmp_path/'chat',factory,execution=b,on_event=event)
        await m.start()
        try:
            s=m.create_session();t=m.submit(s['id'],'Keep same task','replace-task-1');key=t['id']
            assert (await wait(m,key))['state']=='PAUSED'
            cp=load_checkpoint(m.path(key));view=m.detail(s['id'])['turns'][0]['progress']
            assert view['resume']['can_replace_execution'] and view['execution']['generation']==1
            r=await m.replace_execution(key,'replace-manager-1');again=await m.replace_execution(key,'replace-manager-1')
            assert r['to_generation']==2 and again['duplicate'] and m.turn(key)['state']=='PAUSED'
            m.on_event=None;m.resume(key)
            after=await wait(m,key)
            assert after['state']=='COMPLETED' and after['id']==key and after['session_id']==s['id']
            assert after['model_calls']==cp['calls']+1 and after['tool_calls']==cp['tool_calls'] and len(b.calls)==1
        finally:await m.close()
    asyncio.run(scenario())


def test_raw_receipt_survives_final_receipt_storage_failure(tmp_path):
    class CrashStore(LocalRunStateStore):
        def save_json(self,relative,data):
            if relative==RECORD and any(op['status']=='completed' for op in data['operations'].values()) and not getattr(self,'failed',False):
                self.failed=True
                raise OSError('fixture final receipt disk failure')
            super().save_json(relative,data)
    first,root,work,old=run_command(tmp_path,store=CrashStore(tmp_path/'state/run'))
    assert first['state']=='WAITING_USER' and journal(root,work).operation('cmd')['status']=='raw_received'
    new=Backend();after=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),root,execution=new).run())
    assert after['state']=='COMPLETED' and after['tool_calls']==1 and not new.calls


def test_interruption_between_intent_and_spawn_never_blindly_replays(tmp_path):
    root=tmp_path/'run';root.mkdir();b=Backend();j=journal(root,tmp_path/'work',b)
    args={'command':'fixture'};op=j.prepare('a','run_command',args);j.running(op)
    assert journal(root,tmp_path/'work',b).recover('a','run_command',args)[0]=='unknown'
    asyncio.run(j.replace(b,None,'replace-before-spawn-1'))
    result=j.recover('a','run_command',args)[1]
    assert not result['ok'] and result['error']['cause']=='execution_interrupted' and not b.calls


def test_new_replacement_cannot_supersede_an_unresolved_request(tmp_path):
    root=tmp_path/'run';root.mkdir();b=Backend('unavailable');j=journal(root,tmp_path/'work',b)
    with pytest.raises(ToolFailure):asyncio.run(j.replace(b,None,'original-request-1'))
    with pytest.raises(ValueError,match='original'):asyncio.run(j.replace(Backend(),None,'different-request-1'))
    asyncio.run(j.replace(Backend(),None,'original-request-1'))
    asyncio.run(j.replace(Backend(),None,'different-request-1'))
    assert j.data['generation']==3


def test_known_completed_receipt_recovery_works_without_an_execution_backend(tmp_path):
    first,root,work,old=run_command(tmp_path,store=PauseBeforeConsumption(tmp_path/'state/run'))
    after=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),root).run())
    assert first['state']=='PAUSED' and after['state']=='COMPLETED' and after['tool_calls']==1 and len(old.calls)==1


def test_session_identity_cannot_be_switched_during_resume(tmp_path):
    def pause(e):
        if e['type']=='tool_started':raise RunPaused()
    first,root,work,b=run_command(tmp_path,event=pause)
    with pytest.raises(ValueError,match='Session identity'):
        Runtime.from_checkpoint(ScriptedProvider([]),root,session_id='session-B',execution=b)


def test_recovered_receipt_consumes_at_the_original_tool_budget_boundary(tmp_path):
    inp,root,work=setup(tmp_path);b=Backend();store=PauseBeforeConsumption(root)
    first=asyncio.run(Runtime(ScriptedProvider([tool_reply(call('cmd','run_command',command='fixture',timeout_seconds=10))]),
        inp,root,work_root=work,execution=b,session_id='session-A',task=get_task('chat'),state_store=store,
        limits=Limits(max_tool_calls=1,max_model_calls=4,max_steps=4,max_seconds=60),live=False).run())
    assert first['state']=='PAUSED'
    after=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),root,execution=Backend()).run())
    assert after['state']=='COMPLETED' and after['tool_calls']==1


def test_manager_blocks_resume_and_same_session_scheduling_during_replacement(tmp_path):
    async def scenario():
        b=Backend()
        def pause(key,e):
            if e['type']=='tool_started':raise RunPaused()
        m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([tool_reply(call('cmd','run_command',command='fixture',timeout_seconds=10))]),execution=b,on_event=pause)
        await m.start()
        try:
            s=m.create_session();t=m.submit(s['id'],'task','race-task-1');key=t['id'];await wait(m,key)
            entered=asyncio.Event();release=asyncio.Event()
            async def slow(path):entered.set();await release.wait();b.ready=True;return b.public()
            b.prepare=slow
            operation=asyncio.create_task(m.replace_execution(key,'race-replace-1'));await entered.wait()
            with pytest.raises(ValueError,match='progress'):m.resume(key)
            with pytest.raises(ValueError,match='progress'):await m.replace_execution(key,'race-replace-2')
            m.submit(s['id'],'next','race-task-2');assert m._next() is None
            view=m.detail(s['id'])['turns'][0]['progress']['resume']
            assert not view['available'] and not view['can_replace_execution']
            release.set();await operation
        finally:await m.close()
    asyncio.run(scenario())


def test_background_ownership_receipt_is_persisted_before_task_creation(tmp_path):
    class HoldBackend(Backend):
        async def _spawn(self,*args):await asyncio.sleep(100)
    async def scenario():
        b=HoldBackend();r=ProcessRegistry(tmp_path/'registry');r.bind(b)
        metadata={'container':'agentharness-work-'+'a'*32,'turn_id':'turn','call_id':'call','generation':3,'command_sha256':'hash'}
        data=r.start('A','fixture',tmp_path/'work',ownership=metadata)
        saved=read_atomic_json(r.ledger)[0]
        assert all(saved[k]==v for k,v in metadata.items())
        restored=ProcessRegistry(tmp_path/'registry')
        assert restored.items[data['process_id']]['state']=='unknown_after_restart'
        await asyncio.sleep(0)
        await r.stop('A',data['process_id'])
        assert r.status('A',data['process_id'])['container_cleanup_confirmed']
    asyncio.run(scenario())


def test_replacement_preserves_binary_work_and_does_not_snapshot_user_tree(tmp_path):
    root=tmp_path/'run';root.mkdir();work=tmp_path/'work';work.mkdir()
    binary=work/'asset.bin';binary.write_bytes(bytes(range(256)))
    hidden=work/'.local-cache';hidden.mkdir();(hidden/'value').write_text('preserve')
    b=Backend();j=journal(root,work,b);asyncio.run(j.replace(b,None,'binary-replace-1'))
    assert binary.read_bytes()==bytes(range(256)) and (hidden/'value').read_text()=='preserve'
    assert b.probes==[str(root/'execution-probe')]  # Never probe/overwrite user work.


def test_replacement_image_drift_during_probe_is_not_a_success(tmp_path):
    root=tmp_path/'run';root.mkdir();b=Backend();j=journal(root,tmp_path/'work',b)
    async def drift(_):b.image_id='sha256:'+'1'*64;b.ready=True
    b.prepare=drift
    with pytest.raises(ToolFailure):asyncio.run(j.replace(b,None,'image-drift-1'))
    assert j.data['generation']==1 and j.data['status']=='blocked' and b.ready is False


def test_replacement_feedback_is_once_per_generation_and_durable(tmp_path):
    def pause(e):
        if e['type']=='tool_result':raise RunPaused()
    first,root,work,b=run_command(tmp_path,event=pause)
    j=journal(root,work,b);asyncio.run(j.replace(b,None,'notice-replace-1'))
    p=ScriptedProvider([final()])
    after=asyncio.run(Runtime.from_checkpoint(p,root,execution=b).run())
    notes=[m for m in load_checkpoint(root)['messages'] if m.get('role')=='user' and (m.get('content') or '').startswith('[宿主执行环境替换反馈')]
    assert after['state']=='COMPLETED' and len(notes)==1 and '第 2 代' in notes[0]['content']
    assert any(m==notes[0] for m in p.requests[0])
    assert load_checkpoint(root)['execution_notice_generation']==2 and after['tool_calls']==1


def test_replacement_feedback_is_not_duplicated_after_another_pause(tmp_path):
    def pause(e):
        if e['type']=='tool_result':raise RunPaused()
    first,root,work,b=run_command(tmp_path,event=pause)
    asyncio.run(journal(root,work,b).replace(b,None,'notice-resume-1'))
    def again(e):
        if e['type']=='execution_environment_rebound':raise RunPaused()
    middle=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([]),root,execution=b,on_event=again).run())
    assert middle['state']=='PAUSED'
    p=ScriptedProvider([final()]);after=asyncio.run(Runtime.from_checkpoint(p,root,execution=b).run())
    notes=[m for m in p.requests[0] if (m.get('content') or '').startswith('[宿主执行环境替换反馈')]
    assert after['state']=='COMPLETED' and len(notes)==1


def test_environment_notice_invalidates_old_observer_scope_once(tmp_path):
    from types import SimpleNamespace
    snapshots=[];events=[]
    r=SimpleNamespace(execution_journal=SimpleNamespace(data={'generation':2}),execution_notice_generation=1,
                      messages=[],observer=SimpleNamespace(state={'scope_revision':7}),
                      checkpoint=lambda phase:snapshots.append(phase),emit=lambda *a,**kw:events.append((a,kw)))
    Runtime.notify_execution_replacement(r);Runtime.notify_execution_replacement(r)
    assert r.observer.state['scope_revision']==8 and r.execution_notice_generation==2
    assert snapshots==['ready'] and len(events)==1 and len(r.messages)==1


@pytest.mark.parametrize('broken',[[],None,{'format':1,'operations':[]}])
def test_malformed_journal_has_an_explicit_failure_not_a_fallback(tmp_path,broken):
    root=tmp_path/'run';root.mkdir();LocalRunStateStore(root).save_json(RECORD,broken)
    with pytest.raises(ValueError):journal(root,tmp_path/'work',Backend())


@pytest.mark.parametrize('known',[True,False])
def test_lost_command_duration_is_charged_once_on_receipt_consumption(tmp_path,known):
    class Timed(Backend):
        async def run_named(self,*args):
            data=await super().run_named(*args)
            if known:data['seconds']=2.0
            return data
    first,root,work,b=run_command(tmp_path,Timed(),store=PauseBeforeConsumption(tmp_path/'state/run'))
    cp=load_checkpoint(root);p=ScriptedProvider([final()])
    def pause(e):
        if e['type']=='tool_result':raise RunPaused()
    middle=asyncio.run(Runtime.from_checkpoint(p,root,execution=b,on_event=pause).run())
    assert middle['state']=='PAUSED'
    charged=load_checkpoint(root)['elapsed_seconds']-cp['elapsed_seconds']
    assert charged >= (2 if known else 10)
    assert charged < (2 if known else 10)+2
    events=[json.loads(line) for line in (root/'events.jsonl').read_text(encoding='utf8').splitlines()]
    assert [e['seconds_charged'] for e in events if e['type']=='execution_recovery_time']==[2 if known else 10]
    after=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),root,execution=b).run())
    assert after['state']=='COMPLETED' and after['tool_calls']==1
    events=[json.loads(line) for line in (root/'events.jsonl').read_text(encoding='utf8').splitlines()]
    assert len([e for e in events if e['type']=='execution_recovery_time'])==1

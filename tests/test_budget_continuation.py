"""Explicit bounded budget grants; real files/SQLite, scripted providers only."""
import asyncio
from dataclasses import asdict
import json
import pytest
from fastapi.testclient import TestClient
from agentharness.budget_control import make_grant,apply_grants,eligible
from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.persistence import load_checkpoint
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from conftest import ScriptedProvider,call,tool_reply,final


def create_pause(tmp_path,limits=None,replies=None):
    inp=tmp_path/'inputs';inp.mkdir()
    limits=limits or Limits(max_steps=1,max_model_calls=1,max_seconds=60)
    provider=ScriptedProvider(replies or [tool_reply(call('first','write_file',path='outputs/first.md',content='one'))])
    runtime=Runtime(provider,inp,tmp_path/'run',limits=limits,task=get_task('chat'),live=False,pause_on_budget=True)
    result=asyncio.run(runtime.run());cp=load_checkpoint(tmp_path/'run')
    assert result['state']=='PAUSED' and eligible(cp)
    return cp,limits


def test_explicit_grant_preserves_usage_and_never_repeats_completed_write(tmp_path):
    cp,limits=create_pause(tmp_path)
    grant=make_grant(cp,asdict(limits),'grant-request-1')
    p=ScriptedProvider([final('Done')])
    result=asyncio.run(Runtime.from_checkpoint(p,tmp_path/'run',budget_grants=[grant]).run())
    after=load_checkpoint(tmp_path/'run')
    assert result['state']=='COMPLETED' and result['model_calls']==2 and result['tool_calls']==1
    assert after['output_charged']>cp['output_charged'] and after['elapsed_seconds']>=cp['elapsed_seconds']
    assert after['limits']['max_model_calls']==2 and after['budget_grants']==[grant]
    assert after['repair_guard']==cp['repair_guard']
    assert after['task_signature']==cp['task_signature'] and after['model_config']==cp['model_config']
    assert (tmp_path/'run/artifacts/first.md').read_text(encoding='utf8')=='one'
    events=[json.loads(x) for x in (tmp_path/'run/events.jsonl').read_text(encoding='utf8').splitlines()]
    assert sum(e['type']=='tool_started' for e in events)==1
    assert sum(e['type']=='budget_extended' for e in events)==1


def test_tool_batch_pause_preserves_undispatched_call_cursor(tmp_path):
    limits=Limits(max_steps=8,max_model_calls=8,max_tool_calls=1,max_seconds=60)
    cp,limits=create_pause(tmp_path,limits,[tool_reply(call('a','write_file',path='outputs/a.md',content='A'),
                                                    call('b','write_file',path='outputs/b.md',content='B'))])
    assert cp['pending_index']==1 and len(cp['pending'])==2
    assert [m['tool_call_id'] for m in cp['messages'] if m['role']=='tool']==['a']
    grant=make_grant(cp,asdict(limits),'batch-request-1')
    result=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final('Both done')]),tmp_path/'run',budget_grants=[grant]).run())
    assert result['state']=='COMPLETED' and result['tool_calls']==2 and result['model_calls']==2
    assert (tmp_path/'run/artifacts/b.md').read_text(encoding='utf8')=='B'
    cp2=load_checkpoint(tmp_path/'run')
    assert [m['tool_call_id'] for m in cp2['messages'] if m['role']=='tool']==['a','b']


def test_resume_without_grant_repauses_instead_of_resetting_or_spending(tmp_path):
    cp,_=create_pause(tmp_path);p=ScriptedProvider([])
    result=asyncio.run(Runtime.from_checkpoint(p,tmp_path/'run').run())
    assert result['state']=='PAUSED' and not p.requests
    assert result['model_calls']==cp['calls'] and result['tool_calls']==cp['tool_calls']


def test_completed_or_unknown_side_effect_checkpoint_cannot_receive_grant(tmp_path):
    cp,limits=create_pause(tmp_path)
    for patch in [{'state':'COMPLETED'},{'phase':'tool_inflight'},{'phase':'model_inflight'},{'reason':'model_output_truncated'},
                  {'reason':'uncertain_tool_outcome'},{'delivery':{'kind':'python_unittest'}}]:
        with pytest.raises(ValueError):make_grant({**cp,**patch},asdict(limits),'invalid-grant')


def test_grant_cannot_relax_per_request_or_repair_limits(tmp_path):
    cp,limits=create_pause(tmp_path);grant=make_grant(cp,asdict(limits),'request-limit-change')
    for key in ('request_timeout','max_output_tokens','max_repair_attempts','max_consecutive_tool_errors','max_context_estimated_tokens'):
        altered=json.loads(json.dumps(grant));altered['to_limits'][key]+=1
        with pytest.raises(ValueError):apply_grants(cp,[altered])


def test_stale_grant_rejected_and_consumed_grant_is_idempotent(tmp_path):
    cp,limits=create_pause(tmp_path);grant=make_grant(cp,asdict(limits),'request-idempotent')
    with pytest.raises(ValueError):apply_grants({**cp,'saved_at':'changed'},[grant])
    updated,grants,pending=apply_grants(cp,[grant]);assert pending==[grant]
    after={**cp,'limits':asdict(updated),'budget_grants':grants,'saved_at':'new'}
    same,_,pending=apply_grants(after,[grant]);assert pending==[] and same==updated
    with pytest.raises(ValueError):apply_grants(after,[])


def test_three_grant_ceiling(tmp_path):
    cp,limits=create_pause(tmp_path)
    for i in range(3):
        grant=make_grant(cp,asdict(limits),f'request-grant-{i}')
        increased,grants,_=apply_grants(cp,[*cp.get('budget_grants',[]),grant])
        cp={**cp,'limits':asdict(increased),'budget_grants':grants,'saved_at':str(i)}
    with pytest.raises(ValueError,match='3'):make_grant(cp,asdict(limits),'request-grant-4')


async def wait(m,key):
    async with asyncio.timeout(10):
        while m.turn(key)['state'] in {'QUEUED','RUNNING'} or key in m.running:await asyncio.sleep(.01)
    return m.turn(key)


def test_manager_persists_idempotent_grant_and_continues_same_turn(tmp_path):
    async def scenario():
        def factory(turn,cfg):
            return ScriptedProvider([final('Finished')]) if turn['resume'] else ScriptedProvider([tool_reply(call('first','write_file',path='outputs/first.md',content='one'))])
        m=ChatManager(tmp_path/'chat',factory,limits=Limits(max_steps=1,max_model_calls=1,max_seconds=60))
        await m.start()
        try:
            s=m.create_session();turn=m.submit(s['id'],'Write a file','budget-test-task')
            assert (await wait(m,turn['id']))['state']=='PAUSED'
            detail=m.detail(s['id'])['turns'][0]
            assert detail['progress']['resume']['budget_required']
            with pytest.raises(ValueError,match='追加'):m.resume(turn['id'])
            first=m.extend_budget(turn['id'],'explicit-budget-1')
            duplicate=m.extend_budget(turn['id'],'explicit-budget-1')
            assert first['accepted'] and duplicate['duplicate']
            assert (await wait(m,turn['id']))['state']=='COMPLETED'
            assert m.extend_budget(turn['id'],'explicit-budget-1')['duplicate']
            assert len(m.detail(s['id'])['turns'])==1
            cp=load_checkpoint(m.path(turn['id']))
            assert cp['calls']==2 and len(cp['budget_grants'])==1
        finally:await m.close()
    asyncio.run(scenario())


def test_http_budget_endpoint_requires_local_explicit_grant_without_arbitrary_limits(tmp_path):
    manager=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final('ok')]))
    with TestClient(create_app(manager,port=8765),base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        path='/api/turns/'+'a'*32+'/extend-budget'
        assert client.post(path,json={'request_id':'budget-http-test'}).status_code==403
        result=client.post(path,headers={'x-agentharness':'local'},json={'request_id':'budget-http-test','limits':{'max_model_calls':999}})
        assert result.status_code==400 and '自定义' in result.json()['error']


def test_budget_grant_does_not_erase_prior_repair_failures(tmp_path):
    limits=Limits(max_steps=3,max_model_calls=3,max_seconds=60)
    cp,limits=create_pause(tmp_path,limits,[tool_reply(call(str(i),'read_file',path='outputs/missing.md',start_line=1,max_lines=10)) for i in range(2)])
    assert cp['repair_guard']['failures']==2
    grant=make_grant(cp,asdict(limits),'keep-failure-ledger')
    result=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([tool_reply(call('third','read_file',path='outputs/missing.md',start_line=1,max_lines=10)),final('Stopped after a repeated failure.')]),tmp_path/'run',budget_grants=[grant]).run())
    assert result['state']=='FAILED' and result['reason']=='repeated_tool_errors'
    assert load_checkpoint(tmp_path/'run')['repair_guard']['failures']==3


def test_grant_saved_before_runtime_claim_survives_restart_without_double_charge(tmp_path):
    async def scenario():
        from agentharness.budget_control import make_grant
        def factory(turn,cfg):
            return ScriptedProvider([final('Finished after recovered grant')]) if turn['resume'] else ScriptedProvider([tool_reply(call('first','write_file',path='outputs/first.md',content='one'))])
        storage=tmp_path/'chat';m=ChatManager(storage,factory,limits=Limits(max_steps=1,max_model_calls=1,max_seconds=60))
        await m.start();session=m.create_session();t=m.submit(session['id'],'Write file','grant-crash-task')
        assert (await wait(m,t['id']))['state']=='PAUSED'
        cp=load_checkpoint(m.path(t['id']));frozen=json.loads(m.turn(t['id'])['preferences'])
        frozen['budget_grants']=[make_grant(cp,frozen['limits'],'pre-crash-grant')]
        # Crash window: SQLite claimed the turn, Runtime has not consumed the grant.
        m.store.write("UPDATE turns SET preferences=?,state='RUNNING',resume=1 WHERE id=?",(json.dumps(frozen),t['id']))
        await m.close()
        m=ChatManager(storage,factory)
        await m.start()
        try:
            assert m.turn(t['id'])['state']=='INTERRUPTED'
            projection=m.detail(session['id'])['turns'][0]['progress']['resume']
            assert projection['available'] and not projection['budget_required']
            m.resume(t['id'])
            assert (await wait(m,t['id']))['state']=='COMPLETED'
            cp=load_checkpoint(m.path(t['id']))
            assert cp['calls']==2 and cp['tool_calls']==1 and len(cp['budget_grants'])==1
        finally:await m.close()
    asyncio.run(scenario())

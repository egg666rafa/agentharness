"""E2 protocol tests: asynchronous observer is not a live model or quality proof."""
import asyncio
import copy
import json
import time
from dataclasses import replace
import pytest
from agentharness.config import Limits
from agentharness.delivery import chat_task
from agentharness.observer import ProcessObserver,validate,RESPONSE_NAME
from agentharness.persistence import read_atomic_json,load_checkpoint
from agentharness.provider import ProviderFailure,Reply
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider,call,tool_reply,final

CONTRACT={'goal':'Create a concrete plan with recovery evidence.','criteria':['Include a recovery validation, not only normal completion.'],
          'non_goals':'No cloud service; implementation technique may change.'}

class SlowProvider(ScriptedProvider):
    def __init__(self,replies,delay=.015):super().__init__(replies);self.delay=delay;self.specs=[]
    async def complete(self,messages,tools,max_tokens,timeout):
        await asyncio.sleep(self.delay);self.specs.append(copy.deepcopy(tools))
        return await super().complete(messages,tools,max_tokens,timeout)

def judgement(evidence='E1',text='Only a normal path is shown in this inspected receipt.'):
    return final(json.dumps({'findings':[{'criterion_id':'C1','evidence_ids':[evidence],
                 'observation':text,'suggestion':'Add interruption/recovery validation and retain its observed result.'}]}))

def observer_replies():
    return [tool_reply(call('inspect','inspect_observations',evidence_ids=['E1'])),judgement()]

def primary_replies(disposition='adopt'):
    return [tool_reply(call('write','write_file',path='outputs/report.md',content='# Plan\nNormal completion only.')),
            tool_reply(call('list','list_directory',path='outputs')),
            tool_reply(call('read','read_file',path='outputs/report.md',start_line=1,max_lines=40)),
            tool_reply(call('response',RESPONSE_NAME,feedback_id='O1-1',disposition=disposition,
                            reason='Recovery evidence is relevant; will add it without changing the goal.'),
                       call('repair','write_file',path='outputs/recovery.md',content='# Recovery\nInject interruption, then verify no duplicate write.')),
            final('Plan and recovery plan written; not claimed as executed tests.')]

def setup(tmp_path,p=None,q=None,**kwargs):
    inputs=tmp_path/'inputs';inputs.mkdir(exist_ok=True)
    return Runtime(p or SlowProvider(primary_replies()),inputs,tmp_path/'run',task=chat_task(),instruction='Write the plan.',
                   observer=copy.deepcopy(CONTRACT),observer_provider=q or SlowProvider(observer_replies(),.001),
                   limits=kwargs.pop('limits',Limits(max_model_calls=18,max_steps=18,max_seconds=30,total_output_tokens=18000)),live=False,**kwargs)

@pytest.mark.parametrize('change',[{'goal':''},{'goal':True},{'criteria':[]},{'criteria':['']},
    {'criteria':['x']*7},{'criteria':['x',' x ']},{'criteria':'x'},{'criteria':[2]},
    {'non_goals':False},{'implementation_steps':[]},{'goal':'x'*2001}])
def test_outcome_contract_validation(change):
    with pytest.raises(ValueError):validate({**CONTRACT,**change})

@pytest.mark.parametrize('disposition',['adopt','defer','reject'])
def test_process_feedback_arrives_before_final_and_developer_may_disagree(tmp_path,disposition):
    p=SlowProvider(primary_replies(disposition));q=SlowProvider(observer_replies(),.001)
    r=setup(tmp_path,p,q);summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED'
    feedback=summary['observer']['feedback'][0]
    assert feedback['status']=='responded' and feedback['response']['disposition']==disposition
    assert 'O1-1' in json.dumps(p.requests[3])
    assert (tmp_path/'run/artifacts/recovery.md').is_file()
    assert summary['model_calls']==len(p.requests)+len(q.requests)
    assert summary['tool_calls']==6  # five developer tools + one read-only observer inspection
    assert not feedback.get('verified_fixed')
    assert q.specs[0][0]['function']['name']=='inspect_observations' and q.specs[1]==[]
    assert 'Normal completion' not in json.dumps(q.requests[0])
    assert 'Normal completion' in json.dumps(q.requests[1])
    assert all('OLD_PRIVATE' not in json.dumps(x) for x in q.requests)
    usage=read_atomic_json(tmp_path/'run/usage.json')['calls']
    assert len(usage)==summary['model_calls'] and len({u['call'] for u in usage})==len(usage)
    assert summary['observer']['requests']==2
    events=[json.loads(line) for line in (tmp_path/'run/events.jsonl').read_text(encoding='utf8').splitlines()]
    assert all(e['result']['ok'] for e in events if e['type']=='tool_result')


def test_nonblocking_slow_observer_cannot_hold_final_or_replay_developer(tmp_path):
    p=SlowProvider(primary_replies()[:1]+[final('Done')],.001);q=SlowProvider(observer_replies(),20)
    r=setup(tmp_path,p,q);start=time.monotonic();summary=asyncio.run(r.run())
    assert time.monotonic()-start<2 and summary['state']=='COMPLETED'
    assert not q.requests and summary['model_calls']==3
    assert r.output_charged==100+30+1024 and summary['observer']['feedback']==[]
    assert not load_checkpoint(tmp_path/'run')['observer_state']['inflight']


def test_no_observer_or_extra_tool_when_not_selected(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir();p=SlowProvider([final('Hello')])
    r=Runtime(p,inputs,tmp_path/'run',task=chat_task(),live=False,instruction='Hello')
    summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED' and summary['observer'] is None
    assert all(s['function']['name']!=RESPONSE_NAME for s in p.specs[0])


def test_same_provider_instance_rejected(tmp_path):
    p=SlowProvider([])
    with pytest.raises(ValueError):setup(tmp_path,p,p)


@pytest.mark.parametrize('reply',[
    final('not json'),judgement('E999'),judgement(),
    tool_reply(call('bad','write_file',path='outputs/bad.md',content='bad')),
    Reply({'role':'assistant','content':'{"findings":[]}'},'length','test',{'completion_tokens':1024}),
    final('{"findings":[],"findings":[]}'),
])
def test_invalid_or_uninspected_feedback_is_not_delivered_and_does_not_stop_developer(tmp_path,reply):
    p=SlowProvider(primary_replies()[:3]+[final('Done')]);q=SlowProvider([reply],.001)
    r=setup(tmp_path,p,q);summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED' and not summary['observer']['feedback']
    assert not (tmp_path/'run/artifacts/bad.md').exists()
    assert '[过程观察建议；' not in json.dumps(p.requests,ensure_ascii=False)


def test_empty_findings_is_silent_not_a_pass_certificate(tmp_path):
    p=SlowProvider(primary_replies()[:3]+[final('Done')]);q=SlowProvider([final('{"findings":[]}')],.001)
    r=setup(tmp_path,p,q);summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED' and not summary['observer']['feedback']
    assert 'observer_feedback_delivered' not in (tmp_path/'run/events.jsonl').read_text(encoding='utf8')


def test_unrelated_artifact_write_does_not_discard_referenced_feedback(tmp_path):
    p=SlowProvider([primary_replies()[0],
        tool_reply(call('unrelated','write_file',path='outputs/new.md',content='Unrelated file.')),
        *[tool_reply(call(f'list-{i}','list_directory',path='outputs')) for i in range(3)],
        final('Done')]);q=SlowProvider(observer_replies(),.001)
    r=setup(tmp_path,p,q);summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED' and summary['observer']['feedback']
    assert summary['observer']['feedback'][0]['status']=='delivered'


def test_program_triggers_on_plan_change_not_fixed_technical_steps(tmp_path):
    p=SlowProvider([tool_reply(call('plan','update_plan',steps=[{'step':'Explore alternatives first','status':'in_progress'}])),
                   tool_reply(call('list','list_directory',path='outputs')),final('Explored')])
    q=SlowProvider([final('{"findings":[]}')],.001);r=setup(tmp_path,p,q)
    summary=asyncio.run(r.run())
    events=[json.loads(x) for x in (tmp_path/'run/events.jsonl').read_text(encoding='utf8').splitlines()]
    assert summary['state']=='COMPLETED' and any(e.get('trigger')=='plan_changed' for e in events)
    assert 'Explore alternatives first' in json.dumps(q.requests)


def test_budget_reservation_leaves_developer_slots(tmp_path):
    p=SlowProvider(primary_replies()[:1]+[final('Done')]);q=SlowProvider(observer_replies(),.001)
    r=setup(tmp_path,p,q,limits=Limits(max_model_calls=3,max_steps=3,max_seconds=20,total_output_tokens=8000))
    summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED' and not q.requests and summary['model_calls']==2


def test_provider_error_is_nonblocking_and_unknown_output_charged(tmp_path):
    q=SlowProvider([ProviderFailure('connection')],.001)
    p=SlowProvider(primary_replies()[:3]+[final('Done')]);r=setup(tmp_path,p,q)
    summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED' and not summary['observer']['feedback']
    observer_usage=[x for x in r.usage if x.get('role')=='observer']
    assert observer_usage[0]['budget_charge']==1024 and len(q.requests)==1


def test_feedback_reply_idempotency_and_nonempty_reason(tmp_path):
    p=SlowProvider(primary_replies());r=setup(tmp_path,p);summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED'
    args={'feedback_id':'O1-1','disposition':'adopt','reason':'Recovery evidence is relevant; will add it without changing the goal.'}
    assert r.observer.respond(args)['verified_fixed'] is False
    with pytest.raises(ValueError):r.observer.respond({**args,'reason':' '})
    with pytest.raises(ValueError):r.observer.respond({**args,'disposition':'reject'})


def test_session_freezes_observer_and_role_config_without_changing_developer(tmp_path):
    primaries=[];observers=[];configs=[]
    def factory(*_):p=SlowProvider(primary_replies());primaries.append(p);return p
    def observer_factory(turn,config):
        configs.append(config);q=SlowProvider(observer_replies(),.001);observers.append(q);return q
    async def run():
        m=ChatManager(tmp_path/'chat',provider_factory=factory,observer_factory=observer_factory)
        try:
            session=m.create_session();spec=copy.deepcopy(CONTRACT)
            turn=m.submit(session['id'],'Write a plan','observer-req-001',observer=spec)
            spec['criteria'][0]='MUTATED'
            with pytest.raises(ValueError):m.submit(session['id'],'Write a plan','observer-req-001',observer=spec)
            assert m.submit(session['id'],'Write a plan','observer-req-001',observer=CONTRACT)['id']==turn['id']
            await m.start()
            for _ in range(500):
                row=m.turn(turn['id'])
                if row['state'] in {'COMPLETED','FAILED'}:break
                await asyncio.sleep(.01)
            detail=m.detail(session['id'])['turns'][0]
            assert row['state']=='COMPLETED'
            assert detail['observer']['contract']==CONTRACT
            assert configs[0].reasoning_effort==json.loads(turn['model_config'])['reasoning_effort']=='high'
            assert len(primaries)==len(observers)==1 and primaries[0] is not observers[0]
        finally:await m.close()
    asyncio.run(run())

def test_pause_after_delivered_feedback_does_not_redeliver_on_resume(tmp_path):
    from agentharness.control import RunPaused
    def event(e):
        if e['type']=='observer_feedback_delivered':raise RunPaused()
    p=SlowProvider(primary_replies());r=setup(tmp_path,p,on_event=event)
    first=asyncio.run(r.run());assert first['state']=='PAUSED'
    cp=load_checkpoint(tmp_path/'run')
    assert cp['observer_state']['feedback'][0]['status']=='delivered'
    old_deliveries=(tmp_path/'run/events.jsonl').read_text(encoding='utf8').count('"type": "observer_feedback_delivered"')
    p2=SlowProvider(primary_replies()[3:]);q2=SlowProvider([], .001)
    second=asyncio.run(Runtime.from_checkpoint(p2,tmp_path/'run',observer_provider=q2).run())
    assert second['state']=='COMPLETED' and not q2.requests
    assert second['observer']['feedback'][0]['status']=='responded'
    assert (tmp_path/'run/events.jsonl').read_text(encoding='utf8').count('"type": "observer_feedback_delivered"')==old_deliveries==1


def test_unknown_observer_request_is_not_replayed_or_treated_as_free(tmp_path):
    from agentharness.control import RunPaused
    def event(e):
        if e['type']=='observer_started':raise RunPaused()
    p=SlowProvider(primary_replies());q=SlowProvider(observer_replies());r=setup(tmp_path,p,q,on_event=event)
    first=asyncio.run(r.run());assert first['state']=='PAUSED' and not q.requests
    cp=load_checkpoint(tmp_path/'run');charged=cp['output_charged']
    assert cp['observer_state']['inflight'] and charged>=1024
    p2=SlowProvider([final('Continue without observer retry')]);q2=SlowProvider([])
    second=asyncio.run(Runtime.from_checkpoint(p2,tmp_path/'run',observer_provider=q2).run())
    assert second['state']=='COMPLETED' and not q2.requests
    assert second['model_calls']==3 and second['observer']['requests']==1
    saved=load_checkpoint(tmp_path/'run')
    assert saved['output_charged']==charged+30
    assert any(u.get('role')=='observer' and u.get('error')=='interrupted_request_unknown_usage' for u in saved['usage'])


def test_durable_observer_receipt_is_consumed_without_repeating_first_request(tmp_path):
    from agentharness.control import RunPaused
    def event(e):
        if e['type']=='model_response' and e['call']==3:raise RunPaused()
    p=SlowProvider(primary_replies());q=SlowProvider(observer_replies(),.001)
    limits=Limits(max_model_calls=18,max_steps=18,max_seconds=120,total_output_tokens=18000)
    r=setup(tmp_path,p,q,on_event=event,limits=limits)
    first=asyncio.run(r.run());assert first['state']=='PAUSED' and len(q.requests)==1
    assert (tmp_path/'run/observer/checks/1-0.json').is_file()
    p2=SlowProvider([primary_replies()[1],primary_replies()[2],primary_replies()[3],primary_replies()[4]])
    q2=SlowProvider([judgement()],.001)
    second=asyncio.run(Runtime.from_checkpoint(p2,tmp_path/'run',observer_provider=q2).run())
    assert second['state']=='COMPLETED' and len(q2.requests)==1
    assert q2.specs==[[]] and second['observer']['feedback'][0]['status']=='responded'


def test_cannot_replace_outcome_contract_on_resume(tmp_path):
    from agentharness.control import RunPaused
    def event(e):
        if e['type']=='observer_feedback_delivered':raise RunPaused()
    r=setup(tmp_path,on_event=event);assert asyncio.run(r.run())['state']=='PAUSED'
    with pytest.raises(ValueError):Runtime.from_checkpoint(SlowProvider([]),tmp_path/'run',
        observer={**CONTRACT,'goal':'Replace the goal'},observer_provider=SlowProvider([]))


def test_event_triggers_are_deterministic_and_not_a_semantic_verdict():
    from types import SimpleNamespace
    o=ProcessObserver(SimpleNamespace(),CONTRACT,None)
    for i in range(3):o.observe('list_directory','{}',{'ok':True,'data':{'files':[str(i)]}})
    assert o.state['trigger'] is None
    o.observe('list_directory','{}',{'ok':True,'data':{'files':['3']}})
    assert o.state['trigger']=='new_observations'
    o.state['trigger']=None
    for _ in range(2):o.observe('search_text','{}',{'ok':False,'error':{'code':'invalid_arguments'}})
    assert o.state['trigger']=='repeated_failure'
    before=o.state['count'];o.observe('process_status','{}',{'ok':True,'data':{}})
    assert o.state['count']==before


def test_feedback_is_deduplicated_against_identical_evidence_not_call_id(tmp_path):
    r=setup(tmp_path);o=r.observer
    snap={'revision':0,'event_seq':1,'evidence':[{'id':'E1','result_sha256':'same','tool':'read_file','ok':True,'arguments':{}}]}
    flight={'check':1,'seen':['E1'],'snapshot':snap}
    assert len(o.findings(judgement().message,flight))==1
    snap['evidence'][0]['id']='E2'
    assert o.findings(judgement('E2').message,{**flight,'seen':['E2']})==[]


def test_role_has_only_snapshot_evidence_not_history_or_arbitrary_tools(tmp_path):
    p=SlowProvider(primary_replies());q=SlowProvider(observer_replies(),.001)
    r=setup(tmp_path,p,q,history=[{'role':'user','content':'OLD_PRIVATE_HISTORY'}])
    summary=asyncio.run(r.run());assert summary['state']=='COMPLETED'
    assert 'OLD_PRIVATE_HISTORY' not in json.dumps(q.requests)
    assert 'workspace/' not in json.dumps(q.specs)
    assert len(q.specs[0])==1 and q.specs[1]==[]


def test_final_unanswered_feedback_is_visible_not_a_veto(tmp_path):
    p=SlowProvider(primary_replies()[:3]+[final('Finish without responding')]);r=setup(tmp_path,p)
    summary=asyncio.run(r.run())
    assert summary['state']=='COMPLETED' and summary['observer']['feedback'][0]['status']=='delivered'
    assert not summary['observer']['feedback'][0].get('response')


def prepared_snapshot(tmp_path):
    r=setup(tmp_path,SlowProvider([primary_replies()[0],final('Done')]),SlowProvider([],20))
    assert asyncio.run(r.run())['state']=='COMPLETED'
    return r,r.observer.snapshot()


def test_referenced_content_change_or_deletion_invalidates_snapshot(tmp_path):
    r,snap=prepared_snapshot(tmp_path);path=tmp_path/'run/artifacts/report.md'
    assert r.observer.current(snap,['E1'])
    path.write_text('Changed underlying evidence',encoding='utf8')
    assert not r.observer.current(snap,['E1'])
    path.unlink()
    assert not r.observer.current(snap,['E1'])


def test_unreferenced_evidence_does_not_veto_still_current_finding(tmp_path):
    r,snap=prepared_snapshot(tmp_path)
    snap['evidence'].append({'id':'E2','tool':'list_directory','ok':True,'result_sha256':'old'})
    path=tmp_path/'run/artifacts/unrelated.md';path.write_text('unrelated',encoding='utf8')
    r.observer.observe('write_file',json.dumps({'path':'outputs/unrelated.md'}),{'ok':True,'data':{}})
    assert r.observer.current(snap,['E1'])
    assert not r.observer.current(snap,['E2'])  # directory receipt has insufficient dependencies


def test_changed_plan_and_unscoped_execution_are_conservatively_stale(tmp_path):
    r,snap=prepared_snapshot(tmp_path)
    r.observer.observe('run_command','{}',{'ok':False,'error':{'code':'command_failed'}})
    assert not r.observer.current(snap,['E1'])
    fresh=r.observer.snapshot()
    r.agent_controls.execute('update_plan',{'steps':[{'step':'New plan','status':'in_progress'}]},'new-plan')
    assert not r.observer.current(fresh,['E1'])


def test_different_normal_repair_attempts_do_not_trigger_failure_observer():
    from types import SimpleNamespace
    o=ProcessObserver(SimpleNamespace(),CONTRACT,None)
    for i in range(4):o.observe('read_file',json.dumps({'path':str(i)}),{'ok':False,'error':{'code':'not_found'}})
    assert o.state['trigger'] is None


def test_pending_advice_checks_referenced_hash_at_delivery(tmp_path):
    r,snap=prepared_snapshot(tmp_path);o=r.observer
    o.state['checks']=o.MAX_CHECKS;o.provider=None
    o.state['feedback']=o.findings(judgement().message,{'check':1,'seen':['E1'],'snapshot':snap})
    assert len(o.state['feedback'])==1
    (tmp_path/'run/artifacts/report.md').write_text('new content',encoding='utf8')
    asyncio.run(o.boundary())
    assert o.state['feedback'][0]['status']=='expired'


def test_pending_advice_survives_unrelated_write_at_delivery(tmp_path):
    r,snap=prepared_snapshot(tmp_path);o=r.observer
    o.state['checks']=o.MAX_CHECKS;o.provider=None
    o.state['feedback']=o.findings(judgement().message,{'check':1,'seen':['E1'],'snapshot':snap})
    (tmp_path/'run/artifacts/unrelated.md').write_text('unrelated',encoding='utf8')
    o.observe('write_file',json.dumps({'path':'outputs/unrelated.md'}),{'ok':True,'data':{}})
    asyncio.run(o.boundary())
    assert o.state['feedback'][0]['status']=='delivered'
    assert 'freshness' not in json.loads(r.messages[-1]['content'].split('\n',1)[1])


@pytest.mark.parametrize('arguments',['[]','null','42','"text"'])
def test_observer_does_not_crash_on_invalid_non_object_tool_arguments(arguments):
    from types import SimpleNamespace
    o=ProcessObserver(SimpleNamespace(),CONTRACT,None)
    o.observe('read_file',arguments,{'ok':False,'error':{'code':'invalid_arguments'}})
    assert o.state['count']==1

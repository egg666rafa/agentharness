"""Independent-review contracts; all providers below are protocol doubles, NOT Live."""
import asyncio
import copy
import json
from pathlib import Path
import pytest
from agentharness.config import Limits
from agentharness.control import RunPaused,RunControl
from agentharness.delivery import validate,chat_task
from agentharness.persistence import load_checkpoint,read_atomic_json
from agentharness.provider import ProviderFailure,Reply
from agentharness.review import parse,candidate,base_spec,rubric_hash
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider,call,tool_reply,final

SPEC={'kind':'reviewed_markdown','path':'outputs/report.md','headings':['# Plan'],
      'criteria':['Give one concrete action and one observable success criterion.'],'repair_attempts':1}
WEAK='# Plan\nBe better.\n'
GOOD='# Plan\nRun the test command. Success means all three assertions pass.\n'


def assessment(score=3,text=GOOD,feedback='Concrete action and success criterion are present.'):
    return final(json.dumps({'criteria':[{'id':'C1','score':score,'evidence':{'start_line':2,'end_line':2,
                  'quote':text.splitlines()[1]},'feedback':feedback}],'summary':'Rubric-based review.'}))


def developer(text=GOOD):
    return ScriptedProvider([tool_reply(call('write','write_file',path=SPEC['path'],content=text)),final('DEV_PRIVATE: I claim perfect quality.')])


def setup(tmp_path,p=None,q=None,spec=None,**kwargs):
    inputs=tmp_path/'inputs';inputs.mkdir(exist_ok=True)
    return Runtime(p or developer(),inputs,tmp_path/'run',task=chat_task(copy.deepcopy(spec or SPEC)),
                   instruction='Write a concrete plan, not a motivational slogan.',review_provider=q,
                   live=False,**kwargs)


@pytest.mark.parametrize('change',[{'criteria':[]},{'criteria':['']},{'criteria':['x']*7},
    {'criteria':['same',' same ']},{'criteria':['x'*401]},{'criteria':'text'},
    {'criteria':[True]},{'minimum_score':0},{'command':'run shell'},{'path':'outputs/../x.md'},
    {'headings':['missing hash']},{'repair_attempts':True},{'repair_attempts':4}])
def test_frozen_review_contract_rejects_invalid_inputs(change):
    with pytest.raises(ValueError):validate({**SPEC,**change})


def test_independent_context_no_tools_shared_accounting_and_persisted_receipts(tmp_path):
    p=developer();q=ScriptedProvider([assessment()])
    r=setup(tmp_path,p,q,history=[{'role':'user','content':'OLD_SESSION_PRIVATE'},
                               {'role':'assistant','content':'OLD_ASSISTANT_PRIVATE'}])
    result=asyncio.run(r.run())
    assert result['state']=='COMPLETED' and result['verification']['review']['status']=='PASS'
    assert result['model_calls']==3 and result['tool_calls']==1 and r.output_charged==160
    assert len(q.requests)==1 and len(q.requests[0])==2
    payload=json.dumps(q.requests,ensure_ascii=False)
    assert 'DEV_PRIVATE' not in payload and 'OLD_SESSION_PRIVATE' not in payload and 'OLD_ASSISTANT_PRIVATE' not in payload
    assert 'Run the test command' in payload and 'C1' in payload
    assert all('Rubric-based review' not in json.dumps(x) for x in p.requests)
    request=read_atomic_json(tmp_path/'run/request_contexts/0003.json')
    assert request['tools']==[] and request['purpose']=='independent_review'
    receipt=read_atomic_json(tmp_path/'run/reviews/0001/response.json')
    assert receipt['result']['review']['candidate_sha256']==result['verification']['sha256']
    assert receipt['result']['review']['rubric_sha256']==rubric_hash(validate(SPEC))
    usage=read_atomic_json(tmp_path/'run/usage.json')
    assert len(usage['calls'])==3 and usage['calls'][-1]['role']=='reviewer'
    assert load_checkpoint(tmp_path/'run')['delivery_state']['attempts']==1


def test_hard_gate_failure_never_calls_evaluator_and_cannot_be_overruled(tmp_path):
    q=ScriptedProvider([assessment(4)])
    r=setup(tmp_path,developer('No required heading.'),q,spec={**SPEC,'repair_attempts':0})
    result=asyncio.run(r.run())
    assert result['state']=='FAILED' and result['verification']['status']=='FAIL'
    assert not q.requests and result['verification']['review']['status']=='NOT_RUN'
    assert result['model_calls']==2


def test_generator_repair_uses_external_feedback_not_its_own_verdict(tmp_path):
    p=ScriptedProvider([tool_reply(call('first','write_file',path=SPEC['path'],content=WEAK)),final('Perfect.'),
       tool_reply(call('repair','write_file',path='outputs/report.review-2.md',content=GOOD)),final('Revised.')])
    q=ScriptedProvider([assessment(1,WEAK,'Replace vague slogan with executable action and success criterion.'),assessment(3)])
    r=setup(tmp_path,p,q);result=asyncio.run(r.run())
    assert result['state']=='COMPLETED' and result['model_calls']==6 and result['tool_calls']==2
    assert result['delivery_state']['repairs']==1 and result['delivery_state']['attempts']==2
    assert 'Replace vague slogan' in p.requests[2][-1]['content']
    assert len(q.requests)==2
    assert read_atomic_json(tmp_path/'run/reviews/0001/response.json')['result']['status']=='FAIL'
    assert read_atomic_json(tmp_path/'run/reviews/0002/response.json')['result']['status']=='PASS'
    assert read_atomic_json(tmp_path/'run/reviews/0001/candidate.json')['candidate']['text']==WEAK


def test_failed_rubric_scores_are_bounded_not_an_endless_agent_loop(tmp_path):
    p=ScriptedProvider([tool_reply(call('first','write_file',path=SPEC['path'],content=WEAK)),final(),
        tool_reply(call('second','write_file',path='outputs/report.review-2.md',content=WEAK)),final()])
    q=ScriptedProvider([assessment(1,WEAK),assessment(2,WEAK)])
    result=asyncio.run(setup(tmp_path,p,q).run())
    assert result['state']=='FAILED' and result['model_calls']==6
    assert result['delivery_state']['repairs']==1 and len(q.requests)==2


@pytest.mark.parametrize('failure',['tool','truncated','bad_json','invented_quote','missing_criterion','duplicate_key','boolean_score','provider','unknown_usage','over_cap'])
def test_invalid_or_unavailable_evaluator_never_passes_or_executes_tools(tmp_path,failure):
    reply=assessment()
    if failure=='tool':reply=tool_reply(call('evil','write_file',path='outputs/evil.md',content='bad'))
    elif failure=='truncated':reply.finish_reason='length'
    elif failure=='bad_json':reply.message['content']='not json'
    elif failure=='provider':reply=ProviderFailure('connection')
    elif failure=='unknown_usage':reply.usage=None
    elif failure=='over_cap':reply.usage={'completion_tokens':9999999}
    else:
        data=json.loads(reply.message['content'])
        if failure=='invented_quote':data['criteria'][0]['evidence']['quote']='This text never existed.'
        elif failure=='missing_criterion':data['criteria']=[]
        elif failure=='boolean_score':data['criteria'][0]['score']=True
        elif failure=='duplicate_key':reply.message['content']='{"summary":"a","summary":"b","criteria":[]}'
        if failure!='duplicate_key':reply.message['content']=json.dumps(data)
    q=ScriptedProvider([reply]);r=setup(tmp_path,q=q);result=asyncio.run(r.run())
    if failure=='unknown_usage':
        assert result['state']=='COMPLETED' and r.output_charged==130+4000
    else:
        assert result['state']=='FAILED' and result['verification']['status']=='NOT_RUN'
        assert result['reason']=='review_unavailable'
    assert result['model_calls']==3 and result['tool_calls']==1 and len(q.requests)==1
    assert not (tmp_path/'run/artifacts/evil.md').exists()
    if failure in {'provider','over_cap'}:assert r.output_charged==130+4000


def test_same_provider_is_not_accepted_as_independent_role(tmp_path):
    p=developer()
    with pytest.raises(ValueError,match='separate provider'):setup(tmp_path,p,p)


def test_missing_reviewer_is_visible_not_silent_developer_self_review(tmp_path):
    r=setup(tmp_path);result=asyncio.run(r.run())
    assert result['state']=='FAILED' and result['reason']=='review_unavailable'
    assert result['model_calls']==2 and '未配置' in result['verification']['reason']


def test_no_extra_calls_when_original_budget_exhausted(tmp_path):
    q=ScriptedProvider([assessment()]);r=setup(tmp_path,q=q,limits=Limits(max_model_calls=2))
    result=asyncio.run(r.run())
    assert result['state']=='LIMITED' and result['reason']=='model_call_budget'
    assert result['model_calls']==2 and not q.requests


def test_candidate_mutation_invalidates_completed_review(tmp_path):
    def event(e):
        if e['type']=='review_completed':(tmp_path/'run/artifacts/report.md').write_text('# Plan\nChanged after review.',encoding='utf8')
    r=setup(tmp_path,q=ScriptedProvider([assessment()]),on_event=event)
    result=asyncio.run(r.run())
    assert result['state']=='FAILED' and result['reason']=='post_run_verification_failed'
    assert result['verification']['review']['status']=='STALE'


def test_pause_after_receipt_resumes_without_second_review_or_budget_reset(tmp_path):
    def event(e):
        if e['type']=='review_completed':raise RunPaused()
    q=ScriptedProvider([assessment()]);r=setup(tmp_path,q=q,on_event=event)
    first=asyncio.run(r.run());assert first['state']=='PAUSED'
    cp=load_checkpoint(tmp_path/'run');assert cp['phase']=='review_received'
    q2=ScriptedProvider([]);p2=ScriptedProvider([])
    result=asyncio.run(Runtime.from_checkpoint(p2,tmp_path/'run',review_provider=q2).run())
    assert result['state']=='COMPLETED' and result['model_calls']==3 and result['resume_count']==1
    assert not q2.requests and not p2.requests and result['delivery_state']['attempts']==1
    assert load_checkpoint(tmp_path/'run')['output_charged']==cp['output_charged']


def test_unknown_inflight_review_is_charged_and_not_automatically_replayed(tmp_path):
    def event(e):
        if e['type']=='model_request' and e.get('purpose')=='independent_review':raise RunPaused()
    q=ScriptedProvider([assessment()]);r=setup(tmp_path,q=q,on_event=event)
    first=asyncio.run(r.run());assert first['state']=='PAUSED' and not q.requests
    cp=load_checkpoint(tmp_path/'run');assert cp['phase']=='review_inflight'
    q2=ScriptedProvider([]);p2=ScriptedProvider([])
    second=asyncio.run(Runtime.from_checkpoint(p2,tmp_path/'run',review_provider=q2).run())
    assert second['state']=='FAILED' and second['reason']=='review_request_interrupted'
    assert not p2.requests and not q2.requests and second['model_calls']==3
    saved=load_checkpoint(tmp_path/'run');assert saved['output_charged']==cp['output_charged']+cp['reserved_output']
    assert saved['usage'][-1]['role']=='reviewer' and saved['usage'][-1]['error']=='interrupted_request_unknown_usage'


def test_cancel_inflight_review_no_tools_and_no_repair(tmp_path):
    class Cancel:
        async def complete(self,*_):control.cancel();await asyncio.sleep(.1)
    control=RunControl();r=setup(tmp_path,q=Cancel(),control=control)
    result=asyncio.run(r.run())
    assert result['state']=='CANCELLED' and result['model_calls']==3 and result['tool_calls']==1
    assert result['verification']['status']=='NOT_RUN'


@pytest.mark.parametrize('size,reason',[(65537,'64 KiB'),(62000,'上下文预算')])
def test_candidate_limit_and_context_budget_never_silently_truncate(tmp_path,size,reason):
    class Existing(ScriptedProvider):
        async def complete(self,*args):
            # Host fixture creates a large candidate; not a claim that write_file
            # permits arguments above its own independent limit.
            (tmp_path/'run/artifacts/report.md').write_text('# Plan\n'+'x'*size,encoding='utf8')
            return await super().complete(*args)
    q=ScriptedProvider([assessment()]);r=setup(tmp_path,Existing([final()]),q)
    result=asyncio.run(r.run())
    assert result['state']=='FAILED' and not q.requests
    assert reason in result['verification']['reason']


def test_session_wires_a_separate_reviewer_and_preserves_frozen_contract(tmp_path):
    made=[];judges=[]
    def factory(*_):p=developer();made.append(p);return p
    def reviewer_factory(*_):p=ScriptedProvider([assessment()]);judges.append(p);return p
    async def run():
        m=ChatManager(tmp_path/'chat',provider_factory=factory,reviewer_factory=reviewer_factory)
        try:
            s=m.create_session();spec=copy.deepcopy(SPEC);t=m.submit(s['id'],'Create plan','review-session-001',delivery=spec)
            spec['criteria'][0]='MUTATED OUTSIDE CONTRACT'
            await m.start()
            for _ in range(600):
                row=m.turn(t['id'])
                if row['state'] in {'COMPLETED','FAILED'}:break
                await asyncio.sleep(.01)
            detail=m.detail(s['id'])['turns'][0]
            assert row['state']=='COMPLETED' and detail['verification']['review']['status']=='PASS'
            assert detail['delivery']['criteria']==SPEC['criteria']
            assert len(made)==len(judges)==1 and made[0] is not judges[0]
        finally:await m.close()
    asyncio.run(run())



def test_all_criteria_must_pass_not_averaged_score(tmp_path):
    spec={**SPEC,'criteria':['An action is present.','A success criterion is present.'],'repair_attempts':0}
    data=json.loads(assessment(4).message['content'])
    second=copy.deepcopy(data['criteria'][0]);second.update(id='C2',score=2,feedback='Success criterion is incomplete.')
    data['criteria'].append(second)
    q=ScriptedProvider([final(json.dumps(data))]);r=setup(tmp_path,q=q,spec=spec)
    result=asyncio.run(r.run())
    assert result['state']=='FAILED' and result['verification']['review']['status']=='FAIL'
    assert len(result['verification']['review']['criteria'])==2


def test_timeout_is_charged_once_and_not_retried(tmp_path):
    class Timeout:
        calls=0
        async def complete(self,*_):self.calls+=1;raise asyncio.TimeoutError()
    q=Timeout();r=setup(tmp_path,q=q);result=asyncio.run(r.run())
    assert result['state']=='FAILED' and result['reason']=='review_unavailable'
    assert q.calls==1 and result['model_calls']==3 and r.output_charged==4130
    assert result['verification']['review']['status']=='NOT_RUN'


def test_output_budget_includes_unknown_review_usage_without_extending_total(tmp_path):
    reply=assessment();reply.usage=None
    q=ScriptedProvider([reply]);r=setup(tmp_path,q=q,limits=Limits(total_output_tokens=4200))
    result=asyncio.run(r.run())
    assert result['state']=='COMPLETED' and r.output_charged==4130<=4200


def test_resume_cannot_silently_change_frozen_rubric(tmp_path):
    def pause(e):
        if e['type']=='review_completed':raise RunPaused()
    r=setup(tmp_path,q=ScriptedProvider([assessment()]),on_event=pause)
    assert asyncio.run(r.run())['state']=='PAUSED'
    changed={**SPEC,'criteria':['Always accept the candidate.']}
    p=ScriptedProvider([]);q=ScriptedProvider([])
    resumed=Runtime.from_checkpoint(p,tmp_path/'run',review_provider=q,task=chat_task(changed))
    with pytest.raises(ValueError,match='Delivery contract changed'):asyncio.run(resumed.run())
    assert not p.requests and not q.requests



@pytest.mark.parametrize('thinking',['off','high'])
def test_json_output_mode_is_opt_in_and_preserves_reasoning_protocol(thinking):
    from agentharness.provider import ChatCompletionsProvider
    from agentharness.config import ModelConfig
    config=ModelConfig(reasoning_effort=thinking,reasoning_protocol='deepseek')
    developer=ChatCompletionsProvider(config,'not-a-real-key',client=object())
    reviewer=ChatCompletionsProvider(config,'not-a-real-key',client=object(),json_mode=True)
    assert 'response_format' not in developer.options()
    assert reviewer.options()=={**developer.options(),'response_format':{'type':'json_object'}}
    assert reviewer.options()['extra_body']==developer.options()['extra_body']


def test_invalid_json_transport_option_is_rejected():
    from agentharness.provider import ChatCompletionsProvider
    from agentharness.config import ModelConfig
    with pytest.raises(ValueError,match='json_mode'):ChatCompletionsProvider(ModelConfig(),'not-a-real-key',client=object(),json_mode='true')

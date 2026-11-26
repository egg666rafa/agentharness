"""C3 batch feedback contracts: deterministic tools/protocol doubles, no LLM calls."""
import asyncio
import copy
import json

import pytest

from agentharness.config import Limits
from agentharness.context import CONTEXT_SPEC, ConversationContext, ContextSettings, estimate
from agentharness.control import RunPaused
from agentharness.runtime import Runtime
from agentharness.task_contract import TaskProgress
from agentharness.tasks import get_task
from conftest import ScriptedProvider, call, final, tool_reply


SOFT_EVENTS={'repeat_tool_reminder','task_progress'}


def events(run):
    return [json.loads(line) for line in (run/'events.jsonl').read_text('utf-8').splitlines()]


def checkpoint(run):
    return json.loads((run/'checkpoint.json').read_text('utf-8'))


def reads(count, path='workspace'):
    return [call('read'+str(i),'list_directory',path=path) for i in range(count)]


def runtime(tmp_path, replies, *, progress=False, **kwargs):
    inputs=tmp_path/'inputs';inputs.mkdir(exist_ok=True)
    (inputs/'source.md').write_text('actual evidence',encoding='utf-8')
    provider=ScriptedProvider(replies)
    kwargs.setdefault('instruction','Read the authorized workspace and report evidence.')
    rt=Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,
               repeat_tool_reminder=True,workspace=inputs,**kwargs)
    # Exercise the same feedback wiring without inventing a learning assessment.
    # Real learning-v2 acceptance/resume remains in test_learning_mechanisms.py.
    if progress:rt.task_progress=TaskProgress()
    return rt,provider


@pytest.mark.parametrize('count',[5,9,13])
def test_one_progress_note_outranks_repeats_for_the_same_batch(tmp_path,count):
    rt,p=runtime(tmp_path,[tool_reply(*reads(count)),final()],progress=True)
    result=asyncio.run(rt.run())
    soft=[e for e in events(rt.run_dir) if e['type'] in SOFT_EVENTS]
    assert [e['type'] for e in soft]==['task_progress']
    assert soft[0]['count']==count-1
    assert result['tool_calls']==count and result['model_calls']==2
    assert checkpoint(rt.run_dir)['task_progress']['stalled']==count-1
    assert checkpoint(rt.run_dir)['repeat_guard']['count']==count
    assert '[任务进展提醒]' in str(p.requests[-1])
    assert '[宿主重复调用提醒]' not in str(p.requests[-1])
    ordered=events(rt.run_dir)
    assert ordered.index(soft[0])>max(i for i,e in enumerate(ordered) if e['type']=='tool_result')


def test_repeat_batch_keeps_latest_note_without_creating_a_new_user_span(tmp_path):
    rt,p=runtime(tmp_path,[tool_reply(*reads(8)),final()],instruction='CURRENT GOAL: read actual evidence')
    result=asyncio.run(rt.run())
    soft=[e for e in events(rt.run_dir) if e['type'] in SOFT_EVENTS]
    assert len(soft)==1 and soft[0]['count']==8
    sent=p.requests[-1]
    assert sum(m['role']=='user' for m in sent)==sum(m['role']=='user' for m in rt.messages)
    assert any('CURRENT GOAL' in m.get('content','') and '[宿主重复调用提醒]' in m.get('content','')
               for m in sent if m['role']=='user')
    assert '[宿主重复调用提醒]' not in str(rt.messages)
    assert result['tool_calls']==8 and result['model_calls']==2
    assert estimate(sent,rt.request_specs)==rt._assembly_stats['after']


def test_new_evidence_invalidates_queued_soft_advice(tmp_path):
    rt,p=runtime(tmp_path,[tool_reply(*reads(5),call('fresh','read_file',path='workspace/source.md',start_line=1,max_lines=1)),final()],progress=True)
    asyncio.run(rt.run())
    assert not [e for e in events(rt.run_dir) if e['type'] in SOFT_EVENTS]
    assert checkpoint(rt.run_dir)['task_progress']['stalled']==0
    assert '[任务进展提醒]' not in str(p.requests[-1])
    assert '[宿主重复调用提醒]' not in str(p.requests[-1])


@pytest.mark.parametrize('ending',['repair_stop','repairable','waiting','budget'])
def test_error_stop_or_wait_suppresses_entire_batch_advice(tmp_path,ending):
    tools=reads(5)
    extra={}
    if ending in {'repair_stop','repairable'}:
        tools += [call('missing'+str(i),'read_file',path='workspace/missing.md',start_line=1,max_lines=1)
                  for i in range(3 if ending=='repair_stop' else 1)]
    elif ending=='waiting':tools += [call('question','ask_user',question='Choose a source?',choices=[])]
    else:
        tools += [call('over-budget','list_directory',path='workspace')]
        extra['limits']=Limits(max_tool_calls=5)
    rt,p=runtime(tmp_path,[tool_reply(*tools),final()],progress=True,**extra)
    result=asyncio.run(rt.run())
    assert not [e for e in events(rt.run_dir) if e['type'] in SOFT_EVENTS]
    cp=checkpoint(rt.run_dir)
    assert cp['repeat_guard']['note'] is None and cp['task_progress_notes']==[]
    assert not any('[任务进展提醒]' in str(m.get('content')) for m in rt.messages)
    if ending=='repair_stop':
        assert result['reason']=='repeated_tool_errors' and result['model_calls']==2
        assert cp['repair_guard']['failures']==3
        failed=json.loads([m for m in rt.messages if m['role']=='tool'][-1]['content'])
        assert failed['error']['repair_state']['decision']=='stop'
        assert '不再尝试修复' in failed['error']['recovery_hint']
    elif ending=='repairable':
        assert result['state']=='COMPLETED' and cp['repair_guard']['failures']==1
        assert '[宿主重复调用提醒]' not in str(p.requests[-1])
    elif ending=='waiting':assert result['state']=='WAITING_USER' and result['model_calls']==1
    else:assert result['reason']=='tool_call_budget' and result['tool_calls']==5


@pytest.mark.parametrize('legacy',[False,True])
def test_repeat_queue_survives_partial_batch_resume_without_replay(tmp_path,legacy):
    def pause(e):
        if e['type']=='tool_result' and e['call_id']=='read2':raise RunPaused()
    rt,_=runtime(tmp_path,[tool_reply(*reads(5))],on_event=pause)
    first=asyncio.run(rt.run());before=checkpoint(rt.run_dir)
    assert first['state']=='PAUSED' and before['pending_index']==3
    assert before['batch_feedback']['repeat']['count']==3
    if legacy:
        before.pop('batch_feedback')
        (rt.run_dir/'checkpoint.json').write_text(json.dumps(before,ensure_ascii=False),encoding='utf-8')
    p=ScriptedProvider([final()])
    resumed=Runtime.from_checkpoint(p,rt.run_dir)
    result=asyncio.run(resumed.run())
    assert result['tool_calls']==5 and result['model_calls']==2
    assert result['resume_count']==1 and checkpoint(rt.run_dir)['output_charged']>=before['output_charged']
    es=events(rt.run_dir)
    assert sum(e['type']=='tool_started' for e in es)==5
    assert [e['count'] for e in es if e['type']=='repeat_tool_reminder']==[5]
    assert '[宿主重复调用提醒]' in str(p.requests[0])


def test_legacy_partial_batch_preserves_error_precedence(tmp_path):
    def pause(e):
        if e['type']=='tool_result' and e['call_id']=='missing':raise RunPaused()
    rt,_=runtime(tmp_path,[tool_reply(call('missing','read_file',path='workspace/missing',start_line=1,max_lines=1),*reads(5))],on_event=pause)
    assert asyncio.run(rt.run())['state']=='PAUSED'
    cp=checkpoint(rt.run_dir);cp.pop('batch_feedback')
    (rt.run_dir/'checkpoint.json').write_text(json.dumps(cp,ensure_ascii=False),encoding='utf-8')
    resumed=Runtime.from_checkpoint(ScriptedProvider([final()]),rt.run_dir)
    assert asyncio.run(resumed.run())['tool_calls']==6
    assert not [e for e in events(rt.run_dir) if e['type'] in SOFT_EVENTS]
    assert checkpoint(rt.run_dir)['repair_guard']['failures']==1


def test_pause_on_feedback_notification_does_not_duplicate_persisted_note(tmp_path):
    def pause(e):
        if e['type']=='task_progress':raise RunPaused()
    rt,_=runtime(tmp_path,[tool_reply(*reads(5))],progress=True,on_event=pause)
    assert asyncio.run(rt.run())['state']=='PAUSED'
    p=ScriptedProvider([final()]);resumed=Runtime.from_checkpoint(p,rt.run_dir)
    resumed.task_progress=TaskProgress()
    asyncio.run(resumed.run())
    assert sum('[任务进展提醒]' in str(m.get('content')) for m in resumed.messages)==1
    assert sum(e['type']=='task_progress' for e in events(rt.run_dir))==1


@pytest.mark.parametrize('prefix',['[任务进展提醒]','[宿主重复调用提醒]'])
def test_low_budget_keeps_current_goal_with_legacy_host_notes(tmp_path,prefix):
    history=[{'role':'system','content':'PERMISSIONS: read only'}, {'role':'user','content':'first task'}]
    for i in range(10):
        history += [{'role':'assistant','content':'old evidence '+str(i)+'x'*400},
                    {'role':'user','content':'old request '+str(i)}]
    goal='CURRENT GOAL: compare source hashes; ACCEPTANCE: actual evidence only'
    history += [{'role':'user','content':goal},{'role':'assistant','content':'recent evidence'},
                {'role':'user','content':prefix+' advisory only'}]
    original=copy.deepcopy(history)
    context=ConversationContext(tmp_path,ContextSettings(trigger_tokens=100,keep_recent_tokens=100))
    messages,stats=context.assemble(history,[CONTEXT_SPEC],2100)
    assert stats['after']<=2100 and stats['compacted']
    assert goal in str(messages) and prefix in str(messages)
    assert messages[0]==history[0] and history==original
    assert context._user_spans(history)[-1][0]['content']==goal
    for ref in stats['conversation_archives']:
        group=json.loads((context.root/(ref+'.txt')).read_text('utf-8'))
        assert all(m['content']!=goal for m in group)


@pytest.mark.parametrize('limit',['max_tool_calls','max_model_calls','max_steps','cancel'])
def test_budget_or_cancel_at_last_receipt_does_not_emit_continue_advice(tmp_path,limit):
    extra={}
    if limit!='cancel':extra['limits']=Limits(**{limit:5 if limit=='max_tool_calls' else 1})
    rt,_=runtime(tmp_path,[tool_reply(*reads(5)),final()],progress=True,**extra)
    if limit=='cancel':
        def cancel(e):
            if e['type']=='tool_result' and e['call_id']=='read4':rt.control.cancel()
        rt.on_event=cancel
    result=asyncio.run(rt.run())
    assert result['tool_calls']==5
    assert not [e for e in events(rt.run_dir) if e['type'] in SOFT_EVENTS]
    assert checkpoint(rt.run_dir)['repeat_guard']['note'] is None
    assert not any('[任务进展提醒]' in str(m.get('content')) for m in rt.messages)
    if limit=='cancel':assert result['state']=='CANCELLED'
    elif limit=='max_tool_calls':
        # Original behavior still permits a final text reply, not another tool.
        assert result['state']=='COMPLETED' and result['model_calls']==2
    else:assert result['state']=='LIMITED'


def test_error_precedence_does_not_disable_the_next_successful_batch(tmp_path):
    rt,p=runtime(tmp_path,[tool_reply(call('missing','read_file',path='workspace/missing',start_line=1,max_lines=1),*reads(3)),
                           tool_reply(call('read3','list_directory',path='workspace'),call('read4','list_directory',path='workspace')),final()])
    assert asyncio.run(rt.run())['state']=='COMPLETED'
    assert '[宿主重复调用提醒]' not in str(p.requests[1])
    assert '[宿主重复调用提醒]' in str(p.requests[2])
    assert [e['count'] for e in events(rt.run_dir) if e['type']=='repeat_tool_reminder']==[5]
    assert checkpoint(rt.run_dir)['repair_guard']['failures']==1


def test_no_tool_research_synthesis_does_not_reinject_old_repeat_advice(tmp_path):
    rt,_=runtime(tmp_path,[tool_reply(*reads(3)),final()])
    asyncio.run(rt.run())
    assert rt.repeat_guard.state['note']
    rt.messages += [tool_reply(call('search','web_search',query='fixture')).message,
                    {'role':'tool','tool_call_id':'search','content':'{"ok":true,"data":{}}'}]
    rt.calls=rt.limits.max_model_calls-1
    assert rt.assemble_request() is None
    assert rt.request_specs==[] and rt.research_synthesis
    assert '[宿主重复调用提醒]' not in str(rt.context_messages)

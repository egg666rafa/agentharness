"""Universal request-context projection; doubles are not model quality evidence."""
import asyncio
import copy
from dataclasses import replace
import hashlib
import json

import pytest
from agentharness.context import ContextManager,ConversationContext,ContextSettings,CONTEXT_SPEC,estimate
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.config import Limits
from agentharness.control import RunPaused
from conftest import call,tool_reply,final,ScriptedProvider


def history(name='write_file',field='content',text=None,ok=True):
    text=text or ('PREFIX-KEEP-041\n'+'exact material '*2000+'\nSUFFIX-KEEP-092')
    args={'path':'outputs/result.md',field:text}
    if name=='edit_file':args.update(source_path='work/a.txt',output_path='work/a.txt',old_text='old',expected_sha256='a'*64)
    return [{'role':'system','content':'s'}, {'role':'user','content':'Keep the constraint KEEP-041.'},
            {'role':'assistant','content':None,'tool_calls':[call('write',name,**args)]},
            {'role':'tool','tool_call_id':'write','content':json.dumps({'ok':ok,'data':{'path':'outputs/result.md','sha256':'a'*64,'bytes':len(text.encode())}})}]


def make_context(tmp_path,kind=ContextManager,**kw):
    return kind(tmp_path,ContextSettings(trigger_tokens=1500,**kw))


@pytest.mark.parametrize('kind',[ContextManager,ConversationContext])
@pytest.mark.parametrize('name,field',[('write_file','content'),('edit_file','new_text'),('apply_patch','patch')])
def test_successful_inputs_offload_losslessly_without_mutating_calls(tmp_path,kind,name,field):
    h=history(name,field);original=copy.deepcopy(h);c=make_context(tmp_path,kind)
    projected,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    assert h==original and stats['after']<3500
    assert len(stats['offloaded_tool_inputs'])==1
    item=stats['offloaded_tool_inputs'][0]
    text=json.loads(h[2]['tool_calls'][0]['function']['arguments'])[field]
    assert item['field']==field and item['chars']==len(text)
    assert (c.root/(item['ref']+'.txt')).read_text(encoding='utf-8')==text
    assert item['ref']=='ctx-'+hashlib.sha256(text.encode()).hexdigest()
    args=json.loads(projected[2]['tool_calls'][0]['function']['arguments'])
    assert 'placeholder was NOT executed' in args[field] and item['ref'] in args[field]
    assert projected[-1]==h[-1] and projected[1]==h[1]
    assert projected[2]['tool_calls'][0]['id']=='write'
    rebuilt='';offset=0
    while offset is not None:
        page=c.read(json.dumps({'ref':item['ref'],'offset':offset,'max_chars':4000}))
        assert page['ok'];rebuilt+=page['data']['text'];offset=page['data']['next_offset']
    assert rebuilt==text


@pytest.mark.parametrize('case',['disabled','no_read_tool','below_trigger','failed','pending','incomplete_batch','duplicate_id','bad_json','reasoning_suffix','unlisted_tool'])
def test_ineligible_inputs_are_not_rewritten(tmp_path,case):
    h=history();specs=[CONTEXT_SPEC];settings=ContextSettings(trigger_tokens=1500)
    if case=='disabled':settings=replace(settings,offload_tool_inputs=False)
    if case=='no_read_tool':specs=[]
    if case=='below_trigger':settings=replace(settings,trigger_tokens=999999)
    if case=='failed':h[-1]['content']='{"ok":false,"error":{"code":"bad"}}'
    if case=='pending':h.pop()
    if case=='incomplete_batch':h[2]['tool_calls'].append(call('later','write_file',path='outputs/b.md',content='pending'))
    if case=='duplicate_id':h+=copy.deepcopy(h[2:])
    if case=='bad_json':h[2]['tool_calls'][0]['function']['arguments']='invalid json'
    if case=='reasoning_suffix':h.insert(2,{'role':'assistant','content':'thinking','reasoning_content':'preserve reasoning prefix'})
    if case=='unlisted_tool':h[2]['tool_calls'][0]['function']['name']='run_command'
    c=ContextManager(tmp_path,settings);projected,items=c.project_tool_inputs(h,specs,999999 if case=='below_trigger' else 3500,{})
    assert not items and projected==h and not c.refs


def test_full_multi_tool_batch_required_before_either_input_is_rewritten(tmp_path):
    h=history();second=call('second','write_file',path='outputs/b.md',content='b'*18000)
    h[2]['tool_calls'].append(second)
    h.append({'role':'tool','tool_call_id':'second','content':'{"ok":true,"data":{"path":"outputs/b.md"}}'})
    c=make_context(tmp_path);projected,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    assert {x['call_id'] for x in stats['offloaded_tool_inputs']}=={'write','second'}
    assert [m['tool_call_id'] for m in projected if m['role']=='tool']==['write','second']


def test_repeated_projection_is_stable_even_with_small_spill_threshold(tmp_path):
    h=history();c=make_context(tmp_path,spill_chars=100)
    p1,s1=c.assemble(h,[CONTEXT_SPEC],3500)
    refs=copy.deepcopy(c.refs)
    p2,s2=c.assemble(p1,[CONTEXT_SPEC],3500)
    assert p1==p2 and c.refs==refs and not s2['offloaded_tool_inputs']
    p3,s3=c.assemble(h,[CONTEXT_SPEC],3500)
    assert p1==p3 and c.refs==refs


def test_archive_corruption_is_not_silently_accepted(tmp_path):
    h=history();c=make_context(tmp_path);_,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    ref=stats['offloaded_tool_inputs'][0]['ref'];(c.root/(ref+'.txt')).write_text('corrupt',encoding='utf-8')
    with pytest.raises(ValueError,match='changed'):c.assemble(h,[CONTEXT_SPEC],3500)
    assert c.read(json.dumps({'ref':ref,'offset':0,'max_chars':20}))['ok'] is False


@pytest.mark.parametrize('groups',[1,2,4])
def test_recent_window_yields_to_hard_cap_and_latest_request_survives(tmp_path,groups):
    h=[{'role':'system','content':'system'},{'role':'user','content':'original constraint KEEP-041'}]
    for i in range(groups):
        if i:h.append({'role':'user','content':'continue '+str(i)})
        h.append({'role':'assistant','content':'long explanation '*2000})
    h.append({'role':'user','content':'CURRENT: follow KEEP-041 and answer briefly'})
    original=copy.deepcopy(h);c=make_context(tmp_path,ConversationContext)
    projected,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    assert h==original and projected[0]==h[0] and projected[-1]==h[-1]
    assert h[1] in projected and stats['after']<=3500
    if 'conversation_archives' in stats:
        assert stats['recent_window_relaxed'] and stats['retained_user_spans']==1
        restored=[]
        for ref in stats['conversation_archives']:restored+=json.loads((c.root/(ref+'.txt')).read_text(encoding='utf-8'))
        assert restored==h[1:-1]
    else:
        # The existing base ledger can already fit the four-span case.
        assert stats['compacted'] and all(m in projected for m in h if m['role']=='user')


def test_fresh_readback_is_not_recursively_hidden(tmp_path):
    c=make_context(tmp_path,ConversationContext,spill_chars=100)
    text='EXACT_READBACK '*1000
    h=history();h+= [ {'role':'assistant','content':None,'tool_calls':[call('page','read_context',ref='ctx-'+'a'*64,offset=0,max_chars=4000)]},
                      {'role':'tool','tool_call_id':'page','content':json.dumps({'ok':True,'data':{'text':text}})} ]
    projected,stats=c.assemble(h,[CONTEXT_SPEC],30000)
    assert projected[-1]==h[-1]


def test_reasoning_and_latest_user_cannot_be_dropped_to_fake_fitting(tmp_path):
    h=history();h[2]['reasoning_content']='preserved reasoning '*2000
    c=make_context(tmp_path,ConversationContext);projected,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    assert h[2]['reasoning_content'] in json.dumps(projected) and stats['after']>3500
    assert not stats['offloaded_tool_inputs']


def test_runtime_pause_resume_never_dispatches_archived_placeholder(tmp_path):
    async def run():
        inputs=tmp_path/'inputs';inputs.mkdir();run_dir=tmp_path/'run'
        text='KEEP-041\n'+'large content '*2600
        limits=Limits(max_context_estimated_tokens=15000,max_output_tokens=1000,max_model_calls=5,max_tool_calls=5)
        settings=ContextSettings(trigger_tokens=8000,spill_chars=2000)
        def pause(e):
            if e['type']=='tool_result':raise RunPaused()
        first=ScriptedProvider([tool_reply(call('real-write','write_file',path='outputs/report.md',content=text))])
        result=await Runtime(first,inputs,run_dir,limits=limits,context_settings=settings,task=get_task('chat'),live=False,on_event=pause).run()
        assert result['state']=='PAUSED'
        artifact=run_dir/'artifacts/report.md';before=artifact.read_bytes();stamp=artifact.stat().st_mtime_ns
        second=ScriptedProvider([final('done')])
        result=await Runtime.from_checkpoint(second,run_dir).run()
        assert result['state']=='COMPLETED' and result['tool_calls']==1 and result['model_calls']==2
        assert artifact.read_bytes()==before and artifact.stat().st_mtime_ns==stamp
        sent=second.requests[0];args=json.loads(next(c['function']['arguments'] for m in sent for c in m.get('tool_calls',[]) if c['id']=='real-write'))
        assert 'Archived historical tool input' in args['content']
        cp=json.loads((run_dir/'checkpoint.json').read_text(encoding='utf-8'))
        original=json.loads(next(c['function']['arguments'] for m in cp['messages'] for c in m.get('tool_calls',[]) if c['id']=='real-write'))
        assert original['content']==text and cp['context_settings']['offload_tool_inputs'] is True
    asyncio.run(run())


def test_context_input_toggle_is_strict_and_frozen(tmp_path):
    with pytest.raises(ValueError,match='boolean'):ContextSettings(offload_tool_inputs=1)
    c=make_context(tmp_path,offload_tool_inputs=False)
    h=history();projected,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    assert stats['after']>3500 and not stats['offloaded_tool_inputs']
    assert c.public()['offload_tool_inputs'] is False


def test_existing_tool_result_notices_do_not_rearchive_themselves(tmp_path):
    c=make_context(tmp_path,spill_chars=100)
    h=history();h[-1]['content']=json.dumps({'ok':True,'data':{'text':'tool data '*1500}})
    first,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    refs=copy.deepcopy(c.refs);second,_=c.assemble(first,[CONTEXT_SPEC],3500)
    assert first==second and c.refs==refs


def test_model_preference_toggle_freezes_in_new_turn_not_global_mutation(tmp_path):
    from agentharness.sessions import ChatManager
    from agentharness.preferences import model_key,validate
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final('done')]))
    session=m.create_session();config=m.config('deepseek');key=model_key(config)
    doc=m.preferences.read();data=doc['data']
    data['models'][key]={'context_window':24000,'keep_recent_tokens':6000,'offload_tool_inputs':False}
    m.preferences.save(data,doc['revision'])
    turn=m.submit(session['id'],'test','context-toggle-freeze')
    frozen=json.loads(turn['preferences'])
    assert frozen['context_settings']['offload_tool_inputs'] is False
    doc=m.preferences.read();data=doc['data'];data['models'][key]['offload_tool_inputs']=True
    m.preferences.save(data,doc['revision'])
    assert json.loads(m.turn(turn['id'])['preferences'])['context_settings']['offload_tool_inputs'] is False
    data['models'][key]['offload_tool_inputs']='false'
    with pytest.raises(ValueError,match='布尔'):validate(data)
    m.cancel(turn['id']);m.store.close()


def test_cli_exposes_input_offload_switch_without_new_tool(capsys):
    from agentharness.cli import main
    with pytest.raises(SystemExit) as exc:main(['run','--help'])
    assert exc.value.code==0 and '--no-tool-input-offload' in capsys.readouterr().out


def test_long_chat_commits_only_reachable_archives_and_recovers_exact_history(tmp_path):
    import re
    from agentharness.context import ARCHIVE_ENTRY_BYTES

    earliest = {'role':'user','content':'Preserve the initial requirement.'}
    historical = [m for turn in range(60) for m in (
        earliest if turn == 0 else {'role':'user','content':f'Prior request {turn}'},
        {'role':'assistant','content':f'Completed reply {turn}: '+'竹'*6500})]
    original=copy.deepcopy(historical)
    inputs=tmp_path/'inputs'; inputs.mkdir()
    folder=tmp_path/'run'; provider=ScriptedProvider([final('new short answer')])
    runtime=Runtime(provider,inputs,folder,task=get_task('chat'),history=historical,
                    instruction='Only answer the new short request.',live=False)
    summary=asyncio.run(runtime.run())
    assert summary['state']=='COMPLETED' and summary['model_calls']==1
    sent=provider.requests[0]
    assert sent[-1]['content']=='Only answer the new short request.' and earliest in sent
    assert historical==original  # projection cannot change Runtime history
    archives={p.stem:p for p in (folder/'context').glob('*.txt')}
    assert archives and all(0<p.stat().st_size<=ARCHIVE_ENTRY_BYTES for p in archives.values())
    reached=set(); frontier=re.findall(r'ctx-[0-9a-f]{64}',json.dumps(sent,ensure_ascii=False))
    while frontier:
        ref=frontier.pop()
        if ref in reached:continue
        reached.add(ref)
        raw=archives[ref].read_bytes()
        assert hashlib.sha256(raw).hexdigest()==ref[4:]
        frontier.extend(re.findall(r'ctx-[0-9a-f]{64}',raw.decode('utf-8')))
    assert set(archives)==reached
    # For a generic history projection, less than 1 MiB per entry still yields
    # the exact original prefix; a chat-span projection uses the same chunker.
    root_notices=[json.loads(m['content']) for m in sent if m['role']=='user' and m['content'].startswith('{"kind":')]
    restored=[]
    for note in root_notices:
        if note.get('kind')=='older_conversation_archive':
            restored.extend(m for group in note.get('ref_groups',[[r] for r in note['refs']])
                            for m in json.loads(''.join(archives[r].read_text(encoding='utf8') for r in group)))
        elif note.get('kind')=='harness_progress_checkpoint':
            refs=note.get('full_older_history_refs') or [note['full_older_history_ref']]
            restored.extend(json.loads(''.join(archives[r].read_text(encoding='utf8') for r in refs)))
    prior_answers=[m for m in historical if m['role']=='assistant']
    assert [m for m in restored if m['role']=='assistant'] + [m for m in sent if m['role']=='assistant'] == prior_answers
    cp=json.loads((folder/'checkpoint.json').read_text(encoding='utf8'))
    assert cp['messages'][1:1+len(historical)]==original


def test_selected_archive_over_budget_stops_without_publishing_or_retry(tmp_path, monkeypatch):
    monkeypatch.setattr('agentharness.context.ARCHIVE_TOTAL_BYTES',100)
    inputs=tmp_path/'inputs'; inputs.mkdir()
    provider=ScriptedProvider([tool_reply(call('write','write_file',path='outputs/report.md',content='report '+('known '*5500)))])
    folder=tmp_path/'run'
    runtime=Runtime(provider,inputs,folder,task=get_task('chat'),instruction='write once',live=False,
                    context_settings=ContextSettings(trigger_tokens=1500))
    result=asyncio.run(runtime.run())
    assert (result['state'],result['reason'])==('LIMITED','context_archive_budget_exceeded')
    # One request ran to create the artifact; there is no second worker or
    # failure-diagnosis call when preparing its follow-up exceeds storage budget.
    assert len(provider.requests)==result['model_calls']==1
    assert result['failure_report']['source']=='host'
    assert (folder/'artifacts/report.md').is_file() and not list((folder/'context').glob('*.txt'))
    cp=json.loads((folder/'checkpoint.json').read_text(encoding='utf8'))
    assert cp['context_refs']=={}


def test_unfitting_projection_does_not_publish_archives(tmp_path):
    h=history()
    h.append({'role':'user','content':'unshortenable instruction '*3000})
    c=make_context(tmp_path,ConversationContext)
    _,stats=c.assemble(h,[CONTEXT_SPEC],3500)
    assert stats['after'] > 3500
    assert c.refs == {} and not list(c.root.glob('*.txt'))


@pytest.mark.parametrize('layout,last_check', [
    ('legacy','image_reserve'), ('append_only','image_reserve'), ('legacy','system_stage'),
    ('legacy','combined'), ('append_only','tail_stage'), ('legacy','diagnostic_reserve'),
])
def test_rejected_final_projection_does_not_publish_or_reserve(tmp_path, layout, last_check):
    from agentharness.policy_bundle import legacy_bundle, StageRule

    # A compact tool schema leaves more room; keep the combined case spanning the final budget boundary.
    reserve = {'image_reserve':30000, 'combined':5000}.get(last_check,0)

    class Provider(ScriptedProvider):
        def image_tokens(self, messages):
            return reserve

    inputs=tmp_path/'inputs'; inputs.mkdir()
    folder=tmp_path/'run'; provider=Provider([])
    events=[]
    history=[m for i in range(12) for m in (
        {'role':'user','content':f'old question {i}'},
        {'role':'assistant','content':f'answer {i}: '+('old material '*800)})]
    stage = last_check not in {'image_reserve'}
    # In the combined case, the system prompt and image reserve each fit
    # separately; only the sum exceeds the same context budget.
    rule=StageRule(name='delivery',start_fraction=0.01,reserve_calls=1,
                   placement='tail' if last_check=='tail_stage' else 'system',
                   prompt='stage {remaining}: '+('extra material '*(700 if last_check=='combined' else 4100)))
    bundle=replace(legacy_bundle({}),request_layout=layout,stage_rules=(rule,) if stage else ())
    runtime=Runtime(provider,inputs,folder,task=get_task('chat'),history=history,
                    instruction='Only answer this new request.',live=False,
                    policy_bundle=bundle,on_event=events.append)
    if stage:
        # Set the worker counters to the stage boundary in this isolated fixture.
        runtime.calls=runtime.steps=(runtime.limits.max_model_calls-1 if last_check=='diagnostic_reserve' else 1)
    previous_calls=runtime.calls
    result=asyncio.run(runtime.run())
    assert result['reason']==('completion_diagnosis_reserve' if last_check=='diagnostic_reserve' else 'context_budget')
    assert result['model_calls']==previous_calls
    assert not provider.requests and not (folder/'request_contexts').exists()
    assert not runtime.context.refs and not list((folder/'context').glob('*.txt'))
    if layout=='append_only':assert runtime.context.state is None
    assert not any('stage ' in str(m['content']) for m in runtime.messages)
    estimates=[e for e in events if e['type']=='context_estimate']
    if last_check=='diagnostic_reserve':
        assert not estimates
    else:
        event,=estimates
        hard=runtime.limits.max_context_estimated_tokens-runtime.limits.max_output_tokens
        assert event['after'] > hard
        assert not event.get('history_ref') and not event.get('conversation_archives')
        if last_check=='combined':
            assert event['after']-reserve <= hard
            assert event['after']-len(rule.prompt)//3 <= hard


@pytest.mark.parametrize('reserve', [4096, 30000])
def test_learning_history_publication_follows_final_request_budget(tmp_path, reserve):
    from agentharness.task_contract import TaskProgress

    class Provider(ScriptedProvider):
        def image_tokens(self, messages):
            return reserve

    inputs=tmp_path/'inputs'; inputs.mkdir()
    folder=tmp_path/'run'; provider=Provider([final('Use the recorded evidence.')])
    old=[{'role':'user','content':'Original constraint.'},
         {'role':'assistant','content':'Original answer.'}]
    rt=Runtime(provider,inputs,folder,task=get_task('chat'),history=old,
               instruction='Continue the exercise.',live=False)
    rt.task_progress=TaskProgress()
    result=asyncio.run(rt.run())
    if reserve==30000:
        assert result['reason']=='context_budget'
        assert not provider.requests and not rt.context.refs and not list(rt.context.root.glob('*.txt'))
    else:
        assert result['state']=='COMPLETED' and len(provider.requests)==1
        archived=json.loads((folder/'request_contexts/0001.json').read_text(encoding='utf8'))
        notice=json.loads(archived['messages'][1]['content'])
        assert notice['kind']=='learning_task_history' and set(notice['refs'])==set(rt.context.refs)
        assert [json.loads((rt.context.root/(ref+'.txt')).read_text(encoding='utf8'))
                for ref in notice['refs']]==old

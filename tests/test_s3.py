import asyncio
import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from agentharness.context import ContextManager, ContextSettings, CONTEXT_SPEC, estimate
from agentharness.control import RunPaused
from agentharness.persistence import RunLease, load_checkpoint
from agentharness.runtime import Runtime
from agentharness.config import Limits
from agentharness.tools import snapshot
from conftest import ROOT, GOLDEN_A, ScriptedProvider, script, tool_reply, call, final

WORKER=Path(__file__).with_name('s3_worker.py')

def worker(run,inputs,case='a',point='none',action='new'):
    return subprocess.run([sys.executable,str(WORKER),str(run),str(inputs),case,point,action],
                          capture_output=True,timeout=30)

@pytest.mark.parametrize('case',['a','b'])
@pytest.mark.parametrize('point',['read_before','read_after','write_before','write_effect','write_after'])
def test_hard_process_death_and_resume_all_tool_boundaries(tmp_path,case,point):
    inputs=tmp_path/'inputs'
    shutil.copytree(ROOT/'demos'/case/'inputs',inputs)
    before=snapshot(inputs)
    run=tmp_path/'run'
    dead=worker(run,inputs,case,point)
    assert dead.returncode==73,dead.stderr
    cp=load_checkpoint(run)
    if point=='write_before':
        waiting=worker(run,inputs,case,action='resume')
        assert waiting.returncode==3,waiting.stderr
        summary=json.loads((run/'summary.json').read_text(encoding='utf-8'))
        assert summary['state']=='WAITING_USER'
        assert not (run/'artifacts/report.json').exists()
        recovered=worker(run,inputs,case,action='retry')
    else:
        recovered=worker(run,inputs,case,action='resume')
    assert recovered.returncode==0,(recovered.stdout,recovered.stderr)
    summary=json.loads((run/'summary.json').read_text(encoding='utf-8'))
    assert summary['state']=='COMPLETED' and summary['verification']['passed']
    assert summary['model_calls']==4 and summary['resume_count']>=1
    assert snapshot(inputs)==before
    events=[json.loads(l) for l in (run/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    ids=[e['seq'] for e in events]
    assert len(ids)==len(set(ids)) and ids==sorted(ids)
    writes=[e for e in events if e['type']=='tool_started' and e['tool']=='write_file']
    assert len(writes)==(3 if point=='write_before' else 2)
    if point=='write_effect':
        assert any(e['type']=='recovery_write_reconciled' for e in events)
    ScriptedProvider([])  # pairing is independently asserted by the resumed provider


def test_partial_write_is_not_replayed_even_with_retry_flag(inputs,tmp_path):
    run=tmp_path/'run'
    assert worker(run,inputs,point='write_before').returncode==73
    (run/'artifacts/report.json').write_text('{partial',encoding='utf-8')
    original=load_checkpoint(run)
    result=worker(run,inputs,action='retry')
    assert result.returncode==3
    assert json.loads((run/'summary.json').read_text(encoding='utf-8'))['state']=='WAITING_USER'
    assert (run/'artifacts/report.json').read_text(encoding='utf-8')=='{partial'
    assert load_checkpoint(run)==original


def test_changed_inputs_refuse_resume_before_model_or_checkpoint_change(inputs,tmp_path):
    run=tmp_path/'run'
    assert worker(run,inputs,point='read_before').returncode==73
    old=(run/'checkpoint.json').read_bytes()
    (inputs/'README.md').write_text('changed',encoding='utf-8')
    provider=ScriptedProvider([])
    with pytest.raises(ValueError,match='Inputs changed'):
        asyncio.run(Runtime.from_checkpoint(provider,run).run())
    assert provider.requests==[] and (run/'checkpoint.json').read_bytes()==old


def test_changed_artifacts_or_source_refuse_resume(inputs,tmp_path):
    run=tmp_path/'run'
    assert worker(run,inputs,point='read_after').returncode==73
    cp=load_checkpoint(run)
    (run/'artifacts/injected.txt').write_text('changed',encoding='utf-8')
    with pytest.raises(ValueError,match='Artifacts changed'):
        asyncio.run(Runtime.from_checkpoint(ScriptedProvider([]),run).run())
    (run/'artifacts/injected.txt').unlink()
    cp['source_sha256']['runtime.py']='not-current'
    (run/'checkpoint.json').write_text(json.dumps(cp),encoding='utf-8')
    with pytest.raises(ValueError,match='Source changed'):
        asyncio.run(Runtime.from_checkpoint(ScriptedProvider([]),run).run())


def test_lease_rejects_concurrent_resume(inputs,tmp_path):
    run=tmp_path/'run'
    assert worker(run,inputs,point='read_after').returncode==73
    with RunLease(run):
        with pytest.raises(ValueError,match='another process'):
            asyncio.run(Runtime.from_checkpoint(ScriptedProvider([]),run).run())


def test_operator_pause_resumes_same_batch_without_duplicate_write(inputs,tmp_path):
    count=0
    def pause(e):
        nonlocal count
        if e['type']=='tool_result':
            count+=1
            if count==6:
                raise RunPaused()
    run=tmp_path/'run'
    first=asyncio.run(Runtime(ScriptedProvider(script(GOLDEN_A)),inputs,run,live=False,on_event=pause).run())
    assert first['state']=='PAUSED' and (run/'artifacts/report.json').exists()
    stamp=(run/'artifacts/report.json').stat().st_mtime_ns
    resumed=asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),run).run())
    assert resumed['state']=='COMPLETED' and resumed['model_calls']==4
    assert (run/'artifacts/report.json').stat().st_mtime_ns==stamp


def test_inflight_model_unknown_usage_is_reserved_and_budget_not_reset(inputs,tmp_path):
    run=tmp_path/'run'

    class Interrupted:
        async def complete(self,messages,tools,max_tokens,timeout):
            # Read disk from inside the provider, before simulating interruption.
            cp=json.loads((run/'checkpoint.json').read_text(encoding='utf8'))
            assert (cp['phase'],cp['calls'],cp['steps'])==('model_inflight',1,1)
            assert cp['reserved_output']==max_tokens and cp['reserved_seconds']==timeout
            ref=cp['prefix_states']['worker']
            assert ref['request_context_path']=='request_contexts/0001.json'
            raw=(run/ref['request_context_path']).read_bytes()
            assert ref['request_context_sha256']==hashlib.sha256(raw).hexdigest()
            assert json.loads(raw)=={'messages':messages,'tools':tools,'max_output_tokens':max_tokens,
                                     'timeout_seconds':timeout}
            events=[json.loads(line) for line in (run/'events.jsonl').read_text(encoding='utf8').splitlines()]
            event,=[e for e in events if e['type']=='model_request']
            assert event['call']==1 and event['request_context_sha256']==ref['request_context_sha256']
            raise asyncio.CancelledError()
    limits=Limits(max_model_calls=1,max_steps=1)
    first=asyncio.run(Runtime(Interrupted(),inputs,run,limits=limits,live=False).run())
    assert first['state']=='INTERRUPTED'
    provider=ScriptedProvider([])
    result=asyncio.run(Runtime.from_checkpoint(provider,run).run())
    assert result['state']=='LIMITED' and result['model_calls']==1 and not provider.requests
    usage=json.loads((run/'usage.json').read_text(encoding='utf-8'))
    assert usage['output_budget_charged']==limits.max_output_tokens
    assert usage['calls'][0]['usage'] is None


def test_cannot_resume_terminal_run_or_switch_model(inputs,tmp_path):
    run=tmp_path/'run'
    asyncio.run(Runtime(ScriptedProvider(script(GOLDEN_A)),inputs,run,live=False,model_config={'model':'same'}).run())
    with pytest.raises(ValueError,match='same endpoint'):
        Runtime.from_checkpoint(ScriptedProvider([]),run,model_config={'model':'different'})
    with pytest.raises(ValueError,match='Terminal'):
        asyncio.run(Runtime.from_checkpoint(ScriptedProvider([]),run).run())


def test_portfolio_rejects_active_process_observer_checkpoint(inputs, tmp_path):
    def pause(event):
        if event['type'] == 'tool_result':
            raise RunPaused()

    run = tmp_path / 'run'
    first = asyncio.run(Runtime(
        ScriptedProvider(script(GOLDEN_A)), inputs, run, live=False, on_event=pause
    ).run())
    assert first['state'] == 'PAUSED'
    checkpoint = load_checkpoint(run)
    checkpoint['observer_state'] = {'checks': 1}
    (run / 'checkpoint.json').write_text(json.dumps(checkpoint), encoding='utf-8')
    provider = ScriptedProvider([])
    with pytest.raises(ValueError, match='cannot resume checkpoints with a process observer'):
        Runtime.from_checkpoint(provider, run)
    assert provider.requests == []


def test_compaction_preserves_operator_constraints_pairs_and_original_history(inputs,tmp_path):
    run=tmp_path/'run'
    repeated=[tool_reply(call('long-'+str(i),'read_file',path='inputs/README.md',start_line=1,max_lines=80)) for i in range(6)]
    provider=ScriptedProvider([*repeated,*script(GOLDEN_A)])
    instruction='EARLY_RULE: inputs are read-only; preserve exact original source quotes.'
    result=asyncio.run(Runtime(provider,inputs,run,live=False,instruction=instruction,
        context_settings=ContextSettings(trigger_tokens=1100,spill_chars=500,keep_turns=1)).run())
    assert result['state']=='COMPLETED'
    assert all(any(m['role']=='user' and m['content']==instruction for m in req) for req in provider.requests)
    raw=json.loads((run/'messages.json').read_text(encoding='utf-8'))
    events=[json.loads(l) for l in (run/'events.jsonl').read_text(encoding='utf-8').splitlines()]
    compacted=[e for e in events if e['type']=='context_estimate' and e['compacted']]
    assert compacted and all(e['after']<e['before'] for e in compacted)
    assert len(raw)>len(provider.requests[-1])
    assert 'long-0' in json.dumps(raw)
    cp=load_checkpoint(run)
    assert cp['context_refs'] and all((run/'context'/(ref+'.txt')).is_file() for ref in cp['context_refs'])


def test_long_results_spill_exactly_and_can_be_read_in_pages(tmp_path):
    manager=ContextManager(tmp_path,ContextSettings(spill_chars=100,trigger_tokens=999999))
    text=json.dumps({'ok':True,'data':'中文事实'*2000},ensure_ascii=False)
    history=[{'role':'system','content':'keep'},{'role':'user','content':'constraint'},
             {'role':'assistant','content':None,'tool_calls':[call('x','read_file',path='inputs/a.txt',start_line=1,max_lines=80)]},
             {'role':'tool','tool_call_id':'x','content':text}]
    old=copy.deepcopy(history)
    reduced,stats=manager.assemble(history,[CONTEXT_SPEC],99999)
    ref=stats['spilled'][0]
    assert len(reduced[-1]['content'])<len(text) and history==old
    offset=0;parts=[]
    while offset is not None:
        reply=manager.read(json.dumps({'ref':ref,'offset':offset,'max_chars':999}))
        assert reply['ok']
        parts.append(reply['data']['text']);offset=reply['data']['next_offset']
    assert ''.join(parts)==text
    for bad in ('../../config.local.json','ctx-'+'0'*64):
        assert not manager.read(json.dumps({'ref':bad,'offset':0,'max_chars':10}))['ok']
    path=manager.root/(ref+'.txt');path.write_text('tampered',encoding='utf-8')
    assert manager.read(json.dumps({'ref':ref,'offset':0,'max_chars':10}))['error']['code']=='context_changed'


def test_no_compaction_baseline_preserves_full_context_and_hard_budget(inputs,tmp_path):
    provider=ScriptedProvider(script(GOLDEN_A))
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',live=False,
        limits=Limits(max_context_estimated_tokens=100,max_output_tokens=50),
        context_settings=ContextSettings(enabled=False)).run())
    assert result['state']=='LIMITED' and result['reason']=='context_budget' and not provider.requests


def test_archive_tool_real_dispatch_in_loop(inputs,tmp_path):
    class Reader(ScriptedProvider):
        async def complete(self,messages,tools,max_tokens,timeout):
            if not self.requests:
                return await super().complete(messages,tools,max_tokens,timeout)
            if len(self.requests)==1:
                ref=json.loads(messages[-1]['content'])['ref']
                self.replies.insert(0,tool_reply(call('archive','read_context',ref=ref,offset=0,max_chars=4000)))
            return await super().complete(messages,tools,max_tokens,timeout)
    p=Reader([tool_reply(call('read','read_file',path='inputs/README.md',start_line=1,max_lines=80)),*script(GOLDEN_A)])
    result=asyncio.run(Runtime(p,inputs,tmp_path/'run',live=False,context_settings=ContextSettings(spill_chars=100)).run())
    assert result['state']=='COMPLETED'
    raw=json.loads((tmp_path/'run/messages.json').read_text(encoding='utf-8'))
    result=next(json.loads(m['content']) for m in raw if m.get('tool_call_id')=='archive')
    assert 'Beacon Notes' in result['data']['text']


def test_explicit_policy_without_archive_tool_does_not_spill_or_advertise(inputs,tmp_path):
    from agentharness.tasks import get_task
    from agentharness.policy import PermissionPolicy
    task=replace(get_task('inventory'),policy=PermissionPolicy(allowed_tools=('list_directory',)))
    provider=ScriptedProvider([tool_reply(call('denied','read_context',ref='ctx-'+'0'*64,offset=0,max_chars=10))])
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',live=False,task=task).run())
    assert result['state']=='FAILED' and result['reason']=='tool_permission_denied'


def test_torn_audit_tail_repaired_but_checkpoint_not_reconstructed_from_log(inputs,tmp_path):
    def pause(e):
        if e['type']=='tool_result':raise RunPaused()
    run=tmp_path/'run'
    asyncio.run(Runtime(ScriptedProvider(script(GOLDEN_A)),inputs,run,live=False,on_event=pause).run())
    with (run/'events.jsonl').open('ab') as f:f.write(b'{"torn":')
    data=load_checkpoint(run)
    result=asyncio.run(Runtime.from_checkpoint(ScriptedProvider(script(GOLDEN_A)[data['calls']:]),run).run())
    assert result['state']=='COMPLETED'
    assert all(json.loads(line) for line in (run/'events.jsonl').read_text(encoding='utf-8').splitlines())


def test_resumed_read_still_respects_original_tool_budget(inputs,tmp_path):
    def pause(e):
        if e['type']=='tool_result':raise RunPaused()
    run=tmp_path/'run'
    asyncio.run(Runtime(ScriptedProvider(script(GOLDEN_A)),inputs,run,live=False,
        limits=Limits(max_tool_calls=1),on_event=pause).run())
    provider=ScriptedProvider([])
    result=asyncio.run(Runtime.from_checkpoint(provider,run).run())
    assert result['state']=='LIMITED' and result['reason']=='tool_call_budget'
    assert result['tool_calls']==1 and not provider.requests


def test_pinned_constraints_too_large_stop_instead_of_silent_truncation(inputs,tmp_path):
    provider=ScriptedProvider([])
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',live=False,
        instruction='must preserve '*200,limits=Limits(max_context_estimated_tokens=300,max_output_tokens=50),
        context_settings=ContextSettings(trigger_tokens=100)).run())
    assert result['reason']=='context_budget' and not provider.requests
    raw=json.loads((tmp_path/'run/messages.json').read_text(encoding='utf-8'))
    assert raw[2]['content']=='must preserve '*200


def test_offline_checkpoint_cannot_accidentally_trigger_real_cli_provider(inputs,tmp_path,capsys):
    from agentharness.cli import main
    def pause(e):
        if e['type']=='tool_result':raise RunPaused()
    run=tmp_path/'run'
    asyncio.run(Runtime(ScriptedProvider(script(GOLDEN_A)),inputs,run,live=False,on_event=pause).run())
    assert main(['status','--run-dir',str(run)])==0
    assert 'PAUSED' in capsys.readouterr().out
    assert main(['resume','--run-dir',str(run)])==2
    assert 'Offline test-double' in capsys.readouterr().err


def test_exact_sent_context_is_saved_with_hash_and_baseline_tool_schema_matches(inputs,tmp_path):
    import hashlib
    runs=[]
    for enabled in (True,False):
        run=tmp_path/str(enabled)
        provider=ScriptedProvider(script(GOLDEN_A))
        result=asyncio.run(Runtime(provider,inputs,run,live=False,
            context_settings=ContextSettings(enabled=enabled,spill_chars=500,trigger_tokens=1000)).run())
        assert result['state']=='COMPLETED'
        events=[json.loads(x) for x in (run/'events.jsonl').read_text(encoding='utf-8').splitlines()]
        requests=[e for e in events if e['type']=='model_request']
        assert len(requests)==len(provider.requests)
        saved=[]
        for event,actual in zip(requests,provider.requests):
            path=run/event['request_context_path']
            assert hashlib.sha256(path.read_bytes()).hexdigest()==event['request_context_sha256']
            record=json.loads(path.read_text(encoding='utf-8'))
            assert record['messages']==actual
            saved.append(record)
        runs.append(saved)
    assert runs[0][0]['tools']==runs[1][0]['tools']


def test_archive_readback_page_is_not_recursively_offloaded(tmp_path):
    manager=ContextManager(tmp_path,ContextSettings(spill_chars=100,trigger_tokens=999999))
    raw='EXACT_PAGE_'+'data'*1000
    history=[{'role':'system','content':'constraint'},
        {'role':'assistant','content':None,'tool_calls':[call('page','read_context',ref='ctx-'+'0'*64,offset=0,max_chars=4000)]},
        {'role':'tool','tool_call_id':'page','content':json.dumps({'ok':True,'data':{'text':raw}})}]
    messages,stats=manager.assemble(history,[CONTEXT_SPEC],99999)
    assert messages[-1]['content']==history[-1]['content'] and not stats['spilled']


def test_small_history_never_grows_due_to_compaction_notice(tmp_path):
    manager=ContextManager(tmp_path,ContextSettings(spill_chars=10000,trigger_tokens=100,keep_turns=2))
    history=[{'role':'system','content':'pinned '+'x'*400}]
    for i in range(4):
        history.extend([{'role':'assistant','content':None,'tool_calls':[call(str(i),'list_directory',path='inputs')]},
                        {'role':'tool','tool_call_id':str(i),'content':'{"ok":true}'}])
    messages,stats=manager.assemble(history,[CONTEXT_SPEC],99999)
    assert stats['after']<=stats['before']


def test_compacted_progress_keeps_archive_cursor_and_exact_tail_without_task_specific_logic(tmp_path):
    manager=ContextManager(tmp_path,ContextSettings(trigger_tokens=100,keep_turns=0))
    ref='ctx-'+'a'*64
    marker='UNSEEN_USER_VALUE_94'
    history=[{'role':'system','content':'Original constraint: preserve the requested final value.'}]
    for i in range(5):
        page_text='background '*1000 if i<4 else 'last page '+marker
        history.extend([
            {'role':'assistant','content':None,'tool_calls':[call(str(i),'read_context',ref=ref,offset=i*2000,max_chars=2000)]},
            {'role':'tool','tool_call_id':str(i),'content':json.dumps({'ok':True,'data':{
                'ref':ref,'offset':i*2000,'next_offset':(i+1)*2000 if i<4 else None,
                'total_chars':9000,'text':page_text}})}])
    messages,stats=manager.assemble(history,[CONTEXT_SPEC],99999)
    assert stats['compacted']
    note=json.loads(messages[1]['content'])
    assert note['archive_read_progress'][0]['next_offset'] is None
    assert note['archive_read_progress'][0]['verbatim_tail']=='last page '+marker
    assert messages[0]==history[0] and stats['after']<stats['before']


def test_compaction_retains_bounded_exact_small_source_slices_for_cross_file_work(tmp_path):
    manager=ContextManager(tmp_path,ContextSettings(trigger_tokens=100,keep_turns=0))
    history=[{'role':'system','content':'Keep source quotes exact.'}]
    for i in range(10):
        data={'path':f'inputs/source-{i}.md','lines':[{'line':2,'text':f'Exact original fact {i}'}],
              'next_line':None,'total_lines':2}
        history.extend([
            {'role':'assistant','content':None,'tool_calls':[call(str(i),'read_file',path=data['path'],start_line=1,max_lines=80)]},
            {'role':'tool','tool_call_id':str(i),'content':json.dumps({'ok':True,'data':data})}])
    messages,stats=manager.assemble(history,[CONTEXT_SPEC],99999)
    assert stats['compacted']
    note=json.loads(messages[1]['content'])
    cache=note['file_read_cache']
    assert len(cache)<=8 and len(json.dumps(cache,ensure_ascii=False))<=8000
    assert next(x for x in cache if x['path']=='inputs/source-9.md')['lines']==[{'line':2,'text':'Exact original fact 9'}]
    assert stats['after']<stats['before']

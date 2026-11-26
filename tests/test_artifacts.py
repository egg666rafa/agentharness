"""Tool contracts and crash recovery with protocol doubles, NOT live-model evidence."""
import asyncio
import codecs
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import pytest
from agentharness.control import RunPaused, RunControl
from agentharness.runtime import Runtime
from agentharness.persistence import load_checkpoint
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, call, tool_reply, final

TURN='a'*32

def sha(raw):return hashlib.sha256(raw).hexdigest()
def ex(t,name,**args):return t.execute(name,json.dumps(args,ensure_ascii=False))

@pytest.fixture
def setup(tmp_path):
    inp=tmp_path/'inputs';inp.mkdir();out=tmp_path/'outputs';out.mkdir()
    root=tmp_path/'workspace';root.mkdir();(root/'docs').mkdir();(root/'other').mkdir()
    (root/'docs'/'a.md').write_text('before\nNeedle one\nneedle two\nafter\nNeedle three\n',encoding='utf-8')
    (root/'docs'/'b.txt').write_text('Needle wrong extension',encoding='utf-8')
    (root/'other'/'z.md').write_text('Needle wrong directory',encoding='utf-8')
    prior=tmp_path/'prior';prior.mkdir();raw=codecs.BOM_UTF8+'标题\r\n旧内容\r\n保留\r\n'.encode()
    (prior/'note.md').write_bytes(raw)
    sources={TURN:{'root':str(prior),'files':{'note.md':sha(raw)}}}
    tools=WorkspaceTools(inp,out,get_task('chat').policy,root,artifact_sources=sources)
    return tools,raw,sources

def params(raw,**overrides):
    return {'source_path':f'artifacts/{TURN}/note.md','output_path':'outputs/note-v2.md',
            'old_text':'旧内容','new_text':'新内容','expected_sha256':sha(raw),**overrides}

def read(t):return ex(t,'read_artifact',turn_id=TURN,path='note.md',start_line=1,max_lines=80)

def test_search_scope_pattern_case_context_pagination(setup):
    t,_,_=setup
    args=dict(query='Needle',path='workspace/docs',file_pattern='*.md',case_sensitive=True,context_lines=1,limit=1)
    a=ex(t,'search_text',**args)['data'];b=ex(t,'search_text',**args,offset=a['next_offset'])['data']
    assert [a['matches'][0]['line'],b['matches'][0]['line']]==[2,5]
    assert a['matches'][0]['context']==[{'line':1,'text':'before'},{'line':2,'text':'Needle one'},{'line':3,'text':'needle two'}]
    assert b['next_offset'] is None and not b['truncated']
    assert len(ex(t,'search_text',query='needle',path='workspace/docs/a.md')['data']['matches'])==3
    a=ex(t,'glob_files',pattern='*',path='workspace/docs',limit=1)['data']
    b=ex(t,'glob_files',pattern='*',path='workspace/docs',limit=1,offset=a['next_offset'])['data']
    assert a['paths']==['workspace/docs/a.md'] and b['paths']==['workspace/docs/b.txt'] and b['next_offset'] is None

@pytest.mark.parametrize('extra',[{'offset':True},{'limit':0},{'context_lines':4},{'case_sensitive':'yes'},{'path':'workspace/../other'}])
def test_search_rejects_invalid(setup,extra):
    t,_,_=setup
    assert not ex(t,'search_text',**{'query':'needle',**extra})['ok']

def test_artifact_list_read_and_format(setup):
    t,raw,_=setup
    listing=ex(t,'list_artifacts',limit=1)['data']
    assert listing['artifacts'][0]['path']==f'artifacts/{TURN}/note.md'
    assert listing['next_offset'] is None
    data=read(t)['data'];assert data['sha256']==sha(raw) and data['bom'] and data['newline']=='CRLF'
    assert data['lines'][1]['text']=='旧内容'

@pytest.mark.parametrize('tid,path',[('b'*32,'note.md'),(TURN,'../note.md'),(TURN,'missing.md'),(TURN,'C:/note.md'),(TURN,'note.md/../note.md')])
def test_artifact_cannot_guess_escape_or_read_uncommitted(setup,tid,path):
    t,_,_=setup
    assert not ex(t,'read_artifact',turn_id=tid,path=path,start_line=1,max_lines=5)['ok']

@pytest.mark.parametrize('old,expected',[('不存在','edit_no_match'),('标题','success'),('旧内容','success')])
def test_exact_edit_result(setup,old,expected):
    t,raw,sources=setup;read(t)
    result=ex(t,'edit_file',**params(raw,old_text=old))
    if expected!='success':
        assert result['error']['code']==expected;assert not list(t.outputs.iterdir());return
    data=result['data'];after=(t.outputs/'note-v2.md').read_bytes()
    assert after==raw.replace(old.encode(),'新内容'.encode())
    assert data['sha256']==sha(after) and data['diff']['additions']==1 and data['diff']['deletions']==1
    assert '-'+old in data['diff']['unified'] and '+新内容' in data['diff']['unified']
    assert Path(sources[TURN]['root'],'note.md').read_bytes()==raw
    assert ex(t,'edit_file',**params(raw))['error']['code']=='already_exists'

@pytest.mark.parametrize('text,old',[('x x','x'),('aaaa','aa')])
def test_edit_ambiguous_including_overlaps(setup,text,old):
    t,_,_=setup;raw=text.encode();(t.outputs/'source.md').write_bytes(raw)
    ex(t,'read_file',path='outputs/source.md',start_line=1,max_lines=80)
    result=ex(t,'edit_file',**params(raw,source_path='outputs/source.md',old_text=old))
    assert result['error']['code']=='edit_ambiguous' and not (t.outputs/'note-v2.md').exists()

def test_edit_requires_read_and_hash_and_readonly(setup):
    t,raw,_=setup
    assert ex(t,'edit_file',**params(raw))['error']['code']=='source_not_read'
    read(t)
    assert ex(t,'edit_file',**params(raw,expected_sha256='0'*64))['error']['code']=='source_not_read'
    assert ex(t,'edit_file',**params(raw,source_path='workspace/docs/a.md'))['error']['code']=='path_denied'
    assert ex(t,'edit_file',**params(raw,new_text='旧内容'))['error']['code']=='no_change'
    (t.outputs/'now.md').write_bytes(raw);ex(t,'read_file',path='outputs/now.md',start_line=1,max_lines=80)
    (t.outputs/'now.md').write_text('external change')
    assert ex(t,'edit_file',**params(raw,source_path='outputs/now.md'))['error']['code']=='stale_file'


def test_historical_external_change_rejected(setup):
    t,raw,sources=setup;read(t);expected=dict(t.artifacts.reads)
    Path(sources[TURN]['root'],'note.md').write_text('external change')
    assert read(t)['error']['code']=='stale_artifact'
    with pytest.raises(ValueError,match='changed'):t.artifacts.validate_reads(expected)


def test_edit_cancel_preserves_source(setup):
    t,raw,sources=setup;read(t);t.control=RunControl();t.control.cancel()
    assert ex(t,'edit_file',**params(raw))['error']['code']=='cancelled'
    assert not list(t.outputs.iterdir()) and Path(sources[TURN]['root'],'note.md').read_bytes()==raw

async def wait(m,key):
    for _ in range(1000):
        t=m.turn(key)
        if t['state'] not in {'QUEUED','RUNNING'}:return t
        await asyncio.sleep(.01)
    raise AssertionError('worker did not settle')


def test_session_cross_turn_grants_diff_restart(tmp_path):
    raw='标题\n旧内容\n'.encode();ids={}
    def factory(turn,cfg):
        if turn['message']=='follow-up':return ScriptedProvider([final('no new edits')])
        if turn['message']=='create':return ScriptedProvider([tool_reply(call('w','write_file',path='outputs/note.md',content=raw.decode())),final('created')])
        return ScriptedProvider([tool_reply(call('list','list_artifacts')),tool_reply(call('read','read_artifact',turn_id=ids['first'],path='note.md',start_line=1,max_lines=80)),
            tool_reply(call('edit','edit_file',**params(raw,source_path=f"artifacts/{ids['first']}/note.md"))),final('edited')])
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session()
        first=m.submit(s['id'],'create','request-first');ids['first']=first['id'];assert (await wait(m,first['id']))['state']=='COMPLETED'
        second=m.submit(s['id'],'edit','request-second');assert (await wait(m,second['id']))['state']=='COMPLETED'
        assert m._artifact_sources(first)=={}
        other=m.create_session();third=m.submit(other['id'],'create','request-other');assert m._artifact_sources(third)=={}
        await wait(m,third['id'])
        data=m.detail(s['id']);assert data['turns'][1]['edits'][0]['diff']['additions']==1
        assert (m.path(first['id'])/'artifacts/note.md').read_bytes()==raw
        follow=m.submit(s['id'],'follow-up','request-followup');assert (await wait(m,follow['id']))['state']=='COMPLETED'
        assert m.detail(s['id'])['turns'][2]['edits']==[]
        await m.close();m=ChatManager(tmp_path/'chat',factory);await m.start()
        assert m.detail(s['id'])['turns'][1]['edits']==data['turns'][1]['edits'];await m.close()
    asyncio.run(scenario())

@pytest.mark.parametrize('crash',[False,True])
def test_edit_pause_or_inflight_crash_reconciled_without_second_write(setup,tmp_path,crash):
    t,raw,sources=setup;run=tmp_path/'run';paused=False
    def event(e):
        nonlocal paused
        if not paused and e['type']=='tool_result' and e['tool']=='read_artifact' and not crash:
            paused=True;raise RunPaused()
    replies=[tool_reply(call('r','read_artifact',turn_id=TURN,path='note.md',start_line=1,max_lines=80)),tool_reply(call('e','edit_file',**params(raw))),final('done')]
    runtime=Runtime(ScriptedProvider(replies),t.inputs,run,task=get_task('chat'),live=False,artifact_sources=sources,on_event=event)
    if crash:
        script="""
import asyncio, json, os, sys
sys.path.insert(0,'tests')
from pathlib import Path
from conftest import ScriptedProvider, call, tool_reply
from agentharness.runtime import Runtime
from agentharness.workspace import WorkspaceTools
from agentharness.tasks import get_task
inputs,run,sources,args=sys.argv[1:]
original=WorkspaceTools.edit_file
def crash(self,**kwargs):
    original(self,**kwargs)
    os._exit(73)
WorkspaceTools.edit_file=crash
replies=[tool_reply(call('r','read_artifact',turn_id='a'*32,path='note.md',start_line=1,max_lines=80)),tool_reply(call('e','edit_file',**json.loads(args)))]
asyncio.run(Runtime(ScriptedProvider(replies),Path(inputs),Path(run),task=get_task('chat'),live=False,artifact_sources=json.loads(sources)).run())
"""
        child=subprocess.run([sys.executable,'-c',script,str(t.inputs),str(run),json.dumps(sources),json.dumps(params(raw))],capture_output=True)
        assert child.returncode==73,child.stderr.decode(errors='replace')
        assert load_checkpoint(run)['phase']=='tool_inflight'
        remaining=[final('done')]
    else:
        assert asyncio.run(runtime.run())['state']=='PAUSED'
        remaining=replies[1:]
    result=asyncio.run(Runtime.from_checkpoint(ScriptedProvider(remaining),run).run())
    assert result['state']=='COMPLETED' and result['resume_count']==1 and result['model_calls']==3
    assert (run/'artifacts/note-v2.md').read_bytes()==raw.replace('旧内容'.encode(),'新内容'.encode())
    messages=load_checkpoint(run)['messages'];edits=[json.loads(m['content']) for m in messages if m['role']=='tool' and 'diff' in m['content']]
    assert len(edits)==1 and edits[0]['data']['diff']['additions']==1
    if crash:
        events=(run/'events.jsonl').read_text(encoding='utf-8');assert 'no_second_write' in events


def test_current_artifact_edit_diff_no_final_newline(setup):
    t,_,_=setup;raw=b'first\nold';(t.outputs/'source.md').write_bytes(raw)
    ex(t,'read_file',path='outputs/source.md',start_line=1,max_lines=80)
    data=ex(t,'edit_file',**params(raw,source_path='outputs/source.md',old_text='old',new_text='new'))['data']
    assert (t.outputs/'note-v2.md').read_bytes()==b'first\nnew'
    assert data['diff']['additions']==data['diff']['deletions']==1
    assert 'No newline at end of file' in data['diff']['unified']


def test_resume_rejects_changed_historical_read(setup,tmp_path):
    t,raw,sources=setup;run=tmp_path/'changed-run'
    def pause(e):
        if e['type']=='tool_result':raise RunPaused()
    r=Runtime(ScriptedProvider([tool_reply(call('r','read_artifact',turn_id=TURN,path='note.md',start_line=1,max_lines=80))]),t.inputs,run,
        task=get_task('chat'),live=False,artifact_sources=sources,on_event=pause)
    assert asyncio.run(r.run())['state']=='PAUSED'
    Path(sources[TURN]['root'],'note.md').write_text('external edit')
    with pytest.raises(ValueError,match='changed'):
        asyncio.run(Runtime.from_checkpoint(ScriptedProvider([final()]),run).run())


def test_cancel_between_read_and_edit_batch_no_new_file(setup,tmp_path):
    t,raw,sources=setup;run=tmp_path/'cancel-run';control=RunControl()
    def cancel(e):
        if e['type']=='tool_result' and e['tool']=='read_artifact':control.cancel()
    provider=ScriptedProvider([tool_reply(call('r','read_artifact',turn_id=TURN,path='note.md',start_line=1,max_lines=80),call('e','edit_file',**params(raw)))])
    summary=asyncio.run(Runtime(provider,t.inputs,run,task=get_task('chat'),live=False,control=control,artifact_sources=sources,on_event=cancel).run())
    assert summary['state']=='CANCELLED' and summary['tool_calls']==1
    assert not (run/'artifacts/note-v2.md').exists()
    assert not any(json.loads(line).get('tool')=='edit_file' and json.loads(line)['type']=='tool_started' for line in (run/'events.jsonl').read_text(encoding='utf-8').splitlines())

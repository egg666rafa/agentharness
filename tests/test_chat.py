"""Chat/session tests use protocol doubles, not model-quality evidence."""
import asyncio
from dataclasses import asdict
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.config import Limits, ModelConfig
from agentharness.control import RunPaused
from agentharness.context import ConversationContext, ContextSettings
from agentharness.provider import ChatCompletionsProvider, ProviderFailure
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager, paired_history
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools, authorized_root
from conftest import ScriptedProvider, final, call, tool_reply

@pytest.fixture
def workspace(tmp_path):
    root=tmp_path/'project';root.mkdir()
    (root/'docs').mkdir();(root/'docs'/'计划.md').write_text('项目：云桥\n验收口令：青竹七号\n第二行变更。',encoding='utf-8')
    for name in ('.env','config.local.json','credentials.json','ignored.md'):
        (root/name).write_text('DO_NOT_READ',encoding='utf-8')
    (root/'.agentharnessignore').write_text('ignored.md\n',encoding='utf-8')
    return root

@pytest.fixture
def tools(tmp_path,workspace):
    inp=tmp_path/'inputs';inp.mkdir();out=tmp_path/'outputs';out.mkdir()
    return WorkspaceTools(inp,out,get_task('chat').policy,workspace)

def execute(tools,name,**args):return tools.execute(name,json.dumps(args,ensure_ascii=False))

def test_workspace_discovers_unicode_and_reads(tools):
    found=execute(tools,'glob_files',pattern='**/*.md')
    assert found['data']['paths']==['workspace/docs/计划.md']
    search=execute(tools,'search_text',query='青竹')
    assert search['data']['matches'][0]['line']==2
    assert execute(tools,'read_file',path='workspace/docs/计划.md',start_line=2,max_lines=1)['data']['lines'][0]['text']=='验收口令：青竹七号'
    assert 'workspace/docs/计划.md' in tools.read_hashes

@pytest.mark.parametrize('path',['workspace/../config.local.json','workspace/config.local.json','workspace/.env','workspace/credentials.json','workspace/ignored.md','workspace/docs/../../escape.md','workspace/C:/file.md','workspace/docs\\file.md','inputs/a.md'])
def test_workspace_denies_private_and_escape(tools,path):
    assert not execute(tools,'read_file',path=path,start_line=1,max_lines=1)['ok']

def test_workspace_write_only_outputs(tools):
    assert not execute(tools,'write_file',path='workspace/docs/new.md',content='no')['ok']
    assert execute(tools,'write_file',path='outputs/answer.md',content='yes')['ok']
    assert not execute(tools,'write_file',path='outputs/answer.md',content='overwrite')['ok']

def test_workspace_changed_read_detected(tools,workspace):
    execute(tools,'read_file',path='workspace/docs/计划.md',start_line=1,max_lines=5)
    expected=dict(tools.read_hashes)
    (workspace/'docs'/'计划.md').write_text('changed',encoding='utf-8')
    with pytest.raises(ValueError,match='changed'):tools.validate_reads(expected)

def test_workspace_links_not_exposed(tools,workspace,tmp_path):
    target=tmp_path/'outside';target.mkdir();(target/'external.md').write_text('outside')
    link=workspace/'linked'
    if os.name=='nt':
        command="New-Item -ItemType Junction -Path '"+str(link).replace("'","''")+"' -Target '"+str(target).replace("'","''")+"' | Out-Null"
        subprocess.run(['powershell','-NoProfile','-Command',command],check=True,capture_output=True)
    else:link.symlink_to(target,target_is_directory=True)
    assert not execute(tools,'read_file',path='workspace/linked/external.md',start_line=1,max_lines=1)['ok']
    assert 'workspace/linked/external.md' not in execute(tools,'glob_files',pattern='*.md')['data']['paths']


def test_authorize_no_drive_root():
    with pytest.raises(ValueError):authorized_root(Path.cwd().anchor)

def test_cancelled_history_pairs_missing_without_success():
    history=paired_history([{'role':'user','content':'x'},tool_reply(call('a','read_file',path='workspace/a.md',start_line=1,max_lines=1),call('b','glob_files',pattern='*.md')).message,
        {'role':'tool','tool_call_id':'a','content':'{"ok":true}'}])
    assert history[-1]['tool_call_id']=='b'
    assert json.loads(history[-1]['content'])['ok'] is False
    asyncio.run(ScriptedProvider([final()]).complete(history,[],100,1))

async def wait_turn(manager,key,state=None):
    for _ in range(500):
        turn=manager.turn(key)
        if turn['state']==state if state else turn['state'] not in {'QUEUED','RUNNING'}:return turn
        await asyncio.sleep(.01)
    raise AssertionError(manager.turn(key))

def test_three_turns_restart_idempotency_no_idle_calls(tmp_path,workspace):
    providers=[]
    def factory(turn,cfg):
        p=ScriptedProvider([final('收到：'+turn['message'])]);providers.append(p);return p
    async def scenario():
        storage=tmp_path/'chat';m=ChatManager(storage,factory);await m.start()
        w=m.bind_workspace(str(workspace));s=m.create_session(w['id'])
        a=m.submit(s['id'],'记住青竹七号','request-one')
        assert m.submit(s['id'],'记住青竹七号','request-one')['id']==a['id']
        await wait_turn(m,a['id'])
        b=m.submit(s['id'],'刚才的口令是什么','request-two');await wait_turn(m,b['id'])
        assert sum(x.get('content')=='记住青竹七号' for x in providers[-1].requests[0])==1
        assert m.detail(s['id'])['totals']['model_calls']==2
        await m.close()
        m=ChatManager(storage,factory);await m.start();await asyncio.sleep(.05)
        assert len(providers)==2
        c=m.submit(s['id'],'重启后的第三问','request-three');await wait_turn(m,c['id'])
        assert sum(x.get('content')=='记住青竹七号' for x in providers[-1].requests[0])==1
        assert len(m.detail(s['id'])['turns'])==3
        assert m.detail(s['id'])['totals']['model_calls']==3
        await m.close()
    asyncio.run(scenario())

def test_pause_resume_same_budget_and_new_turn_independent(tmp_path,workspace):
    providers=[];paused=False
    def factory(turn,cfg):
        p=ScriptedProvider([tool_reply(call('find','glob_files',pattern='*.md')),final('完成')])
        if turn['resume']:p=ScriptedProvider([final('恢复完成')])
        providers.append(p);return p
    def event(key,value):
        nonlocal paused
        if value['type']=='tool_result' and not paused:paused=True;raise RunPaused()
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory,on_event=event);await m.start()
        s=m.create_session(m.bind_workspace(str(workspace))['id'])
        a=m.submit(s['id'],'查找资料','pause-request');assert (await wait_turn(m,a['id']))['state']=='PAUSED'
        assert m.turn(a['id'])['model_calls']==1
        b=m.submit(s['id'],'下一轮','next-request');await asyncio.sleep(.05)
        assert m.turn(b['id'])['state']=='QUEUED'
        m.resume(a['id']);assert (await wait_turn(m,a['id']))['model_calls']==2
        assert (await wait_turn(m,b['id']))['model_calls']==2
        assert m.turn(a['id'])['resume_count']==1
        assert m.detail(s['id'])['totals']['model_calls']==4
        await m.close()
    asyncio.run(scenario())

def test_cancel_mid_request_no_late_tool_then_followup(tmp_path):
    class Slow(ScriptedProvider):
        async def complete(self,*args):
            await asyncio.sleep(10)
            return tool_reply(call('late','write_file',path='outputs/late.md',content='must not happen'))
    async def scenario():
        count=0
        def factory(turn,cfg):
            nonlocal count
            count+=1;return Slow([]) if count==1 else ScriptedProvider([final('下一轮正常')])
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session()
        a=m.submit(s['id'],'等待并取消','cancel-request');await wait_turn(m,a['id'],'RUNNING')
        await asyncio.sleep(.03);assert m.cancel(a['id'])['accepted']
        assert (await wait_turn(m,a['id']))['state']=='CANCELLED'
        assert not (m.path(a['id'])/'artifacts'/'late.md').exists()
        b=m.submit(s['id'],'继续正常聊天','followup-request');assert (await wait_turn(m,b['id']))['state']=='COMPLETED'
        await m.close()
    asyncio.run(scenario())

def test_restart_mid_request_never_auto_replays(tmp_path):
    class Slow(ScriptedProvider):
        async def complete(self,*args):await asyncio.sleep(10)
    async def scenario():
        storage=tmp_path/'chat';m=ChatManager(storage,lambda *a:Slow([]));await m.start()
        s=m.create_session();a=m.submit(s['id'],'等待','interrupt-request');await wait_turn(m,a['id'],'RUNNING');await asyncio.sleep(.03)
        await m.close()
        p=ScriptedProvider([final('显式恢复')]);m=ChatManager(storage,lambda *a:p);await m.start();await asyncio.sleep(.05)
        assert m.turn(a['id'])['state']=='INTERRUPTED';assert not p.requests
        m.resume(a['id']);turn=await wait_turn(m,a['id']);assert turn['state']=='COMPLETED';assert turn['model_calls']==2
        await m.close()
    asyncio.run(scenario())

def test_http_local_boundary_and_preview(tmp_path,workspace):
    m=ChatManager(tmp_path/'chat',lambda *a:ScriptedProvider([final('ok')]))
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as client:
        assert client.get('/api/index').status_code==403
        client.get('/')
        assert client.get('/api/index').status_code==200
        headers={'X-AgentHarness':'local'}
        assert client.post('/api/workspaces',json={'path':str(workspace)}).status_code==403
        assert client.post('/api/workspaces',json={'path':str(workspace)},headers={**headers,'Origin':'https://evil.test'}).status_code==403
        assert client.get('/api/index',headers={'Host':'evil.test'}).status_code==403
        w=client.post('/api/workspaces',json={'path':str(workspace)},headers=headers).json()
        s=client.post('/api/sessions',json={'workspace_id':w['id']},headers=headers).json()
        assert client.get('/api/sessions/'+s['id']+'/file',params={'path':'workspace/docs/计划.md'}).json()['lines'][1]['line']==2
        assert client.get('/api/sessions/'+s['id']+'/file',params={'path':'workspace/config.local.json'}).status_code==400
        assert client.post('/api/sessions/'+s['id']+'/messages',json={'message':'hello','request_id':'http-request'},headers=headers).status_code==200

def chunk(text=None,tools=None,finish=None,usage=None):
    return NS(model='test-model',usage=usage,choices=[NS(delta=NS(content=text,tool_calls=tools),finish_reason=finish)])
class FakeStream:
    def __init__(self,chunks):self.chunks=chunks;self.closed=False
    async def __aiter__(self):
        for c in self.chunks:yield c
    async def close(self):self.closed=True

def test_native_stream_accumulates_tools_only_after_complete():
    fragments=[NS(index=0,id='call-1',function=NS(name='glob_files',arguments='{"pat')),
               NS(index=0,id=None,function=NS(name=None,arguments='tern":"*.md"}'))]
    stream=FakeStream([chunk(text='正在找'),chunk(tools=[fragments[0]]),chunk(tools=[fragments[1]],finish='tool_calls')])
    class Completions:
        async def create(self,**kwargs):assert kwargs['stream'];return stream
    provider=ChatCompletionsProvider(ModelConfig(), 'test',client=NS(chat=NS(completions=Completions())))
    pieces=[];reply=asyncio.run(provider.complete_stream([],[],100,1,pieces.append))
    assert pieces==['正在找'];assert stream.closed
    assert json.loads(reply.message['tool_calls'][0]['function']['arguments'])=={'pattern':'*.md'}

@pytest.mark.parametrize('chunks',[[chunk(text='partial')],[chunk(finish='stop')]])
def test_native_stream_rejects_unfinished_or_empty(chunks):
    stream=FakeStream(chunks)
    class Completions:
        async def create(self,**kwargs):return stream
    provider=ChatCompletionsProvider(ModelConfig(),'test',client=NS(chat=NS(completions=Completions())))
    with pytest.raises(ProviderFailure):asyncio.run(provider.complete_stream([],[],100,1,lambda x:None))
    assert stream.closed

def test_long_conversation_keeps_recent_groups_and_archive(tmp_path):
    history=[{'role':'system','content':'system'}]
    for i in range(14):history.extend([{'role':'user','content':f'question-{i} '+('长'*500)}, {'role':'assistant','content':f'answer-{i} '+('答'*500)}])
    context=ConversationContext(tmp_path,ContextSettings(trigger_tokens=1000))
    messages,stats=context.assemble(history,[],10000)
    assert stats['compacted'];assert stats['conversation_archive'] in context.refs
    assert any(m.get('content','').startswith('question-13') for m in messages)
    assert any(m.get('content','').startswith('question-0') for m in messages)

def test_glob_bounded_and_utf8_search_tolerates_binary(tools,workspace):
    for i in range(105):(workspace/f'file-{i}.md').write_text('ordinary',encoding='utf-8')
    (workspace/'bad.md').write_bytes(b'\xff\xfe\xff')
    result=execute(tools,'glob_files',pattern='*.md')
    assert result['data']['truncated'] and len(result['data']['paths'])==100
    result=execute(tools,'search_text',query='验收口令')
    assert result['ok'] and len(result['data']['matches'])==1


def test_context_reference_survives_new_turn(tmp_path,workspace):
    (workspace/'large.md').write_text('ARCHIVE_MARKER '+('x'*6000),encoding='utf-8')
    async def scenario():
        providers=[]
        def factory(turn,cfg):
            p=ScriptedProvider([tool_reply(call('read','read_file',path='workspace/large.md',start_line=1,max_lines=1)),final('read')])
            providers.append(p);return p
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session(m.bind_workspace(str(workspace))['id'])
        a=m.submit(s['id'],'读取大文件','context-first');assert (await wait_turn(m,a['id']))['state']=='COMPLETED'
        data=json.loads((m.path(a['id'])/'checkpoint.json').read_text(encoding='utf-8'))
        ref=next(iter(data['context_refs']))
        m.factory=lambda *a:ScriptedProvider([tool_reply(call('archive','read_context',ref=ref,offset=0,max_chars=300)),final('retrieved')])
        b=m.submit(s['id'],'读回上轮归档','context-second');assert (await wait_turn(m,b['id']))['state']=='COMPLETED'
        results=[e for e in m.events(b['id']) if e['type']=='tool_result']
        assert results[0]['result']['ok']
        assert 'ARCHIVE_MARKER' in json.dumps(results[0])
        await m.close()
    asyncio.run(scenario())


def test_changed_workspace_refuses_resume_before_model(tmp_path,workspace):
    providers=[]
    def factory(*args):
        p=ScriptedProvider([tool_reply(call('read','read_file',path='workspace/docs/计划.md',start_line=1,max_lines=5)),final()]);providers.append(p);return p
    def pause(key,e):
        if e['type']=='tool_result':raise RunPaused()
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory,on_event=pause);await m.start();s=m.create_session(m.bind_workspace(str(workspace))['id'])
        a=m.submit(s['id'],'读取后暂停','changed-input');assert (await wait_turn(m,a['id']))['state']=='PAUSED'
        (workspace/'docs'/'计划.md').write_text('changed',encoding='utf-8')
        m.resume(a['id']);assert (await wait_turn(m,a['id']))['state']=='INTERRUPTED'
        assert not providers[-1].requests
        assert 'changed' in m.turn(a['id'])['reason']
        await m.close()
    asyncio.run(scenario())


def test_profile_switch_on_new_turn_keeps_history(tmp_path):
    profiles=[];requests=[]
    def factory(turn,cfg):
        profiles.append(turn['profile']);p=ScriptedProvider([final('切换成功')]);requests.append(p);return p
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session(profile='deepseek')
        a=m.submit(s['id'],'记住灯塔','profile-first');await wait_turn(m,a['id'])
        b=m.submit(s['id'],'换模型继续聊','profile-second',profile='relay');await wait_turn(m,b['id'])
        assert profiles==['deepseek','relay']
        assert any(msg.get('content')=='记住灯塔' for msg in requests[-1].requests[0])
        assert m.detail(s['id'])['totals']['model_calls']==2
        await m.close()
    asyncio.run(scenario())


def test_reconcile_crash_after_summary_committed(tmp_path):
    async def scenario():
        storage=tmp_path/'chat';p=ScriptedProvider([final('durable')]);m=ChatManager(storage,lambda *a:p);await m.start();s=m.create_session()
        a=m.submit(s['id'],'写入完整结果','crash-after-result');await wait_turn(m,a['id'])
        m.store.write("UPDATE turns SET state='RUNNING',response=NULL,model_calls=0 WHERE id=?",(a['id'],))
        await m.close()
        next_provider=ScriptedProvider([]);m=ChatManager(storage,lambda *a:next_provider);await m.start();await asyncio.sleep(.03)
        assert m.turn(a['id'])['state']=='COMPLETED';assert m.turn(a['id'])['response']=='durable';assert m.turn(a['id'])['model_calls']==1
        assert not next_provider.requests
        await m.close()
    asyncio.run(scenario())


def test_queued_cancellation_does_not_execute(tmp_path):
    async def scenario():
        providers=[]
        def factory(*args):providers.append(True);return ScriptedProvider([final()])
        m=ChatManager(tmp_path/'chat',factory);await m.start();s=m.create_session();a=m.submit(s['id'],'尚未启动','cancel-queued')
        assert m.cancel(a['id'])['state']=='CANCELLED'
        await asyncio.sleep(.05);assert not providers
        await m.close()
    asyncio.run(scenario())

def test_real_process_death_session_requires_explicit_resume(tmp_path):
    import sys,time
    storage=tmp_path/'chat';ready=tmp_path/'ready.txt'
    code=r'''
import asyncio,sys
from pathlib import Path
from agentharness.sessions import ChatManager
class Slow:
    async def complete(self,*args):await asyncio.sleep(600)
async def run():
    m=ChatManager(Path(sys.argv[1]),lambda *a:Slow(),on_event=lambda key,e:Path(sys.argv[2]).write_text(key) if e['type']=='model_request' else None)
    await m.start();s=m.create_session();m.submit(s['id'],'abrupt process death','process-death-request')
    await asyncio.sleep(600)
asyncio.run(run())
'''
    process=subprocess.Popen([sys.executable,'-c',code,str(storage),str(ready)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        deadline=time.monotonic()+15
        while not ready.is_file() and time.monotonic()<deadline:
            assert process.poll() is None
            time.sleep(.03)
        assert ready.is_file()
    finally:
        process.kill();process.wait(timeout=10)
    key=ready.read_text();assert not (storage/'turns'/key/'summary.json').exists()
    async def scenario():
        provider=ScriptedProvider([final('恢复成功')]);m=ChatManager(storage,lambda *a:provider);await m.start();await asyncio.sleep(.03)
        assert m.turn(key)['state']=='INTERRUPTED'
        assert m.turn(key)['model_calls']==1
        assert not provider.requests
        m.resume(key);turn=await wait_turn(m,key)
        assert turn['state']=='COMPLETED' and turn['model_calls']==2
        assert turn['output_charged']>=4000  # unknown interrupted call is conservatively reserved
        await m.close()
    asyncio.run(scenario())


def test_worker_exception_is_not_success_or_raw_error(tmp_path):
    def broken(*args):raise RuntimeError('sensitive-provider-body-do-not-expose')
    async def scenario():
        m=ChatManager(tmp_path/'chat',broken);await m.start();s=m.create_session();a=m.submit(s['id'],'失败测试','worker-failure')
        turn=await wait_turn(m,a['id']);assert turn['state']=='FAILED';assert 'sensitive' not in turn['reason']
        await m.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('checkpoint', [[], {'format': True}, {'format': 1},
                                         {'format': 1, 'phase': 'ready', 'calls': -1, 'tool_calls': 0, 'output_charged': 0, 'resume_count': 0}])
def test_damaged_checkpoint_does_not_block_other_sessions(tmp_path, checkpoint):
    from agentharness.persistence import atomic_json

    async def scenario():
        provider = ScriptedProvider([final('其他会话正常')])
        manager = ChatManager(tmp_path/'chat', lambda *_: provider)
        broken = manager.submit(manager.create_session()['id'], '旧任务', 'broken-checkpoint')
        manager.store.write("UPDATE turns SET state='RUNNING' WHERE id=?", (broken['id'],))
        folder = manager.path(broken['id'])
        folder.mkdir()
        atomic_json(folder/'checkpoint.json', checkpoint)
        try:
            await manager.start()
            old = manager.turn(broken['id'])
            assert old['state'] == 'INTERRUPTED'
            assert old['reason'] == 'server_restarted_without_valid_checkpoint'
            assert not provider.requests
            good = manager.submit(manager.create_session()['id'], '新任务', 'healthy-session')
            assert (await wait_turn(manager, good['id']))['state'] == 'COMPLETED'
            assert len(provider.requests) == 1
        finally:
            await manager.close()

    asyncio.run(scenario())

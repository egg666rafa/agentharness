import asyncio
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import time

from fastapi.testclient import TestClient
import pytest

from agentharness.chat_web import create_app
from agentharness.config import ModelConfig
from agentharness.provider import Reply, ProviderFailure
from agentharness.sessions import ChatManager
from agentharness.workbench_gateway import Gateway, Wallet


SETTINGS = {'controller':{'profile':'deepseek','label':'测试主控'},
    'channels':{'a':{'profile':'deepseek','label':'主'},'b':{'profile':'relay','label':'备'}},
    'handles':{'deepseek':{'label':'DeepSeek','channels':['a','b']},'6.2-sol':{'label':'Sol','channels':['b']}}}
HEADERS = {'X-AgentHarness':'local'}


def post(client,path,value):
    return client.post('/api/'+path,json=value,headers=HEADERS)


def terminal(client,s,key):
    return wait_for(lambda: next((t for t in client.get('/api/sessions/'+s).json()['turns']
               if t['id']==key and t['state'] in {'COMPLETED','FAILED','LIMITED','CANCELLED'}),None))


def wait_for(check):
    end=time.monotonic()+12
    while time.monotonic()<end:
        got=check()
        if got:return got
        time.sleep(0.04)
    pytest.fail('state did not arrive within deadline')


def test_channel_opens_and_backup_takes_over_only_on_confirmed_no_send(tmp_path):
    manager=ChatManager(tmp_path/'instance',provider_factory=lambda *a:None)
    session=manager.create_session(None,'deepseek','general')['id']
    turn=manager.submit(session,'hello','request-abc')['id']
    wallet=Wallet(manager.store);wallet.init(turn,5,200)
    current=[100.0];seen=[];events=[]
    async def sleep(seconds):current[0]+=seconds
    gateway=Gateway(lambda:None,clock=lambda:current[0],sleep=sleep,jitter=lambda:0)
    async def invoke(route,timeout):
        seen.append(route)
        assert timeout.connect==5 and timeout.read==30
        if route=='a':raise ProviderFailure('connection',not_sent=True,transient=True)
        return Reply({'role':'assistant','content':'ok'},'stop','b',{'completion_tokens':5})
    async def run():
        await gateway.call(['a','b'],invoke,wallet,turn,'try',50,200,emit=lambda kind,**k:events.append((kind,k)))
        assert gateway.public('a','A')['state']=='open'
        assert gateway.public('b','B')['state']=='healthy'
        assert seen==['a','a','a','b']
        assert ('channel_changed',{'channel_id':'b','from_channel_id':'a'}) in events
        with pytest.raises(ProviderFailure,match='attempt_already_reserved'):
            wallet.reserve(turn,'try:3',5)
        async def uncertain(route,timeout):
            seen.append(route)
            raise ProviderFailure('provider_timeout',transient=True)
        with pytest.raises(ProviderFailure,match='provider_timeout'):
            await gateway.call(['a','b'],uncertain,wallet,turn,'unknown',50,200,emit=lambda *a,**k:None)
        assert seen[-1]=='b' and len(seen)==5
        with pytest.raises(ProviderFailure,match='shared_budget_exhausted'):
            wallet.reserve(turn,'forbidden',5)
        assert manager.store.one("SELECT charged FROM wb_charges WHERE attempt_id='unknown:0'")['charged']==50
        current[0]+=61
        assert gateway.public('a','A')['state']=='half_open'
    try:asyncio.run(run())
    finally:manager.store.close()


def test_opt_in_route_validates_mentions_and_non_opt_in_stays_unchanged(tmp_path):
    manager=ChatManager(tmp_path/'instance',provider_factory=lambda *a:None)
    with TestClient(create_app(manager,workbench_config=SETTINGS),base_url='http://127.0.0.1:8765') as c:
        c.get('/')
        assert c.get('/api/index').json()['workbench']['version']==1
        s=post(c,'sessions',{}).json()['id']
        route=f'sessions/{s}/messages';base={'message':'@deepseek 请总结','request_id':'a-test-id'}
        assert post(c,route,{**base,'orchestration':{'mentions':['6.2-sol']}}).status_code==400
        assert post(c,route,{**base,'orchestration':{'mentions':['deepseek'],'write_paths':['../foo.py']}}).status_code==400
        assert post(c,route,{**base,'orchestration':{'mentions':['deepseek'],'write_paths':['foo.py']}}).status_code==400
        assert post(c,route,{**base,'orchestration':{'mentions':['deepseek'],'file_delivery_gate':True}}).status_code==400
        assert c.get('/api/sessions/'+s).json()['turns']==[]
    ordinary=ChatManager(tmp_path/'ordinary',provider_factory=lambda *a:None)
    with TestClient(create_app(ordinary),base_url='http://127.0.0.1:8765') as c:
        c.get('/')
        s=post(c,'sessions',{}).json()['id']
        assert post(c,f'sessions/{s}/messages',{**base,'orchestration':{'mentions':['deepseek']}}).status_code==400
        assert 'workbench' not in c.get('/api/index').json()


def test_real_worktree_patches_candidate_only_and_contains_failed_sibling(tmp_path):
    repo=tmp_path/'original';repo.mkdir()
    def git(*args):return subprocess.check_output(['git','-C',str(repo),*args],text=True).strip()
    git('init','-q');git('config','user.email','dev@example.test');git('config','user.name','Local Test')
    (repo/'main.py').write_text('VALUE = 1\n',encoding='utf8',newline='\n')
    (repo/'notes.md').write_text('# Old\n',encoding='utf8',newline='\n')
    git('add','.');git('commit','-qm','fixture')
    (repo/'notes.md').write_text('# Uncommitted original\n',encoding='utf8',newline='\n')
    starting_status=git('status','--porcelain')
    observed=[]
    plan=[{'handle':'deepseek','goal':'Update value','read_paths':[],'write_paths':['main.py']},
          {'handle':'6.2-sol','goal':'Review the note','read_paths':['notes.md'],'write_paths':[]}]
    patch='--- a/work/main.py\n+++ b/work/main.py\n@@ -1 +1 @@\n-VALUE = 1\n+VALUE = 2\n'
    class Script:
        def __init__(self,cfg):self.model=cfg.model
        async def complete(self,messages,tools,tokens,timeout):
            if messages[0]['content'].startswith('You are the turn controller'):
                v=plan
            else:
                prompt=json.loads(messages[-1]['content']);observed.append((self.model,prompt))
                if prompt['goal']=='Review the note' and self.model!='deepseek-flash':
                    raise ProviderFailure('provider_timeout',transient=True)
                v={'summary':'node summary','patch':patch if prompt['write_paths'] else None}
            return Reply({'role':'assistant','content':json.dumps(v)},'stop',self.model,{'completion_tokens':22})
        async def complete_stream(self,messages,tools,tokens,timeout,on_delta):
            assert '宿主编排收据' in messages[0]['content']
            on_delta('controller reply')
            return Reply({'role':'assistant','content':'controller reply'},'stop',self.model,{'completion_tokens':8})
    manager=ChatManager(tmp_path/'instance',provider_factory=lambda turn,config:Script(config))
    assert manager.config('deepseek').model=='deepseek-flash'
    with TestClient(create_app(manager,workbench_config=SETTINGS),base_url='http://127.0.0.1:8765') as c:
        c.get('/')
        ws=post(c,'workspaces',{'path':str(repo)}).json()['id']
        s=post(c,'sessions',{'workspace_id':ws}).json()['id']
        message={'message':'@deepseek update main.py; @6.2-sol review notes.md','request_id':'a-test-id',
                 'orchestration':{'mentions':['deepseek','6.2-sol'],'write_paths':['main.py'],'file_delivery_gate':False}}
        r=post(c,f'sessions/{s}/messages',message);assert r.status_code==200,r.text
        key=r.json()['id']
        assert post(c,f'sessions/{s}/messages',message).json()['id']==key
        t=terminal(c,s,key);assert t['state']=='COMPLETED',t['reason']
        written,failed=t['workbench']['delegations']
        assert written['state']=='COMPLETED' and written['delivery']['status']=='not_checked',written
        assert written['delivery']['actual']==['main.py']
        assert failed['state']=='FAILED' and 'takeover_node' in failed['allowed_actions']
        assert any(p['sources']=={'notes.md':'# Old\n'} for _,p in observed)
        refs=written['delivery']
        assert c.get(f'/api/turns/{key}/workbench-artifact',params={'path':refs['diff_ref']}).json()['lines'][-1]['text']=='+VALUE = 2'
        action={'action':'takeover_node','node_id':failed['id'],'expected_attempt':1,'request_id':'action-01','handle':'deepseek'}
        r=post(c,f'turns/{key}/workbench-actions',action);assert r.status_code==200,r.text
        assert post(c,f'turns/{key}/workbench-actions',action).status_code==200
        assert post(c,f'turns/{key}/workbench-actions',dict(action,request_id='action-02')).status_code==400
        def repaired():
            n=c.get('/api/sessions/'+s).json()['turns'][-1]['workbench']['delegations'][1]
            return n if n['state']=='COMPLETED' else None
        assert wait_for(repaired)['attempt']==2
        assert manager.store.one('SELECT COUNT(*) n FROM wb_charges WHERE turn_id=?',(key,))['n']==5
    assert git('status','--porcelain')==starting_status
    assert git('worktree','list','--porcelain').count('worktree ')==1
    assert (repo/'main.py').read_text()=='VALUE = 1\n'

def test_workbench_sse_disconnect_reconnect_keeps_run_and_health(tmp_path):
    import socket
    import threading
    import httpx
    import uvicorn

    class Script:
        async def complete(self,messages,tools,tokens,timeout):
            if messages[0]['content'].startswith('You are the turn controller'):
                items=[{'handle':'deepseek','goal':'isolated failure','read_paths':[],'write_paths':[]}]
                return Reply({'role':'assistant','content':json.dumps(items)},'stop','script',{'completion_tokens':4})
            await asyncio.sleep(.60)
            raise ProviderFailure('provider_timeout',transient=True)
        async def complete_stream(self,messages,tools,tokens,timeout,on_delta):
            for _ in range(8):
                on_delta('controller is emitting text')
                await asyncio.sleep(.18)
            return Reply({'role':'assistant','content':'still succeeds'},'stop','script',{'completion_tokens':20})
    manager=ChatManager(tmp_path/'sse',provider_factory=lambda *a:Script())
    sock=socket.socket();sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    server=uvicorn.Server(uvicorn.Config(create_app(manager,port,workbench_config=SETTINGS),log_level='error'))
    thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True);thread.start()
    def frames(response):
        packet={}
        for line in response.iter_lines():
            if ': ' in line and not line.startswith(':'):
                k,v=line.split(': ',1);packet[k]=v
            elif not line and 'event' in packet:
                yield packet['event'],json.loads(packet['data']);packet={}
    try:
        wait_for(lambda:server.started)
        with httpx.Client(base_url=f'http://127.0.0.1:{port}',trust_env=False,timeout=4) as c:
            assert c.get('/').status_code==200
            sid=post(c,'sessions',{}).json()['id']
            req={'message':'@deepseek isolate failure','request_id':'a-test-id','orchestration':{'mentions':['deepseek']}}
            tid=post(c,f'sessions/{sid}/messages',req).json()['id']
            path=f'/api/sessions/{sid}/events'
            with c.stream('GET',path) as response:
                cursor=frames(response);kind,data=next(cursor)
                assert kind=='snapshot' and data['turns'][0]['id']==tid
                for kind,data in cursor:
                    if kind=='workbench.metrics' and data['output_tps'] is not None:break
                else:pytest.fail('missing live metrics')
                assert data['source']=='estimated'
            terminal(c,sid,tid)
            with c.stream('GET',path,headers={'Last-Event-ID':'0'}) as response:
                kind,snapshot=next(frames(response))
                assert kind=='snapshot' and snapshot['turns'][0]['response']=='still succeeds'
                assert snapshot['turns'][0]['workbench']['delegations'][0]['state']=='FAILED'
    finally:
        server.should_exit=True;thread.join(6)
        assert not thread.is_alive()


@pytest.mark.parametrize('out_of_scope',[False,True])
def test_scoped_worktree_routes_real_bytes_to_independent_gate(tmp_path,out_of_scope):
    from types import SimpleNamespace
    from agentharness import workbench_git as git
    from agentharness.control import RunControl
    repo=tmp_path/'repo';repo.mkdir()
    def cmd(*args):return subprocess.check_output(['git','-C',str(repo),*args])
    cmd('init','-q');cmd('config','user.email','test@example.test');cmd('config','user.name','Fixture')
    (repo/'main.py').write_bytes(b'print(1)\n');(repo/'extra.py').write_bytes(b'print(9)\n')
    cmd('add','.');cmd('commit','-qm','initial');base=git.baseline(repo)
    root=tmp_path/'host';root.mkdir();mirror=git.mirror(root,repo,base)
    node=root/'attempt';node.mkdir();tree=git.create(mirror,node,'ah/test',base)
    inputs=root/'inputs';inputs.mkdir()
    observed=[]
    class Verifier:
        ready=True
        last_cleanup_confirmed=None
        def fork(self):return self
        async def run(self,command,work,timeout):
            observed.append((work/'main.py').read_bytes())
            assert sorted(p.name for p in work.iterdir())==['.ah-case.json','main.py']
            self.last_cleanup_confirmed=True
            return {'exit_code':0,'output':'2'}
    manager=SimpleNamespace(storage=root,execution=Verifier())
    before=git.read_files(tree,['main.py'])
    patch='--- a/work/main.py\n+++ b/work/main.py\n@@ -1 +1 @@\n-print(1)\n+print(2)\n'
    if out_of_scope:patch+='--- a/work/extra.py\n+++ b/work/extra.py\n@@ -1 +1 @@\n-print(9)\n+print(3)\n'
    observed_steps=[]
    result=asyncio.run(git.candidate(manager,tree,node,root/'evidence','raw/n1',base,['main.py'],before,patch,
                       {'entry':'main.py','cases':{'sample':[{},2]}},lambda s:observed_steps.append(dict(s)),RunControl()))
    assert observed_steps[0]['status']=='pending'
    assert result['status']==('blocked' if out_of_scope else 'passed'),result
    assert observed==([] if out_of_scope else [b'print(2)\n'])
    assert (tree/'main.py').read_bytes()==(b'print(1)\n' if out_of_scope else b'print(2)\n')
    assert (tree/'extra.py').read_bytes()==(repo/'extra.py').read_bytes()==b'print(9)\n'
    assert (repo/'main.py').read_bytes()==b'print(1)\n'

def test_gate_cannot_promote_controller_text_to_accepted_delivery(tmp_path):
    from agentharness.model_workbench import Workbench
    manager=ChatManager(tmp_path/'instance',provider_factory=lambda *a:None)
    manager.workbench=Workbench(manager,SETTINGS)
    try:
        sid=manager.create_session(None,'deepseek','general')['id']
        row=manager.submit(sid,'fixture','gate-check')
        frozen=json.loads(row['preferences'])
        frozen['workbench_contract']={'preset':{'entry':'main.py'}}
        manager.store.write('UPDATE turns SET preferences=? WHERE id=?',(json.dumps(frozen),row['id']))
        manager._finish(row['id'],{'state':'COMPLETED','reason':'test_report','model_final':'claimed complete',
                                    'model_calls':1,'tool_calls':0})
        after=manager.turn(row['id'])
        assert after['state']=='FAILED'
        assert after['reason']=='workbench_file_delivery_not_accepted'
        assert after['response']=='claimed complete'
    finally:
        manager.store.close()
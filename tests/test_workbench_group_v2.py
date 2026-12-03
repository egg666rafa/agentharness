import asyncio
from copy import deepcopy
from io import BytesIO
import json
import tarfile

from fastapi.testclient import TestClient
import pytest

from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.control import RunControl
from agentharness.provider import ProviderFailure,Reply
from agentharness.sessions import ChatManager
from agentharness.workbench_node_tools import NodeTools,TEST_COMMAND
from agentharness.workbench_repo import parse_repo,snapshot
from test_model_workbench import post,terminal
from test_workbench_relay_pilot import CONFIG


def test_failure_drops_partial_and_cross_family_receives_public_context(monkeypatch,tmp_path):
    monkeypatch.setenv('AH_WORKBENCH_SIDECAR_KEY','fixture-key')
    cfg={**deepcopy(CONFIG),'sidecar':{'daily_output_tokens':120000}}
    seen=[]
    def reply(text):return Reply({'role':'assistant','content':text},'stop','fixture',{'prompt_tokens':7,'completion_tokens':8,'total_tokens':15})
    class Provider:
        def __init__(self,message):self.message=message
        async def complete(self,messages,tools,*_):
            content=json.loads(messages[-1]['content']);seen.append(content)
            if 'task' in content:
                return reply(json.dumps([{'handle':h,'goal':'work','read_paths':[],'write_paths':[]} for h in content['handles']]))
            return reply('{"summary":"card milestone","patch":null}')
        async def complete_stream(self,messages,tools,tokens,timeout,on_delta):
            seen.append([dict(m) for m in messages])
            if self.message=='please break':
                on_delta('PARTIAL-MUST-NOT-LEAK');raise ProviderFailure('malformed_stream_response')
            assert 'PARTIAL-MUST-NOT-LEAK' not in json.dumps(messages)
            assert all(m['role']!='tool' and not m.get('tool_calls') for m in messages)
            return reply('ok')
    m=ChatManager(tmp_path/'data',limits=Limits(max_output_tokens=512,total_output_tokens=10000,max_model_calls=16),
                  provider_factory=lambda t,c:Provider(t['message']))
    with TestClient(create_app(m,workbench_config=cfg),base_url='http://127.0.0.1:8765') as c:
        c.get('/');sid=post(c,'sessions',{}).json()['id']
        def run(text,request_id,mentions=()):
            response=post(c,f'sessions/{sid}/messages',{'message':text,'request_id':request_id,'orchestration':{'mentions':list(mentions)}})
            assert response.status_code==200,response.text
            return terminal(c,sid,response.json()['id'])
        assert run('@sol initial task','first-public-turn',['sol'])['state']=='COMPLETED'
        failed=run('please break','bad-stream-turn')
        assert failed['state']=='FAILED' and not failed['response'] and not failed['partial']
        assert run('你好','after-failure-turn')['state']=='COMPLETED'
        assert run('@sol continue','sol-followup',['sol'])['state']=='COMPLETED'
        node=next(item for item in reversed(seen) if isinstance(item,dict) and item.get('own_previous_card'))
        assert node['own_previous_card']=='card milestone'
        assert [row['user'] for row in node['public_timeline']]==['@sol initial task','please break','你好']
        assert node['public_timeline'][1]=={'user':'please break','outcome':'not_completed'}


def test_node_atomic_tools_scope_staging_and_disposable_test(tmp_path):
    class Execution:
        ready=True
        def fork(self):return self
        async def run(self,cmd,root,timeout):
            assert cmd==TEST_COMMAND and timeout==18 and not (root/'.git').exists()
            assert (root/'answer.py').read_text()=='VALUE = 2\n'
            assert (root/'tests/test_answer.py').read_text()=='trusted test\n'
            (root/'answer.py').write_text('tamper')
            return {'exit_code':0,'output':'ok','truncated':False}
    m=ChatManager(tmp_path/'state',execution=Execution(),provider_factory=lambda *a:None)
    node=tmp_path/'node';node.mkdir()
    before={'answer.py':'VALUE = 1\n','tests/test_answer.py':'trusted test\n'}
    tools=NodeTools(m,node,before,['answer.py'],RunControl(),checks=True,remote={'files':{'README.md':'external text'}})
    async def run():
        assert await tools.call('write_file',{'path':'../escape.py','content':'no'})=={'error':'write_scope_or_size_denied'}
        assert await tools.call('write_file',{'path':'tests/test_answer.py','content':'no'})=={'error':'write_scope_or_size_denied'}
        assert await tools.call('apply_patch',{'patch':'--- a/work/tests/test_answer.py\n+++ b/work/tests/test_answer.py\n@@ -1 +1 @@\n-trusted test\n+untrusted\n'})=={'error':'patch_out_of_scope'}
        assert await tools.call('write_file',{'path':'answer.py','content':'VALUE = 2'})=={'path':'answer.py','status':'staged'}
        assert (await tools.call('search_code',{'query':'VALUE'}))['matches'][0]['text']=='VALUE = 2'
        assert (await tools.call('repo_read',{'path':'README.md'}))=={'text':'external text'}
        assert (await tools.call('run_checks',{'cmd':'arbitrary'}))['error']=='tool_or_arguments_denied'
        assert (await tools.call('run_checks',{}))['exit_code']==0
        assert (await tools.call('read_file',{'path':'answer.py'}))['text']=='VALUE = 2\n'
    asyncio.run(run())
    assert '+VALUE = 2' in tools.patch() and not list(node.glob('check-*'))
    assert not (tmp_path/'escape.py').exists()
    m.store.close()


def test_pinned_repo_snapshot_reads_text_and_rejects_links_and_traversal():
    sha='a'*40
    assert parse_repo('/repo-fetch sample/repo@'+sha+'\n@sol read')==('sample','repo',sha)
    with pytest.raises(ValueError):parse_repo('/repo-fetch sample/repo@main')
    def bundle(name,link=False):
        out=BytesIO()
        with tarfile.open(fileobj=out,mode='w:gz') as tar:
            info=tarfile.TarInfo(f'repo-{sha}/{name}')
            if link:info.type=tarfile.SYMTYPE;info.linkname='/outside';tar.addfile(info)
            else:info.size=3;tar.addfile(info,BytesIO(b'abc'))
        return out.getvalue()
    assert snapshot(bundle('README.md'),'repo',sha)=={'README.md':'abc'}
    assert snapshot(bundle('.env'),'repo',sha)=={}
    for data in (bundle('../README.md'),bundle('link.md',True)):
        with pytest.raises(ValueError):snapshot(data,'repo',sha)


def test_staged_tool_write_is_replayed_into_candidate_never_source(tmp_path,monkeypatch):
    import subprocess
    from pathlib import Path
    def git(root,*args):
        return subprocess.run(['git','-C',str(root),*args],capture_output=True,check=True).stdout
    monkeypatch.setenv('AH_WORKBENCH_SIDECAR_KEY','fixture-key')
    source=tmp_path/'source'; source.mkdir(); git(source,'init');
    (source/'answer.py').write_bytes(b'VALUE = 1\n')
    git(source,'add','answer.py');git(source,'-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','initial')
    before=git(source,'rev-parse','HEAD')
    cfg={**deepcopy(CONFIG),'sidecar':{'daily_output_tokens':120000}}
    def reply(text):return Reply({'role':'assistant','content':text},'stop','fixture',{'prompt_tokens':7,'completion_tokens':8,'total_tokens':15})
    class Provider:
        async def complete(self,messages,tools,*_):
            if messages[0]['content'].startswith('You are the turn controller'):
                return reply('[{"handle":"sol","goal":"update","read_paths":["answer.py"],"write_paths":["answer.py"]}]')
            if messages[-1]['role']=='tool':
                assert json.loads(messages[-1]['content'])=={'status':'staged','path':'answer.py'}
                return reply('{"summary":"changed sample","patch":null}')
            return Reply({'role':'assistant','content':None,'tool_calls':[{'id':'write1','type':'function',
                'function':{'name':'write_file','arguments':'{"path":"answer.py","content":"VALUE = 2"}'}}]},
                'tool_calls','fixture',{'prompt_tokens':7,'completion_tokens':8,'total_tokens':15})
        async def complete_stream(self,messages,tools,*_):
            assert all('VALUE = 2' not in (m.get('content') or '') for m in messages)
            assert all(m['role']!='tool' for m in messages)
            return reply('candidate available')
    manager=ChatManager(tmp_path/'data',limits=Limits(max_output_tokens=512,total_output_tokens=6400,max_model_calls=10),provider_factory=lambda *a:Provider())
    with TestClient(create_app(manager,workbench_config=cfg),base_url='http://127.0.0.1:8765') as c:
        c.get('/');ws=post(c,'workspaces',{'path':str(source)}).json()
        sid=post(c,'sessions',{'workspace_id':ws['id']}).json()['id']
        out=post(c,f'sessions/{sid}/messages',{'message':'@sol update answer.py','request_id':'stage-private-test',
                  'orchestration':{'mentions':['sol'],'write_paths':['answer.py']}})
        assert out.status_code==200,out.text
        key=out.json()['id'];result=terminal(c,sid,key)
        assert result['state']=='COMPLETED', result['reason']
        node=result['workbench']['delegations'][0]
        assert node['state']=='COMPLETED',node
        assert node['delivery']['actual']==['answer.py'] and node['delivery']['status']=='not_checked'
        candidate=next((manager.storage/'workbench'/key/'delegations').glob('*/attempt-1/worktree/answer.py'))
        assert candidate.read_bytes()==b'VALUE = 2\n'
        assert (source/'answer.py').read_bytes()==b'VALUE = 1\n' and git(source,'rev-parse','HEAD')==before

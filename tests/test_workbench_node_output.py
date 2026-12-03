"""Zero-token final-card contract tests; never fetch an upstream model."""
from copy import deepcopy
import json
import subprocess

from fastapi.testclient import TestClient
import pytest

from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.provider import Reply
from agentharness.sessions import ChatManager
from agentharness.workbench_node_tools import NodeTools
from test_model_workbench import post, terminal
from test_workbench_relay_pilot import CONFIG


METERED = {'prompt_tokens':83,'completion_tokens':74,'total_tokens':157}


def final(text, *, finish='stop', usage=METERED, **extra):
    return Reply({'role':'assistant','content':text,**extra},finish,'fixture',usage)


@pytest.fixture
def run_node(monkeypatch,tmp_path):
    monkeypatch.setenv('AH_WORKBENCH_SIDECAR_KEY','fixture-key')
    config={**deepcopy(CONFIG),'sidecar':{'daily_output_tokens':120_000}}

    def run(reply, *, source=None, preceding=None):
        seen=[]
        target=['answer.py'] if source else []

        class Provider:
            async def complete(self,messages,specs,*_):
                if messages[0]['content'].startswith('You are the turn controller'):
                    return final(json.dumps([{'handle':'deepseek','goal':'fixture','read_paths':target,'write_paths':target}]))
                seen.append(messages[-1]['role'])
                if preceding is not None and messages[-1]['role']=='user':
                    assert specs
                    return preceding
                return reply

            async def complete_stream(self,messages,tools,*_):
                system=next(m['content'] for m in messages if '宿主编排收据' in (m.get('content') or ''))
                seen.append(json.loads(system.split('不得重做节点的写入。',1)[1].split(']\n',1)[1].splitlines()[0]))
                return final('controller done')

        manager=ChatManager(tmp_path/'data',limits=Limits(max_output_tokens=512,total_output_tokens=6000,max_model_calls=16),
                            provider_factory=lambda *_:Provider())
        with TestClient(create_app(manager,workbench_config=config),base_url='http://127.0.0.1:8765') as client:
            client.get('/')
            ws={'workspace_id':post(client,'workspaces',{'path':str(source)}).json()['id']} if source else {}
            sid=post(client,'sessions',ws).json()['id']
            response=post(client,f'sessions/{sid}/messages',{'message':'@deepseek review','request_id':'output-test-fixture',
                'orchestration':{'mentions':['deepseek'],'write_paths':target}})
            assert response.status_code==200,response.text
            key=response.json()['id'];turn=terminal(client,sid,key)
            charges=manager.store.rows("SELECT status,charged,output_cap FROM wb_charges WHERE turn_id=? AND attempt_id LIKE 'n1-1:%'",(key,))
        folder=manager.storage/'workbench'/key/'delegations'/'n1'/'attempt-1'
        return turn['workbench']['delegations'][0], charges[0], folder, seen

    return run


@pytest.mark.parametrize('body,mode,display',[
    ('{"summary":"正常","patch":null}','standard','正常'),
    ('结果如下：\n```json\n{"summary":"已核对"}\n```\n供参考。','normalized','已核对'),
    ('结果：{"summary":"没有围栏","patch":null}，见上。','normalized','没有围栏'),
    ('{"summary":"缺可选字段"}','normalized','缺可选字段'),
    ('供参考：\n第一点\n第二点 <script>不可执行</script>','plain_text','供参考：\n第一点\n第二点 <script>不可执行</script>'),
    ('两个对象 {"summary":"1"} 和 {"summary":"2"}','plain_text','两个对象 {"summary":"1"} 和 {"summary":"2"}'),
    ('甲'*5000,'plain_text','甲'*4000+'\n…（已截断）'),
],ids=['standard','fenced','prose','missing-patch','plain','ambiguous','bounded'])
def test_readonly_deepseek_card_delivery(run_node,body,mode,display):
    node,charge,folder,seen=run_node(final(body,reasoning_content='PRIVATE_REASONING_FIXTURE'))
    assert (node['state'],node['output_mode'],node['summary'])==('COMPLETED',mode,display)
    assert not node.get('delivery') and node['allowed_actions']==['collect_bad_case']
    assert (charge['status'],charge['charged'])==('reported',74)
    assert (folder/'archive.json').is_file()
    archive=''.join(p.read_text(encoding='utf-8') for p in (folder/'context').glob('*.txt'))
    assert 'PRIVATE_REASONING_FIXTURE' not in archive
    assert seen[-1]['nodes'][0]['summary']==display[:500]


@pytest.mark.parametrize('reply,reason',[
    (final('仍有内容',finish='tool_calls'),'node_finish_not_stop'),
    (final('不完整',tool_calls=[{'id':'broken'}]),'node_tool_response_contract'),
    (final('不完整',finish='length',tool_calls=[{'id':'broken'}]),'node_tool_response_contract'),
    (final('不完整',tool_calls={}),'node_tool_response_contract'),
    (final('  '),'node_invalid_final_text'),
    (final('说明：```json\n{"summary":"无权写入","patch":"diff"}\n```'),'node_patch_must_use_private_tools'),
    (final('正文有内容但用量缺失',usage=None),'missing_reported_usage'),
])
def test_billing_protocol_and_inline_write_remain_closed(run_node,reply,reason):
    node,charge,folder,_=run_node(reply)
    assert (node['state'],node['reason_code'])==('FAILED',reason)
    assert not {'output_mode','summary','delivery'} & set(node)
    if reason=='missing_reported_usage':
        assert charge['status']=='unknown' and charge['charged']==charge['output_cap']>0
        assert not (folder/'archive.json').exists()


def test_readonly_tool_batch_cannot_write(monkeypatch,run_node):
    called=[]
    async def forbidden(*_):
        called.append(True)
        raise AssertionError('tool should not execute')
    monkeypatch.setattr(NodeTools,'call',forbidden)
    node,*_=run_node(final('正文',finish='tool_calls',tool_calls=[{'id':'try_write','type':'function',
        'function':{'name':'write_file','arguments':'{"path":"answer.py","content":"bad"}'}}]))
    assert node['state']=='FAILED' and not called
    assert 'output_mode' not in node


@pytest.mark.parametrize('invalid',['文件改好了。','{"summary":"文件改好了"}'])
def test_staged_write_needs_strict_final_contract(run_node,tmp_path,invalid):
    source=tmp_path/'source';source.mkdir()
    def git(*args):
        subprocess.run(['git','-C',str(source),*args],check=True,capture_output=True)
    git('init');(source/'answer.py').write_bytes(b'VALUE = 1\n');git('add','answer.py')
    git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-m','initial')
    staged=final(None,finish='tool_calls',tool_calls=[{'id':'write1','type':'function',
        'function':{'name':'write_file','arguments':'{"path":"answer.py","content":"VALUE = 2"}'}}])
    node,_,folder,seen=run_node(final(invalid),source=source,preceding=staged)
    assert seen[:2]==['user','tool']
    assert node['state']=='FAILED' and not {'output_mode','summary','delivery'} & set(node)
    assert (folder/'archive.json').is_file()
    assert (folder/'worktree'/'answer.py').read_bytes()==b'VALUE = 1\n'
    assert (source/'answer.py').read_bytes()==b'VALUE = 1\n'


def test_readonly_length_preserves_full_text_without_finishing(run_node):
    body='very long code\n' * 600
    node,charge,_,_=run_node(final(body,finish='length'))
    assert node['state']=='LIMITED' and node['reason_code']=='model_output_truncated'
    assert node['partial_output']==body and 'summary' not in node
    assert charge['status']=='reported'

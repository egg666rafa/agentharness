"""Protocol doubles test host decisions, not real LLM or Docker ability."""
import asyncio
import copy
import json
from pathlib import Path
import pytest
from agentharness.config import Limits,ModelConfig
from agentharness.context import ContextSettings
from agentharness.control import RunControl,RunPaused
from agentharness.delivery import chat_task,validate
from agentharness.persistence import read_atomic_json,atomic_json
from agentharness.preferences import Preferences,model_key
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure
from agentharness.verification import WorkVersions,tree,restore_preview,restore_version
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider,call,tool_reply,final

SPEC={'kind':'python_unittest','test_dir':'tests','repair_attempts':2}
SOURCE='def add(a,b):\n    return a - b\n'
FIXED='def add(a,b):\n    return a + b\n'
TEST='import unittest\nfrom module import add\nclass Check(unittest.TestCase):\n def test_sum(self): self.assertEqual(add(2,3),5)\n'

class Backend:
    ready=True
    last_cleanup_confirmed=True
    def __init__(self):self.calls=[]
    async def run(self,command,root,timeout):
        self.calls.append((command,Path(root),timeout))
        assert command=='python -I .ah-verify-runner.py 2>&1'
        ok=(Path(root)/'module.py').read_text(encoding='utf8')==FIXED
        return {'exit_code':0 if ok else 1,'output':'AH_ACCEPTANCE_RESULT='+json.dumps({'tests':1,'passed':ok}), 'truncated':False}

def setup(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir();work=tmp_path/'work';work.mkdir();(work/'module.py').write_text(SOURCE,encoding='utf8');(work/'tests').mkdir();(work/'tests/test_sum.py').write_text(TEST,encoding='utf8')
    return inputs,work

def runtime(tmp_path,provider,backend=None,spec=None,**kwargs):
    inputs,work=setup(tmp_path)
    r=Runtime(provider,inputs,tmp_path/'run',task=chat_task(spec or SPEC),work_root=str(work),execution=backend or Backend(),live=False,**kwargs)
    return r,work

@pytest.mark.parametrize('bad',[{'kind':'python_unittest','test_dir':'../x'}, {'kind':'python_unittest','test_dir':'tests','command':'rm'},
 {'kind':'python_unittest','test_dir':'/x'}, {'kind':'python_unittest','test_dir':'tests','repair_attempts':True},
 {'kind':'python_unittest','test_dir':'tests','repair_attempts':4}, {'kind':'python_unittest','test_dir':3}])
def test_invalid_gate_spec(bad):
    with pytest.raises(ValueError):validate(bad)

def test_repair_feedback_then_verified_version_in_same_budget(tmp_path):
    class P(ScriptedProvider):
        async def complete(self,messages,tools,*a):
            if len(self.requests)==1:
                assert '宿主独立验收反馈' in messages[-1]['content']
                assert json.loads(messages[-1]['content'].split('\n')[1])['exit_code']==1
                (tmp_path/'work/module.py').write_text(FIXED,encoding='utf8')
            return await super().complete(messages,tools,*a)
    provider=P([final('第一次声称完成'),final('修复后再次提交')]);r,work=runtime(tmp_path,provider)
    original=(work/'module.py').read_bytes()
    result=asyncio.run(r.run());assert result['state']=='COMPLETED'
    assert result['model_calls']==2 and result['tool_calls']==2
    cp=read_atomic_json(tmp_path/'run/checkpoint.json');gate=cp['delivery_state']
    assert gate['stage']=='committed' and gate['repairs']==1 and gate['attempts']==2
    store=WorkVersions(tmp_path/'run');assert store.read(gate['baseline_version'])[1]['module.py']==original
    assert store.read(gate['verified_version'])[1]['module.py']==(work/'module.py').read_bytes()
    assert all(root!=work for _,root,_ in r.execution.calls)
    assert all('不授予新权限' in request[0]['content'] for request in provider.requests)

def test_failed_acceptance_cannot_commit_and_repairs_are_bounded(tmp_path):
    r,_=runtime(tmp_path,ScriptedProvider([final(),final(),final()]))
    result=asyncio.run(r.run());g=result['delivery_state']
    assert result['state']=='FAILED' and result['reason']=='artifact_verification_failed'
    assert g['attempts']==3 and g['repairs']==2 and g['verified_version'] is None
    assert result['verification']['status']=='FAIL'

def test_frozen_tests_cannot_be_replaced(tmp_path):
    class P(ScriptedProvider):
        async def complete(self,*a):
            (tmp_path/'work/tests/test_sum.py').write_text('import unittest\n',encoding='utf8')
            return await super().complete(*a)
    backend=Backend();r,_=runtime(tmp_path,P([final()]),backend=backend,spec={**SPEC,'repair_attempts':0})
    result=asyncio.run(r.run());assert result['state']=='FAILED' and not backend.calls
    assert '冻结测试目录' in result['verification']['errors'][0]

def test_zero_tests_and_missing_result_do_not_pass(tmp_path):
    class B(Backend):
        async def run(self,*a):return {'exit_code':0,'output':'AH_ACCEPTANCE_RESULT={"tests":0,"passed":true}','truncated':False}
    r,_=runtime(tmp_path,ScriptedProvider([final()]),backend=B(),spec={**SPEC,'repair_attempts':0})
    assert asyncio.run(r.run())['state']=='FAILED'

def test_missing_acceptance_files_prevents_any_model_call(tmp_path):
    r,w=runtime(tmp_path,ScriptedProvider([final()]));(w/'tests/test_sum.py').unlink()
    result=asyncio.run(r.run());assert result['state']=='FAILED' and result['model_calls']==0
    assert result['reason']=='tool_verification_unavailable'

def test_unknown_or_permission_failure_still_stops(tmp_path):
    class B(Backend):
        async def run(self,*a):raise ToolFailure('path_denied','no')
    r,_=runtime(tmp_path,ScriptedProvider([final()]),backend=B())
    result=asyncio.run(r.run());assert result['reason']=='tool_path_denied' and result['model_calls']==1

def test_cleanup_uncertainty_stops_without_repair(tmp_path):
    class B(Backend):
        async def run(self,*a):self.last_cleanup_confirmed=False;raise ToolFailure('tool_timeout','timeout')
    r,_=runtime(tmp_path,ScriptedProvider([final()]),backend=B())
    result=asyncio.run(r.run());assert result['state']=='FAILED' and result['reason']=='tool_sandbox_cleanup_failed'
    assert result['delivery_state']['repairs']==0 and not r.execution.ready

def test_pass_receipt_identifies_bytes_actually_verified(tmp_path, monkeypatch):
    inputs, work = setup(tmp_path)
    outputs = tmp_path/'outputs'; outputs.mkdir()
    run = tmp_path/'run'; run.mkdir()
    tools = WorkspaceTools(inputs,outputs,get_task('chat').policy,work_root=work)
    versions = WorkVersions(run)
    baseline = versions.freeze(tools,SPEC)
    module = work/'module.py'
    module.write_text(FIXED,encoding='utf8')
    intended, expected_bytes = tree(tools)
    backend = Backend()
    capture = versions.capture

    def concurrent_edit_at_second_read(tools):
        # A transient edit is visible only to the extra capture, not to the
        # bytes copied into the verifier or the post-run live-work check.
        module.write_text(SOURCE,encoding='utf8')
        try:
            return capture(tools)
        finally:
            module.write_text(FIXED,encoding='utf8')

    monkeypatch.setattr(versions,'capture',concurrent_edit_at_second_read)
    receipt = asyncio.run(versions.verify(tools,SPEC,baseline,backend,RunControl(),10,1))
    assert receipt['passed'] and len(backend.calls) == 1
    assert (backend.calls[0][1]/'module.py').read_bytes() == expected_bytes['module.py']
    assert versions.read(receipt['candidate_version']) == (intended,expected_bytes)
    assert receipt['candidate_version'] != baseline
    saved = next((run/'verification').glob('attempt-*/result.json'))
    assert read_atomic_json(saved)['candidate_version'] == receipt['candidate_version']

def test_live_work_change_during_verifier_invalidates_candidate(tmp_path):
    class B(Backend):
        async def run(self,*a):
            (tmp_path/'work/module.py').write_text('external change',encoding='utf8')
            return {'exit_code':0,'output':'AH_ACCEPTANCE_RESULT={"tests":1,"passed":true}','truncated':False}
    r,_=runtime(tmp_path,ScriptedProvider([final()]),backend=B())
    result=asyncio.run(r.run());assert result['reason']=='tool_stale_file'
    assert result['delivery_state']['verified_version'] is None

def test_no_extra_model_request_when_budget_exhausted(tmp_path):
    r,_=runtime(tmp_path,ScriptedProvider([final()]),limits=Limits(max_steps=1,max_model_calls=1))
    result=asyncio.run(r.run());assert result['state']=='FAILED' and result['model_calls']==1

def test_verifier_obeys_tool_budget_without_starting(tmp_path):
    class P(ScriptedProvider):
        async def complete(self,*a):
            r.tool_calls=r.limits.max_tool_calls
            return await super().complete(*a)
    r,_=runtime(tmp_path,P([final()]))
    result=asyncio.run(r.run());assert result['state']=='LIMITED' and not r.execution.calls

def test_cancel_verification_no_commit(tmp_path):
    class B(Backend):
        async def run(self,*a):
            r.control.cancel();await asyncio.sleep(.1)
    r,_=runtime(tmp_path,ScriptedProvider([final()]),backend=B())
    result=asyncio.run(r.run());assert result['state']=='CANCELLED' and result['delivery_state']['verified_version'] is None

def test_resume_repair_boundary_keeps_attempt_budget_and_baseline(tmp_path):
    class Pause(ScriptedProvider):
        async def complete(self,*a):
            if len(self.requests)==1:raise RunPaused()
            return await super().complete(*a)
    r,work=runtime(tmp_path,Pause([final()]))
    first=asyncio.run(r.run());assert first['state']=='PAUSED'
    cp=read_atomic_json(tmp_path/'run/checkpoint.json');assert cp['delivery_state']['repairs']==1
    assert cp['phase']=='model_inflight'
    work.joinpath('module.py').write_text(FIXED,encoding='utf8')
    resumed=Runtime.from_checkpoint(ScriptedProvider([final()]),tmp_path/'run',execution=Backend())
    result=asyncio.run(resumed.run());assert result['state']=='COMPLETED'
    assert result['delivery_state']['repairs']==1 and result['delivery_state']['attempts']==2

def test_restore_cas_preserves_displaced_and_does_not_rewrite_history(tmp_path):
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final()]))
    s=m.create_session();work=m.work_root(s['id']);work.mkdir(parents=True,exist_ok=True)
    (work/'a.py').write_text('original',encoding='utf8')
    turn=m.submit(s['id'],'task','restore-case-001');folder=m.path(turn['id']);folder.mkdir();(folder/'artifacts').mkdir()
    tools=WorkspaceTools(m.storage/'inputs',folder/'artifacts',get_task('chat').policy,work_root=work)
    store=WorkVersions(folder);version=store.capture(tools)
    atomic_json(folder/'checkpoint.json',{'delivery_state':{'baseline_version':version,'verified_version':None}})
    m.store.write("UPDATE turns SET state='FAILED' WHERE id=?",(turn['id'],))
    (work/'a.py').write_text('changed',encoding='utf8');(work/'extra.md').write_text('keep backup',encoding='utf8')
    _,_,p=restore_preview(m,turn['id'],version)
    (work/'a.py').write_text('newer',encoding='utf8')
    with pytest.raises(ValueError,match='改变'):restore_version(m,turn['id'],version,p['expected_current'])
    _,_,p=restore_preview(m,turn['id'],version);out=restore_version(m,turn['id'],version,p['expected_current'])
    assert out['restored'] and (work/'a.py').read_text()=='original'
    journal=read_atomic_json(store.root/'restore-journal.json')
    assert Path(journal['displaced'],'a.py').read_text()=='newer'
    assert Path(journal['displaced'],'extra.md').read_text()=='keep backup'
    assert m.turn(turn['id'])['state']=='FAILED'
    m.store.close()

def test_explicit_compact_budget_independent_of_million_capacity(tmp_path):
    prefs=Preferences(tmp_path);doc=prefs.read();config=ModelConfig();key=model_key(config)
    doc['data']['models'][key]={'context_window':1000000,'keep_recent_tokens':32000,'compact_tokens':128000}
    prefs.save(doc['data'],doc['revision'])
    inputs=tmp_path/'inputs';inputs.mkdir();out=tmp_path/'out';out.mkdir();tools=WorkspaceTools(inputs,out,get_task('chat').policy)
    result=prefs.snapshot('general',None,tools,config,Limits())
    assert result['context_settings']['trigger_tokens']==128000
    assert result['context_settings']['keep_recent_tokens']==32000
    assert result['limits']['max_context_estimated_tokens']==900000

@pytest.mark.parametrize('cleanup_ok',[True,False])
def test_readonly_navigation_outer_timeout_only_recoverable_after_cleanup(tmp_path,cleanup_ok):
    from agentharness.dispatcher import ToolDispatcher
    from agentharness.control import RunControl
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy)
    class Control(RunControl):
        async def wait(self,*a):raise TimeoutError()
    dispatcher=ToolDispatcher(tools,get_task('chat').policy,Control())
    async def close():
        if not cleanup_ok:raise ToolFailure('browser_cleanup_failed','not confirmed')
    dispatcher.capabilities.close=close
    async def run():
        if cleanup_ok:
            outcome=await dispatcher.execute_async('browser_navigate',json.dumps({'url':'https://example.com'}),30)
            assert outcome.result['error']['code']=='web_source_unavailable' and outcome.error_action=='repair'
        else:
            with pytest.raises(ToolFailure,match='not confirmed'):await dispatcher.execute_async('browser_navigate',json.dumps({'url':'https://example.com'}),30)
    asyncio.run(run())

def test_click_timeout_is_not_softened_or_replayed(tmp_path):
    from agentharness.dispatcher import ToolDispatcher
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy)
    class Control(RunControl):
        async def wait(self,*a):raise TimeoutError()
    d=ToolDispatcher(tools,get_task('chat').policy,Control())
    outcome=asyncio.run(d.execute_async('browser_click',json.dumps({'ref':'a'*12+'-1'}),30))
    assert outcome.result['error']['code']=='tool_timeout' and outcome.error_action=='stop'

def test_current_search_note_supersedes_historical_outage_without_forcing_tool(tmp_path,monkeypatch):
    # The harness advertises present truth; it does not invent a successful search.
    p=ScriptedProvider([final('evidence insufficient')]);inputs=tmp_path/'inputs';inputs.mkdir();workspace=tmp_path/'workspace';workspace.mkdir()
    monkeypatch.setenv('AGENTHARNESS_SEARCH_PROVIDER','exa')
    r=Runtime(p,inputs,tmp_path/'run',task=get_task('chat'),workspace=str(workspace),history=[{'role':'assistant','content':'搜索接口仍未修复'}],instruction='继续',live=False)
    result=asyncio.run(r.run());assert result['state']=='COMPLETED'
    assert '旧轮搜索失败不代表本轮不可用' in p.requests[0][0]['content']
    assert '搜索接口仍未修复' in p.requests[0][1]['content']

def test_restore_forbidden_while_session_queued(tmp_path):
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final()]))
    s=m.create_session();t=m.submit(s['id'],'task','busy-test-001')
    with pytest.raises(ValueError,match='idle'):restore_preview(m,t['id'],'0'*64)
    m.store.close()

@pytest.mark.parametrize('confirmed',[True,False])
def test_command_timeout_requires_confirmed_cleanup_to_offer_repair(tmp_path,confirmed):
    from agentharness.dispatcher import ToolDispatcher
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir();work=tmp_path/'work';work.mkdir()
    class B:
        ready=True
        last_cleanup_confirmed=confirmed
        async def run(self,*a):raise ToolFailure('tool_timeout','deadline')
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,work_root=work)
    d=ToolDispatcher(tools,get_task('chat').policy,RunControl(),execution=B())
    out=asyncio.run(d.execute_async('run_command',json.dumps({'command':'python x.py','timeout_seconds':2}),10))
    assert out.result['error']['code']==('command_failed' if confirmed else 'tool_timeout')
    assert out.error_action==('repair' if confirmed else 'stop')

def test_invalid_field_feedback_names_constraint_without_echoing_values(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir();tools=WorkspaceTools(inputs,outputs,get_task('chat').policy)
    result=tools.execute('read_file',json.dumps({'path':'outputs/SECRET_PRIVATE_NAME.py','start_line':1,'max_lines':200}))
    message=result['error']['message']
    assert 'max_lines' in message and 'maximum=80' in message
    assert 'SECRET_PRIVATE_NAME' not in message
    assert result['error']['code']=='invalid_arguments'

@pytest.mark.parametrize('bad',[None,{},[],123,'../work'])
def test_restore_rejects_malformed_ids_before_lookup(bad):
    with pytest.raises(ValueError,match='version ID'):restore_preview(None,'turn',bad)
    with pytest.raises(ValueError,match='expected work hash'):restore_version(None,'turn','a'*64,bad)

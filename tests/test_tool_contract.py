"""Zero-token boundary fixtures; no benchmark or external service."""
import asyncio
from dataclasses import replace
import hashlib
import json
from types import SimpleNamespace

import pytest

from agentharness.config import Limits
from agentharness.control import RunControl
from agentharness.dispatcher import ToolDispatcher
from agentharness.tool_contract import model_specs
from agentharness.policy import PermissionPolicy, SUPPORTED_TOOLS
from agentharness.pre_delivery import PreDeliveryVerifier
from agentharness.provider import Reply
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools


def invoke(dispatch, tool, **args):
    return dispatch.execute(tool, json.dumps(args))


def refused(outcome, rule, *, soft=True):
    error = outcome.result['error']
    assert not outcome.result['ok'] and error['automatic_retry'] is False
    assert outcome.error_action == ('repair' if soft else 'stop')
    assert error['correction']['rule'] == rule
    assert error['correction']['may_correct_in_turn'] is soft
    return error['correction']['next_step']


@pytest.fixture
def files(tmp_path):
    i, o = (tmp_path / name for name in ('inputs', 'outputs'))
    i.mkdir(); o.mkdir()
    (i/'seed.txt').write_text('old', encoding='utf8')
    p = PermissionPolicy(allowed_tools=('list_directory','read_file','write_file','edit_file','glob_files','search_text'))
    c = RunControl()
    return ToolDispatcher(WorkspaceTools(i,o,p,control=c),p,c), i, o


@pytest.mark.parametrize(('bad','good','rule','hint'),[
    ('outputs/./report.txt','outputs/report.txt','dot_path_segment','standalone'),
    ('outputs/.draft.txt','outputs/tmp_draft.txt','dot_prefixed_output','tmp_draft.txt'),
])
def test_local_spelling_corrects_on_next_call(files,bad,good,rule,hint):
    d,i,o = files
    assert hint in refused(invoke(d,'write_file',path=bad,content='fixed'),rule)
    assert not list(o.iterdir()) and (i/'seed.txt').read_text()=='old'
    assert invoke(d,'write_file',path=good,content='fixed').result['ok']
    assert (o/good.split('/')[-1]).read_text()=='fixed'


def test_create_only_never_replaces_deliverable(files):
    d,_,o = files
    final = 'outputs/report.txt'
    assert invoke(d,'write_file',path=final,content='original').result['ok']
    assert 'already occupied' in refused(invoke(d,'write_file',path=final,content='changed'),'already_exists')
    assert invoke(d,'write_file',path='outputs/report-v2.txt',content='changed').result['ok']
    assert (o/'report.txt').read_text()=='original' and (o/'report-v2.txt').read_text()=='changed'


def test_readonly_edit_returns_authorized_draft_workflow(files):
    d,i,o = files
    legacy_hash = hashlib.sha256(b'old').hexdigest()
    edit = dict(old_text='old',new_text='new',expected_sha256=legacy_hash,output_path='outputs/report.txt')
    hint = refused(invoke(d,'edit_file',source_path='inputs/seed.txt',**edit),'readonly_edit_source')
    assert 'read_file' in hint and 'write_file' in hint and not list(o.iterdir())
    read = invoke(d,'read_file',path='inputs/seed.txt',start_line=1,max_lines=10)
    assert invoke(d,'write_file',path='outputs/tmp_seed.txt',content=read.result['data']['lines'][0]['text']).result['ok']
    invoke(d,'read_file',path='outputs/tmp_seed.txt',start_line=1,max_lines=10)
    assert invoke(d,'edit_file',source_path='outputs/tmp_seed.txt',**edit).result['ok']
    assert (i/'seed.txt').read_text()=='old' and (o/'report.txt').read_text()=='new'


@pytest.mark.parametrize(('path','rule'),[
    ('outputs/../outside.txt','unsafe_path_segment'),('outputs/.ssh/key.txt','unsafe_path_segment'),
    ('outputs/.env','unsafe_path_segment'),('outputs/.config.local.txt','unsafe_path_segment'),
    ('inputs/seed.txt','readonly_write_target'),
    ('inputs/restricted/seed.txt','path_scope'),('C:/outside.txt','path_shape'),
])
def test_security_denials_still_hard_stop(files,path,rule):
    d,_,o = files
    assert refused(invoke(d,'write_file',path=path,content='no'),rule,soft=False)
    assert not list(o.iterdir())


def test_all_dispatch_denials_have_advice_without_replay(files):
    d,_,_ = files
    refused(d.execute('read_file','not json'),'invalid_arguments')
    refused(invoke(d,'invented'),'unknown_tool')
    refused(invoke(d,'run_command',command='echo test',timeout_seconds=1),'permission_denied',soft=False)
    d.control.cancel()
    refused(invoke(d,'write_file',path='outputs/nonexistent.txt',content='no'),'cancelled',soft=False)


def test_command_invalid_timeout_can_correct_without_starting_process(tmp_path):
    i,o,w = (tmp_path/name for name in ('inputs','outputs','work'))
    for p in (i,o,w):p.mkdir()
    p=PermissionPolicy(allowed_tools=('run_command',),read_roots=('work',),write_roots=('work',))
    c=RunControl(); calls=[]
    class Backend:
        ready=True
        last_cleanup_confirmed=True
        async def run(self,command,work_root,timeout):
            calls.append((command,work_root,timeout))
            return {'exit_code':0,'stdout':'fixture','truncated':False}
    d=ToolDispatcher(WorkspaceTools(i,o,p,control=c,work_root=w),p,c,execution=Backend())
    async def run(timeout):
        return await d.execute_async('run_command',json.dumps({'command':'echo fixture','timeout_seconds':timeout}),30)
    assert 'schema' in refused(asyncio.run(run(121)),'invalid_arguments')
    assert not calls
    assert asyncio.run(run(1)).result['ok'] and len(calls)==1
    d.execution.ready=False
    assert 'sandbox' in refused(asyncio.run(run(1)),'isolation_unavailable',soft=False)
    assert len(calls)==1


def names(specs):
    return {s['function']['name'] for s in specs}


def test_registry_and_mounts_remain_separate_from_exposure(tmp_path):
    i,o,w = (tmp_path/name for name in ('inputs','outputs','work'))
    for p in (i,o,w):p.mkdir()
    policy = replace(get_task('chat').policy,allowed_tools=SUPPORTED_TOOLS)
    control = RunControl()
    t=WorkspaceTools(i,o,policy,control=control,work_root=w)
    d=ToolDispatcher(t,policy,control,context=object(),execution=SimpleNamespace(ready=True),
                     processes=object(),agent_control=object())
    d.capabilities=SimpleNamespace(vision_available=True,search=SimpleNamespace(available=True))
    registry=names(d.specs)
    assert registry==set(SUPPORTED_TOOLS)-{'respond_to_observation','check_skill_output'}
    plain=names(model_specs(d.specs, compact=True,request='Review and deliver the files.'))
    assert plain < registry and 'run_command' in plain and 'apply_patch' not in plain and 'git_status' not in plain
    assert names(model_specs(d.specs, compact=True,request='Check git status and use a patch.'))-plain == {'git_status','git_log','git_diff','apply_patch'}
    assert 'read_artifact' not in plain and 'read_artifact' in registry
    assert names(model_specs(d.specs, compact=True,file_only=True)) == {'list_directory','glob_files','read_file','search_text','write_file','edit_file','read_context'}
    d.execution.ready=False
    assert 'run_command' not in names(model_specs(d.specs, compact=True))


def tool_reply(tool=None, **args):
    msg={'role':'assistant','content':None if tool else 'done'}
    if tool:
        msg['tool_calls']=[{'id':f'{tool}:{args.get("path", args.get("output_path", ""))}', 'type':'function',
                           'function':{'name':tool,'arguments':json.dumps(args)}}]
    return Reply(msg,'tool_calls' if tool else 'stop','offline-fixture',{'completion_tokens':1})


def test_clean_repair_bad_name_can_recover_and_commit(tmp_path):
    i=tmp_path/'inputs';i.mkdir()
    (i/'public.txt').write_text('Output must contain new.',encoding='utf8')
    task=get_task('chat')
    task=replace(task,file_output_path='outputs/report.txt',policy=PermissionPolicy(
        allowed_tools=('list_directory','read_file','search_text','glob_files','write_file','edit_file','read_context')))
    run=tmp_path/'run';attempts=[]; requests=[]
    class Solver:
        async def complete(self,messages,tools,*bounds):
            requests.append(messages)
            n=len(requests)
            if n==1:
                return tool_reply('write_file',path='outputs/report.txt',content='old')
            if n==2:
                return tool_reply()
            if n==3:
                assert [m['role'] for m in messages]==['system','user'] and 'dot-prefixed' in messages[0]['content']
                return tool_reply('search_text',query='old')
            previous=json.loads(messages[-1]['content'])
            if n==4:
                assert previous['data']['matches'][0]['path']=='outputs/report.txt'
                return tool_reply('read_file',path='outputs/report.txt',start_line=1,max_lines=10)
            edit = dict(source_path='outputs/report.txt',old_text='old',new_text='new',
                        expected_sha256=hashlib.sha256(b'old').hexdigest())
            if n==5:
                assert previous['data']['sha256']==edit['expected_sha256']
                return tool_reply('edit_file',output_path='outputs/.draft.txt',**edit)
            if n==6:
                assert previous['error']['correction']['rule']=='dot_prefixed_output'
                assert previous['error']['correction']['may_correct_in_turn']
                data=json.loads(next(m['content'] for m in messages if m['role']=='user'))
                return tool_reply('edit_file',output_path=data['revision_path'],**edit)
            assert previous['ok']
            return tool_reply()
    class Reviewer:
        async def complete(self,messages,tools,*bounds):
            attempts.append(messages)
            return Reply({'role':'assistant','content':'{"status":"DEFECTS","defects":["Use new."]}'},'stop','offline-fixture',{'completion_tokens':1})
    result=asyncio.run(Runtime(Solver(),i,run,limits=replace(Limits(),max_model_calls=10,max_steps=12),
                  task=task,live=False,instruction='Return the public report.',
                  pre_delivery_verifier=PreDeliveryVerifier(Reviewer(),('public.txt',),clean_repair=True)).run())
    assert result['state']=='COMPLETED' and len(attempts)==1
    assert (run/'artifacts/report.txt').read_text()=='new'
    assert (run/'pre-delivery-original.bin').read_text()=='old'

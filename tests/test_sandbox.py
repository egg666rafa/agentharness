"""Docker control-plane/protocol fault tests. NOT real container validation."""
import asyncio
import ast
import copy
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from agentharness import sandbox as module
from agentharness.sandbox import DockerSandbox, BOOTSTRAP, MAX_PROTOCOL_BYTES
from agentharness.tools import FileTools,ToolFailure,snapshot
from agentharness.policy import PermissionPolicy
from agentharness.dispatcher import ToolDispatcher
from agentharness.control import RunControl
from agentharness.runtime import Runtime
from conftest import ScriptedProvider,call,tool_reply

IMAGE='sha256:'+'1'*64


@pytest.fixture
def tools(inputs,tmp_path):
    outputs=tmp_path/'outputs'; outputs.mkdir()
    return FileTools(inputs,outputs)


def ready():
    item=DockerSandbox(); item.docker='docker-fixture.exe'; item.image_id=IMAGE; item.ready=True
    return item


def data(files=None,exit_code=0):
    return {'exit_code':exit_code,'stdout':'fixture output','truncated':False,'files':files or {}}


def test_transport_program_is_valid_python_not_executed_on_host():
    ast.parse(BOOTSTRAP)


def test_flags_enforce_outer_boundary_without_host_mounts_or_keys(monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_API_KEY','fake-do-not-inherit')
    monkeypatch.setenv('DEEPSEEK_API_KEY','fake-do-not-inherit')
    monkeypatch.setenv('AGENTHARNESS_RELAY_API_KEY','fake-do-not-inherit')
    monkeypatch.setenv('DOCKER_HOST','tcp://remote-untrusted:2375')
    box=ready(); args=box.argv('agentharness-test')
    for flag in ['--network=none','--read-only','--user=65532:65532','--cap-drop=ALL',
        '--security-opt=no-new-privileges','--memory=256m','--memory-swap=256m','--cpus=1',
        '--pids-limit=64','--pull=never','--entrypoint=python']:
        assert flag in args
    assert IMAGE in args and '--mount' not in args and '-v' not in args and '--privileged' not in args
    assert '--env' not in args and 'fake-do-not-inherit' not in str(args)
    env=module.docker_environment()
    assert not any(k in env for k in ('AGENTHARNESS_API_KEY','DEEPSEEK_API_KEY','AGENTHARNESS_RELAY_API_KEY','DOCKER_HOST'))


@pytest.mark.parametrize('image',['--privileged','name with space','image;echo hi',''])
def test_image_setting_not_shell_or_arbitrary_flags(image):
    with pytest.raises(ValueError):DockerSandbox(image)


@pytest.mark.parametrize('failure',['remote','windows','missing_image'])
def test_prepare_rejects_unsupported_environment_before_any_command(monkeypatch,failure):
    box=ready(); box.ready=False
    def meta(args):
        if args[0]=='context':return 'tcp://remote:2375' if failure=='remote' else 'unix:///var/run/docker.sock'
        if args[0]=='info':return 'windows' if failure=='windows' else 'linux'
        return '' if failure=='missing_image' else IMAGE
    monkeypatch.setattr(box,'_metadata',meta)
    with pytest.raises(ToolFailure):asyncio.run(box.prepare())
    assert not box.ready


def test_probe_is_required_even_when_engine_and_image_exist(monkeypatch):
    box=ready(); box.ready=False
    monkeypatch.setattr(box,'_preflight',lambda:None)
    async def probe(payload,timeout):
        assert payload['inputs']=={} and payload['outputs']=={} and timeout==15
        box.last_cleanup_confirmed=True
        return {'exit_code':0,'files':{'boundary.txt':'isolated'}}
    monkeypatch.setattr(box,'_invoke',probe)
    assert asyncio.run(box.prepare())['validated'] is True


@pytest.mark.parametrize('cleanup',[True,False])
def test_probe_failure_never_enables_commands(monkeypatch,cleanup):
    box=ready(); monkeypatch.setattr(box,'_preflight',lambda:None)
    async def probe(*args):
        box.last_cleanup_confirmed=cleanup
        return {'exit_code':1,'files':{}}
    monkeypatch.setattr(box,'_invoke',probe)
    with pytest.raises(ToolFailure):asyncio.run(box.prepare())
    assert not box.ready


def test_only_authorized_text_copies_are_sent(tools):
    (tools.inputs/'restricted').mkdir()
    (tools.inputs/'restricted/sentinel.txt').write_text('fake-denied-sentinel',encoding='utf-8')
    box=ready(); before=snapshot(tools.inputs)
    payload=box._snapshot(tools)
    assert 'restricted/sentinel.txt' not in payload['inputs'] and 'fake-denied-sentinel' not in str(payload)
    assert snapshot(tools.inputs)==before


def test_valid_export_can_edit_and_delete_only_outputs(tools):
    box=ready(); box.last_cleanup_confirmed=True
    (tools.outputs/'old.txt').write_text('old',encoding='utf-8')
    (tools.outputs/'edit.txt').write_text('before',encoding='utf-8')
    before=snapshot(tools.inputs)
    result=box._import(data({'edit.txt':'after','src/new.py':'print(1)'}),tools)
    assert (tools.outputs/'edit.txt').read_text(encoding='utf-8')=='after'
    assert not (tools.outputs/'old.txt').exists()
    assert snapshot(tools.inputs)==before and result['output_files']==['edit.txt','src/new.py']


@pytest.mark.parametrize('name',['../escape.txt','a/../../escape.txt','/absolute.txt','C:/host.txt',
    'a\\host.txt','config.local.json','a.py/../escape.txt'])
def test_malicious_export_path_is_rejected_before_any_write(tools,name):
    box=ready()
    with pytest.raises(ToolFailure):box._import(data({'good.txt':'must not write',name:'escape'}),tools)
    assert not list(tools.outputs.iterdir())


@pytest.mark.parametrize('files',[{'x.exe':'binary'},{'a.txt':'x'*65537},{'a.py':'a','a.py/child.txt':'conflict'}])
def test_unbounded_binary_or_conflicting_export_rejected(tools,files):
    with pytest.raises(ToolFailure):ready()._import(data(files),tools)
    assert not list(tools.outputs.iterdir())


@pytest.mark.parametrize('payload',[{},[],{'export_error':True},data({'a.txt':5}),
    {'exit_code':True,'stdout':'','truncated':False,'files':{}}])
def test_invalid_transport_result_is_not_success(tools,payload):
    with pytest.raises(ToolFailure):ready()._import(payload,tools)


class ProcessFixture:
    def __init__(self,raw,never_end=False):
        self.stdout=asyncio.StreamReader(); self.stderr=asyncio.StreamReader()
        self.returncode=None; self.killed=False; self.payload=None
        self.stdin=SimpleNamespace(write=self.write,drain=self.drain,close=self.close)
        self.raw=raw; self.never_end=never_end
    def write(self,value):self.payload=json.loads(value)
    async def drain(self):pass
    def close(self):
        if not self.never_end:
            self.stdout.feed_data(self.raw); self.stdout.feed_eof(); self.stderr.feed_eof()
    async def wait(self):
        self.returncode=0 if not self.killed else -1
        return self.returncode
    def kill(self):
        self.killed=True; self.returncode=-1
        if not self.stdout.at_eof():self.stdout.feed_eof()
        if not self.stderr.at_eof():self.stderr.feed_eof()


def install_process(monkeypatch,box,raw,never_end=False,cleanup=True):
    processes=[]; removed=[]
    async def create(*args,**kwargs):
        assert args[0]=='docker-fixture.exe' and kwargs['env']==module.docker_environment()
        process=ProcessFixture(raw,never_end); processes.append(process)
        return process
    monkeypatch.setattr(module.asyncio,'create_subprocess_exec',create)
    monkeypatch.setattr(box,'_remove',lambda name:removed.append(name) is None and cleanup)
    return processes,removed


def test_bounded_async_transport_and_cleanup(monkeypatch):
    box=ready(); processes,removed=install_process(monkeypatch,box,json.dumps(data()).encode())
    result=asyncio.run(box._invoke({'inputs':{},'outputs':{},'command':'echo fixture'},2))
    assert result['exit_code']==0 and box.last_cleanup_confirmed
    assert len(removed)==1 and removed[0].startswith('agentharness-')
    assert processes[0].payload['command']=='echo fixture'


@pytest.mark.parametrize('case',['timeout','overflow','bad_json','cleanup_uncertain'])
def test_transport_failures_cleanup_and_disable_when_uncertain(monkeypatch,case):
    box=ready()
    raw=(b'x'*(MAX_PROTOCOL_BYTES+1) if case=='overflow' else b'invalid' if case=='bad_json' else json.dumps(data()).encode())
    processes,removed=install_process(monkeypatch,box,raw,never_end=case=='timeout',cleanup=case!='cleanup_uncertain')
    if case=='cleanup_uncertain':
        asyncio.run(box._invoke({'inputs':{},'outputs':{},'command':'x'},.05))
        assert not box.ready and box.last_cleanup_confirmed is False
    else:
        with pytest.raises(ToolFailure):asyncio.run(box._invoke({'inputs':{},'outputs':{},'command':'x'},.05))
    assert len(removed)==1
    if case=='timeout':assert processes[0].killed


def test_command_cancel_reaps_container_transport(monkeypatch):
    async def scenario():
        box=ready(); processes,removed=install_process(monkeypatch,box,b'',never_end=True)
        control=RunControl()
        job=asyncio.create_task(control.wait(lambda:box._invoke({'inputs':{},'outputs':{},'command':'sleep 30'},30),30))
        while not processes:await asyncio.sleep(.001)
        control.cancel()
        from agentharness.control import RunCancelled
        with pytest.raises(RunCancelled):await job
        assert processes[0].killed and len(removed)==1 and box.last_cleanup_confirmed
    asyncio.run(scenario())


def test_no_command_schema_or_execution_until_sandbox_validated(tools):
    policy=replace(PermissionPolicy(),allowed_tools=(*PermissionPolicy().allowed_tools,'run_command'))
    box=ready(); box.ready=False
    dispatcher=ToolDispatcher(tools,policy,RunControl(),box)
    assert 'run_command' not in str(dispatcher.specs)
    result=asyncio.run(dispatcher.execute_async('run_command',json.dumps({'command':'echo x','timeout_seconds':1}),10))
    assert result.result['error']['code']=='isolation_unavailable' and not result.dispatched


@pytest.mark.parametrize('args',[{'command':'echo hi','timeout_seconds':True}, {'command':'hi','timeout_seconds':31},
    {'command':'hi','timeout_seconds':1,'mount':'C:/'}, {'command':'hi'}])
def test_command_arguments_do_not_allow_host_flags(tools,args):
    policy=replace(PermissionPolicy(),allowed_tools=(*PermissionPolicy().allowed_tools,'run_command'))
    dispatcher=ToolDispatcher(tools,policy,RunControl(),ready())
    result=asyncio.run(dispatcher.execute_async('run_command',json.dumps(args),10))
    assert result.result['error']['code']=='invalid_arguments' and not result.dispatched


def test_nonzero_command_is_correctable_with_outputs_preserved(tools,monkeypatch):
    box=ready()
    async def invoke(payload,timeout):
        box.last_cleanup_confirmed=True
        return data({'debug.txt':'failed test fixture'},1)
    monkeypatch.setattr(box,'_invoke',invoke)
    result=asyncio.run(box.execute({'command':'false','timeout_seconds':1},tools,10))
    assert not result['ok'] and result['error']['code']=='command_failed'
    assert (tools.outputs/'debug.txt').exists()


def test_unavailable_sandbox_stops_before_any_provider_request(inputs,tmp_path):
    class Unavailable:
        ready=False
        def public(self):return {'backend':'fixture-not-docker'}
        async def prepare(self):raise ToolFailure('isolation_unavailable','fixture unavailable')
    provider=ScriptedProvider([])
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',live=False,sandbox=Unavailable()).run())
    assert result['reason']=='tool_isolation_unavailable' and result['model_calls']==0
    assert not provider.requests


def test_runtime_cancel_during_command_preserves_batch_pairing(inputs,tmp_path):
    control=RunControl()
    class FixtureSandbox:
        ready=True
        last_cleanup_confirmed=None
        def public(self):return {'backend':'test-double-not-docker'}
        async def prepare(self):return self.public()
        async def execute(self,*args):
            control.cancel()
            try:await asyncio.sleep(30)
            finally:self.last_cleanup_confirmed=True
    provider=ScriptedProvider([tool_reply(call('command','run_command',command='sleep 30',timeout_seconds=30),
                                        call('skip','write_file',path='outputs/must-not-exist.txt',content='no'))])
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',live=False,sandbox=FixtureSandbox(),control=control).run())
    assert result['state']=='CANCELLED' and not (tmp_path/'run/artifacts/must-not-exist.txt').exists()
    messages=json.loads((tmp_path/'run/messages.json').read_text(encoding='utf-8'))
    paired=[m for m in messages if m['role']=='tool']
    assert [m['tool_call_id'] for m in paired]==['command','skip']
    assert json.loads(paired[-1]['content'])['error']['code']=='not_started'


def test_case_aliases_and_directory_file_aliases_rejected(tools):
    for files in ({'A.py':'x','a.py':'y'},{'A.py':'x','a.py/child.txt':'y'}):
        with pytest.raises(ToolFailure):ready()._import(data(files),tools)
        assert not list(tools.outputs.iterdir())


def test_cancel_during_process_creation_does_not_lose_cleanup_handle(monkeypatch):
    async def scenario():
        box=ready(); began=asyncio.Event(); release=asyncio.Event(); processes=[]; removed=[]
        async def create(*args,**kwargs):
            began.set(); await release.wait()
            process=ProcessFixture(b'',True); processes.append(process); return process
        monkeypatch.setattr(module.asyncio,'create_subprocess_exec',create)
        monkeypatch.setattr(box,'_remove',lambda name:removed.append(name) is None)
        job=asyncio.create_task(box._invoke({'inputs':{},'outputs':{},'command':'sleep 30'},30))
        await began.wait(); job.cancel(); release.set()
        with pytest.raises(asyncio.CancelledError):await job
        assert processes[0].killed and len(removed)==1
    asyncio.run(scenario())

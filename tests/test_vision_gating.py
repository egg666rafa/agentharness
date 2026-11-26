"""Image capability advertisement, repair and recovery; these are offline protocol tests."""
import asyncio
from dataclasses import asdict, replace
import json
from types import SimpleNamespace
import pytest
from agentharness.config import Limits, ModelConfig
from agentharness.control import RunControl, RunPaused
from agentharness.dispatcher import ToolDispatcher
from agentharness.image_inputs import vision_enabled
from agentharness.provider import ChatCompletionsProvider
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, call, tool_reply, final

NOTICE = '当前模型未启用经过验证的视觉能力'

@pytest.fixture
def roots(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir()
    workspace=tmp_path/'workspace';workspace.mkdir()
    (workspace/'note.txt').write_text('actual text',encoding='utf-8')
    return inputs, workspace

@pytest.mark.parametrize('url,model,expected',[
    ('https://api.deepseek.com','deepseek-flash',True),
    ('https://api.yunsuisui.top/v1','gpt-6.1-sol',True),
    ('https://api.yunsuisui.top/v1','deepseek-flash',False),
    ('https://api.deepseek.com','gpt-6.1-sol',False),
    ('https://api.deepseek.com','unverified-model',False),
])
def test_exact_endpoint_model(monkeypatch,url,model,expected):
    monkeypatch.delenv('AGENTHARNESS_VISION_MODELS',raising=False)
    config=ModelConfig(base_url=url,model=model)
    provider=ChatCompletionsProvider(config,'',client=SimpleNamespace())
    assert vision_enabled(config) is expected
    assert provider.supports_images is expected

@pytest.mark.parametrize('override,expected',[('',False),('other-model',False),('deepseek-flash',True)])
def test_explicit_override_and_opt_out(monkeypatch,override,expected):
    monkeypatch.setenv('AGENTHARNESS_VISION_MODELS',override)
    assert vision_enabled(ModelConfig()) is expected


def test_specs_follow_capability_and_policy(roots,tmp_path):
    inputs,workspace=roots;outputs=tmp_path/'run/artifacts';outputs.mkdir(parents=True)
    policy=get_task('chat').policy;control=RunControl()
    tools=WorkspaceTools(inputs,outputs,policy,workspace,control=control)
    d=ToolDispatcher(tools,policy,control)
    names=lambda:{s['function']['name'] for s in d.specs}
    assert 'read_image' not in names() and 'read_file' in names()
    d.capabilities.vision_available=True
    assert 'read_image' in names()
    d.policy=replace(policy,allowed_tools=tuple(n for n in policy.allowed_tools if n!='read_image'))
    assert 'read_image' not in names()


def test_disabled_image_never_reads_file_and_is_repairable(roots,tmp_path,monkeypatch):
    inputs,workspace=roots;outputs=tmp_path/'run/artifacts';outputs.mkdir(parents=True)
    control=RunControl();tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,workspace,control=control)
    d=ToolDispatcher(tools,tools.policy,control)
    def forbidden(*args,**kwargs):raise AssertionError('Disabled vision must not read bytes')
    monkeypatch.setattr('agentharness.capabilities.read_capability_bytes',forbidden)
    outcome=asyncio.run(d.execute_async('read_image',json.dumps({'path':'workspace/missing.png'}),30))
    assert outcome.error_action=='repair'
    error=outcome.result['error']
    assert error['code']=='vision_unavailable' and error['automatic_retry'] is False
    assert '未发送任何像素' in error['message'] and '不要自行切换模型' in error['message']
    assert not d.capabilities.images.root.exists()


def test_no_vision_runtime_can_explain_then_use_text_tools(roots,tmp_path):
    inputs,workspace=roots
    class Provider(ScriptedProvider):
        async def complete(self,messages,tools,*args):
            assert 'read_image' not in {s['function']['name'] for s in tools}
            assert messages[0]['content'].count(NOTICE)==1
            return await super().complete(messages,tools,*args)
    p=Provider([tool_reply(call('disabled','read_image',path='workspace/missing.png')),
                tool_reply(call('text','read_file',path='workspace/note.txt',start_line=1,max_lines=10)),
                final('当前图片未读取。文本为 actual text。')])
    run=tmp_path/'runtime'
    result=asyncio.run(Runtime(p,inputs,run,task=get_task('chat'),workspace=workspace,live=False).run())
    assert result['state']=='COMPLETED' and result['model_calls']==3
    tool_messages=[m for m in p.requests[-1] if m['role']=='tool']
    assert json.loads(tool_messages[0]['content'])['error']['action']=='repair'
    assert json.loads(tool_messages[1]['content'])['ok']
    for filename in ['messages.json','checkpoint.json']:
        raw=(run/filename).read_text(encoding='utf-8')
        assert NOTICE not in raw and 'data:image/' not in raw
    event_context=json.loads((run/'request_contexts/0001.json').read_text(encoding='utf-8'))
    assert NOTICE in event_context['messages'][0]['content']


def test_repeated_unavailable_still_stops_at_error_budget(roots,tmp_path):
    inputs,workspace=roots
    p=ScriptedProvider([*[tool_reply(call(str(i),'read_image',path='workspace/missing.png')) for i in range(3)],final('三次读取均返回当前模型未启用视觉能力；图片没有读取，任务未完成。')])
    result=asyncio.run(Runtime(p,inputs,tmp_path/'runtime',task=get_task('chat'),workspace=workspace,live=False).run())
    assert result['state']=='FAILED' and result['reason']=='repeated_tool_errors'
    assert result['model_calls']==4 and result['tool_calls']==3
    assert result['failure_report']['source']=='model'


def test_cancelled_disabled_image_is_not_executed(roots,tmp_path):
    inputs,workspace=roots;outputs=tmp_path/'run/artifacts';outputs.mkdir(parents=True)
    control=RunControl();tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,workspace,control=control)
    d=ToolDispatcher(tools,tools.policy,control);control.cancel()
    outcome=asyncio.run(d.execute_async('read_image',json.dumps({'path':'workspace/missing.png'}),30))
    assert not outcome.dispatched and outcome.result['error']['code']=='cancelled'
    assert not d.capabilities.images.root.exists()


def test_capability_note_survives_resume_without_polluting_history(roots,tmp_path):
    inputs,workspace=roots;run=tmp_path/'resume';config=asdict(ModelConfig(model='unverified-model'))
    def pause(event):
        if event['type']=='tool_started':raise RunPaused()
    p=ScriptedProvider([tool_reply(call('disabled','read_image',path='workspace/missing.png'))])
    runtime=Runtime(p,inputs,run,task=get_task('chat'),workspace=workspace,model_config=config,live=False,on_event=pause)
    result=asyncio.run(runtime.run());assert result['state']=='PAUSED'
    resumed=ScriptedProvider([final('未发送图片，请选择已验证的视觉模型。')])
    result=asyncio.run(Runtime.from_checkpoint(resumed,run,model_config=config).run())
    # The pre-execution reservation is charged before the pause; resume charges a new attempt.
    assert result['state']=='COMPLETED' and result['model_calls']==2 and result['tool_calls']==2
    assert resumed.requests[0][0]['content'].count(NOTICE)==1
    cp=json.loads((run/'checkpoint.json').read_text(encoding='utf-8'))
    assert cp['model_config']==config and NOTICE not in cp['messages'][0]['content']


def test_no_capability_notice_for_verified_provider(roots,tmp_path):
    inputs,workspace=roots
    class Provider(ScriptedProvider):
        supports_images=True
        async def complete(self,messages,tools,*args):
            assert 'read_image' in {s['function']['name'] for s in tools}
            assert NOTICE not in messages[0]['content']
            return await super().complete(messages,tools,*args)
    result=asyncio.run(Runtime(Provider([final('ready')]),inputs,tmp_path/'runtime',task=get_task('chat'),
                               workspace=workspace,instruction='Read the image.',live=False).run())
    assert result['state']=='COMPLETED'

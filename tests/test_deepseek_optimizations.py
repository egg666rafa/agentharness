"""DeepSeek protocol/loop guard validation; all transport fixtures are NOT real models."""
import asyncio
import copy
from dataclasses import asdict, replace
import json
from types import SimpleNamespace as NS

import httpx
import pytest
from openai import AsyncOpenAI

from agentharness.config import ModelConfig, Limits
from agentharness.context import ContextManager, ConversationContext, ContextSettings, CONTEXT_SPEC
from agentharness.control import RunControl, RunPaused
from agentharness.persistence import load_checkpoint
from agentharness.preferences import DEFAULTS, validate, model_key
from agentharness.provider import ChatCompletionsProvider, ProviderFailure, public_message
from agentharness.repeat_guard import RepeatToolReminder
from agentharness.runtime import Runtime
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from conftest import ScriptedProvider, call, final, tool_reply

PRIVATE='PRIVATE_REASONING_FIXTURE_NOT_FOR_UI'
CFG=ModelConfig(reasoning_effort='low',reasoning_protocol='deepseek')


def response(message=None,thought=PRIVATE,finish='stop',tokens=45):
    message=copy.deepcopy(message or {'role':'assistant','content':'完成'})
    if thought is not None:message['reasoning_content']=thought
    return {'id':'fixture-completion','object':'chat.completion','created':1,'model':'fixture-model',
            'choices':[{'index':0,'message':message,'finish_reason':finish}],
            'usage':{'prompt_tokens':120,'completion_tokens':tokens,'total_tokens':120+tokens,
                     'completion_tokens_details':{'reasoning_tokens':30}}}


def transport_provider(responses,config=CFG,status=200):
    requests=[]
    async def handle(req):
        requests.append(json.loads(req.content))
        value=responses.pop(0)
        return httpx.Response(status,json=value)
    client=AsyncOpenAI(api_key='fixture-not-live',base_url='https://fixture.invalid/v1',max_retries=0,
                      http_client=httpx.AsyncClient(transport=httpx.MockTransport(handle)))
    return ChatCompletionsProvider(config,'fixture-not-live',client=client),requests


@pytest.mark.parametrize('effort',['low','high','max'])
@pytest.mark.parametrize('endpoint',['https://api.deepseek.com','https://api.yunsuisui.top/v1'])
def test_real_sdk_serializes_selected_protocol_effort_and_scoped_history(effort,endpoint):
    async def run():
        cfg=replace(CFG,base_url=endpoint,reasoning_effort=effort)
        p,sent=transport_provider([response()],cfg)
        history=[{'role':'user','content':'一'},{'role':'assistant','content':'旧答案',
                  'reasoning_content':PRIVATE,'_reasoning_scope':p.reasoning_scope},{'role':'user','content':'二'}]
        try:
            reply=await p.complete(history,[CONTEXT_SPEC],100,2)
            assert sent[0]['thinking']=={'type':'enabled'}
            assert sent[0]['reasoning_effort']==effort
            assert sent[0]['messages'][1]['reasoning_content']==PRIVATE
            assert '_reasoning_scope' not in json.dumps(sent)
            assert reply.message['_reasoning_scope']==p.reasoning_scope
            assert reply.usage['completion_tokens']==45
            assert reply.usage['completion_tokens_details']['reasoning_tokens']==30
            assert PRIVATE not in json.dumps(public_message(reply.message))
        finally:await p.close()
    asyncio.run(run())


def test_without_tools_does_not_send_reasoning_but_does_not_mutate_durable_history():
    p,_=transport_provider([])
    original={'role':'assistant','content':'旧','reasoning_content':PRIVATE,'_reasoning_scope':p.reasoning_scope}
    assert 'reasoning_content' not in p.wire_messages([original],[])[0]
    assert original['reasoning_content']==PRIVATE
    asyncio.run(p.close())


@pytest.mark.parametrize('config',[ModelConfig(),replace(CFG,model='other-model'),replace(CFG,base_url='https://api.yunsuisui.top/v1')])
def test_other_model_endpoint_or_disabled_mode_cannot_replay_private_protocol_fields(config):
    p,_=transport_provider([],config)
    history=[{'role':'assistant','content':'旧','reasoning_content':PRIVATE,
              '_reasoning_scope':CFG.base_url+'|'+CFG.model}]
    assert PRIVATE not in json.dumps(p.wire_messages(history,[CONTEXT_SPEC]))
    assert PRIVATE not in json.dumps(p.prepare_history(history))
    asyncio.run(p.close())


@pytest.mark.parametrize('kwargs',[{'reasoning_effort':'huge'},{'reasoning_effort':'high'},
                                   {'reasoning_protocol':'auto'},{'reasoning_effort':True},
                                   {'reasoning_protocol':None}])
def test_invalid_or_implicit_thinking_configuration_rejected(kwargs):
    with pytest.raises(ValueError):ModelConfig(**kwargs)


@pytest.mark.parametrize('body,status',[(response(thought=None),200),({'error':{'message':'SECRET_SERVER_BODY'}},400)])
def test_unsupported_thinking_fails_without_fallback_or_response_body_leak(body,status):
    async def run():
        p,sent=transport_provider([body],status=status)
        try:
            with pytest.raises(ProviderFailure) as err:await p.complete([{'role':'user','content':'x'}],[CONTEXT_SPEC],100,2)
            assert len(sent)==1 and 'SECRET_SERVER_BODY' not in str(err.value)
        finally:await p.close()
    asyncio.run(run())


def chunk(delta=None,finish=None,usage=None):
    return NS(usage=usage,model='fixture',choices=[] if usage else [NS(delta=NS(content=None,reasoning_content=None,tool_calls=None,**(delta or {})),finish_reason=finish)])


class Stream:
    def __init__(self,parts,block=False):self.parts=parts;self.closed=False;self.block=block;self.waiting=asyncio.Event()
    def __aiter__(self):return self
    async def __anext__(self):
        if self.parts:return self.parts.pop(0)
        if self.block:self.waiting.set();await asyncio.sleep(60)
        raise StopAsyncIteration
    async def close(self):self.closed=True


def streaming_provider(stream):
    async def create(**kwargs):return stream
    return ChatCompletionsProvider(CFG,'fixture',client=NS(chat=NS(completions=NS(create=create))))


def delta(**kwargs):return NS(content=kwargs.get('content'),reasoning_content=kwargs.get('reasoning_content'),tool_calls=kwargs.get('tool_calls'))

def part(d,finish=None):return NS(usage=None,model='fixture',choices=[NS(delta=d,finish_reason=finish)])


def test_stream_accumulates_private_reasoning_and_only_emits_public_text():
    async def run():
        stream=Stream([part(delta(reasoning_content=PRIVATE[:10])),part(delta(reasoning_content=PRIVATE[10:])),
                       part(delta(content='完成'),finish='stop')])
        p=streaming_provider(stream);visible=[]
        reply=await p.complete_stream([{'role':'user','content':'x'}],[CONTEXT_SPEC],100,2,visible.append)
        assert reply.message['reasoning_content']==PRIVATE and visible==['完成'] and stream.closed
    asyncio.run(run())


def test_stream_cancel_waits_for_connection_cleanup_no_partial_tool_dispatch():
    async def run():
        tool=NS(index=0,id='partial',function=NS(name='write_file',arguments='{"path":'))
        stream=Stream([part(delta(reasoning_content=PRIVATE)),part(delta(tool_calls=[tool]))],block=True)
        p=streaming_provider(stream);control=RunControl()
        operation=asyncio.create_task(control.wait(lambda:p.complete_stream([], [CONTEXT_SPEC],100,30,lambda _:None),30))
        await stream.waiting.wait();control.cancel()
        from agentharness.control import RunCancelled
        with pytest.raises(RunCancelled):await operation
        assert stream.closed
    asyncio.run(run())


def test_stream_reasoning_size_is_bounded_and_truncation_keeps_tool_unexecuted():
    async def run():
        stream=Stream([part(delta(reasoning_content='x'*200001))])
        with pytest.raises(ProviderFailure):await streaming_provider(stream).complete_stream([],[],100,2,lambda _:None)
        assert stream.closed
    asyncio.run(run())


@pytest.mark.parametrize('context_type',[ContextManager,ConversationContext])
def test_context_compaction_preserves_complete_reasoning_groups_and_original_text(tmp_path,context_type):
    history=[{'role':'system','content':'s'},{'role':'user','content':'问题'}]
    for i in range(8):
        msg={'role':'assistant','content':None,'tool_calls':[call(str(i),'list_directory',path='inputs')]}
        if i>=3:msg.update(reasoning_content=PRIVATE+str(i),_reasoning_scope=CFG.base_url+'|'+CFG.model)
        history += [msg,{'role':'tool','tool_call_id':str(i),'content':json.dumps({'ok':True,'data':'x'*2000})}]
    original=copy.deepcopy(history)
    c=context_type(tmp_path,ContextSettings(trigger_tokens=1000,keep_turns=0,spill_chars=400))
    projected,_=c.assemble(history,[CONTEXT_SPEC],2000)
    assert [m['reasoning_content'] for m in projected if 'reasoning_content' in m]==[PRIVATE+str(i) for i in range(3,8)]
    assert history==original
    assert sum(m['role']=='assistant' for m in projected)>=5


def test_repeat_reminder_canonicalization_thresholds_and_no_argument_echo():
    g=RepeatToolReminder(True);result={'ok':True,'data':'same'}
    seen=[]
    for i in range(1,10):
        a='{"nested":{"b":2,"a":"SECRET"}}' if i%2 else '{"nested":{"a":"SECRET","b":2}}'
        reminder=g.observe('read_file',a,result)
        if reminder:seen.append(reminder['count']);assert 'SECRET' not in json.dumps(reminder)
    assert seen==[3,5,8]
    assert g.state['count']==9 and g.state['note']


@pytest.mark.parametrize('mode',['disabled','different_arguments','changed_result','error','polling','reset'])
def test_guard_not_a_false_progress_or_polling_veto(mode):
    g=RepeatToolReminder(mode!='disabled');r={'ok':True,'data':1}
    for _ in range(2):assert g.observe('read_file','{}',r) is None
    if mode=='different_arguments':assert g.observe('read_file','{"start":2}',r) is None
    elif mode=='changed_result':assert g.observe('read_file','{}',{'ok':True,'data':2}) is None
    elif mode=='error':assert g.observe('read_file','{}',{'ok':False,'error':{'code':'x'}}) is None
    elif mode=='polling':
        for _ in range(10):assert g.observe('process_status','{}',r) is None
        assert g.state['count']==2
    elif mode=='reset':g.reset();assert g.observe('read_file','{}',r) is None
    else:assert g.observe('read_file','{}',r) is None


def test_runtime_repeat_state_survives_pause_without_replaying_tool_or_resetting_budget(inputs,tmp_path):
    run=tmp_path/'run'
    def pause(e):
        if e['type']=='tool_result' and e['call_id']=='two':raise RunPaused()
    replies=[tool_reply(call(name,'list_directory',path='inputs')) for name in ('one','two','three')]
    provider=ScriptedProvider(replies)
    first=asyncio.run(Runtime(provider,inputs,run,task=get_task('inventory'),repeat_tool_reminder=True,on_event=pause,live=False).run())
    assert first['state']=='PAUSED'
    before=load_checkpoint(run);assert before['calls']==2 and before['repeat_guard']['count']==2
    p=ScriptedProvider([replies[-1],final()])
    asyncio.run(Runtime.from_checkpoint(p,run).run())
    after=load_checkpoint(run)
    assert after['calls']==4 and after['tool_calls']==3 and after['resume_count']==1
    assert after['output_charged']>=before['output_charged']
    assert any('[宿主重复调用提醒]' in (m.get('content') or '') for m in p.requests[-1])
    events=[json.loads(x) for x in (run/'events.jsonl').read_text('utf-8').splitlines()]
    assert sum(x['type']=='tool_started' for x in events)==3
    assert sum(x['type']=='repeat_tool_reminder' for x in events)==1


async def wait(m,key):
    for _ in range(400):
        if m.turn(key)['state'] not in {'RUNNING','QUEUED'}:return m.turn(key)
        await asyncio.sleep(.025)
    raise AssertionError('Test fixture did not finish')


def test_preferences_freeze_thinking_and_reminder_across_session_restart_and_sanitize_ui(tmp_path):
    paused=False;configs=[];providers=[]
    def factory(turn,cfg):
        configs.append(cfg)
        reply=final('完成') if turn['resume'] else tool_reply(call('write','write_file',path='outputs/once.md',content='once'))
        reply.message.update(reasoning_content=PRIVATE,_reasoning_scope=cfg.base_url+'|'+cfg.model)
        provider=ScriptedProvider([reply]);providers.append(provider);return provider
    def pause(_,event):
        nonlocal paused
        if event['type']=='tool_result' and not paused:paused=True;raise RunPaused()
    async def run():
        m=ChatManager(tmp_path/'chat',factory,on_event=pause)
        doc=m.preferences.read();key=model_key(m.config('deepseek'))
        doc['data']['models'][key]={'context_window':64000,'keep_recent_tokens':6000,
                                  'reasoning_protocol':'deepseek','reasoning_effort':'low','repeat_tool_reminder':True}
        m.preferences.save(doc['data'],doc['revision'])
        s=m.create_session();t=m.submit(s['id'],'写一次然后继续','reasoning-frozen')
        await m.start();assert (await wait(m,t['id']))['state']=='PAUSED'
        before=load_checkpoint(m.path(t['id']))
        doc=m.preferences.read();doc['data']['models'][key]['reasoning_effort']='off';doc['data']['models'][key]['repeat_tool_reminder']=False
        m.preferences.save(doc['data'],doc['revision'])
        await m.close()
        m=ChatManager(tmp_path/'chat',factory);await m.start();m.resume(t['id'])
        assert (await wait(m,t['id']))['state']=='COMPLETED'
        assert configs[-1].reasoning_effort=='low'
        cp=load_checkpoint(m.path(t['id']))
        assert cp['repeat_tool_reminder'] and cp['calls']==2 and cp['tool_calls']==1
        assert PRIVATE in json.dumps(cp['messages'])
        assert PRIVATE not in json.dumps(m.detail(s['id']))
        assert PRIVATE not in (m.path(t['id'])/'events.jsonl').read_text('utf-8')
        assert before['model_config']==cp['model_config']
        assert (m.path(t['id'])/'artifacts/once.md').read_text()=='once'
        await m.close()
    asyncio.run(run())


@pytest.mark.parametrize('value',[True,12,'high',None])
def test_preferences_reject_non_boolean_reminder(value):
    d=copy.deepcopy(DEFAULTS);d['models'][model_key(CFG)]={'context_window':24000,'keep_recent_tokens':6000,'repeat_tool_reminder':value}
    if value is True:assert validate(d)==d
    else:
        with pytest.raises(ValueError):validate(d)

def test_real_sdk_multi_step_thinking_tool_roundtrip_checkpoint_resume_and_budget(inputs,tmp_path):
    async def run():
        first=tool_reply(call('ls1','list_directory',path='inputs')).message
        second=tool_reply(call('ls2','list_directory',path='inputs')).message
        p,sent=transport_provider([response(first,finish='tool_calls'),response(second,finish='tool_calls')])
        def pause(e):
            if e['type']=='tool_result' and e['call_id']=='ls2':raise RunPaused()
        folder=tmp_path/'run'
        try:
            result=await Runtime(p,inputs,folder,model_config=asdict(CFG),live=False,on_event=pause,
                                 repeat_tool_reminder=True).run()
            assert result['state']=='PAUSED'
            assert sent[1]['messages'][-2]['reasoning_content']==PRIVATE
            assert all('_reasoning_scope' not in m for m in sent[1]['messages'])
        finally:await p.close()
        checkpoint=load_checkpoint(folder)
        p,sent=transport_provider([response(thought='RESUMED_REASONING')])
        try:
            # No inventory reports were produced: this case validates protocol, not task success.
            await Runtime.from_checkpoint(p,folder,model_config=asdict(CFG)).run()
            prior=[m for m in sent[0]['messages'] if m.get('reasoning_content')==PRIVATE]
            assert len(prior)==2
            after=load_checkpoint(folder)
            assert after['calls']==3 and after['tool_calls']==2
            assert after['output_charged']==checkpoint['output_charged']+45
            assert after['resume_count']==1
            assert PRIVATE not in (folder/'events.jsonl').read_text('utf-8')
        finally:await p.close()
    asyncio.run(run())


def test_runtime_cancel_thinking_stream_charges_unknown_usage_and_never_dispatches(inputs,tmp_path):
    async def run():
        stream=Stream([part(delta(reasoning_content=PRIVATE)),part(delta(tool_calls=[NS(index=0,id='partial',function=NS(name='write_file',arguments='{"path":'))]))],block=True)
        control=RunControl();p=streaming_provider(stream)
        runtime=Runtime(p,inputs,tmp_path/'run',model_config=asdict(CFG),control=control,live=False,stream=True)
        running=asyncio.create_task(runtime.run());await stream.waiting.wait();control.cancel();result=await running
        assert stream.closed and result['state']=='CANCELLED'
        assert result['model_calls']==1 and result['tool_calls']==0
        assert load_checkpoint(tmp_path/'run')['output_charged']==runtime.limits.max_output_tokens
        assert not list((tmp_path/'run/artifacts').iterdir())
    asyncio.run(run())


def test_steering_clears_repeat_chain_at_existing_batch_boundary(inputs,tmp_path):
    folder=tmp_path/'run';queued=False
    def steer(e):
        nonlocal queued
        if e['type']=='tool_result' and e['call_id']=='two' and not queued:
            from agentharness.control import queue_instruction
            queue_instruction(folder,'新要求：请继续检查','steering-repeat-reset');queued=True
    p=ScriptedProvider([tool_reply(call(i,'list_directory',path='inputs')) for i in ('one','two','three')]+[final()])
    asyncio.run(Runtime(p,inputs,folder,repeat_tool_reminder=True,on_event=steer,live=False).run())
    cp=load_checkpoint(folder)
    assert cp['repeat_guard']['count']==1
    assert not any('重复调用提醒' in (m.get('content') or '') for m in p.requests[-1])


def test_thinking_history_cannot_silently_compact_away_under_context_pressure(inputs,tmp_path):
    thought='x'*24000
    body=tool_reply(call('one','list_directory',path='inputs')).message
    async def run():
        p,sent=transport_provider([response(body,thought=thought,finish='tool_calls')])
        try:
            result=await Runtime(p,inputs,tmp_path/'run',model_config=asdict(CFG),live=False,
                                 limits=Limits(max_context_estimated_tokens=7000,max_output_tokens=1000),
                                 context_settings=ContextSettings(trigger_tokens=1000,keep_turns=0)).run()
            assert result['state']=='LIMITED' and result['reason']=='context_budget'
            assert len(sent)==1
            assert thought in json.dumps(load_checkpoint(tmp_path/'run')['messages'])
        finally:await p.close()
    asyncio.run(run())

@pytest.mark.parametrize('streaming',[False,True])
def test_explicit_empty_reasoning_is_legal_not_a_silent_mode_fallback(streaming):
    async def run():
        if streaming:
            stream=Stream([part(delta(reasoning_content='',content='无需额外思考'),finish='stop')])
            p=streaming_provider(stream)
            reply=await p.complete_stream([], [CONTEXT_SPEC],100,2,lambda _:None)
            assert stream.closed
        else:
            p,sent=transport_provider([response(thought='')])
            try:reply=await p.complete([{'role':'user','content':'x'}],[CONTEXT_SPEC],100,2)
            finally:await p.close()
            assert sent[0]['thinking']=={'type':'enabled'}
        assert reply.message['reasoning_content']=='' and reply.message['_reasoning_scope']==CFG.base_url+'|'+CFG.model
    asyncio.run(run())

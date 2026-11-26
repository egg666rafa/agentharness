"""The new relay protocol stays isolated from legacy DeepSeek and frozen runs."""
import asyncio
import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.config import ModelConfig, use_config_file
from agentharness.provider import ChatCompletionsProvider, ProviderFailure, make_provider, public_message
from agentharness.responses_provider import ResponsesProvider
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider, final

RELAY = 'https://api.yunsuisui.top/v1'
DS = 'https://api.deepseek.com'
SOL = ModelConfig('gpt-6.2-sol', RELAY, 'high', 'responses')
TOOLS = [{'type':'function','function':{'name':'read_file','description':'Read','parameters':{'type':'object'}}}]


def response(*output, status='completed', model=SOL.model):
    return NS(model_dump=lambda **kwargs: {'status':status,'output':output,'model':model,'reasoning':{'effort':'high'},
        'usage':{'input_tokens':80,'output_tokens':12,'total_tokens':92,'output_tokens_details':{'reasoning_tokens':4}},
        'incomplete_details':{'reason':'max_output_tokens'} if status=='incomplete' else None})


def client_for(*results):
    requests=[]
    planned=iter(results)
    async def create(**kwargs):
        requests.append(kwargs)
        result=next(planned)
        if not kwargs.get('stream') or hasattr(result,'__aiter__'):return result
        class FixtureStream:
            async def __aiter__(self):
                status=result.model_dump()['status']
                yield NS(type='response.'+status,response=result)
            async def close(self):pass
        return FixtureStream()
    return NS(responses=NS(create=create)),requests


def test_stateless_function_pair_budget_and_no_cross_provider_reasoning():
    reason={'type':'reasoning','id':'rs_fixture','encrypted_content':'OPAQUE','summary':[]}
    call={'type':'function_call','name':'read_file','arguments':'{"path":"inputs/example.txt"}','call_id':'call_fixture'}
    client,requests=client_for(response(reason,call),response({'type':'message','content':[{'type':'output_text','text':'done'}]}))
    provider=make_provider(SOL,'fixture-only',client=client)
    other=ChatCompletionsProvider(ModelConfig(reasoning_effort='high',reasoning_protocol='deepseek'),'fixture-only',client=client)
    history=[{'role':'user','content':'Read file'}]
    async def scenario():
        first=await provider.complete(history,TOOLS,128,5)
        assert first.finish_reason=='tool_calls'
        assert first.usage['completion_tokens']==12
        assert 'OPAQUE' not in json.dumps(public_message(first.message))
        assert 'OPAQUE' not in json.dumps(other.wire_messages([first.message],TOOLS))
        assert 'OPAQUE' not in json.dumps(provider.payload([{**first.message,'_reasoning_scope':DS+'|deepseek-flash'}],TOOLS,128,5,False))
        accumulated=[*history,first.message,{'role':'tool','tool_call_id':'call_fixture','content':'actual value'}]
        # Runtime projects history before the adapter serializes it a second time.
        result=await provider.complete(provider.prepare_history(accumulated),TOOLS,128,5)
        assert result.message['content']=='done'
    asyncio.run(scenario())
    assert requests[0]['reasoning']=={'effort':'high'} and requests[0]['store'] is False
    assert 'previous_response_id' not in requests[1] and 'thinking' not in requests[0]
    assert requests[1]['input'][1:]==[reason,call,{'type':'function_call_output','call_id':'call_fixture','output':'actual value'}]
    assert requests[0]['tools']==[{'type':'function',**TOOLS[0]['function'],'strict':False}]


@pytest.mark.parametrize('terminal', ['completed','incomplete',None])
def test_stream_uses_terminal_receipt_and_never_executes_partial_calls(terminal):
    call={'type':'function_call','name':'read_file','arguments':'{}','call_id':'call_fixture'}
    class Stream:
        closed=False
        async def __aiter__(self):
            yield NS(type='response.output_text.delta',output_index=0,content_index=0,delta='text')
            yield NS(type='response.function_call_arguments.delta',output_index=0,delta='{}')
            if terminal:
                yield NS(type='response.'+terminal,response=response(call,status=terminal))
        async def close(self):self.closed=True
    stream=Stream();client,requests=client_for(stream)
    provider=ResponsesProvider(SOL,'fixture-only',client=client)
    deltas=[]
    async def scenario():
        request=provider.complete_stream([{'role':'user','content':'read'}],TOOLS,128,5,deltas.append)
        if terminal is None:
            with pytest.raises(ProviderFailure,match='connection'):await request
        else:
            reply=await request
            assert reply.finish_reason==('tool_calls' if terminal=='completed' else 'length')
            assert ('tool_calls' in reply.message)==(terminal=='completed')
    asyncio.run(scenario())
    assert stream.closed and requests[0]['stream'] is True and deltas==['text']


def test_http_new_default_and_dropdown_routes_keep_existing_frozen_turns(tmp_path,monkeypatch):
    profiles={'default_profile':'relay','profiles':{
        'relay':{'base_url':RELAY,'model':SOL.model,'reasoning_protocol':'responses','reasoning_effort':'high','api_key':'test-relay-key'},
        'deepseek':{'base_url':DS,'model':'deepseek-flash','reasoning_protocol':'deepseek','reasoning_effort':'high','api_key':'test-ds-key'}}}
    config_path=tmp_path/'config.json';config_path.write_text(json.dumps(profiles),encoding='utf8')
    used=[]
    def selected(config,key,**kwargs):
        used.append((config,key,type(make_provider(config,key,client=object()))))
        return ScriptedProvider([final('test fixture')])
    monkeypatch.setattr('agentharness.sessions.make_provider',selected)
    with use_config_file(config_path):
        manager=ChatManager(tmp_path/'run')
        async def startup(): pass
        monkeypatch.setattr(manager,'start',startup)  # Queue all three before executing any.
        c=TestClient(create_app(manager),base_url='http://127.0.0.1:8765',headers={'x-agentharness':'local'})
        assert c.get('/').status_code==200
        index=c.get('/api/index').json()
        assert index['default_profile']=='relay' and 'test-relay-key' not in json.dumps(index)
        cid=c.post('/api/sessions',json={}).json()['id']
        assert manager.session(cid)['profile']=='relay'
        url=f'/api/sessions/{cid}/messages'
        queued=[]
        for i,profile in enumerate(('relay','deepseek','relay')):
            r=c.post(url,json={'profile':profile,'message':f'New user task {i}','request_id':f'switch-model-{i}'})
            assert r.status_code==200,r.json()
            queued.append(r.json()['id'])
        expected=[(RELAY,SOL.model,'responses'),(DS,'deepseek-flash','deepseek'),(RELAY,SOL.model,'responses')]
        frozen=[json.loads(manager.turn(key)['model_config']) for key in queued]
        assert [(d['base_url'],d['model'],d['reasoning_protocol']) for d in frozen]==expected
        # Exact credential and actual provider class follow the selected route.
        async def drive():
            for key in queued:
                from agentharness.control import RunControl
                manager.controls[key]=RunControl()
                await manager._run_turn(manager.turn(key))
                assert manager.turn(key)['state']=='COMPLETED'
            await manager.close()
        asyncio.run(drive())
    assert [(c.base_url,c.model,c.reasoning_protocol) for c,_,_ in used]==expected
    assert [k for _,k,_ in used]==['test-relay-key','test-ds-key','test-relay-key']
    assert [t for _,_,t in used]==[ResponsesProvider,ChatCompletionsProvider,ResponsesProvider]


@pytest.mark.parametrize('model,url,effort', [('gpt-6.1-sol',RELAY,'high'),(SOL.model,DS,'high'),(SOL.model,RELAY,'off')])
def test_responses_guard_does_not_widen_to_unverified_routes(model,url,effort):
    with pytest.raises(ValueError,match='verified Yunsuisui'):
        ModelConfig(model,url,effort,'responses')

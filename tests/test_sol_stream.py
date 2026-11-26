import asyncio
import json

import httpx
import httpx2
import pytest
from openai import APIConnectionError, AsyncOpenAI

from agentharness.provider import ProviderFailure, classify_chat_error
from agentharness.responses_provider import ResponsesProvider
from test_sol_route import SOL


def sse(*items):
    return ''.join(f'event: {item["type"]}\ndata: {json.dumps(item)}\n\n' for item in items).encode()


def event(kind, **kwargs):
    return {'type':'response.'+kind, **kwargs}


def test_real_sdk_rebuilds_interleaved_tool_deltas_and_terminal_usage():
    api_calls=[]
    opaque={'type':'reasoning','id':'rs_1','summary':[],'encrypted_content':'opaque'}
    a={'type':'function_call','id':'fc_1','call_id':'call_a','name':'read_file','arguments':'','status':'in_progress'}
    b={'type':'function_call','id':'fc_2','call_id':'call_b','name':'write_file','arguments':'','status':'in_progress'}
    m={'type':'message','id':'msg_1','role':'assistant','content':[],'status':'in_progress'}
    end={'id':'resp_1','model':SOL.model,'status':'completed','output':[opaque,dict(a,status='completed'),dict(b,status='completed'),dict(m,status='completed')],
         'usage':{'input_tokens':15,'output_tokens':12,'output_tokens_details':{'reasoning_tokens':7},'total_tokens':27}}
    def fake(req):
        api_calls.append(json.loads(req.content))
        return httpx.Response(200,headers={'content-type':'text/event-stream'},content=sse(
            event('output_item.added',output_index=1,item=a),
            event('output_item.added',output_index=2,item=b),
            event('output_item.added',output_index=3,item=m),
            event('function_call_arguments.delta',output_index=1,item_id='fc_1',delta='{"p'),
            event('function_call_arguments.delta',output_index=2,item_id='fc_2',delta='{"f":'),
            event('function_call_arguments.delta',output_index=1,item_id='fc_1',delta='":"a"}'),
            event('function_call_arguments.delta',output_index=2,item_id='fc_2',delta='"b"}'),
            event('output_text.delta',output_index=3,content_index=0,item_id='msg_1',delta='hel'),
            event('output_text.delta',output_index=3,content_index=0,item_id='msg_1',delta='lo'),
            event('completed',response=end)))
    async def exercise():
        async with AsyncOpenAI(api_key='fixture',base_url=SOL.base_url,max_retries=0,
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(fake))) as client:
            return await ResponsesProvider(SOL,'fixture',client=client).complete([{'role':'user','content':'go'}],[],1000,10)
    reply=asyncio.run(exercise())
    assert api_calls[0]['stream'] is True and 'stream_options' not in api_calls[0]
    assert reply.finish_reason=='tool_calls' and reply.message['content']=='hello'
    assert [c['id'] for c in reply.message['tool_calls']]==['call_a','call_b']
    assert [json.loads(c['function']['arguments']) for c in reply.message['tool_calls']]==[{'p':'a'},{'f':'b'}]
    assert reply.message['_responses_reasoning']==[opaque]
    assert reply.usage['completion_tokens']==12 and reply.usage['output_tokens_details']['reasoning_tokens']==7


@pytest.mark.parametrize('broken',[False,True])
def test_stream_error_receipt_and_stream_is_closed(broken):
    class Body(httpx.AsyncByteStream):
        closed=False
        async def aclose(self):self.closed=True
        async def __aiter__(self):
            yield sse(event('output_text.delta',output_index=0,content_index=0,item_id='msg_1',delta='untrusted text'))
            if broken:raise httpx.ReadError('do not log this secret')
    body=Body()
    async def exercise():
        async with AsyncOpenAI(api_key='fixture',base_url=SOL.base_url,max_retries=0,
             http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,stream=body,headers={'content-type':'text/event-stream'})))) as client:
            with pytest.raises(ProviderFailure,match='connection') as err:
                await ResponsesProvider(SOL,'fixture',client=client).complete([{'role':'user','content':'go'}],[],1000,10)
            return err.value
    error=asyncio.run(exercise())
    assert body.closed and error.transient and error.http_status==200
    assert error.diagnostic['exception_class']==('ReadError' if broken else 'StreamEndedBeforeTerminal')
    assert error.diagnostic['transport_phase']=='sse_body' and error.diagnostic['elapsed_seconds']>=0
    assert error.diagnostic['first_event_seconds']>=0 and 'untrusted' not in str(error.diagnostic)


def test_native_httpx2_cause_is_not_discarded():
    err=APIConnectionError(request=httpx2.Request('POST',SOL.base_url))
    err.__cause__=httpx2.RemoteProtocolError('fixture')
    result=classify_chat_error(err)
    assert (result.transport,result.not_sent,result.transient)==('RemoteProtocolError',False,True)
    err.__cause__=httpx2.ConnectTimeout('fixture')
    result=classify_chat_error(err)
    assert (result.transport,result.not_sent)==('ConnectTimeout',True)

"""Stateless Responses transport for the explicitly verified relay route."""
import json
import time

import httpx
import httpx2
from openai import APIConnectionError, APIStatusError, APITimeoutError
from .provider import ChatCompletionsProvider, ProviderFailure, Reply, classify_chat_error, parse_failure, public_message, reported_usage


MAX_RESPONSE_CHARS = 200_000


def as_data(x):
    if hasattr(x,'model_dump'):
        return x.model_dump(mode='json',exclude_none=True)
    return x if isinstance(x,dict) else vars(x)


class StreamOutput:
    """Key fragments by wire indices, but commit only on a terminal receipt."""
    def __init__(self):
        self.items, self.args, self.text = {}, {}, {}
        self.size = 0

    def add(self,event):
        kind = event['type']
        if kind in ('response.output_item.added','response.output_item.done'):
            idx = event['output_index']
            item = as_data(event['item'])
            initial = self.items.get(idx,{})
            self.items[idx] = initial | item
            self.size += len(json.dumps(item,ensure_ascii=False))
        elif kind in ('response.output_text.delta','response.output_text.done',
                      'response.function_call_arguments.delta','response.function_call_arguments.done'):
            idx = event['output_index']
            table = self.text if kind.startswith('response.output_text') else self.args
            key = (idx,event.get('content_index',0)) if table is self.text else idx
            done = kind.endswith('.done')
            value = event[('text' if table is self.text else 'arguments') if done else 'delta']
            if not isinstance(value,str):raise ValueError('Non-text fragment')
            if done:table[key] = [value]
            else:table.setdefault(key,[]).append(value)
            self.size += len(value)
        if self.size > MAX_RESPONSE_CHARS * 4:
            raise ValueError('Stream payload exceeds bound')

    def finish(self,body):
        if body.get('status')!='completed':return body
        output = body.get('output')
        if output is not None and not isinstance(output,list):return body
        emitted = {i:as_data(item) for i,item in enumerate(output or [])}
        ids = sorted(set(self.items) | set(emitted))
        items = []
        for i in ids:
            hints = self.items.get(i,{})
            final = emitted.get(i,{})
            item = hints | final
            if hints.get('id') and final.get('id') and hints['id']!=final['id']:
                raise parse_failure('malformed_responses_reply','sse_item_identity_mismatch',body,reported_usage(body.get('usage')))
            if item.get('type')=='function_call' and not item.get('arguments') and i in self.args:
                item['arguments'] = ''.join(self.args[i])
            if item.get('type')=='message':
                content = {j:dict(p) for j,p in enumerate(item.get('content') or [])}
                for (index,j), fragments in self.text.items():
                    if index==i and (j not in content or content[j].get('type')=='output_text' and not content[j].get('text')):
                        content[j] = {'type':'output_text','text':''.join(fragments)}
                item['content'] = [content[j] for j in sorted(content)]
            items.append(item)
        return {**body,'output':items}


class ResponsesProvider(ChatCompletionsProvider):
    # Reuse only the SDK client lifecycle, metadata discovery and capability gate.
    def prepare_history(self, messages):
        result = []
        for original in messages:
            message = public_message(original)
            if original.get('_reasoning_scope') == self.reasoning_scope and original.get('_responses_reasoning'):
                message['_responses_reasoning'] = original['_responses_reasoning']
                message['_reasoning_scope'] = self.reasoning_scope
            result.append(message)
        return result

    def payload(self, messages, tools, max_tokens, timeout, stream):
        inputs = []
        for message in self.prepare_history(messages):
            role, content = message['role'], message.get('content')
            if role == 'tool':
                inputs.append({'type':'function_call_output','call_id':message['tool_call_id'],'output':content})
                continue
            if role == 'assistant':
                inputs.extend(message.get('_responses_reasoning', []))
            if content:
                if not isinstance(content, str):
                    raise ProviderFailure('responses_text_input_required')
                inputs.append({'role':role,'content':content})
            if role == 'assistant':
                inputs.extend({'type':'function_call','call_id':c['id'],**c['function']} for c in message.get('tool_calls', []))
        functions = [{'type':'function', **t['function'], 'strict':False} for t in tools or []]
        return {'model':self.config.model,'input':inputs,'tools':functions,'store':False,
                'reasoning':{'effort':self.config.reasoning_effort},'include':['reasoning.encrypted_content'],
                'max_output_tokens':max_tokens,'timeout':timeout,'stream':stream,
                **({'text':{'format':{'type':'json_object'}}} if self.json_mode else {})}

    def reply(self, response):
        data = response.model_dump(mode='json', exclude_none=True) if hasattr(response,'model_dump') else response
        if not isinstance(data,dict):
            raise parse_failure('malformed_responses_reply','responses_envelope',data)
        usage = reported_usage(data.get('usage'))
        model = data.get('model') if data.get('model') == self.config.model else None
        try:
            return self._decode_reply(data, usage)
        except ProviderFailure as e:
            raise parse_failure(e.code,'responses_envelope_or_route',data,usage,model) from None
        except (KeyError, TypeError, ValueError, AttributeError):
            raise parse_failure('malformed_responses_reply','responses_output_item',data,usage,model) from None

    def _decode_reply(self, data, usage):
        status = data['status']
        if data['model'] != self.config.model:
            raise ProviderFailure('provider_returned_unselected_model')
        effort = (data.get('reasoning') or {}).get('effort')
        if effort and effort != self.config.reasoning_effort:
            raise ProviderFailure('provider_returned_unselected_reasoning_effort')
        if status == 'incomplete':
            finish = 'length' if (data.get('incomplete_details') or {}).get('reason') == 'max_output_tokens' else 'content_filter'
            return Reply({'role':'assistant','content':None},finish,data['model'],usage)
        if status != 'completed':
            raise ProviderFailure('responses_request_not_completed')
        text, calls, reasoning = [], [], []
        refused = False
        for item in data['output']:
            match item['type']:
                case 'message':
                    for part in item['content']:
                        if part['type']=='output_text':text.append(part['text'])
                        elif part['type']=='refusal':refused=True
                        else:raise ValueError()
                case 'function_call':
                    if item.get('status') not in (None,'completed') or not all(isinstance(item.get(k),str) and item[k] for k in ('call_id','name','arguments')):raise ValueError()
                    calls.append({'id':item['call_id'],'type':'function','function':{'name':item['name'],'arguments':item['arguments']}})
                case 'reasoning':
                    if item.get('encrypted_content'):
                        reasoning.append({'type':'reasoning','id':item['id'],'summary':[],'encrypted_content':item['encrypted_content']})
                case _:raise ValueError()
        message = {'role':'assistant','content':''.join(text) or None}
        if refused:
            return Reply(message,'content_filter',data['model'],usage)
        if not text and not calls:raise ValueError()
        if calls:
            message['tool_calls'] = calls
            if reasoning:
                message.update(_responses_reasoning=reasoning,_reasoning_scope=self.reasoning_scope)
        if len(str(message)) > 200000:raise ValueError()
        return Reply(message,'tool_calls' if calls else 'stop',data['model'],usage)

    async def _request(self, messages, tools, max_tokens, timeout, on_delta=None):
        stream = None
        started = time.monotonic()
        headers_at = first_event_at = last_event_at = status = None
        phase = 'request_headers'
        seen = StreamOutput()
        try:
            stream = await self.client.responses.create(**self.payload(messages,tools,max_tokens,timeout,True))
            headers_at = time.monotonic()
            http = getattr(stream,'response',None)
            if http is not None:
                status = http.status_code
                kind = http.headers.get('content-type','').partition(';')[0].strip().lower()
                if kind in ('application/json','application/problem+json'):
                    phase = 'unexpected_json_body'
                    await http.aread()
                    body = http.json()
                    reply = self.reply(body)
                    raise parse_failure('responses_expected_stream',phase,body,reply.usage,reply.model)
            phase = 'sse_body'
            async for raw in stream:
                last_event_at = time.monotonic()
                if first_event_at is None:first_event_at = last_event_at
                event = as_data(raw)
                kind = event.get('type')
                if kind in ('response.completed','response.incomplete','response.failed'):
                    phase = 'terminal_decode'
                    body = as_data(event['response'])
                    # Never release partial/cancelled tool calls to the Runtime.
                    return self.reply(seen.finish(body))
                if kind == 'error':
                    raise parse_failure('responses_stream_error','sse_error_event',event)
                seen.add(event)
                if kind == 'response.output_text.delta' and on_delta is not None:
                    on_delta(event['delta'])
            raise ProviderFailure('connection',transport='StreamEndedBeforeTerminal',transient=True)
        except (ProviderFailure, APIConnectionError, APIStatusError, APITimeoutError,
                httpx.RequestError, httpx2.RequestError, ConnectionResetError, OSError,
                ValueError, AttributeError, TypeError, KeyError) as exc:
            if isinstance(exc,ProviderFailure):
                failure = exc
            elif isinstance(exc,(APIConnectionError,APIStatusError,APITimeoutError)):
                failure = classify_chat_error(exc)
            elif isinstance(exc,(httpx.RequestError,httpx2.RequestError,OSError)):
                timeout_types = (httpx.TimeoutException,httpx2.TimeoutException,TimeoutError)
                failure = ProviderFailure('provider_timeout' if isinstance(exc,timeout_types) else 'connection',
                                          transient=True,transport=type(exc).__name__)
            else:
                failure = ProviderFailure('malformed_responses_reply')
            end = time.monotonic()
            chain = []
            cause = exc
            for _ in range(4):
                if cause is None:break
                chain.append(type(cause).__name__)
                cause = cause.__cause__
            failure.http_status = failure.http_status if failure.http_status is not None else status
            failure.diagnostic = {**(failure.diagnostic or {}),'transport_phase':phase,
                'exception_class':failure.transport or chain[-1],'exception_chain':chain,
                'elapsed_seconds':round(end-started,3),
                'headers_seconds':None if headers_at is None else round(headers_at-started,3),
                'first_event_seconds':None if first_event_at is None else round(first_event_at-started,3),
                'seconds_since_last_event':None if last_event_at is None else round(end-last_event_at,3),
                'http_status':failure.http_status}
            raise failure from None
        finally:
            if stream is not None:
                await stream.close()

    async def complete(self, messages, tools, max_tokens, timeout):
        return await self._request(messages,tools,max_tokens,timeout)

    async def complete_stream(self, messages, tools, max_tokens, timeout, on_delta):
        return await self._request(messages,tools,max_tokens,timeout,on_delta)

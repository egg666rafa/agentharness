"""Protocol adaptation only: no planning, execution loop, or automatic retries."""
from dataclasses import dataclass
from typing import Any
import httpx
import httpx2
import re
from types import SimpleNamespace
from openai import AsyncOpenAI, APIConnectionError, APIStatusError, APITimeoutError, DefaultAsyncHttpxClient
from .config import ModelConfig


class ProviderFailure(Exception):
    def __init__(self, code: str, *, http_status=None, transport=None, not_sent=False, transient=False, usage=None, returned_model=None, diagnostic=None):
        self.code = code
        self.http_status = http_status
        self.transport = transport
        self.not_sent = not_sent
        self.transient = transient
        self.usage, self.returned_model, self.diagnostic = usage, returned_model, diagnostic
        super().__init__(code)


USAGE_FIELDS = {'prompt_tokens', 'completion_tokens', 'input_tokens', 'output_tokens', 'total_tokens',
                'prompt_cache_hit_tokens', 'prompt_cache_miss_tokens', 'cached_tokens', 'reasoning_tokens'}
USAGE_DETAILS = {'input_tokens_details', 'output_tokens_details', 'prompt_tokens_details', 'completion_tokens_details'}


def reported_usage(value):
    if hasattr(value, 'model_dump'):
        value = value.model_dump(mode='json')
    if not isinstance(value, dict):
        return None
    result = {k:v for k,v in value.items() if k in USAGE_FIELDS and type(v) is int and v >= 0}
    for k in USAGE_DETAILS:
        if isinstance(value.get(k), dict):
            kept = {a:b for a,b in value[k].items() if a in USAGE_FIELDS and type(b) is int and b >= 0}
            if kept:result[k] = kept
    if 'output_tokens' in result:
        result.setdefault('completion_tokens', result['output_tokens'])
    return result or None


def redacted_shape(value, depth=0):
    """Only field structure and lengths: never log text, reasoning, arguments or IDs."""
    if depth >= 6:return {'type':type(value).__name__}
    if isinstance(value, dict):
        return {'type':'object','fields':{(key if isinstance(key, str) and re.fullmatch(r'[a-zA-Z_]{1,48}',key)
            and not any(x in key.lower() for x in ('credential','authorization','secret','apikey','api_key')) else '<redacted-key>'):
                redacted_shape(v, depth+1) for key,v in list(value.items())[:24]}, 'count':len(value)}
    if isinstance(value, list):
        return {'type':'array','count':len(value),'items':[redacted_shape(v,depth+1) for v in value[:4]]}
    if isinstance(value, str):return {'type':'string','characters':len(value)}
    return {'type':type(value).__name__}


def parse_failure(code, stage, data, usage=None, model=None):
    return ProviderFailure(code, usage=usage, returned_model=model,
                           diagnostic={'stage':stage,'response_structure':redacted_shape(data)})


async def response_body(resource, **kwargs):
    # Before SDK body-model coercion, capture valid JSON so that bad content
    # cannot discard usage already returned by the server. Test doubles may
    # expose only create() and are handled by the adapters below.
    raw = getattr(resource, 'with_raw_response', None)
    if raw is not None:
        reply = await raw.create(**kwargs)
        try:
            return reply.http_response.json()
        except ValueError:
            raise parse_failure('malformed_response','http_body_not_json',None) from None
    return await resource.create(**kwargs)


def classify_chat_error(exc):
    if isinstance(exc, APIStatusError):
        status=exc.status_code
        code={400:'request_rejected',401:'authentication',403:'authorization',
              404:'endpoint_or_model_not_found',429:'rate_limit'}.get(status,'http_error')
        # A forwarding gateway can return an error after the upstream accepted the request.
        return ProviderFailure(code,http_status=status,transient=status in {408,429,500,502,503,504})
    cause=exc.__cause__
    not_sent=isinstance(cause,(httpx.ConnectTimeout,httpx.ConnectError,httpx.PoolTimeout,
                               httpx2.ConnectTimeout,httpx2.ConnectError,httpx2.PoolTimeout))
    return ProviderFailure('provider_timeout' if isinstance(exc,APITimeoutError) else 'connection',
                           transport=type(cause).__name__ if cause is not None else type(exc).__name__,
                           not_sent=not_sent,transient=True)


@dataclass
class Reply:
    message: dict[str, Any]
    finish_reason: str
    model: str
    usage: dict[str, Any] | None


def public_message(message):
    return {key:value for key,value in message.items() if key not in {'reasoning_content','_reasoning_scope','_responses_reasoning'}}


class ChatCompletionsProvider:
    def __init__(self, config: ModelConfig, key: str, *, client=None, json_mode=False, allow_missing_reasoning=False):
        if type(json_mode) is not bool:raise ValueError("json_mode must be boolean")
        self.json_mode = json_mode
        self.allow_missing_reasoning = allow_missing_reasoning
        self.config = config
        self.client = client or AsyncOpenAI(api_key=key, base_url=config.base_url, max_retries=0,
            http_client=DefaultAsyncHttpxClient(follow_redirects=False))

    @property
    def supports_images(self):
        from .image_inputs import vision_enabled
        return vision_enabled(self.config)

    def image_tokens(self,messages):
        store=getattr(self,'image_store',None)
        return store.token_reserve(messages) if store and self.supports_images else 0

    @property
    def reasoning_scope(self):
        return self.config.base_url + '|' + self.config.model

    @property
    def thinking_enabled(self):
        return self.config.reasoning_protocol=='deepseek' and self.config.reasoning_effort!='off'

    def prepare_history(self,messages):
        result=[]
        for original in messages:
            message=dict(original)
            if not self.thinking_enabled or message.get('_reasoning_scope')!=self.reasoning_scope:
                message=public_message(message)
            result.append(message)
        return result

    def options(self):
        result = {}
        if self.thinking_enabled:
            result = {'reasoning_effort':self.config.reasoning_effort,
                      'extra_body':{'thinking':{'type':'enabled'}}}
        elif self.config.base_url=='https://api.deepseek.com' or self.config.reasoning_protocol=='deepseek':
            result = {'extra_body':{'thinking':{'type':'disabled'}}}
        if self.json_mode:
            # Opt-in evaluator transport only. JSON mode does not validate the
            # rubric schema, evidence quotes or factual accuracy; the host does.
            result['response_format'] = {'type':'json_object'}
        return result

    def accept_reasoning(self,value):
        if value is not None and (not isinstance(value,str) or len(value)>200000):
            raise ValueError('Invalid reasoning field')
        if not self.thinking_enabled and value:
            raise ValueError('Unexpected reasoning while disabled')
        return value or ''

    def wire_messages(self,messages,tools=None):
        messages=self.prepare_history(messages)
        messages=[{k:v for k,v in m.items() if k not in {'_reasoning_scope','_responses_reasoning'}} for m in messages]
        for message in messages:
            if self.thinking_enabled and tools and message.get('role')=='assistant':
                if not self.allow_missing_reasoning:
                    message.setdefault('reasoning_content','')
            else:
                message.pop('reasoning_content',None)
        from .tools import ToolFailure
        store=getattr(self,'image_store',None)
        if not store or not self.supports_images:return messages
        try:return store.expand(messages)
        except ToolFailure as exc:raise ProviderFailure('image_'+exc.code) from None

    async def complete(self, messages, tools, max_tokens, timeout):
        options = self.options()
        try:
            response = await response_body(self.client.chat.completions,
                model=self.config.model, messages=self.wire_messages(messages,tools), tools=tools,
                max_tokens=max_tokens, timeout=timeout, stream=False,
                **options,
            )
        except ProviderFailure:
            raise
        except (APITimeoutError, APIStatusError, APIConnectionError) as exc:
            raise classify_chat_error(exc) from None
        except Exception:
            raise ProviderFailure("provider_protocol_or_client_error") from None
        if hasattr(response, 'model_dump'):
            response = response.model_dump(mode='json')
        data = response if isinstance(response, dict) else vars(response) if hasattr(response,'__dict__') else {}
        model = data.get('model') if data.get('model') == self.config.model else None
        usage = reported_usage(data.get('usage'))
        stage = 'chat_choices'
        try:
            choices = data['choices']
            if not isinstance(choices,list) or len(choices) != 1:
                raise ValueError()
            choice = SimpleNamespace(**choices[0]) if isinstance(choices[0],dict) else choices[0]
            stage = 'chat_message'
            msg = SimpleNamespace(**choice.message) if isinstance(choice.message,dict) else choice.message
            raw_reasoning = getattr(msg,'reasoning_content',None)
            stage = 'missing_reasoning' if raw_reasoning is None else 'malformed_or_oversize_reasoning'
            reasoning = self.accept_reasoning(raw_reasoning)
            if self.thinking_enabled and raw_reasoning is None and not self.allow_missing_reasoning:
                raise ValueError()
            stage = 'chat_message_content'
            if msg.content is not None and not isinstance(msg.content,str):raise ValueError()
            message = {'role':'assistant','content':msg.content}
            if self.thinking_enabled and raw_reasoning is not None:
                message.update(reasoning_content=reasoning,_reasoning_scope=self.reasoning_scope)
            stage = 'chat_tool_calls'
            if getattr(msg,'tool_calls',None):
                calls = []
                for raw in msg.tool_calls:
                    c = SimpleNamespace(**raw) if isinstance(raw,dict) else raw
                    f = SimpleNamespace(**c.function) if isinstance(c.function,dict) else c.function
                    calls.append({'id':c.id,'type':'function','function':{'name':f.name,'arguments':f.arguments}})
                message['tool_calls'] = calls
            stage = 'chat_finish_reason_or_model'
            if not isinstance(choice.finish_reason,str) or not isinstance(data.get('model'),str):raise ValueError()
            return Reply(message,choice.finish_reason,data['model'],usage)
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise parse_failure('malformed_response',stage,data,usage,model) from None

    async def complete_stream(self,messages,tools,max_tokens,timeout,on_delta):
        """Accumulate a complete native tool response; deltas never execute tools."""
        stream=None
        content=[]; reasoning=[]; reasoning_seen=False; calls={}; finish=None; usage=None; model=self.config.model; size=0
        options=self.options()
        try:
            stream=await self.client.chat.completions.create(model=self.config.model,messages=self.wire_messages(messages,tools),tools=tools,
                max_tokens=max_tokens,timeout=timeout,stream=True,stream_options={"include_usage":True},**options)
            async for chunk in stream:
                if chunk.usage:
                    usage=chunk.usage.model_dump(mode='json')
                if chunk.model:model=chunk.model
                if not chunk.choices:continue
                if len(chunk.choices)!=1:raise ValueError()
                choice=chunk.choices[0];delta=choice.delta
                raw_reasoning=getattr(delta,'reasoning_content',None)
                reasoning_seen=reasoning_seen or raw_reasoning is not None
                thought=self.accept_reasoning(raw_reasoning)
                if thought:reasoning.append(thought);size+=len(thought)
                if delta.content:
                    if not isinstance(delta.content,str):raise ValueError()
                    content.append(delta.content);size+=len(delta.content)
                    on_delta(delta.content)
                for call in delta.tool_calls or []:
                    if type(call.index) is not int or call.index<0 or call.index>15:raise ValueError()
                    target=calls.setdefault(call.index,{'id':'','type':'function','function':{'name':'','arguments':''}})
                    if call.id:target['id']+=call.id
                    if call.function:
                        target['function']['name']+=call.function.name or ''
                        fragment=call.function.arguments or ''
                        target['function']['arguments']+=fragment;size+=len(fragment)
                if size>200000:raise ValueError()
                if choice.finish_reason:finish=choice.finish_reason
            if not finish:raise ValueError()
            message={'role':'assistant','content':''.join(content) or None}
            if self.thinking_enabled and not reasoning_seen and not self.allow_missing_reasoning:
                raise ValueError('Missing reasoning from selected thinking protocol')
            if self.thinking_enabled and reasoning_seen:
                message.update(reasoning_content=''.join(reasoning),_reasoning_scope=self.reasoning_scope)
            if calls:message['tool_calls']=[calls[i] for i in sorted(calls)]
            if not calls and not message['content']:raise ValueError()
            return Reply(message,finish,model,usage)
        except ProviderFailure:
            raise
        except APITimeoutError:
            raise ProviderFailure('provider_timeout', transport='StreamEndedBeforeTerminal' if stream is not None else None) from None
        except APIStatusError as exc:
            raise ProviderFailure({400:'request_rejected',401:'authentication',403:'authorization',
                404:'endpoint_or_model_not_found',429:'rate_limit'}.get(exc.status_code,'http_error'), http_status=exc.status_code) from None
        except APIConnectionError:
            raise ProviderFailure('connection', transport='StreamEndedBeforeTerminal' if stream is not None else None) from None
        except Exception:
            raise ProviderFailure('malformed_stream_response') from None
        finally:
            if stream is not None:
                await stream.close()

    async def list_models(self, timeout=15):
        """One bounded metadata request; no completions and no automatic pagination."""
        try:
            page = await self.client.models.list(timeout=timeout)
            ids = [model.id for model in page.data]
            if len(ids) > 2000 or any(not isinstance(model, str) or len(model) > 200 for model in ids):
                raise ProviderFailure("malformed_model_list")
            return sorted(set(ids))
        except ProviderFailure:
            raise
        except APITimeoutError:
            raise ProviderFailure("provider_timeout") from None
        except APIStatusError as exc:
            raise ProviderFailure({401: "authentication", 403: "authorization", 404: "models_endpoint_unavailable",
                                   429: "rate_limit"}.get(exc.status_code, "http_error")) from None
        except APIConnectionError:
            raise ProviderFailure("connection") from None
        except Exception:
            raise ProviderFailure("malformed_model_list") from None

    async def close(self):
        await self.client.close()



class VerifiedSidecarProvider(ChatCompletionsProvider):
    """Planning and nodes use the same provenance-checked SSE as the controller."""
    def accept_reasoning(self,value):
        # Some relays send a separate reasoning delta even on an ordinary chat route.
        # Do not persist, render or feed it back; keep the existing shape/size guard.
        if not self.thinking_enabled and isinstance(value,str) and len(value)<=200000:
            return ''
        return super().accept_reasoning(value)

    async def complete(self,messages,tools,max_tokens,timeout):
        return await self.complete_stream(messages,tools,max_tokens,timeout,lambda _:None)


def make_provider(config, key, *, chat_factory=ChatCompletionsProvider, **options):
    if config.reasoning_protocol == 'responses':
        from .responses_provider import ResponsesProvider
        return ResponsesProvider(config,key,**options)
    return chat_factory(config,key,**options)

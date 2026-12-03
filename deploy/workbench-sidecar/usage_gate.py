"""Pinned LiteLLM OpenAI-stream hook: bill only fields seen before normalization."""
from importlib.metadata import version


def _reported(value):
    if hasattr(value, 'model_dump'):
        value = value.model_dump(exclude_unset=True)
    if not isinstance(value, dict):
        return None
    keys = ('prompt_tokens', 'completion_tokens', 'total_tokens')
    if not all(type(value.get(key)) is int and value[key] >= 0 for key in keys):
        return None
    if value['prompt_tokens'] + value['completion_tokens'] != value['total_tokens']:
        return None
    tracked = {key:value[key] for key in keys}
    # Preserve numeric cache/reasoning breakdowns only when supplied upstream.
    for key in ('prompt_tokens_details','completion_tokens_details'):
        if isinstance(details := value.get(key), dict):
            subset = {name:details[name] for name in ('cached_tokens','reasoning_tokens','audio_tokens','text_tokens')
                      if type(details.get(name)) is int and details[name] >= 0}
            if subset:tracked[key] = subset
    return tracked


def install():
    # These hooks are internal APIs. A different build must pass the fixture before activation.
    if (version('litellm'),version('openai')) != ('1.112.1','3.62.2'):
        raise RuntimeError('Reported usage hook requires the verified LiteLLM/OpenAI SDK pair')
    from openai import AsyncOpenAI
    from openai.types.chat import ChatCompletionChunk
    from litellm.llms.openai.openai import _ChatCompletionChunkDecoder
    from litellm.litellm_core_utils.streaming_handler import CustomStreamWrapper
    from litellm.types.utils import Usage

    key = 'agentharness.verified_provider_usage'
    original_decode = AsyncOpenAI._process_response_data
    original_build = CustomStreamWrapper._async_build_complete_streaming_response

    def observe(self, *, data, cast_to, response):
        # Observe the SDK-decoded JSON before any SDK/LiteLLM model type coercion.
        # The httpx response holds the proof, not a process-global or per-model cache.
        if cast_to in (ChatCompletionChunk,_ChatCompletionChunkDecoder) and isinstance(data,dict):
            raw = data.get('usage')
            if raw is not None:
                response.extensions[key] = _reported(raw)
        return original_decode(self,data=data,cast_to=cast_to,response=response)

    async def settle(self):
        reply = await original_build(self)
        if reply is not None:
            upstream = getattr(self.completion_stream,'response',None)
            original = upstream.extensions.get(key) if self.custom_llm_provider=='openai' and upstream is not None else None
            # Never use the builder's estimate. The Runtime SDK sees usage=None for missing or malformed upstream usage.
            reply.usage = Usage(**original) if original is not None else None
        return reply

    AsyncOpenAI._process_response_data = observe
    CustomStreamWrapper._async_build_complete_streaming_response = settle

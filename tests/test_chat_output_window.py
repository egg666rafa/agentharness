"""New-chat response headroom without taking away the old input headroom."""
import asyncio
from dataclasses import replace
import json

import httpx
from openai import AsyncOpenAI
import pytest

from agentharness.config import ModelConfig, Limits
from agentharness.context import ContextSettings
from agentharness.control import queue_instruction
from agentharness.preferences import Preferences
from agentharness.provider import ChatCompletionsProvider
from agentharness.runtime import Runtime
from agentharness.tasks import get_task


@pytest.mark.parametrize('long_input', [False, True])
def test_larger_chat_cap_preserves_input_and_respects_wire_budget(tmp_path, long_input):
    # Accepted bounded supplements are mandatory for this turn.
    instruction = 'Fixed task.\n' + ('x' * 3800 if long_input else 'Short input.')
    config = ModelConfig(reasoning_effort='high', reasoning_protocol='deepseek')
    limits = Limits(max_steps=48, max_model_calls=48, max_tool_calls=120, max_seconds=1200,
                    request_timeout=120, max_output_tokens=16384, total_output_tokens=131072,
                    max_context_estimated_tokens=64000)
    preferences = Preferences(tmp_path)

    async def evaluate(label, cap):
        root = tmp_path/label
        inputs = root/'inputs'
        inputs.mkdir(parents=True)
        frozen = preferences.snapshot('general', None, None, config, replace(limits, max_output_tokens=cap),
                                      adapt_default_output=True)
        sent = []

        def mock(req):
            body = json.loads(req.content)
            sent.append(body)
            wanted = 100 if long_input else 26000
            demand = min(wanted, body['max_tokens'])
            ref = {'id': 'fixture', 'object': 'chat.completion.chunk', 'created': 1, 'model': config.model}
            frames = [{**ref, 'choices': [{'index': 0, 'finish_reason': None, 'delta': {'role':'assistant'}}]}]
            # Protocol usage is synthetic; drive the actual SDK with a long, bounded stream.
            for _ in range(1 if long_input else 26):
                frames.append({**ref, 'choices': [{'index': 0, 'finish_reason': None,
                                                   'delta': {'reasoning_content': 'r'*1000}}]})
            frames += [{**ref, 'choices':[{'index':0,'finish_reason':'stop' if wanted <= demand else 'length',
                                          'delta':{'content':'final answer'}}]},
                       {**ref, 'choices':[], 'usage':{'prompt_tokens':100, 'completion_tokens':demand,'total_tokens':100+demand}}]
            return httpx.Response(200, headers={'Content-Type':'text/event-stream'},
                                  content=''.join('data: '+json.dumps(f)+'\n\n' for f in frames)+'data: [DONE]\n\n')

        client = AsyncOpenAI(api_key='protocol-fixture',base_url='https://fixture.invalid/v1',max_retries=0,
                             http_client=httpx.AsyncClient(transport=httpx.MockTransport(mock)))
        provider = ChatCompletionsProvider(config, 'protocol-fixture', client=client)
        def on_event(event):
            if long_input and event['type']=='state' and event['state']=='RUNNING':
                for i in range(20):
                    queue_instruction(root/'run', f'Accepted requirement number {i}: '+('x'*3900))

        runtime = Runtime(provider, inputs, root/'run', task=get_task('chat'), instruction=instruction,
                          live=False, stream=True, limits=Limits(**frozen['limits']), behavior=frozen['behavior'],
                          context_settings=ContextSettings(**frozen['context_settings']), on_event=on_event)
        try:
            result = await runtime.run()
        finally:
            await provider.close()
        return result, sent, runtime, frozen

    base, old_wire, old_run, old_frozen = asyncio.run(evaluate('before', 16384))
    candidate, new_wire, new_run, new_frozen = asyncio.run(evaluate('after', 32768))
    assert candidate['state'] == 'COMPLETED' and len(new_wire) == 1, candidate['reason']
    assert new_frozen['context_settings'] == old_frozen['context_settings']
    assert len(old_wire) == 1 and old_wire[0]['max_tokens'] == 16384
    assert new_wire[0]['messages'] == old_wire[0]['messages']
    assert new_wire[0]['tools'] == old_wire[0]['tools']
    expected = min(32768, new_run.limits.max_context_estimated_tokens-new_run._assembly_stats['after'])
    assert new_wire[0]['max_tokens'] == expected > 16384
    assert (expected < 32768) == long_input
    if long_input:
        assert base['state']=='COMPLETED'
    else:
        assert (base['state'],base['reason'])==('LIMITED','model_output_truncated')
        assert candidate['model_final']=='final answer'
    assert candidate['tool_calls']==0 and new_run.limits.total_output_tokens==old_run.limits.total_output_tokens==131072





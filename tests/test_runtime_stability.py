import asyncio
import json

import pytest

from agentharness.config import Limits
from agentharness.control import RunPaused
from agentharness.run_storage import LocalRunStateStore
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from conftest import ScriptedProvider, call, final, tool_reply


@pytest.mark.parametrize('boundary', ['wall_time', 'cancel'])
def test_post_assembly_gate_stops_unsent_worker(inputs, tmp_path, boundary):
    class CrossBoundary(Runtime):
        def assemble_request(self):
            reason = super().assemble_request()
            assert reason is None
            if boundary == 'wall_time':
                self.elapsed_before = self.limits.max_seconds
            else:
                self.control.cancel()
            return reason

    root = tmp_path/'run'
    provider = ScriptedProvider([final('Must not receive a request')])
    result = asyncio.run(CrossBoundary(provider, inputs, root, live=False).run())
    assert (result['state'], result['reason']) == (
        ('LIMITED', 'wall_time_budget') if boundary == 'wall_time' else ('CANCELLED', 'user_cancelled'))
    assert (result['model_calls'], result['tool_calls'], len(provider.requests)) == (0, 0, 0)
    assert not (root/'request_contexts').exists()


@pytest.mark.parametrize(('text', 'synthesis', 'expected'), [
    pytest.param('  ', False, 'empty_final_response', id='empty'),
    pytest.param('<|DSML| tool markup', True, 'unexpected_tools_during_synthesis', id='synthesis-markup'),
    pytest.param('Valid final reply', False, 'model_finished_and_verified', id='valid-control'),
])
def test_only_valid_final_response_reaches_resumable_checkpoint(tmp_path, text, synthesis, expected):
    class PauseAfterFinal(LocalRunStateStore):
        def __init__(self, root):
            super().__init__(root)
            self.saved_final = False

        def save_json(self, relative, data):
            super().save_json(relative, data)
            if relative == 'checkpoint.json' and data['phase'] == 'final_received':
                self.saved_final = True
                raise RunPaused()

    inputs = tmp_path/'inputs'
    inputs.mkdir()
    root = tmp_path/'run'
    store = PauseAfterFinal(root)
    # An invalid-argument search receipt exercises the synthesis path with zero network.
    replies = ([tool_reply(call('research', 'web_search'))] if synthesis else []) + [final(text)]
    if synthesis:
        replies.append(final('Host diagnostic: the research turn did not complete.'))
    provider = ScriptedProvider(replies)
    result = asyncio.run(Runtime(provider, inputs, root, task=get_task('chat'),
                                 limits=Limits(max_model_calls=4, max_tool_calls=2), state_store=store, live=False).run())
    if result['state'] == 'PAUSED':
        unused = ScriptedProvider([])
        result = asyncio.run(Runtime.from_checkpoint(unused, root).run())
        assert unused.requests == []
    valid = expected == 'model_finished_and_verified'
    assert (result['state'], result['reason']) == ('COMPLETED' if valid else 'FAILED', expected)
    assert store.saved_final is valid
    assert result['model_calls'] == (3 if synthesis else 1)


@pytest.mark.parametrize(('reported', 'reason', 'charge', 'basis'), [
    pytest.param(-1, 'malformed_usage', 4000, 'reserved_unknown_usage', id='invalid-report'),
    pytest.param(4001, 'provider_exceeded_output_limit', 4001, 'reported', id='over-cap'),
])
def test_rejected_worker_usage_still_has_auditable_charge(inputs, tmp_path, reported, reason, charge, basis):
    root = tmp_path/'run'
    reply = tool_reply(call('write', 'write_file', path='outputs/never.txt', content='should not execute'))
    reply.usage['completion_tokens'] = reported
    provider = ScriptedProvider([reply])
    result = asyncio.run(Runtime(provider, inputs, root, live=False, model_retries=2).run())
    assert (result['state'], result['reason']) == ('FAILED', reason)
    assert (result['model_calls'], result['tool_calls'], len(provider.requests)) == (1, 0, 1)
    assert not (root/'artifacts/never.txt').exists()
    usage = json.loads((root/'usage.json').read_text(encoding='utf8'))
    checkpoint = json.loads((root/'checkpoint.json').read_text(encoding='utf8'))
    assert usage['output_budget_charged'] == checkpoint['output_charged'] == charge
    assert usage['calls'][0]['error'] == reason
    assert usage['calls'][0]['usage']['completion_tokens'] == reported
    events = [json.loads(row) for row in (root/'events.jsonl').read_text(encoding='utf8').splitlines()]
    error, = (event for event in events if event['type'] == 'model_error')
    assert (error['error'], error['budget_charge'], error['charge_basis']) == (reason, charge, basis)
    assert not any(event['type'] in {'model_retry_scheduled', 'tool_result'} for event in events)

"""Transient request retries: never restart the task or replay completed tools."""
import asyncio
import json
from dataclasses import replace
import pytest
from agentharness.config import Limits
from agentharness.control import RunControl
from agentharness.provider import ProviderFailure
from agentharness.runtime import Runtime
from conftest import ScriptedProvider,call,tool_reply,final,script,GOLDEN_A


def run(provider,inputs,path,**kwargs):
    return asyncio.run(Runtime(provider,inputs,path,live=False,retry_base_seconds=.001,**kwargs).run())


def test_three_retries_of_same_request_only_and_unknown_usage_reserved(inputs,tmp_path):
    provider=ScriptedProvider([ProviderFailure('connection') for _ in range(3)]+script(GOLDEN_A))
    result=run(provider,inputs,tmp_path/'run',model_retries=3,limits=Limits(total_output_tokens=24000))
    assert result['state']=='COMPLETED' and result['model_calls']==7
    assert provider.requests[0]==provider.requests[1]==provider.requests[2]==provider.requests[3]
    usage=json.loads((tmp_path/'run/usage.json').read_text(encoding='utf-8'))
    assert all(c['usage'] is None for c in usage['calls'][:3])
    assert usage['output_budget_charged']>=12000 and usage['cost'] is None


def test_retry_limit_stops_on_fourth_failed_attempt(inputs,tmp_path):
    provider=ScriptedProvider([ProviderFailure('connection') for _ in range(8)])
    result=run(provider,inputs,tmp_path/'run',model_retries=3,limits=Limits(total_output_tokens=24000))
    assert result['state']=='FAILED' and result['reason']=='connection' and len(provider.requests)==4


@pytest.mark.parametrize('code',['authentication','authorization','request_rejected','malformed_response'])
def test_nontransient_errors_never_retry(inputs,tmp_path,code):
    provider=ScriptedProvider([ProviderFailure(code),final()])
    result=run(provider,inputs,tmp_path/'run',model_retries=3)
    assert result['reason']==code and len(provider.requests)==1


def test_completed_write_is_not_replayed_when_next_model_request_retries(inputs,tmp_path):
    task_script=script(GOLDEN_A)
    provider=ScriptedProvider(task_script[:-1]+[ProviderFailure('connection'),task_script[-1]])
    result=run(provider,inputs,tmp_path/'run',model_retries=3)
    assert result['state']=='COMPLETED' and result['tool_calls']==7
    assert provider.requests[-1]==provider.requests[-2]


def test_call_budget_still_bounds_retry_count(inputs,tmp_path):
    provider=ScriptedProvider([ProviderFailure('connection') for _ in range(5)])
    result=run(provider,inputs,tmp_path/'run',model_retries=3,limits=Limits(max_model_calls=2))
    assert result['state']=='LIMITED' and result['reason']=='model_call_budget' and len(provider.requests)==2


def test_cancel_during_backoff_never_sends_next_request(inputs,tmp_path):
    control=RunControl()
    def event(e):
        if e['type']=='model_retry_scheduled':control.cancel()
    provider=ScriptedProvider([ProviderFailure('connection'),final()])
    result=run(provider,inputs,tmp_path/'run',model_retries=3,control=control,on_event=event)
    assert result['state']=='CANCELLED' and len(provider.requests)==1


@pytest.mark.parametrize('number',[-1,4,True,1.5])
def test_retry_setting_bounded(inputs,tmp_path,number):
    with pytest.raises(ValueError):Runtime(ScriptedProvider([]),inputs,tmp_path/'run',model_retries=number)


@pytest.mark.parametrize('source', ['user', 'shutdown'])
def test_pause_route_does_not_mask_cancellation(inputs, tmp_path, source):
    from agentharness.policy_bundle import ModelRoute, legacy_bundle
    from agentharness.tasks import get_task

    async def scenario():
        started = asyncio.Event()

        class SlowProvider:
            async def complete(self, *args):
                started.set()
                await asyncio.Event().wait()

        control = RunControl()
        cfg = {'model': 'fixture'}
        bundle = legacy_bundle(cfg, routes=(ModelRoute('worker', 'explicit', 'fixture', unavailable='pause'),))
        path = tmp_path/'run'
        runtime = Runtime(SlowProvider(), inputs, path, live=False, control=control,
                          model_config=cfg, policy_bundle=bundle, task=get_task('chat'))
        job = asyncio.create_task(runtime.run())
        await asyncio.wait_for(started.wait(), 2)
        if source == 'user':
            control.cancel()
        else:
            job.cancel()
        result = await asyncio.wait_for(job, 2)
        expected = ('CANCELLED', 'user_cancelled') if source == 'user' else ('INTERRUPTED', 'process_interrupt_checkpoint_available')
        assert (result['state'], result['reason']) == expected
        usage = json.loads((path/'usage.json').read_text(encoding='utf-8'))
        assert len(usage['calls']) == 1 and usage['calls'][0]['usage'] is None
        assert usage['output_budget_charged'] > 0

    asyncio.run(scenario())


def test_pause_route_still_pauses_on_provider_failure(inputs, tmp_path):
    from agentharness.policy_bundle import ModelRoute, legacy_bundle

    cfg = {'model': 'fixture'}
    bundle = legacy_bundle(cfg, routes=(ModelRoute('worker', 'explicit', 'fixture', unavailable='pause'),))
    result = run(ScriptedProvider([ProviderFailure('connection')]), inputs, tmp_path/'run', model_config=cfg, policy_bundle=bundle)
    assert (result['state'], result['reason']) == ('PAUSED', 'model_route_unavailable')

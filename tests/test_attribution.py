"""Stage 1 attribution contracts; deterministic tests, no real-model claims."""
import asyncio
from dataclasses import FrozenInstanceError, replace, asdict
import json
from types import SimpleNamespace as NS
import pytest
from agentharness.policy_bundle import PolicyBundle, ModelRoute, legacy_bundle, completion_bundle
from agentharness.usage import PriceTable, normalize_usage, usage_totals
from agentharness.attribution import record_request
from agentharness.context import AppendOnlyContext, ContextManager, ContextSettings
from agentharness.provider import Reply, ProviderFailure
from agentharness.runtime import Runtime
from agentharness.config import Limits


def test_bundle_is_immutable_hashed_and_has_lineage():
    a=legacy_bundle({'model':'fixture'},model_retries=2);b=completion_bundle({'model':'fixture'});c=completion_bundle({'model':'fixture'},tail=True)
    assert b.parent_id==a.bundle_id and c.parent_id==b.bundle_id
    assert len({a.bundle_id,b.bundle_id,c.bundle_id})==3
    assert PolicyBundle.from_dict(c.public())==c
    with pytest.raises(FrozenInstanceError):c.name='changed'
    with pytest.raises(ValueError):replace(c,prompt_fragments=['mutable'])
    with pytest.raises(ValueError):replace(c,context_settings=(('bad',[]),))
    changed=c.public();changed['name']='tampered'
    with pytest.raises(ValueError):PolicyBundle.from_dict(changed)


@pytest.mark.parametrize('raw,expected',[
    ({'prompt_tokens':100,'prompt_tokens_details':{'cached_tokens':80},'completion_tokens':20,'completion_tokens_details':{'reasoning_tokens':7}},(100,80,20,20,7)),
    ({'prompt_tokens':100,'prompt_cache_hit_tokens':70,'prompt_cache_miss_tokens':30,'completion_tokens':12},(100,70,30,12,None)),
    (None,(None,None,None,None,None)),
    ({'prompt_tokens':100,'completion_tokens':2},(100,None,None,2,None)),
    ({'input_tokens':100,'input_tokens_details':{'cached_tokens':80},'output_tokens':20},(100,80,20,20,None)),
    ({'prompt_cache_hit_tokens':70,'prompt_cache_miss_tokens':30},(100,70,30,None,None)),
])
def test_usage_normalization(raw,expected):
    u=normalize_usage(raw,'requested','returned',1.5)
    assert (u.input,u.cache_hit,u.cache_miss,u.output,u.reasoning)==expected
    assert u.raw_usage==raw and u.estimated_cost is None and u.price_table_id is None


def test_price_requires_explicit_table_and_complete_usage():
    table=PriceTable('fixture-only-v1','m',1,2,3)
    raw={'prompt_tokens':100,'prompt_tokens_details':{'cached_tokens':80},'completion_tokens':20}
    u=normalize_usage(raw,'m','m',2,table)
    assert u.estimated_cost==pytest.approx(.00018)
    assert normalize_usage(None,'m','m',2,table).estimated_cost is None
    assert normalize_usage(raw,'other','other',2,table).estimated_cost is None
    assert usage_totals([u.public(),normalize_usage(None).public()])['input'] is None
    assert usage_totals([u.public(),normalize_usage(None).public()])['known_input']==100


def test_inconsistent_usage_not_priced():
    u=normalize_usage({'prompt_tokens':100,'prompt_cache_hit_tokens':90,'prompt_cache_miss_tokens':20,'completion_tokens':1},'m','m',1,PriceTable('fixture','m',1,2,3))
    assert u.anomalies==('cache_partition_mismatch',) and u.estimated_cost is None


def test_prefix_break_and_explicit_compaction_are_distinct():
    events=[];r=NS(_prefix_state=None,calls=1,policy_bundle=completion_bundle({},tail=True),emit=lambda kind,**kw:events.append(dict(type=kind,**kw)))
    a=[{'role':'system','content':'s'},{'role':'user','content':'u'}];tools=[{'x':1}]
    record_request(r,a,tools);r.calls+=1;record_request(r,a+[{'role':'assistant','content':'a'}],tools)
    assert not any(e['type']=='prefix_break' for e in events)
    r.calls+=1;record_request(r,[a[0],{'role':'user','content':'compressed'}],tools,compression='declared_test_compression')
    assert any(e['type']=='prefix_compression' for e in events)
    r.calls+=1;record_request(r,[{'role':'system','content':'changed'}],[])
    assert any(e['type']=='prefix_break' and e['reason']=='tool_schema_changed' for e in events)


def test_append_context_compresses_once_then_extends(tmp_path):
    ctx=AppendOnlyContext(ContextManager(tmp_path,ContextSettings(trigger_tokens=400,spill_chars=800,keep_turns=1)))
    specs=[{'function':{'name':'read_context'}}]
    history=[{'role':'system','content':'s'},{'role':'user','content':'u'}]
    for i in range(5):
        history.extend([{'role':'assistant','content':'a'*300,'tool_calls':[{'id':str(i),'function':{'name':'read_file','arguments':'{}'}}]},
                        {'role':'tool','tool_call_id':str(i),'content':json.dumps({'ok':True,'data':{'text':'x'*200}})}])
    first,stats=ctx.assemble(history,specs,5000)
    assert stats['compression_event']
    second,_=ctx.assemble(history+[{'role':'assistant','content':'short'}],specs,5000)
    assert second[:len(first)]==first


def test_runtime_freezes_and_resume_cannot_swap_bundle(tmp_path):
    from agentharness.delivery import chat_task
    from agentharness.control import RunControl
    class Pausing:
        async def complete(self,*a):raise ProviderFailure('connection')
    config={'model':'script'};base=legacy_bundle(config)
    bundle=replace(base,model_routes=(ModelRoute('worker','explicit','script',unavailable='pause'),))
    inputs=tmp_path/'inputs';inputs.mkdir();directory=tmp_path/'run'
    runtime=Runtime(Pausing(),inputs,directory,limits=Limits(max_seconds=20),model_config=config,task=chat_task(),policy_bundle=bundle,live=False)
    result=asyncio.run(runtime.run())
    assert result['state']=='PAUSED' and result['reason']=='model_route_unavailable'
    checkpoint=json.loads((directory/'checkpoint.json').read_text())
    assert checkpoint['format']==1 and checkpoint['policy_bundle']['bundle_id']==bundle.bundle_id
    with pytest.raises(ValueError,match='frozen policy'):
        Runtime.from_checkpoint(Pausing(),directory,policy_bundle=completion_bundle(config))


def test_route_rejects_silent_model_switch(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir()
    with pytest.raises(ValueError,match='frozen role route'):
        Runtime(NS(),inputs,tmp_path/'run',model_config={'model':'one'},policy_bundle=legacy_bundle({'model':'two'}))


def test_explicit_role_retry_charges_and_archives_each_attempt(tmp_path):
    import time
    from agentharness.run_storage import LocalRunStateStore
    class Provider:
        def __init__(self):self.calls=0
        async def complete(self,*args):
            self.calls+=1
            if self.calls==1:raise ProviderFailure('connection')
            return Reply({'role':'assistant','content':'review'},'stop','role-model',None)
    events=[];bundle=replace(legacy_bundle({'model':'worker'}),model_routes=(ModelRoute('worker','p','worker'),ModelRoute('reviewer','p','role-model',unavailable='retry_n',retry_n=1)))
    store=NS(save_json=lambda name,data: (tmp_path/name).parent.mkdir(parents=True,exist_ok=True) or (tmp_path/name).write_text(json.dumps(data)))
    r=NS(policy_bundle=bundle,usage=[],calls=1,steps=1,output_charged=0,limits=Limits(),retry_base_seconds=.001,
         remaining=lambda:20,emit=lambda kind,**kw:events.append({'type':kind,**kw}),_role_last_seconds={},
         state_store=store,checkpoint=lambda *a,**kw:None,_prefix_state=None,_prefix_states={})
    provider=Provider()
    reply=asyncio.run(Runtime.routed_role_request(r,'reviewer',provider,[{'role':'user','content':'rubric'}],[],10,1,purpose='independent_review'))
    assert reply.model=='role-model' and provider.calls==2 and r.calls==2 and r.output_charged==10
    assert r.usage[0]['call']==1 and r.usage[0]['usage'] is None
    assert (tmp_path/'request_contexts/0002.json').exists()


def test_old_checkpoint_without_bundle_uses_legacy(tmp_path):
    from agentharness.delivery import chat_task
    class Pause:
        async def complete(self,*args):
            return Reply({'role':'assistant','content':None,'tool_calls':[{'id':'q','type':'function','function':{'name':'ask_user','arguments':'{"question":"Pick","choices":["a","b"]}'}}]},'tool_calls','script',None)
    inputs=tmp_path/'inputs';inputs.mkdir();directory=tmp_path/'run'
    result=asyncio.run(Runtime(Pause(),inputs,directory,model_config={'model':'script'},task=chat_task(),live=False).run())
    assert result['state']=='WAITING_USER'
    path=directory/'checkpoint.json';data=json.loads(path.read_text(encoding='utf-8'));data.pop('policy_bundle');data.pop('run_manifest',None)
    path.write_text(json.dumps(data),encoding='utf-8')
    (directory/'policy-bundle.json').unlink();(directory/'run-manifest.json').unlink()
    restored=Runtime.from_checkpoint(Pause(),directory)
    assert restored.policy_bundle.name=='legacy-v0' and restored.policy_bundle.request_layout=='legacy'



def test_compaction_must_not_hide_a_system_prefix_break():
    events=[];r=NS(_prefix_state=None,calls=1,policy_bundle=legacy_bundle({}),emit=lambda kind,**kw:events.append(dict(type=kind,**kw)))
    record_request(r,[{'role':'system','content':'before'}],[])
    r.calls+=1
    record_request(r,[{'role':'system','content':'after'}],[],compression='history_compaction')
    assert any(e['type']=='prefix_break' and e['reason']=='system_message_changed' for e in events)
    assert not any(e['type']=='prefix_compression' for e in events)


@pytest.mark.parametrize('layout', ['legacy', 'append_only'])
def test_tail_notice_keeps_local_metadata_and_is_context_budgeted(tmp_path, layout):
    from agentharness.delivery import chat_task
    inputs = tmp_path/'inputs'
    inputs.mkdir()
    bundle = replace(completion_bundle({'model': 'script'}, tail=True), request_layout=layout)
    runtime = Runtime(NS(), inputs, tmp_path/'run', limits=Limits(max_model_calls=8, max_steps=8),
                      model_config={'model': 'script'}, task=chat_task(), policy_bundle=bundle, live=False)
    runtime.repeat_guard = NS(enabled=True, state={'note': 'request-local-marker'})
    runtime.calls = runtime.steps = 4
    import time
    runtime.started = time.monotonic()
    runtime.run_dir.mkdir()
    runtime.dispatcher = NS(specs=[], capabilities=None)
    runtime.context = ContextManager(runtime.run_dir, runtime.context_settings)
    if layout == 'append_only':
        runtime.context = AppendOnlyContext(runtime.context)
    assert runtime.limit_reason() is None
    assert any('request-local-marker' in str(m.get('content')) for m in runtime.context_messages)
    assert '[Runtime budget notice' in runtime.context_messages[-1]['content']
    assert '[Runtime budget notice' in runtime.messages[-1]['content']
    # If context assembly did not receive the notice, this large prompt would go unnoticed.
    rule = replace(bundle.stage_rules[0], prompt='[Runtime budget notice {remaining}]' + 'x'*100000)
    runtime.policy_bundle = replace(bundle, stage_rules=(rule,))
    assert runtime.limit_reason() == 'context_budget'

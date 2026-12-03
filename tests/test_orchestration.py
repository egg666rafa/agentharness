"""Stage 2 contracts: real Runtime and SQLite, scripted providers only."""
import asyncio
from dataclasses import asdict, replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from agentharness.config import Limits, ModelConfig
from agentharness.context import ContextSettings
from agentharness.control import RunControl
from agentharness.delivery import chat_task
from agentharness.orchestration import (GraphDriver, NodeLimiter, NodeResult, OrchestrationSettings,
    orchestration_bundle, validate_plan, task_options, verify_evidence, shared_limiter)
from agentharness.policy import PermissionPolicy
from agentharness.policy_bundle import legacy_bundle, ModelRoute, PolicyBundle, validate_route_config
from agentharness.runtime import Runtime
from agentharness.provider import ProviderFailure
from conftest import ScriptedProvider, final, call, tool_reply


def spec(key='n1',ref='inputs/a.txt',**extra):
    return {'node_id':key,'goal':'Read and extract evidence','input_refs':[ref],
        'budget_slice':{'max_model_calls':2,'max_steps':4,'max_tool_calls':4,'total_output_tokens':1024,'max_seconds':3},
        'deadline_seconds':4,**extra}


def setup(tmp_path,plan=None,node_replies=None,settings=None,lead=None,**kwargs):
    inputs=tmp_path/'inputs';inputs.mkdir(exist_ok=True);(inputs/'a.txt').write_text('Revenue = 42\nSecond line\n',encoding='utf-8')
    limits=Limits(max_model_calls=20,max_steps=40,max_tool_calls=40,total_output_tokens=16000,max_seconds=30,max_output_tokens=1024,request_timeout=5)
    bundle=orchestration_bundle(legacy_bundle({'model':'fixture'}),settings or OrchestrationSettings(enabled=True,join_seconds=5,min_seconds=1))
    planner=ScriptedProvider([final(json.dumps(plan if plan is not None else [spec()]))]);nodes={}
    def factory(role,node):
        if role=='planner':return planner
        p=ScriptedProvider(node_replies if node_replies is not None else [final(json.dumps({'evidence':[{'claim':'revenue','source':'inputs/a.txt','quote':'Revenue = 42','location':{'line':1}}]}))])
        nodes[node['node_id']]=p;return p
    task=replace(chat_task(),policy=PermissionPolicy(allowed_tools=('read_file','list_directory','search_text','write_file','read_context','update_plan'),read_roots=('inputs','outputs'),denied_roots=()))
    runtime=Runtime(lead or ScriptedProvider([final('Lead result')]),inputs,tmp_path/'run',limits=limits,model_config={'model':'fixture'},
        task=task,policy_bundle=bundle,live=False,graph_options={'decompose':True,'input_refs':['inputs/a.txt']},graph_provider_factory=factory,**kwargs)
    return runtime,planner,nodes


def test_schema1_hash_unchanged_schema2_roundtrip():
    bundle=legacy_bundle({'model':'fixture'})
    assert 'orchestration' not in bundle.public()
    assert bundle.bundle_id==hashlib.sha256(json.dumps(bundle.declaration(),ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    graph=orchestration_bundle(bundle)
    assert PolicyBundle.from_dict(json.loads(json.dumps(graph.public()))).bundle_id==graph.bundle_id
    assert graph.bundle_id!=bundle.bundle_id
    with pytest.raises(ValueError):replace(bundle,orchestration=OrchestrationSettings())


def test_medium_rejected_at_resolution_not_historical_deserialization(tmp_path):
    route=ModelRoute('worker','explicit','fixture','medium')
    bundle=replace(legacy_bundle({'model':'fixture'}),model_routes=(route,))
    assert PolicyBundle.from_dict(bundle.public()).bundle_id==bundle.bundle_id
    with pytest.raises(ValueError,match='ModelConfig reasoning effort'):validate_route_config(route)
    with pytest.raises(ValueError):ModelConfig(reasoning_effort='medium')


@pytest.mark.parametrize('kind',['duplicate','wide','input','budget','dependency','write'])
def test_invalid_planner_falls_back_once(tmp_path,kind):
    plan=[spec()]
    if kind=='duplicate':plan.append(spec())
    if kind=='wide':plan=[spec('n'+str(i)) for i in range(5)]
    if kind=='input':plan[0]['input_refs']=['inputs/secret.txt']
    if kind=='budget':plan[0]['budget_slice']['max_model_calls']=200
    if kind=='dependency':plan[0]['depends_on']=['other']
    if kind=='write':plan[0]['write_roots']=['work']
    r,p,n=setup(tmp_path,plan)
    result=asyncio.run(r.run())
    assert result['state']=='COMPLETED' and len(p.requests)==1 and not n
    assert result['model_calls']==2
    assert json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))['phase']=='fallback'


def test_real_runtime_fanout_and_conservation(tmp_path):
    r,p,n=setup(tmp_path,[spec('left'),spec('right')])
    result=asyncio.run(r.run())
    assert result['state']=='COMPLETED',result
    assert len(p.requests)==1 and set(n)=={'left','right'}
    assert result['model_calls']==4 and r.output_charged==120
    assert all(v['settled'] for v in r.graph_accounted.values())
    cp=json.loads((r.run_dir/'checkpoint.json').read_text(encoding='utf-8'))
    assert cp['format']==1 and cp['graph_ref']=='graph.json'
    data=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
    assert all(row['state']=='COMPLETED' for row in data['nodes'].values())
    assert json.loads(r.messages[-2]['content'].split('\n',1)[1])['results'][0]['evidence'][0]['verified'] is True
    for field,attr in {'max_model_calls':'calls','max_steps':'steps','max_tool_calls':'tool_calls','total_output_tokens':'output_charged'}.items():
        assert getattr(r,attr)<=getattr(r.limits,field)
    t=json.loads((r.run_dir/'trajectory.json').read_text(encoding='utf-8'))
    # Frozen JSON Schema exported from Harbor 0.25.0, ATIF-v1.8.
    # The independent evaluator owns Harbor's full model-level validation.
    import jsonschema
    schema = json.loads((Path(__file__).parent/'fixtures'/'atif-v1.8-harbor-0.25.0.schema.json').read_text(encoding='utf-8'))
    jsonschema.Draft202012Validator(schema).validate(t)
    assert len(t['subagent_trajectories'])==2
    assert t['final_metrics']['total_completion_tokens']==60
    assert t['extra']['agentharness']['graph_usage_totals']['output']==120


@pytest.mark.parametrize('reason',['disabled','not_requested','command_tools','parent_budget'])
def test_fast_path_never_calls_planner(tmp_path,reason):
    r,p,n=setup(tmp_path)
    if reason=='disabled':r.policy_bundle=replace(r.policy_bundle,orchestration=OrchestrationSettings(enabled=False))
    if reason=='not_requested':r.graph_options={'decompose':False,'input_refs':[]}
    if reason=='command_tools':
        # A declared executable capability with a ready backend must never fan out.
        r.execution=NS(ready=True)
    if reason=='parent_budget':r.limits=replace(r.limits,max_model_calls=2)
    result=asyncio.run(r.run())
    assert len(p.requests)==0 and not n and result['model_calls']==1


def test_fake_quotes_not_verified(tmp_path):
    r,p,n=setup(tmp_path,node_replies=[final(json.dumps({'evidence':[{'claim':'forged','source':'inputs/a.txt','quote':'Revenue = 999','location':{'line':1}}]}))])
    asyncio.run(r.run())
    evidence=json.loads((r.run_dir/'nodes/n1/node-evidence.json').read_text(encoding='utf-8'))['evidence']
    assert len(evidence)==1 and evidence[0]['verified'] is False


def test_worker_policy_and_context_isolation(tmp_path):
    replies=[tool_reply(call('good','write_file',path='outputs/same.txt',content='own'),call('bad','write_file',path='work/evil.txt',content='evil')),
             final('{"evidence":[]}')]
    r,p,n=setup(tmp_path,[spec('a'),spec('b')],node_replies=replies)
    result=asyncio.run(r.run())
    assert result['state']=='COMPLETED'
    for key,node in n.items():
        assert (r.run_dir/'nodes'/key/'artifacts/same.txt').read_text(encoding='utf-8')=='own'
        cp=json.loads((r.run_dir/'nodes'/key/'checkpoint.json').read_text(encoding='utf-8'))
        policy=cp['task_signature'][2]
        assert policy['write_roots']==['outputs'] and 'run_command' not in policy['allowed_tools'] and 'ask_user' not in policy['allowed_tools']
        assert 'Lead result' not in json.dumps(cp['messages'])
        assert not PermissionPolicy(**{k:tuple(v) for k,v in policy.items()}).allows_path('work/evil.txt',write=True)
        assert any('feature_unavailable' in (m.get('content') or '') for m in cp['messages'] if m['role']=='tool')


@pytest.mark.parametrize('width',[1,2,3,4])
def test_widths_and_global_limit(tmp_path,width):
    async def run():
        r,p,n=setup(tmp_path,[spec('n'+str(i)) for i in range(width)],graph_max_concurrent_nodes=2)
        result=await r.run()
        assert result['state']=='COMPLETED'
        limiter=shared_limiter(2)
        assert limiter.peak<=2 and limiter.active==0
        assert all(v['settled'] for v in r.graph_accounted.values())
        assert not [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]
    asyncio.run(run())

class SleepProvider(ScriptedProvider):
    def __init__(self,seconds=60):super().__init__([final('{"evidence":[]}')]);self.seconds=seconds
    async def complete(self,*args):
        await asyncio.sleep(self.seconds)
        return await super().complete(*args)


def test_deadline_hang_returns_partial_and_releases_all_tasks(tmp_path):
    async def run():
        plan=[spec('fast'),spec('hang',deadline_seconds=.15)]
        r,p,n=setup(tmp_path,plan)
        factory=r.graph_provider_factory
        r.graph_provider_factory=lambda role,node:SleepProvider() if role=='worker' and node['node_id']=='hang' else factory(role,node)
        result=await asyncio.wait_for(r.run(),3)
        assert result['state']=='COMPLETED'
        graph=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
        assert graph['nodes']['hang']['state']=='TIMED_OUT'
        joined=json.loads(r.messages[-2]['content'].split('\n',1)[1])
        assert [x['node_id'] for x in joined['results']]==['fast']
        assert shared_limiter().active==0
    asyncio.run(run())


def test_cancel_cascades_without_cancelling_independent_parent(tmp_path):
    async def run():
        a=tmp_path/'a';b=tmp_path/'b';a.mkdir();b.mkdir()
        r,p,n=setup(a,[spec('a'),spec('b')]);other,_,_=setup(b)
        factory=r.graph_provider_factory
        r.graph_provider_factory=lambda role,node:SleepProvider() if role=='worker' else factory(role,node)
        job=asyncio.create_task(r.run());other_job=asyncio.create_task(other.run())
        async with asyncio.timeout(4):
            while not r.graph_accounted:await asyncio.sleep(.01)
        r.control.cancel()
        result=await asyncio.wait_for(job,3)
        assert result['state']=='CANCELLED'
        assert (await other_job)['state']=='COMPLETED'
        graph=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
        assert all(row['state']=='CANCELLED' for row in graph['nodes'].values())
        assert shared_limiter().active==0
    asyncio.run(run())


def test_source_hash_and_arrival_cutoff_discard_results(tmp_path):
    async def run():
        r,p,n=setup(tmp_path)
        original=GraphDriver.joined
        def stale(driver):
            (driver.r.inputs/'a.txt').write_text('changed',encoding='utf-8')
            return original(driver)
        from unittest.mock import patch
        with patch.object(GraphDriver,'joined',stale):await r.run()
        graph=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
        assert graph['nodes']['n1']['state']=='STALE'
        events=[json.loads(line) for line in (r.run_dir/'events.jsonl').read_text(encoding='utf-8').splitlines()]
        assert any(e['type']=='graph_result_discarded' and e['reason']=='input_or_evidence_hash_mismatch' for e in events)
    asyncio.run(run())


def test_late_receipt_never_enters_join(tmp_path):
    async def run():
        r,p,n=setup(tmp_path)
        original=GraphDriver.joined
        def late(driver):
            driver.data['nodes']['n1']['arrived_at']=driver.data['join_deadline']+1
            return original(driver)
        from unittest.mock import patch
        with patch.object(GraphDriver,'joined',late):await r.run()
        joined=json.loads(r.messages[-2]['content'].split('\n',1)[1])
        assert joined['results']==[] and joined['gaps'][0]['status']=='TIMED_OUT'
    asyncio.run(run())


def test_missing_usage_charged_reservation_once(tmp_path):
    from agentharness.provider import Reply
    reply=Reply({'role':'assistant','content':'{"evidence":[]}'},'stop','fixture',None)
    r,p,n=setup(tmp_path,node_replies=[reply])
    result=asyncio.run(r.run())
    assert result['state']=='COMPLETED'
    request=json.loads((r.run_dir/'nodes/n1/request_contexts/0001.json').read_text(encoding='utf-8'))
    assert r.output_charged==request['max_output_tokens']+60
    before=(r.calls,r.steps,r.tool_calls,r.output_charged,len(r.usage))
    driver=GraphDriver.__new__(GraphDriver);driver.r=r;driver.data=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
    driver.settle('n1')
    assert before==(r.calls,r.steps,r.tool_calls,r.output_charged,len(r.usage))


@pytest.mark.parametrize('outcome',['failed','limited'])
def test_failed_or_limited_nodes_are_terminal_and_lead_runs(tmp_path,outcome):
    r,p,n=setup(tmp_path)
    if outcome=='failed':
        class Failure:
            async def complete(self,*args):raise ProviderFailure('connection')
        factory=r.graph_provider_factory
        r.graph_provider_factory=lambda role,node:Failure() if role=='worker' else factory(role,node)
    else:
        r.graph_provider_factory=lambda role,node:p if role=='planner' else ScriptedProvider([tool_reply(call('r'+str(i),'read_file',path='inputs/a.txt',start_line=1,max_lines=2)) for i in range(2)])
    result=asyncio.run(r.run())
    assert result['state']=='COMPLETED'
    graph=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
    assert graph['nodes']['n1']['state']==('FAILED' if outcome=='failed' else 'LIMITED')
    cp=json.loads((r.run_dir/'nodes/n1/checkpoint.json').read_text(encoding='utf-8'))
    assert cp['state']!='PAUSED'


@pytest.mark.parametrize('failure_policy',['pause','retry_n','fail'])
def test_planner_unavailable_follows_frozen_policy(tmp_path,failure_policy):
    r,p,n=setup(tmp_path)
    route=replace(r.policy_bundle.route('planner'),unavailable=failure_policy,retry_n=1 if failure_policy=='retry_n' else 0)
    r.policy_bundle=replace(r.policy_bundle,model_routes=(r.policy_bundle.route('worker'),route))
    class Failure:
        count=0
        async def complete(self,*args):self.count+=1;raise ProviderFailure('connection')
    failure=Failure();r.graph_provider_factory=lambda role,node:failure
    result=asyncio.run(r.run())
    assert failure.count==(2 if failure_policy=='retry_n' else 1)
    assert result['state']==('PAUSED' if failure_policy=='pause' else 'FAILED')
    assert not r.provider.requests
    assert not n


def test_chatmanager_explicit_bundle_freezes_and_exposes_nodes(tmp_path):
    from agentharness.sessions import ChatManager
    async def run():
        providers=[]
        def factory(turn,cfg):return ScriptedProvider([final('lead')])
        def graph_factory(turn,cfg,role,node):
            p=ScriptedProvider([final(json.dumps([spec(ref='workspace/a.txt')]))] if role=='planner' else [final('{"evidence":[]}')]);providers.append(p);return p
        m=ChatManager(tmp_path/'storage',factory,graph_provider_factory=graph_factory)
        root=tmp_path/'source';root.mkdir();(root/'a.txt').write_text('Original',encoding='utf-8')
        workspace=m.bind_workspace(str(root));session=m.create_session(workspace['id'])
        cfg=m.config(session['profile'])
        bundle=orchestration_bundle(legacy_bundle(asdict(cfg)))
        await m.start()
        try:
            t=m.submit(session['id'],'Read sources','graph-manager-request',policy_bundle=bundle,graph_options={'decompose':True,'input_refs':['workspace/a.txt']})
            async with asyncio.timeout(6):
                while m.turn(t['id'])['state'] in {'QUEUED','RUNNING'}:await asyncio.sleep(.01)
            assert m.turn(t['id'])['state']=='COMPLETED'
            detail=m.detail(session['id'])
            assert detail['turns'][0]['nodes'][0]['state']=='COMPLETED'
            with pytest.raises(ValueError,match='graph contract'):
                m.submit(session['id'],'Read sources','graph-manager-request',policy_bundle=bundle,graph_options={'decompose':False,'input_refs':['workspace/a.txt']})
        finally:await m.close()
    asyncio.run(run())


@pytest.mark.parametrize('stage',['planner','reserved','running','inflight','completed','joined'])
def test_real_process_death_requires_explicit_resume_and_no_done_node_replay(tmp_path,stage):
    import os,subprocess,sys
    root=Path(__file__).resolve().parents[1]
    probe=Path(__file__).with_name('orchestration_worker.py')
    env={**os.environ,'PYTHONPATH':str(root/'src')}
    crashed=subprocess.run([sys.executable,'-X','utf8',str(probe),str(tmp_path),stage],env=env,capture_output=True,timeout=15)
    assert crashed.returncode==77,crashed.stderr.decode('utf-8',errors='replace')
    counts_path=tmp_path/'counts.json'
    before=json.loads(counts_path.read_text(encoding='utf-8')) if counts_path.exists() else {}
    done={}
    graph=json.loads((tmp_path/'run/graph.json').read_text(encoding='utf-8'))
    for key,row in graph['nodes'].items():
        if row['state']=='COMPLETED':done[key]=before.get(key,0)
    # Merely reopening files never schedules model work.
    assert not (tmp_path/'resumed-result.json').exists()
    resumed=subprocess.run([sys.executable,'-X','utf8',str(probe),str(tmp_path),stage,'resume'],env=env,capture_output=True,timeout=20)
    assert resumed.returncode==0,resumed.stderr.decode('utf-8',errors='replace')
    after=json.loads(counts_path.read_text(encoding='utf-8'))
    for key,count in done.items():assert after[key]==count
    assert after.get('planner',0)==before.get('planner',0)
    cp=json.loads((tmp_path/'run/checkpoint.json').read_text(encoding='utf-8'))
    for field,attr in {'max_model_calls':'calls','max_steps':'steps','max_tool_calls':'tool_calls','total_output_tokens':'output_charged'}.items():
        assert cp[attr]<=cp['limits'][field]
    for value in cp['graph_accounted'].values():assert value['settled']


@pytest.mark.parametrize('seed',list(range(6)))
def test_seeded_random_outcomes_terminate_with_conserved_budget(tmp_path,seed):
    import random
    async def run():
        randomizer=random.Random(20261112+seed);width=randomizer.randint(1,4)
        plans=[spec('n'+str(i),deadline_seconds=.5) for i in range(width)]
        r,p,n=setup(tmp_path,plans)
        factory=r.graph_provider_factory
        choices={s['node_id']:randomizer.choice(['success','fail','hang','limited']) for s in plans}
        class Failure:
            async def complete(self,*args):raise ProviderFailure('connection')
        def providers(role,node):
            if role=='planner':return factory(role,node)
            mode=choices[node['node_id']]
            if mode=='fail':return Failure()
            if mode=='hang':return SleepProvider()
            if mode=='limited':return ScriptedProvider([tool_reply(call('r'+str(i),'read_file',path='inputs/a.txt',start_line=1,max_lines=2)) for i in range(2)])
            return factory(role,node)
        r.graph_provider_factory=providers
        result=await asyncio.wait_for(r.run(),5)
        assert result['state']=='COMPLETED'
        graph=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
        assert all(row['state'] in {'COMPLETED','FAILED','LIMITED','TIMED_OUT'} for row in graph['nodes'].values())
        assert sum(v['usage']['max_seconds'] for v in r.graph_accounted.values())<=r.limits.max_seconds
        assert shared_limiter().active==0
    asyncio.run(run())


def test_global_node_limit_across_two_parent_graphs(tmp_path):
    async def run():
        parents=[]
        for name in ('a','b'):
            folder=tmp_path/name;folder.mkdir()
            r,planner,nodes=setup(folder,[spec('x'),spec('y')],graph_max_concurrent_nodes=2)
            factory=r.graph_provider_factory
            r.graph_provider_factory=lambda role,node,f=factory:SleepProvider(.05) if role=='worker' else f(role,node)
            parents.append(r)
        results=await asyncio.gather(*(r.run() for r in parents))
        assert all(r['state']=='COMPLETED' for r in results)
        assert shared_limiter(2).peak<=2 and shared_limiter(2).active==0
    asyncio.run(run())


def test_invalid_input_shapes_and_frozen_planner_requirement():
    for bad in ({'input_refs':[{}]},{'decompose':1},{'input_refs':['inputs/../secret']},{'input_refs':['work/file.txt']}):
        with pytest.raises(ValueError):task_options(bad)
    with pytest.raises(ValueError,match='planner route'):
        replace(legacy_bundle({'model':'fixture'}),schema_version=2,orchestration=OrchestrationSettings(enabled=True))


def test_frozen_graph_plan_cannot_change_before_explicit_resume(tmp_path):
    async def run():
        r,p,n=setup(tmp_path);await r.run()
        data=json.loads((r.run_dir/'graph.json').read_text(encoding='utf-8'))
        data['nodes']['n1']['spec']['goal']='tampered'
        (r.run_dir/'graph.json').write_text(json.dumps(data),encoding='utf-8')
        with pytest.raises(ValueError,match='Frozen graph plan changed'):GraphDriver(r)
    asyncio.run(run())

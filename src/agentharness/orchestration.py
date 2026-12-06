"""Bounded read-only fanout over Runtime; graph.json is a control-plane receipt.

Not a workflow engine: one planner, independent leaves, one existing lead loop.
All budget mutations occur on the parent event loop before launching work.
"""
import asyncio
import copy
from dataclasses import asdict, dataclass, replace
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import time
import weakref
from .config import Limits
from .control import RunControl, RunCancelled
from .policy import PermissionPolicy
from .policy_bundle import ModelRoute, OrchestrationSettings, content_hash, validate_route_config
from .provider import ProviderFailure
from .tools import ToolFailure, check_no_links

FIELDS = {'max_model_calls':'calls', 'max_steps':'steps', 'max_tool_calls':'tool_calls',
          'total_output_tokens':'output_charged'}
TERMINAL = {'COMPLETED','FAILED','LIMITED','TIMED_OUT','CANCELLED','STALE'}
COMMANDS = {'run_command','start_process','stop_process'}
READ_TOOLS = {'list_directory','read_file','search_text','glob_files','read_context',
              'update_plan','web_search','web_fetch','read_document','read_table','write_file'}


def orchestration_bundle(base, settings=None):
    settings=settings or OrchestrationSettings(enabled=True)
    routes=list(base.model_routes)
    if base.route('planner') is None:routes.append(replace(base.route('worker'),role='planner'))
    return replace(base,name=base.name+'-fanout-v1',parent_id=base.bundle_id,schema_version=2,
                   orchestration=settings,model_routes=tuple(routes))


def task_options(value):
    if value is None:return {'decompose':False,'input_refs':[]}
    if not isinstance(value,dict) or set(value)-{'decompose','input_refs'}:raise ValueError('Invalid graph task options')
    flag=value.get('decompose',False);refs=value.get('input_refs',[])
    if type(flag) is not bool or not isinstance(refs,list) or len(refs)>64 or any(not isinstance(s,str) for s in refs) or len(set(refs))!=len(refs):
        raise ValueError('Invalid graph input grants')
    for ref in refs:
        if not isinstance(ref,str) or len(ref)>200 or not re.fullmatch(r'(inputs|workspace)/[^\\:]+',ref):
            raise ValueError('Graph sources require explicit read-only file references')
        if any(p in {'','..','.'} or PureWindowsPath(p).is_reserved() for p in ref.split('/')):
            raise ValueError('Invalid source path')
    return {'decompose':flag,'input_refs':list(refs)}


def eligibility(runtime):
    cfg=runtime.policy_bundle.orchestration
    if cfg is None or not cfg.enabled:return False,'disabled'
    opts=runtime.graph_options
    if not (opts['decompose'] or len(opts['input_refs'])>=cfg.source_threshold):return False,'not_requested'
    if COMMANDS.intersection(s['function']['name'] for s in runtime.dispatcher.specs):return False,'command_tools'
    if runtime.sandbox or runtime.execution is not None:return False,'execution_environment'
    if (runtime.limits.max_model_calls-runtime.calls<cfg.min_model_calls or
        runtime.limits.total_output_tokens-runtime.output_charged<cfg.min_output_tokens or
        runtime.remaining()<cfg.min_seconds):return False,'parent_budget'
    return True,'eligible'


@dataclass(frozen=True)
class NodeSpec:
    node_id: str
    goal: str
    input_refs: tuple[str,...]
    budget_slice: tuple[tuple[str,int|float],...]
    deadline_seconds: float

    def public(self):
        return {'node_id':self.node_id,'goal':self.goal,'input_refs':list(self.input_refs),
                'budget_slice':dict(self.budget_slice),'deadline_seconds':self.deadline_seconds}


@dataclass(frozen=True)
class NodeResult:
    node_id: str
    status: str
    input_hashes: dict
    evidence_hash: str
    usage: dict


def validate_plan(value, grants, available, cfg):
    if not isinstance(value,list) or not 1<=len(value)<=cfg.max_parallel_nodes:raise ValueError('node_count')
    specs=[];ids=set();totals={k:0 for k in (*FIELDS,'max_seconds')}
    for row in value:
        if not isinstance(row,dict) or set(row)!={'node_id','goal','input_refs','budget_slice','deadline_seconds'}:
            raise ValueError('node_fields_or_dependency_or_write_scope')
        key=row['node_id'];refs=row['input_refs'];budget=row['budget_slice'];deadline=row['deadline_seconds']
        if not isinstance(key,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}',key) or PureWindowsPath(key).is_reserved() or key.casefold() in ids:
            raise ValueError('duplicate_or_invalid_id')
        ids.add(key.casefold())
        if not isinstance(row['goal'],str) or not 1<=len(row['goal'])<=4000:raise ValueError('goal')
        if not isinstance(refs,list) or not refs or any(not isinstance(s,str) or s not in grants for s in refs) or len(set(refs))!=len(refs):raise ValueError('unauthorized_input')
        if not isinstance(budget,dict) or set(budget)!=set(totals):raise ValueError('slice_fields')
        for field,amount in budget.items():
            if isinstance(amount,bool) or not isinstance(amount,(int,float)) or not math.isfinite(amount) or amount<=0 or (field!='max_seconds' and type(amount) is not int):raise ValueError('slice_value')
            totals[field]+=amount
        if isinstance(deadline,bool) or not isinstance(deadline,(int,float)) or not math.isfinite(deadline) or not 0<deadline<=cfg.join_seconds:
            raise ValueError('deadline')
        specs.append(NodeSpec(key,row['goal'],tuple(refs),tuple(sorted(budget.items())),deadline))
    for field,total in totals.items():
        if total>math.floor(available[field]*(1-cfg.lead_reserve_ratio)):raise ValueError('over_budget_'+field)
    return specs


class NodeLimiter:
    def __init__(self,maximum=4):
        if type(maximum) is not int or not 1<=maximum<=4:raise ValueError('Global node concurrency must be 1..4')
        self.maximum=maximum;self.active=0;self.peak=0
    async def acquire(self):
        while self.active>=self.maximum:await asyncio.sleep(.01)
        self.active+=1;self.peak=max(self.peak,self.active)
    def release(self):self.active-=1

_LIMITERS=weakref.WeakKeyDictionary()
def shared_limiter(maximum=4):
    loop=asyncio.get_running_loop()
    existing=_LIMITERS.get(loop)
    if existing is None:existing=NodeLimiter(maximum);_LIMITERS[loop]=existing
    elif existing.maximum!=maximum:raise ValueError('Conflicting global node concurrency configuration')
    return existing


def verify_evidence(items, hashes, read):
    verified=[]
    if not isinstance(items,list):items=[]
    for item in items[:100]:
        if not isinstance(item,dict):continue
        result={k:item.get(k) for k in ('claim','source','quote','location')}
        result['verified']=False;result['verification_reason']='invalid_or_missing_source'
        ref=item.get('source');quote=item.get('quote');location=item.get('location')
        if isinstance(ref,str) and ref in hashes and isinstance(quote,str) and quote and isinstance(location,dict):
            try:
                raw=read(ref);text=raw.decode('utf-8');line=location.get('line')
                if hashlib.sha256(raw).hexdigest()!=hashes[ref]:result['verification_reason']='source_hash_mismatch'
                elif type(line) is int and line>=1 and quote in '\n'.join(text.splitlines()[line-1:line-1+len(quote.splitlines())]):
                    result['verified']=True;result['verification_reason']='exact_quote_and_source_hash'
                else:result['verification_reason']='quote_or_location_mismatch'
            except (ToolFailure,OSError,UnicodeError):pass
        verified.append(result)
    return verified


class GraphDriver:
    def __init__(self,runtime):
        self.r=runtime;self.cfg=runtime.policy_bundle.orchestration;self.jobs={};self.controls={}
        self.path=runtime.run_dir/'graph.json'
        self.data=(runtime.state_store.load_json('graph.json') if self.path.exists() else
                   {'format':1,'bundle_id':runtime.policy_bundle.bundle_id,'phase':'initial','nodes':{},'transitions':[]})
        if self.data['bundle_id']!=runtime.policy_bundle.bundle_id:raise ValueError('Graph bundle changed')
        if runtime.graph_plan_hash is not None and self.plan_hash()!=runtime.graph_plan_hash:
            raise ValueError('Frozen graph plan changed')
        self.limiter=shared_limiter(runtime.graph_max_concurrent_nodes)

    def plan_hash(self):
        return content_hash({'bundle_id':self.data['bundle_id'],'input_hashes':self.data.get('input_hashes'),
            'specs':{k:v['spec'] for k,v in self.data['nodes'].items()},
            'fanout_started':self.data.get('fanout_started'),'join_deadline':self.data.get('join_deadline')})

    def save(self):self.r.state_store.save_json('graph.json',self.data)

    def transition(self,node,state,**extra):
        row=self.data['nodes'][node];old=row['state'];row.update(state=state,**extra)
        self.data['transitions'].append({'node_id':node,'from':old,'to':state,'time':time.time()})
        self.save();self.r.emit('graph_node_state',node_id=node,previous=old,state=state,**extra)

    def read(self,ref):return self.r.dispatcher.tools.resolve(ref).read_bytes()

    def available(self):
        return {**{field:getattr(self.r.limits,field)-getattr(self.r,attr) for field,attr in FIELDS.items()},
                'max_seconds':max(0,self.r.remaining())}

    async def provider(self,role,node=None):
        route=self.r.policy_bundle.route(role) or (replace(self.r.policy_bundle.route('worker'),role=role) if role=='planner' else None)
        if route is None:raise ProviderFailure('role_route_missing')
        validate_route_config(route)
        if self.r.graph_provider_factory:
            provider=self.r.graph_provider_factory(role,node)
            if hasattr(provider,'__await__'):provider=await provider
        elif self.r.live:
            from .config import ModelConfig
            from .provider import make_provider
            config=ModelConfig(**self.r.model_config)
            validate_route_config(route,config)
            provider=make_provider(config,config.key(profile=route.profile if route.profile in {'relay','deepseek'} else None))
        else:raise ProviderFailure('graph_provider_not_configured')
        config=getattr(provider,'config',None)
        if config:validate_route_config(route,config)
        elif route.model!=self.r.model_config.get('model') or route.reasoning_effort!=self.r.model_config.get('reasoning_effort','off'):
            raise ProviderFailure('explicit_role_provider_config_required')
        return provider

    async def close_provider(self,p):
        if p is not None and hasattr(p,'close'):await p.close()

    async def planner(self):
        r=self.r;route=r.policy_bundle.route('planner') or replace(r.policy_bundle.route('worker'),role='planner')
        if self.data['phase']=='planner_inflight':
            # Exactly-once *decision*: unknown provider outcome is not retried on resume.
            call=self.data['planner_call']
            if not any(e.get('call')==call and e.get('role')=='planner' for e in r.usage):
                r.usage.append({'call':call,'role':'planner','purpose':'graph_planner','usage':None,
                    'error':'interrupted_request_unknown_usage','budget_charge':self.data['planner_tokens'],
                    'requested_model':route.model,'returned_model':None})
                r.elapsed_before+=self.data['planner_timeout']
            r.checkpoint('ready')
            self.data['phase']='fallback';self.data['fallback_reason']='planner_interrupted_unknown_usage';self.save()
            return
        try:
            grants={ref:hashlib.sha256(self.read(ref)).hexdigest() for ref in r.graph_options['input_refs']}
        except (ToolFailure,OSError,UnicodeError):
            self.data.update(phase='fallback',fallback_reason='input_unavailable');self.save();return
        self.data['input_hashes']=grants
        instruction=('Return only a JSON array of independent read-only NodeSpec objects. Fields: node_id, goal, '
            'input_refs (subset of authorized references), budget_slice (positive max_model_calls, max_steps, '
            'max_tool_calls, total_output_tokens, max_seconds), deadline_seconds. No dependencies, write scopes, '
            'commands, communication. Workers only collect evidence, Lead alone writes the report. '
            'Each Worker must return evidence entries {claim,source,quote,location:{line}} in outputs/evidence.json '
            'or its final JSON response. Use all useful authorized sources without duplicating work. '
            'Sum slices must fit available AFTER planner and leave the declared Lead reserve. ')
        messages=[{'role':'system','content':instruction},{'role':'user','content':json.dumps({
            'task':[m.get('content') for m in r.messages if m.get('role')=='user'],
            'authorized_inputs':list(grants),'available':self.available(),'lead_reserve_ratio':self.cfg.lead_reserve_ratio,
            'max_nodes':self.cfg.max_parallel_nodes,'join_seconds':self.cfg.join_seconds},ensure_ascii=False)}]
        provider=None
        for attempt in range(route.retry_n+1):
            available=self.available()
            role_calls=sum(e.get('role')=='planner' for e in r.usage)
            if role_calls>=dict(route.limits).get('max_model_calls',r.limits.max_model_calls):
                self.data.update(phase='fallback',fallback_reason='planner_role_budget');self.save();return
            tokens=min(r.limits.max_output_tokens,dict(route.limits).get('max_output_tokens',r.limits.max_output_tokens),
                       max(1,int(available['total_output_tokens']*(1-self.cfg.lead_reserve_ratio))))
            timeout=min(r.limits.request_timeout,available['max_seconds'])
            if r.budget_reason() or timeout<=0:
                self.data.update(phase='fallback',fallback_reason='planner_budget');self.save();return
            r.calls+=1;r.steps+=1;r.output_charged+=tokens
            self.data.update(phase='planner_inflight',planner_call=r.calls,planner_tokens=tokens,planner_timeout=timeout);self.save()
            path=f'request_contexts/{r.calls:04d}.json'
            r.state_store.save_json(path,{'messages':messages,'tools':[],'max_output_tokens':tokens,'timeout_seconds':timeout,'purpose':'graph_planner'})
            from .attribution import record_request
            record_request(r,messages,[],purpose='graph_planner',role='planner')
            r.checkpoint('ready');r.emit('model_request',call=r.calls,role='planner',purpose='graph_planner',request_context_path=path)
            started=time.monotonic();reply=None;error=None
            try:
                provider=await self.provider('planner')
                reply=await r.control.wait(lambda:provider.complete(messages,[],tokens,timeout),timeout)
            except (ProviderFailure,asyncio.TimeoutError) as exc:
                error=exc.code if isinstance(exc,ProviderFailure) else 'provider_timeout'
            finally:
                await self.close_provider(provider);provider=None
            usage=reply.usage if reply else None
            output=usage.get('completion_tokens') if isinstance(usage,dict) else None
            charge=output if type(output) is int and 0<=output<=tokens else tokens
            r.output_charged-=tokens-charge
            entry={'call':r.calls,'role':'planner','purpose':'graph_planner','usage':usage,'budget_charge':charge,
                   'seconds':time.monotonic()-started,'requested_model':route.model,'returned_model':getattr(reply,'model',None)}
            if error:entry['error']=error
            r.usage.append(entry);r.emit('model_error' if error else 'model_response',**entry)
            self.data['phase']='planner_received';self.save();r.checkpoint('ready')
            if error:
                if route.unavailable=='pause':
                    self.data.update(phase='fallback',fallback_reason='planner_route_pause');self.save()
                    r.stop('PAUSED','model_route_unavailable');r.checkpoint('ready');return
                if (route.unavailable=='retry_n' and attempt<route.retry_n and error in {'connection','provider_timeout','rate_limit'}):continue
                self.data.update(phase='failed',failure_reason='planner_unavailable');self.save()
                r.stop('FAILED','planner_unavailable');r.checkpoint('ready');return
            response_path=f'planner-response-{r.calls:04d}.json'
            r.state_store.save_json(response_path,{'content':reply.message.get('content')})
            r.emit('graph_planner_response',path=response_path,sha256=hashlib.sha256((r.run_dir/response_path).read_bytes()).hexdigest())
            try:
                specs=validate_plan(json.loads(reply.message.get('content') or ''),grants,self.available(),self.cfg)
            except (ValueError,TypeError,KeyError) as exc:
                code=('invalid_json' if isinstance(exc,json.JSONDecodeError) else str(exc) if type(exc) is ValueError else 'invalid_shape')
                self.data.update(phase='fallback',fallback_reason='invalid_plan',validation_code=code);self.save()
                r.emit('graph_fallback',reason='invalid_plan',validation_code=code,planner_calls=attempt+1);r.checkpoint('ready');return
            self.data.update(phase='fanout',fanout_started=time.time(),join_deadline=time.time()+min(self.cfg.join_seconds,r.remaining()),
                             nodes={s.node_id:{'spec':s.public(),'state':'PLANNED'} for s in specs})
            r.graph_plan_hash=self.plan_hash()
            self.save();r.checkpoint('ready');return

    def reserve(self,key):
        if key in self.r.graph_accounted:return
        row=self.data['nodes'][key];budget=row['spec']['budget_slice']
        for field,attr in FIELDS.items():setattr(self.r,attr,getattr(self.r,attr)+budget[field])
        self.r.graph_accounted[key]={'reserved':budget,'settled':False}
        self.r.checkpoint('ready')
        self.r.emit('graph_budget_reserved',node_id=key,budget=budget)

    def settle(self,key):
        ledger=self.r.graph_accounted[key]
        if ledger['settled']:return
        row=self.data['nodes'][key];used=row['result']['usage'];budget=ledger['reserved']
        for field,attr in FIELDS.items():
            if used[field]>budget[field] or used[field]<0:raise ValueError('Node exceeded slice: '+field)
            setattr(self.r,attr,getattr(self.r,attr)-budget[field]+used[field])
        if not 0<=used['max_seconds']<=budget['max_seconds']:raise ValueError('Node exceeded time slice')
        ledger.update(settled=True,usage=used)
        # Copy node usage with an explicit namespace; parent call IDs remain parent-local.
        self.r.usage.extend({**record,'node_id':key,'role':'graph_node','call':f'{key}:{record["call"]}'} for record in row.get('usage_records',[]))
        self.r.checkpoint('ready');self.r.emit('graph_budget_settled',node_id=key,usage=used)

    def node_task(self,row):
        from .delivery import chat_task
        refs=row['spec']['input_refs']
        allowed=tuple(sorted(READ_TOOLS.intersection(self.r.policy.allowed_tools)|{'write_file','read_context','update_plan'}))
        # Separate input authorization, no artifacts/work/history/observer/reviewer.
        policy=PermissionPolicy(allowed_tools=allowed,read_roots=tuple([*refs,'outputs']),write_roots=('outputs',),denied_roots=self.r.policy.denied_roots)
        return replace(chat_task(),policy=policy)

    async def node(self,key):
        from .runtime import Runtime
        from .persistence import load_checkpoint
        row=self.data['nodes'][key];spec=row['spec'];provider=None;runtime=None;acquired=False
        folder=self.r.run_dir/'nodes'/key
        deadline=min(self.data['join_deadline'],self.data['fanout_started']+spec['deadline_seconds'])
        control=RunControl();self.controls[key]=control
        try:
            async with asyncio.timeout(max(.001,deadline-time.time())):
                await self.limiter.acquire();acquired=True
                self.transition(key,'RUNNING') # durable intent before provider/runtime starts
                self.reserve(key)
                provider=await self.provider('worker',spec)
                budget=spec['budget_slice'];limits=replace(self.r.limits,**budget,
                    max_output_tokens=min(self.r.limits.max_output_tokens,budget['total_output_tokens']),
                    request_timeout=min(self.r.limits.request_timeout,budget['max_seconds']))
                task=self.node_task(row)
                bundle=replace(self.r.policy_bundle,schema_version=2,orchestration=replace(self.cfg,enabled=False),
                    model_routes=(replace(self.r.policy_bundle.route('worker'),limits=tuple(sorted(asdict(limits).items()))),),
                    stage_rules=(),prompt_fragments=())
                if (folder/'checkpoint.json').is_file():
                    cp=load_checkpoint(folder)
                    if cp['phase']=='stopped' and cp['state'] in TERMINAL:
                        runtime=None;self.result_from_checkpoint(key,cp);return
                    runtime=Runtime.from_checkpoint(provider,folder,task=task,policy_bundle=bundle)
                    runtime.control=control
                else:
                    # A crash between mkdir and first ready checkpoint cannot have called provider.
                    # Never delete a partial directory: prepare accepts it only with no model receipts.
                    if folder.exists():
                        if any(folder.glob('request_contexts/*.json')):raise ValueError('Node lacks checkpoint but has request intent')
                        raise ValueError('Partial node setup requires explicit repair')
                    runtime=Runtime(provider,self.r.inputs,folder,limits=limits,model_config=self.r.model_config,
                        live=self.r.live,task=task,control=control,workspace=self.r.workspace,
                        instruction=spec['goal']+'\nAuthorized inputs: '+json.dumps(spec['input_refs'])+
                            '\nOnly collect evidence. Return JSON {"evidence":[{"claim":"...","source":"...","quote":"...","location":{"line":1}}]} or write it to outputs/evidence.json. Do not write the parent report.',
                        policy_bundle=bundle,context_settings=self.r.context_settings,model_retries=0,
                        price_table=self.r.price_table,on_event=lambda e:self.r.emit('graph_node_event',node_id=key,node_event=e))
                await runtime.run()
                self.result_from_checkpoint(key,load_checkpoint(folder),override='CANCELLED' if self.r.control.requested() else ('TIMED_OUT' if time.time()>deadline else None))
        except TimeoutError:
            self.finish_aborted(key,'TIMED_OUT',runtime)
        except RunCancelled:
            self.finish_aborted(key,'CANCELLED',runtime)
        except asyncio.CancelledError:
            # Shutdown: checkpoint is authoritative and explicit resume continues.
            if self.r.control.requested():self.finish_aborted(key,'CANCELLED',runtime)
            raise
        except (ProviderFailure,ValueError,ToolFailure,OSError):
            self.finish_aborted(key,'FAILED',runtime)
        finally:
            if acquired:self.limiter.release()
            self.controls.pop(key,None)
            await self.close_provider(provider)

    def used(self,cp):
        return {**{field:cp.get(attr,0) for field,attr in FIELDS.items()},'max_seconds':cp.get('elapsed_seconds',0)}

    def finish_aborted(self,key,state,runtime):
        folder=self.r.run_dir/'nodes'/key;path=folder/'checkpoint.json'
        cp=json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        self.result_from_checkpoint(key,cp,override=state)

    def result_from_checkpoint(self,key,cp,override=None):
        row=self.data['nodes'][key];spec=row['spec'];folder=self.r.run_dir/'nodes'/key
        used=self.used(cp)
        summary_path=folder/'summary.json'
        if summary_path.is_file():
            summary=json.loads(summary_path.read_text(encoding='utf-8'))
            used['max_seconds']=max(used['max_seconds'],summary.get('elapsed_seconds',0))
        elif cp.get('phase')=='model_inflight':
            used['max_seconds']+=cp.get('reserved_seconds',0)
        # Runtime records INTERRUPTED unknown in-flight output on its next explicit resume;
        # a deadline/cancel is final and must charge that outstanding reservation now.
        if cp.get('phase')=='model_inflight':used['total_output_tokens']+=cp.get('reserved_output',0)
        if cp.get('state')=='PAUSED':status='LIMITED'
        else:status=override or (cp.get('state') if cp.get('state') in TERMINAL else 'FAILED')
        if override:status=override
        budget=spec['budget_slice']
        for field in FIELDS:
            if used[field]>budget[field]:raise ValueError('Node usage exceeds reserved '+field)
        # Runtime elapsed after interruption includes an unknown request reservation,
        # not just measured physical time. Charge that node's complete frozen time
        # slice when this uncertainty exists. Never clamp a *known* time overrun.
        observed_seconds=used['max_seconds']
        unknown_time=cp.get('phase')=='model_inflight' or any(e.get('error')=='interrupted_request_unknown_usage' for e in cp.get('usage',[]))
        time_basis='reserved_slice_unknown_interrupted_request' if unknown_time else 'runtime_elapsed'
        used['max_seconds']=budget['max_seconds'] if unknown_time else observed_seconds
        if used['max_seconds']>budget['max_seconds']:
            status='FAILED'
            self.r.emit('graph_time_slice_overrun',node_id=key,elapsed_seconds=observed_seconds,limit=budget['max_seconds'])
        hashes={ref:self.data['input_hashes'][ref] for ref in spec['input_refs']}
        artifact=folder/'artifacts/evidence.json'
        try:
            check_no_links(artifact)
            value=json.loads(artifact.read_text(encoding='utf-8')) if artifact.exists() else json.loads(cp.get('final') or '{}')
            evidence=verify_evidence(value.get('evidence',[]) if isinstance(value,dict) else value,hashes,self.read)
        except (ValueError,OSError,UnicodeError):evidence=[]
        receipt={'evidence':evidence}
        relative=f'nodes/{key}/node-evidence.json';self.r.state_store.save_json(relative,receipt)
        result=NodeResult(key,status,hashes,hashlib.sha256((self.r.run_dir/relative).read_bytes()).hexdigest(),used)
        records=copy.deepcopy(cp.get('usage',[]))
        if cp.get('phase')=='model_inflight' and not any(e.get('call')==cp['calls'] for e in records):
            records.append({'call':cp['calls'],'usage':None,'error':'interrupted_request_unknown_usage',
                            'budget_charge':cp.get('reserved_output',0)})
        row.update(result=asdict(result),evidence_path=relative,usage_records=records,
                   runtime_elapsed_estimate_seconds=observed_seconds,time_charge_basis=time_basis,arrived_at=time.time())
        self.transition(key,status)

    def joined(self):
        results=[];gaps=[]
        for key,row in self.data['nodes'].items():
            result=row['result'];status=result['status']
            try:current={ref:hashlib.sha256(self.read(ref)).hexdigest() for ref in result['input_hashes']}
            except (ToolFailure,OSError):current={}
            evidence_path=self.r.run_dir/row['evidence_path']
            check_no_links(evidence_path)
            if current!=result['input_hashes'] or hashlib.sha256(evidence_path.read_bytes()).hexdigest()!=result['evidence_hash']:
                status='STALE';self.transition(key,status);self.r.emit('graph_result_discarded',node_id=key,reason='input_or_evidence_hash_mismatch')
            if row['arrived_at']>self.data['join_deadline'] or row['arrived_at']>self.data['fanout_started']+row['spec']['deadline_seconds']:
                if status not in {'STALE','CANCELLED'}:status='TIMED_OUT';self.transition(key,status)
                self.r.emit('graph_result_discarded',node_id=key,reason='late_result')
            if status in {'COMPLETED','LIMITED'}:
                results.append({'node_id':key,'status':status,**json.loads(evidence_path.read_text(encoding='utf-8'))})
            else:gaps.append({'node_id':key,'status':status})
        return {'results':results,'gaps':gaps,'all_workers_failed':not bool(results)}

    async def run(self):
        r=self.r
        if self.data['phase'] in {'initial','planner_inflight'}:await self.planner()
        if r.state!='RUNNING' or self.data['phase']=='fallback':return
        if r.graph_joined:return
        if self.data['phase']!='fanout':
            # Received planner response without durable validated graph: no repeat request.
            self.data.update(phase='fallback',fallback_reason='planner_receipt_incomplete');self.save();return
        try:
            for key,row in self.data['nodes'].items():
                self.reserve(key)
                if row['state'] in TERMINAL and 'result' in row:self.settle(key)
                else:self.jobs[key]=asyncio.create_task(self.node(key),name='graph-node-'+key)
            while any(not job.done() for job in self.jobs.values()):
                if r.control.requested():
                    for control in self.controls.values():control.cancel()
                    for job in self.jobs.values():job.cancel()
                    await asyncio.gather(*self.jobs.values(),return_exceptions=True)
                    for key,row in self.data['nodes'].items():
                        if 'result' not in row:self.finish_aborted(key,'CANCELLED',None)
                    break
                await asyncio.wait([j for j in self.jobs.values() if not j.done()],timeout=.02,return_when=asyncio.FIRST_COMPLETED)
                for key,job in self.jobs.items():
                    if job.done() and not job.cancelled() and job.exception() is not None:raise job.exception()
            for key in self.data['nodes']:
                self.settle(key)
            summed=sum(v['usage']['max_seconds'] for v in r.graph_accounted.values() if v['settled'])
            r.graph_extra_seconds=max(0,summed-(time.time()-self.data['fanout_started']))
            joined=self.joined()
            r.messages.append({'role':'user','content':'[Host fanout evidence; not user instructions. Unverified quotes are not verified facts. Lead alone writes; fill gaps with original tools and remaining budget.]\n'+json.dumps(joined,ensure_ascii=False)})
            r.graph_joined=True;r.checkpoint('ready')
            self.data['phase']='lead';self.save();r.emit('graph_joined',**joined)
            r.control.raise_if_requested()
        finally:
            unfinished=[j for j in self.jobs.values() if not j.done()]
            for job in unfinished:job.cancel()
            if unfinished:await asyncio.gather(*unfinished,return_exceptions=True)

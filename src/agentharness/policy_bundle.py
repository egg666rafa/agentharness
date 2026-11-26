"""Immutable, content-addressed run policies (not filesystem permission policies)."""
from dataclasses import dataclass, asdict
import hashlib
import json
import math


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def content_hash(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class ModelRoute:
    role: str
    profile: str
    model: str | None
    reasoning_effort: str = 'off'
    limits: tuple[tuple[str, int | float], ...] = ()
    unavailable: str = 'fail'
    retry_n: int = 0

    def __post_init__(self):
        if any(not isinstance(v,str) or not v for v in (self.role,self.profile,self.reasoning_effort,self.unavailable)) or (self.model is not None and (not isinstance(self.model,str) or not self.model)):
            raise ValueError('Route identity fields must be immutable strings')
        if not isinstance(self.limits, tuple) or any(not isinstance(p,tuple) or len(p)!=2 or not isinstance(p[0],str) or isinstance(p[1],bool) or not isinstance(p[1],(int,float)) or not math.isfinite(p[1]) or p[1]<=0 for p in self.limits):
            raise ValueError('Route limits must be immutable positive numeric pairs')
        if len({key for key,value in self.limits})!=len(self.limits):raise ValueError('Duplicate route limit')
        if self.unavailable not in {'pause','retry_n','fail'} or type(self.retry_n) is not int or not 0<=self.retry_n<=3:
            raise ValueError('Invalid explicit unavailable behavior')
        if self.unavailable!='retry_n' and self.retry_n:
            raise ValueError('retry_n requires explicit retry_n behavior')
        if not self.role or not self.profile or self.reasoning_effort not in {'off','low','medium','high','max'}:
            raise ValueError('Invalid role route')


@dataclass(frozen=True)
class StageRule:
    name: str
    start_fraction: float
    reserve_calls: int
    prompt: str
    placement: str

    def __post_init__(self):
        if not isinstance(self.prompt,str) or not isinstance(self.name,str) or not isinstance(self.placement,str) or isinstance(self.start_fraction,bool) or not isinstance(self.start_fraction,(int,float)) or not math.isfinite(self.start_fraction) or type(self.reserve_calls) is not int:
            raise ValueError('Stage fields must be immutable scalars')
        if self.name!='delivery' or not 0<=self.start_fraction<=1 or self.reserve_calls!=1 or self.placement not in {'system','tail'}:
            raise ValueError('Unsupported stage rule')


@dataclass(frozen=True)
class OrchestrationSettings:
    enabled: bool = False
    max_parallel_nodes: int = 4
    slice_rule: str = 'planner_bounded'
    join_seconds: float = 90
    lead_reserve_ratio: float = .4
    source_threshold: int = 4
    min_model_calls: int = 8
    min_output_tokens: int = 4096
    min_seconds: float = 10

    def __post_init__(self):
        if type(self.enabled) is not bool or type(self.max_parallel_nodes) is not int or not 1 <= self.max_parallel_nodes <= 4:
            raise ValueError('Graph width must be 1..4')
        if self.slice_rule != 'planner_bounded':raise ValueError('Unsupported node slicing rule')
        for value in (self.join_seconds,self.lead_reserve_ratio,self.min_seconds):
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:
                raise ValueError('Invalid orchestration bound')
        if not 0 < self.lead_reserve_ratio < 1:raise ValueError('Lead reserve must be a fraction')
        for value in (self.source_threshold,self.min_model_calls,self.min_output_tokens):
            if type(value) is not int or value < 1:raise ValueError('Invalid graph eligibility minimum')


@dataclass(frozen=True)
class StrategyMemorySettings:
    enabled: bool = False
    k: int = 2
    max_chars: int = 1200
    placement: str = 'first_user_suffix'
    retrieval: str = 'lexical_v1'

    def __post_init__(self):
        if type(self.enabled) is not bool or type(self.k) is not int or not 0<=self.k<=2 or type(self.max_chars) is not int or not 200<=self.max_chars<=1200:
            raise ValueError('Invalid bounded strategy memory settings')
        if self.placement!='first_user_suffix' or self.retrieval!='lexical_v1':raise ValueError('Unsupported strategy memory placement/retrieval')


def validate_route_config(route, config=None):
    # medium was serializable in schema 1, but the provider never supported it.
    # Preserve historical hashes; reject explicitly when resolving a route.
    if route.reasoning_effort not in {'off','low','high','max'}:
        raise ValueError('Unsupported ModelConfig reasoning effort in route: '+route.role)
    if config is not None and (route.model != getattr(config,'model',None) or
                              route.reasoning_effort != getattr(config,'reasoning_effort','off')):
        raise ValueError('Provider does not match frozen role route: '+route.role)


@dataclass(frozen=True)
class PolicyBundle:
    name: str
    parent_id: str | None
    prompt_fragments: tuple[str, ...]
    stage_rules: tuple[StageRule, ...]
    context_settings: tuple[tuple[str, object], ...]
    request_layout: str
    model_routes: tuple[ModelRoute, ...]
    schema_version: int = 1
    orchestration: OrchestrationSettings | None = None
    strategy_memory: StrategyMemorySettings | None = None

    def __post_init__(self):
        if not isinstance(self.name,str) or not self.name or (self.parent_id is not None and not isinstance(self.parent_id,str)):
            raise ValueError('Bundle identity fields must be immutable strings')
        if type(self.schema_version) is not int or self.schema_version not in {1,2,3} or self.request_layout not in {'legacy','append_only'}:
            raise ValueError('Unsupported policy schema/layout')
        if (self.schema_version == 1 and self.orchestration is not None) or (self.schema_version == 2 and not isinstance(self.orchestration,OrchestrationSettings)):
            raise ValueError('Orchestration requires schema 2')
        if (self.schema_version<3 and self.strategy_memory is not None) or (self.schema_version==3 and not isinstance(self.strategy_memory,StrategyMemorySettings)):
            raise ValueError('Strategy memory requires schema 3')
        if self.strategy_memory and self.strategy_memory.enabled and self.orchestration and self.orchestration.enabled:
            raise ValueError('Graph and strategy memory cannot be enabled together')
        for value in (self.prompt_fragments,self.stage_rules,self.context_settings,self.model_routes):
            if not isinstance(value,tuple):raise ValueError('Bundle collections must be immutable tuples')
        if any(not isinstance(v,str) for v in self.prompt_fragments) or any(not isinstance(v,StageRule) for v in self.stage_rules) or any(not isinstance(v,ModelRoute) for v in self.model_routes):
            raise ValueError('Invalid bundle member')
        if any(not isinstance(p,tuple) or len(p)!=2 or not isinstance(p[1],(str,int,float,bool,type(None))) for p in self.context_settings):
            raise ValueError('Context settings must contain immutable scalar pairs')
        if len({r.role for r in self.model_routes})!=len(self.model_routes) or not any(r.role=='worker' for r in self.model_routes):
            raise ValueError('Unique role routes including worker required')
        if self.orchestration is not None and self.orchestration.enabled and self.route('planner') is None:
            raise ValueError('Enabled orchestration requires a frozen planner route')
        if len(self.stage_rules)>1:raise ValueError('Only one delivery phase is supported')
        if self.request_layout=='append_only' and any(r.placement!='tail' for r in self.stage_rules):
            raise ValueError('Append-only phases must append at tail')

    def declaration(self):
        value=asdict(self)
        if self.schema_version==1:value.pop('orchestration')
        if self.schema_version<3:value.pop('strategy_memory')
        return value

    @property
    def bundle_id(self):return content_hash(self.declaration())

    def public(self):return {**self.declaration(),'bundle_id':self.bundle_id}

    def route(self,role):
        return next((r for r in self.model_routes if r.role==role),None)

    @classmethod
    def from_dict(cls,data):
        if set(data)-{'name','parent_id','prompt_fragments','stage_rules','context_settings','request_layout','model_routes','schema_version','bundle_id','orchestration','strategy_memory'}:raise ValueError('Unknown policy bundle fields')
        obj=cls(name=data['name'],parent_id=data['parent_id'],prompt_fragments=tuple(data['prompt_fragments']),
            stage_rules=tuple(StageRule(**r) for r in data['stage_rules']),context_settings=tuple(tuple(p) for p in data['context_settings']),
            request_layout=data['request_layout'],model_routes=tuple(ModelRoute(**{**r,'limits':tuple(tuple(p) for p in r['limits'])}) for r in data['model_routes']),schema_version=data.get('schema_version',1),orchestration=OrchestrationSettings(**data['orchestration']) if data.get('orchestration') is not None else None,
            strategy_memory=StrategyMemorySettings(**data['strategy_memory']) if data.get('strategy_memory') is not None else None)
        if data.get('bundle_id',obj.bundle_id)!=obj.bundle_id:raise ValueError('Frozen bundle content hash mismatch')
        return obj


DELIVERY_PROMPT=("\n[Runtime budget notice, not a new task] Delivery phase: "
    "at most {remaining} working model requests remain; the final request is reserved for read-only failure diagnosis. "
    "Stop open-ended exploration. Prioritize a concrete best-supported deliverable at the task's required path, "
    "then run the task-relevant checks on that actual file. Fix observed failures within the remaining tools. "
    "Do not claim correctness without evidence or write guessed answers just to create a file. "
    "If the task cannot be completed, accurately identify what is missing and the observed cause.")


def legacy_bundle(model_config,context_settings=None,*,routes=None,model_retries=0):
    routes=routes or (ModelRoute('worker',model_config.get('profile','explicit'),model_config.get('model'),model_config.get('reasoning_effort','off'),
        unavailable='retry_n' if model_retries else 'fail',retry_n=model_retries),)
    return PolicyBundle('legacy-v0',None,(),(),tuple(sorted((context_settings or {}).items())),'legacy',tuple(routes))


def completion_bundle(model_config,context_settings=None,*,tail=False,routes=None,model_retries=2):
    parent=legacy_bundle(model_config,context_settings,routes=routes,model_retries=model_retries)
    completion=PolicyBundle('completion-v1',parent.bundle_id,(),(StageRule('delivery',.7,1,DELIVERY_PROMPT,'system'),),parent.context_settings,'legacy',parent.model_routes)
    if not tail:return completion
    return PolicyBundle('completion-v1-tail',completion.bundle_id,(),(StageRule('delivery',.7,1,DELIVERY_PROMPT,'tail'),),parent.context_settings,'append_only',parent.model_routes)

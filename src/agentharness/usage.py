"""Provider-neutral usage with unknowns preserved and explicit price provenance."""
from dataclasses import dataclass, asdict
import copy
import math


def count(value):
    return value if type(value) is int and value>=0 else None


@dataclass(frozen=True)
class PriceTable:
    """Explicit per-million rates. Never inferred from a model name or list price."""
    price_table_id: str
    model: str
    cache_hit_per_million: float
    cache_miss_per_million: float
    output_per_million: float
    currency: str = 'USD'

    def __post_init__(self):
        if not self.price_table_id or not self.model or self.currency!='USD' or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<0 for v in (self.cache_hit_per_million,self.cache_miss_per_million,self.output_per_million)):
            raise ValueError('Explicit nonnegative USD price table required')


@dataclass(frozen=True)
class UsageRecord:
    requested_model: str | None
    returned_model: str | None
    input: int | None
    cache_hit: int | None
    cache_miss: int | None
    output: int | None
    reasoning: int | None
    seconds: float | None
    raw_usage: dict | None
    price_table_id: str | None
    estimated_cost: float | None
    currency: str | None
    anomalies: tuple[str,...] = ()

    def public(self):return asdict(self)


def normalize_usage(raw,requested_model=None,returned_model=None,seconds=None,price_table=None):
    data=raw if isinstance(raw,dict) else {}
    inp=count(data.get('prompt_tokens',data.get('input_tokens')))
    details=data.get('prompt_tokens_details') or data.get('input_tokens_details') or {}
    if not isinstance(details,dict):details={}
    hit=count(details.get('cached_tokens'))
    if hit is None:hit=count(data.get('prompt_cache_hit_tokens'))
    miss=count(data.get('prompt_cache_miss_tokens'))
    anomalies=[]
    if inp is None and hit is not None and miss is not None:inp=hit+miss
    if miss is None and inp is not None and hit is not None and hit<=inp:miss=inp-hit
    if hit is None and inp is not None and miss is not None and miss<=inp:hit=inp-miss
    if inp is not None and hit is not None and miss is not None and inp!=hit+miss:anomalies.append('cache_partition_mismatch')
    output=count(data.get('completion_tokens',data.get('output_tokens')))
    output_details=data.get('completion_tokens_details') or data.get('output_tokens_details') or {}
    reasoning=count(output_details.get('reasoning_tokens')) if isinstance(output_details,dict) else None
    cost=None
    if price_table and price_table.model==(returned_model or requested_model) and not anomalies and all(v is not None for v in (hit,miss,output)):
        cost=(hit*price_table.cache_hit_per_million+miss*price_table.cache_miss_per_million+output*price_table.output_per_million)/1e6
    return UsageRecord(requested_model,returned_model,inp,hit,miss,output,reasoning,seconds,copy.deepcopy(raw) if isinstance(raw,dict) else None,
        price_table.price_table_id if price_table else None,cost,price_table.currency if price_table else None,tuple(anomalies))


def enrich(entry,model=None,price_table=None):
    record=normalize_usage(entry.get('usage'),entry.get('requested_model',model),entry.get('returned_model'),entry.get('seconds'),price_table).public()
    # Keep old raw `usage` and call/role fields for checkpoint format 1 consumers.
    return {**entry,**record,'usage':entry.get('usage')}


def usage_totals(entries):
    result={}
    for key in ('input','cache_hit','cache_miss','output','reasoning','seconds','estimated_cost'):
        values=[r.get(key) for r in entries]
        result[key]=sum(values) if values and all(v is not None for v in values) else None
        result['known_'+key]=sum(v for v in values if v is not None)
        result['unknown_'+key]=sum(v is None for v in values)
    result['cost_status']='known' if result['estimated_cost'] is not None else 'unknown'
    result['currency']='USD' if result['estimated_cost'] is not None else None
    return result

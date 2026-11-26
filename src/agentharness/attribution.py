"""Per-request prefix evidence and frozen run identity; no model or network calls."""
from dataclasses import dataclass, asdict
import copy
import hashlib
import json
from .policy_bundle import ModelRoute, content_hash


def wire_bytes(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')


def prefix_comparison(previous,messages,tools):
    old=previous['messages'];common=0
    for a,b in zip(old,messages):
        if wire_bytes(a)!=wire_bytes(b):break
        common+=1
    tools_stable=wire_bytes(previous['tools'])==wire_bytes(tools)
    return dict(common_messages=common,previous_messages=len(old),current_messages=len(messages),
        first_mismatch_message_index=common if common<len(old) else None,
        common_prefix_message_ratio=common/len(old) if old else 1,
        tools_byte_stable=tools_stable,
        tools_sha256=hashlib.sha256(wire_bytes(tools)).hexdigest(),
        is_extension=common==len(old) and tools_stable)


@dataclass(frozen=True)
class RunManifest:
    source_snapshot_hash: str
    bundle_id: str
    resolved_routes: tuple[ModelRoute,...]
    dataset_revision: str | None = None
    split: str | None = None
    image_digest: str | None = None
    scorer_version: str | None = None
    trial_index: str | None = None
    schema_version: int = 1

    strategy_memory: dict | None = None
    evaluation: dict | None = None

    def public(self):
        value=asdict(self)
        for key in ('strategy_memory','evaluation'):
            if value[key] is None:value.pop(key)
        if self.strategy_memory is not None or self.evaluation is not None:value['schema_version']=2
        return {**value,'manifest_id':content_hash(value)}


def record_request(runtime,messages,tools,*,purpose='working',compression=None,role='worker'):
    if not hasattr(runtime,'_prefix_states'):runtime._prefix_states={}
    previous=runtime._prefix_states.get(role,runtime._prefix_state if role=='worker' else None)
    if previous:
        result=prefix_comparison(previous,messages,tools)
        reason=None
        if not result['is_extension']:
            if compression and result['tools_byte_stable'] and result['first_mismatch_message_index']!=0:
                runtime.emit('prefix_compression',call=runtime.calls,purpose=purpose,role=role,reason=compression,**result)
            else:
                if not result['tools_byte_stable']:reason='tool_schema_changed'
                elif purpose=='failure_diagnosis':reason='failure_diagnosis_layout'
                elif result['first_mismatch_message_index']==0:reason='system_message_changed'
                else:reason='history_message_changed'
                runtime.emit('prefix_break',call=runtime.calls,purpose=purpose,role=role,reason=reason,layout=runtime.policy_bundle.request_layout,**result)
        runtime.emit('request_prefix',call=runtime.calls,purpose=purpose,role=role,declared_compression=compression,break_reason=reason,**result)
    runtime._prefix_states[role]=copy.deepcopy(dict(messages=messages,tools=tools,call=runtime.calls,purpose=purpose))
    if role=='worker':runtime._prefix_state=runtime._prefix_states[role]


def checkpoint_prefix_states(runtime):
    """Only hash-bound archive refs enter checkpoints, never request-local notes."""
    result={}
    for role,state in runtime._prefix_states.items():
        relative=f"request_contexts/{state['call']:04d}.json"
        path=runtime.run_dir/relative
        result[role]={'call':state['call'],'purpose':state['purpose'],'request_context_path':relative,
                      'request_context_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    return result


def restore_prefix_states(runtime,states):
    from .tools import check_no_links
    result={}
    for role,state in states.items():
        if 'messages' in state:
            result[role]=state
            continue
        relative=f"request_contexts/{state['call']:04d}.json"
        if state['request_context_path']!=relative:raise ValueError('Invalid prefix archive reference')
        path=runtime.run_dir/relative;check_no_links(path);raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=state['request_context_sha256']:raise ValueError('Prefix request archive changed')
        data=json.loads(raw)
        result[role]={'messages':data['messages'],'tools':data['tools'],'call':state['call'],'purpose':state['purpose']}
    return result

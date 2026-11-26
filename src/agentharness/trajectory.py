"""ATIF export validated by the installed Harbor models, no extra dependency."""
import json
from collections import defaultdict, deque
from pathlib import Path
from agentharness.usage import usage_totals


def trajectory_data(runtime):
    from agentharness.provider import public_message
    from agentharness.policy_bundle import canonical
    steps=[];calls={};responses=defaultdict(deque);pending=None
    usage_by_call={r['call']:r for r in runtime.usage}
    prefix_events=[];requests=[]
    for line in (runtime.run_dir/'events.jsonl').read_text(encoding='utf-8').splitlines():
        event=json.loads(line)
        if event['type'] in {'request_prefix','prefix_break','prefix_compression'}:prefix_events.append(event)
        if event['type']=='model_request':requests.append(event)
        if event['type']=='model_response' and event.get('role','worker')=='worker':pending=usage_by_call.get(event['call'])
        elif event['type']=='assistant_message' and pending is not None:
            responses[canonical(event['message'])].append(pending);pending=None
    for index,message in enumerate(runtime.messages):
        role=message.get('role')
        if role=='tool':
            step=calls.get(message.get('tool_call_id'))
            if step is not None:
                step.setdefault('observation',{'results':[]})['results'].append({'source_call_id':message['tool_call_id'],'content':message.get('content','')})
            continue
        source='agent' if role=='assistant' else role
        if source not in {'system','user','agent'}:continue
        content=message.get('content') or ''
        if not isinstance(content,str):content=json.dumps(content,ensure_ascii=False)
        step={'step_id':len(steps)+1,'source':source,'message':content}
        if source=='agent':
            records=responses[canonical(public_message(message))]
            record=records.popleft() if records else None
            if record:
                step.update(model_name=record.get('returned_model') or record.get('requested_model'),llm_call_count=1,
                    metrics={'prompt_tokens':record.get('input'),'completion_tokens':record.get('output'),'cached_tokens':record.get('cache_hit'),'cost_usd':record.get('estimated_cost')},
                    extra={'agentharness':{'usage':record}})
            elif runtime._restored or index<runtime.turn_start:
                step['is_copied_context']=True
            else:
                step['llm_call_count']=0
            if message.get('tool_calls'):
                tool_calls=[]
                for call in message['tool_calls']:
                    fn=call['function']
                    try:arguments=json.loads(fn['arguments'])
                    except (ValueError,TypeError):arguments={}
                    tc={'tool_call_id':call['id'],'function_name':fn['name'],'arguments':arguments if isinstance(arguments,dict) else {}}
                    if not isinstance(arguments,dict) or arguments=={}:
                        tc['extra']={'agentharness':{'raw_arguments':fn['arguments']}}
                    tool_calls.append(tc)
                    calls[call['id']]=step
                step['tool_calls']=tool_calls
        steps.append(step)
    totals=usage_totals([r for r in runtime.usage if not r.get('node_id')])
    data={'schema_version':'ATIF-v1.8','session_id':runtime.session_id or runtime.run_dir.name,
        'agent':{'name':'agentharness','version':'0.1.0','model_name':runtime.model_config.get('model')},'steps':steps,
        'final_metrics':{'total_prompt_tokens':totals['input'],'total_completion_tokens':totals['output'],
                         'total_cached_tokens':totals['cache_hit'],'total_cost_usd':totals['estimated_cost'],'total_steps':len(steps)},
        'extra':{'agentharness':{'bundle':runtime.policy_bundle.public(),'manifest':runtime.run_manifest,
            'usage':runtime.usage,'requests':requests,'prefix_events':prefix_events,'runtime_state':runtime.state,'runtime_reason':runtime.reason,
            'official_grading':'external_verifier_only'}}}
    if getattr(runtime,'graph_ref',None):
        children=[]
        graph=runtime.state_store.load_json('graph.json')
        for key in graph.get('nodes',{}):
            path=runtime.run_dir/'nodes'/key/'trajectory.json'
            if path.is_file():
                child=json.loads(path.read_text(encoding='utf-8'))
                child['trajectory_id']=f'node-{key}'
                children.append(child)
        data['subagent_trajectories']=children
        if children:
            data['steps'].append({'step_id':len(steps)+1,'source':'system','message':'Host read-only fanout trajectories',
                'observation':{'results':[{'content':'Read-only evidence nodes',
                    'subagent_trajectory_ref':[{'trajectory_id':c['trajectory_id']} for c in children]}]}})
            data['final_metrics']['total_steps']=len(data['steps'])
        data['extra']['agentharness']['graph_usage_totals']=usage_totals(runtime.usage)
        data['extra']['agentharness']['graph']=graph
    return data

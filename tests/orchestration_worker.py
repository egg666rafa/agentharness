"""Crash probe, executed only in isolated test directories, no live credentials."""
import asyncio,json,os,sys
from pathlib import Path
from test_orchestration import setup,spec,ScriptedProvider,final
from agentharness.runtime import Runtime
base=Path(sys.argv[1]);stage=sys.argv[2];resume=len(sys.argv)>3
base.mkdir(parents=True,exist_ok=True)
r,planner,nodes=setup(base,[spec('a'),spec('b')])
counts_path=base/'counts.json'
class CountProvider(ScriptedProvider):
    def __init__(self,key,replies):super().__init__(replies);self.key=key
    async def complete(self,*args):
        counts=json.loads(counts_path.read_text(encoding='utf-8')) if counts_path.exists() else {}
        counts[self.key]=counts.get(self.key,0)+1;counts_path.write_text(json.dumps(counts),encoding='utf-8')
        return await super().complete(*args)
def factory(role,node):
    key='planner' if role=='planner' else node['node_id']
    return CountProvider(key,[final(json.dumps([spec('a'),spec('b')]))] if role=='planner' else [final('{"evidence":[]}')])
def event(e):
    if resume:return
    hit=(stage=='planner' and e['type']=='model_response' and e.get('role')=='planner' or
         stage=='reserved' and e['type']=='graph_budget_reserved' or
         stage=='running' and e['type']=='graph_node_state' and e['state']=='RUNNING' or
         stage=='inflight' and e['type']=='graph_node_event' and e['node_event']['type']=='model_request' or
         stage=='completed' and e['type']=='graph_node_state' and e['state']=='COMPLETED' and e['node_id']=='a' or
         stage=='joined' and e['type']=='graph_joined')
    if hit:os._exit(77)
if resume:
    r=Runtime.from_checkpoint(CountProvider('lead',[final('Lead resumed')]),base/'run',task=r.task,graph_provider_factory=factory)
else:
    r.provider=CountProvider('lead',[final('Lead')]);r.graph_provider_factory=factory;r.on_event=event
result=asyncio.run(r.run())
(base/'resumed-result.json').write_text(json.dumps(result),encoding='utf-8')
assert result['state'] in {'COMPLETED','LIMITED'},result
print(json.dumps({'state':result['state'],'model_calls':result['model_calls']}))

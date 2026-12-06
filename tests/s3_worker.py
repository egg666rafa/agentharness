"""Test-only subprocess worker. os._exit bypasses all runtime finally blocks.
No real credentials, no real provider, no command tool. Not production code.
"""
import asyncio
import json
import os
from pathlib import Path
import sys
from conftest import GOLDEN_A, GOLDEN_B, ScriptedProvider, script
from agentharness.runtime import Runtime
from agentharness.tools import FileTools

run_dir, inputs, case, point, action = sys.argv[1:]
run_dir,inputs=Path(run_dir),Path(inputs)
report=GOLDEN_A if case=='a' else GOLDEN_B

def event(e):
    target={'read_before':('tool_started','read_file'),'read_after':('tool_result','read_file'),
            'write_before':('tool_started','write_file'),'write_after':('tool_result','write_file')}.get(point)
    if target and e['type']==target[0] and e.get('tool')==target[1]:
        os._exit(73)

if point=='write_effect' and action=='new':
    original=FileTools.write_file
    def crash(self,*args,**kwargs):
        result=original(self,*args,**kwargs)
        os._exit(73)
    FileTools.write_file=crash

if action=='new':
    runtime=Runtime(ScriptedProvider(script(report)),inputs,run_dir,live=False,
                    model_config={'model':'offline-scripted-model'},on_event=event)
else:
    data=json.loads((run_dir/'checkpoint.json').read_text(encoding='utf-8'))
    replies=script(report)[data['calls']:]
    runtime=Runtime.from_checkpoint(ScriptedProvider(replies),run_dir,retry_pending_write=action=='retry')
result=asyncio.run(runtime.run())
print(json.dumps(result,ensure_ascii=True))
sys.exit(0 if result['state']=='COMPLETED' else 3)

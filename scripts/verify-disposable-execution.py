"""Real Docker acceptance for durable task continuation; never enables the web service.

Run with the project venv. Needs an accessible LOCAL Linux engine and an already
present immutable image; does not pull images, start services, or use host-shell
fallback. All effects live in a new evidence directory. Provider is scripted:
PASS proves real containers + Runtime persistence, NOT real-model autonomy.
"""
import argparse
import asyncio
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from agentharness.control import RunPaused
from agentharness.execution import DockerWorkBackend,ProcessRegistry
from agentharness.execution_journal import ExecutionJournal
from agentharness.persistence import load_checkpoint
from agentharness.provider import Reply
from agentharness.run_storage import LocalRunStateStore
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure


class Provider:
    def __init__(self,command=None):self.command=command
    async def complete(self,messages,tools,max_tokens,timeout):
        if self.command is not None:
            cmd=self.command;self.command=None
            msg={'role':'assistant','content':None,'tool_calls':[{'id':'docker-command','type':'function','function':{
                'name':'run_command','arguments':json.dumps({'command':cmd,'timeout_seconds':60})}}]}
            return Reply(msg,'tool_calls','scripted-acceptance',{'completion_tokens':10,'prompt_tokens':10,'total_tokens':20})
        return Reply({'role':'assistant','content':'Same task continued; no blind replay.'},'stop','scripted-acceptance',{'completion_tokens':10,'prompt_tokens':10,'total_tokens':20})


class PauseStore(LocalRunStateStore):
    def save_json(self,relative,data):
        if relative=='checkpoint.json' and data['phase']=='model_received' and data['pending_index']==1 and not getattr(self,'paused',False):
            self.paused=True;raise RunPaused()
        return super().save_json(relative,data)


async def until(predicate,timeout=10):
    start=time.monotonic()
    while not predicate():
        if time.monotonic()-start>timeout:raise AssertionError('Expected bounded Docker effect did not appear')
        await asyncio.sleep(.1)


async def main(args,out,report):
    backend=DockerWorkBackend(args.image);registry=None
    try:
        try:await backend.prepare(out/'boundary-probe')
        except ToolFailure as exc:
            report.update(status='BLOCKED',code=exc.code,reason=exc.message,boundary=backend.public())
            return 2
        report['boundary']=backend.public();checks=[]
        inp=out/'inputs';inp.mkdir();work=out/'work-A';work.mkdir();work_b=out/'work-B';work_b.mkdir()
        root=out/'state/complete';registry=ProcessRegistry(out/'processes');registry.bind(backend)
        a=registry.start('A',"python -c 'import time; print(\"A\",flush=True); time.sleep(60)'",work)
        b=registry.start('B',"python -c 'import time; print(\"B\",flush=True); time.sleep(60)'",work_b)
        await until(lambda: len(registry.handles)==2)
        cmd="python -c 'from pathlib import Path; p=Path(\"counter.txt\"); p.write_text(p.read_text()+\"once\\n\" if p.exists() else \"once\\n\")'"
        first=await Runtime(Provider(cmd),inp,root,task=get_task('chat'),execution=backend,processes=registry,
                            session_id='A',work_root=work,state_store=PauseStore(root),live=False).run()
        assert first['state']=='PAUSED' and load_checkpoint(root)['phase']=='tool_inflight'
        j=ExecutionJournal(LocalRunStateStore(root),work,'A',backend)
        replaced=await j.replace(backend,registry,'real-docker-replace-1')
        assert replaced['to_generation']==2 and registry.status('A',a['process_id'])['container_cleanup_confirmed']
        assert registry.status('B',b['process_id'])['state']=='running'
        resumed=await Runtime.from_checkpoint(Provider(),root,execution=backend,processes=registry).run()
        assert resumed['state']=='COMPLETED' and resumed['tool_calls']==1 and resumed['model_calls']==2
        assert (work/'counter.txt').read_text()=='once\n'
        checks+=['completed_receipt_no_replay','same_turn_cumulative_budget','background_A_stopped_B_untouched']
        await registry.stop('B',b['process_id'])
        root2=out/'state/interrupted'
        cmd2="python -c 'from pathlib import Path; import time; Path(\"partial.md\").write_text(\"partial\"); time.sleep(60)'"
        running=asyncio.create_task(Runtime(Provider(cmd2),inp,root2,task=get_task('chat'),execution=backend,
                                          session_id='A',work_root=work,live=False).run())
        await until(lambda:(work/'partial.md').is_file())
        running.cancel();interrupted=await running
        assert interrupted['state']=='INTERRUPTED'
        j2=ExecutionJournal(LocalRunStateStore(root2),work,'A',backend)
        r2=await j2.replace(backend,registry,'real-docker-interrupt-1')
        assert r2['interrupted_calls']==['docker-command']
        resumed2=await Runtime.from_checkpoint(Provider(),root2,execution=backend).run()
        assert resumed2['state']=='COMPLETED' and resumed2['tool_calls']==1 and (work/'partial.md').read_text()=='partial'
        checks+=['interruption_cleanup_partial_work_preserved','interrupted_result_no_replay']
        report.update(status='PASS',checks=checks,scope='real Docker + scripted developer; no real model',
                      first_task=resumed,interrupted_task=resumed2)
        return 0
    except Exception as exc:
        report.update(status='FAIL',error_type=type(exc).__name__,reason=str(exc)[:400])
        return 1
    finally:
        if registry:
            cleanup=[]
            for item in list(registry.items.values()):
                if item.get('container_cleanup_confirmed') is not True:
                    try:await registry.stop(item['session_id'],item['process_id']);cleanup.append(True)
                    except Exception:cleanup.append(False)
            report['remaining_process_cleanup_confirmed']=all(cleanup)
        (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--image',default='python:3.12-slim');parser.add_argument('--output',type=Path)
    args=parser.parse_args();out=(args.output or ROOT/'tmp'/('disposable-docker-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))).absolute()
    out.mkdir(parents=True,exist_ok=False)
    report={'status':'NOT_RUN','created_at':datetime.now(timezone.utc).isoformat(),'model_api':'NOT_RUN_SCRIPTED_PROVIDER',
            'production_mutations':0,'host_fallback':False,'image_pull':False,'report_path':str(out/'report.json')}
    code=asyncio.run(main(args,out,report));print(json.dumps(report,ensure_ascii=False,indent=2));raise SystemExit(code)

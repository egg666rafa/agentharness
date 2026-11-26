"""Durable command receipts and explicit disposable-environment rebinding.

One journal per Runtime turn; the session work directory is never deleted or
copied. This is not arbitrary-shell exactly-once execution or a filesystem VM
snapshot. Unknown effects become a failed tool result only AFTER owned-container
cleanup, allowing the model to inspect actual work rather than replay a command.
"""
import asyncio
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from .tools import ToolFailure, check_no_links

RECORD = 'execution-state.json'
CONTAINER = re.compile(r'agentharness-work-[0-9a-f]{32}')


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class ExecutionJournal:
    def __init__(self, store, work_root, session_id, backend=None):
        self.store = store
        self.work = str(check_no_links(Path(work_root)).resolve())
        self.session = session_id
        self.turn = Path(store.root).name
        self.image = getattr(backend, 'image_id', None)
        path = check_no_links(Path(store.root)/RECORD)
        if path.exists():
            if path.stat().st_size > 30*1024*1024:
                raise ValueError('Execution journal exceeds bounded size')
            self.data = store.load_json(RECORD)
            d = self.data
            if (not isinstance(d,dict) or d.get('format') != 1 or d.get('work_root') != self.work or
                    d.get('session_id') != session_id or d.get('turn_id') != self.turn or
                    type(d.get('generation')) is not int or d['generation'] < 1 or
                    d.get('status') not in {'ready', 'discarding', 'blocked'} or
                    not isinstance(d.get('operations'), dict) or not isinstance(d.get('replacements'), dict)):
                raise ValueError('Execution journal identity/state mismatch')
            if self.image and self.image != d.get('image_id'):
                raise ValueError('Execution image changed; explicit task migration required')
            for key, op in d['operations'].items():
                if (not isinstance(op,dict) or key != digest(op.get('call_id')) or not CONTAINER.fullmatch(op.get('container', '')) or
                        op.get('tool') not in {'run_command','start_process'} or
                        op.get('status') not in {'prepared','running','raw_received','completed','uncertain'}):
                    raise ValueError('Invalid execution operation')
        else:
            self.data = {'format':1, 'session_id':session_id, 'turn_id':self.turn,
                         'work_root':self.work, 'image_id':self.image, 'generation':1,
                         'status':'ready', 'operations':{}, 'replacements':{}}

    def save(self):
        self.data['updated_at'] = now()
        if len(json.dumps(self.data,ensure_ascii=False).encode('utf-8'))>30*1024*1024:
            raise OSError('Execution journal storage bound exceeded; no action replay')
        self.store.save_json(RECORD, self.data)

    def operation(self, call_id):
        return self.data['operations'].get(digest(call_id))

    def prepare(self, call_id, tool, args):
        if self.data['status'] != 'ready':
            raise ToolFailure('sandbox_cleanup_failed', 'Execution replacement incomplete; no action started')
        op = self.operation(call_id)
        signature = digest([tool,args])
        if op:
            if op['arguments_sha256'] != signature:
                raise ValueError('Execution call identity reused with different arguments')
            return op
        if len(self.data['operations']) >= 1000:
            raise ToolFailure('output_limit', 'Execution journal operation bound reached')
        op = {'call_id':call_id, 'tool':tool, 'arguments_sha256':signature,
              'command_sha256':digest(args['command']), 'generation':self.data['generation'],
              'container':'agentharness-work-'+uuid.uuid4().hex, 'status':'prepared', 'prepared_at':now()}
        self.data['operations'][digest(call_id)] = op
        self.save()  # Before Runtime's inflight checkpoint, before any spawn.
        return op

    def running(self, op, reserved_seconds=0):
        if self.data['status'] != 'ready' or op['status'] != 'prepared':
            raise ToolFailure('sandbox_cleanup_failed', 'Unresolved execution intent; no automatic replay')
        op.update(status='running', started_at=now(),reserved_seconds=reserved_seconds)
        self.save()  # A crash after this point is conservatively unknown, even before spawn.

    async def run(self, op, backend, args):
        backend.last_cleanup_confirmed = None  # Never reuse the previous command's proof.
        data = await backend.run_named(args['command'], Path(self.work), args['timeout_seconds'], op['container'])
        op.update(status='raw_received', raw_result=data, received_at=now())
        self.save()  # Close the command-return / tool-result checkpoint gap.
        return data

    def complete(self, op, result, dispatched):
        confirmed = result.get('container_cleanup_confirmed', result.get('data',{}).get('container_cleanup_confirmed'))
        if not dispatched and result.get('error',{}).get('code')=='isolation_unavailable':
            op.update(status='prepared')  # No spawn; keep the charged pending call recoverable.
        elif op['tool']=='run_command' and dispatched and confirmed is not True:
            op.update(status='uncertain', result=result)
        else:
            op.update(status='completed', result=result, dispatched=dispatched, completed_at=now())
        self.save()

    def recover(self, call_id, tool, args):
        op = self.operation(call_id)
        if not op or op.get('arguments_sha256') != digest([tool,args]):
            return 'unknown', None
        if self.data['status'] != 'ready':
            return 'unknown', None
        if op['status'] == 'prepared':
            return 'not_started', None
        if op['status'] == 'completed':
            return 'receipt', op['result']
        if op['status']=='raw_received' and op['raw_result'].get('container_cleanup_confirmed') is True:
            data = op['raw_result']
            result = ({'ok':True,'data':data} if data.get('exit_code')==0 else
                      {'ok':False,'data':data,'error':{'code':'command_failed','message':'Isolated command exited nonzero'}})
            self.complete(op,result,True)
            return 'receipt', result
        return 'unknown', None

    def recovery_seconds(self, call_id):
        """Time between the inflight checkpoint and a lost result is not free.

        Known foreground duration is charged; unknown foreground duration reserves
        the original bounded deadline. Background lifetime is not task wall time.
        The consuming checkpoint commits this once, together with its tool cursor.
        """
        op=self.operation(call_id)
        if not op or op['tool']!='run_command' or op['status']=='prepared':return 0
        result=op.get('result') or {}
        seconds=result.get('data',{}).get('seconds')
        if isinstance(seconds,(int,float)) and not isinstance(seconds,bool) and 0<=seconds<=125:
            return seconds
        return op.get('reserved_seconds',0)

    async def replace(self, backend, processes, request_id):
        if not isinstance(request_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,80}',request_id):
            raise ValueError('Invalid replacement request ID')
        if not backend or not callable(getattr(backend,'run_named',None)):
            raise ValueError('Disposable execution backend is not explicitly configured')
        if getattr(backend,'image_id',None) != self.data['image_id']:
            raise ValueError('Execution image changed; cannot silently change task toolchain')
        previous = self.data['replacements'].get(request_id)
        if previous and previous['status']=='completed':
            return {**previous, 'duplicate':True}
        if len(self.data['replacements'])>=20 and previous is None:
            raise ValueError('At most 20 explicit replacements per turn')
        if previous and previous['from_generation']!=self.data['generation']:
            raise ValueError('Replacement request belongs to an older generation')
        if any(r['status'] in {'discarding','blocked'} and k!=request_id for k,r in self.data['replacements'].items()):
            raise ValueError('Retry the original replacement request before creating another')
        receipt = previous or {'request_id':request_id, 'from_generation':self.data['generation'], 'started_at':now()}
        receipt['status']='discarding'
        self.data['replacements'][request_id]=receipt
        self.data['status']='discarding'
        self.save()
        try:
            # The caller owns the turn lease and blocks all scheduling in this session.
            # Only session-owned processes are stopped; captured logs remain on disk.
            if processes:
                for item in list(processes.items.values()):
                    if item.get('session_id')==self.session and item.get('container_cleanup_confirmed') is not True:
                        await processes.stop(self.session,item['process_id'])
            interrupted=[]
            for op in self.data['operations'].values():
                if op['status'] in {'running','uncertain','raw_received'}:
                    if not await asyncio.to_thread(backend._remove,op['container']):
                        raise ToolFailure('sandbox_cleanup_failed','Owned container cleanup not confirmed')
                    if op['status']=='raw_received' and op.get('raw_result',{}).get('container_cleanup_confirmed') is True:
                        continue  # A known completed result is never replaced with "interrupted".
                    interrupted.append(op)
            # Revalidate the actual execution boundary, not merely backend.ready.
            # Probe storage is outside user work so user .probe-boundary cannot be overwritten.
            await backend.prepare(Path(self.store.root)/'execution-probe')
            if backend.image_id != self.data['image_id']:
                backend.ready=False
                raise ToolFailure('isolation_unavailable','Execution image changed during replacement')
            for op in interrupted:
                op.update(status='completed', dispatched=False, completed_at=now(), result={
                    'ok':False, 'container_cleanup_confirmed':True,
                    'error':{'code':'command_failed','cause':'execution_interrupted',
                             'message':'旧执行环境已清理，命令是否完成无法确认，未重放；work 可能有部分改动。先读取当前文件和日志，再自主决定修复步骤。'},
                    'data':{'interrupted':True,'generation':op['generation'],'container_cleanup_confirmed':True}})
            self.data['generation']=receipt['from_generation']+1
            self.data['status']='ready'
            receipt.update(status='completed', to_generation=self.data['generation'], completed_at=now(),
                           interrupted_calls=[op['call_id'] for op in interrupted], cleanup_confirmed=True)
            self.save()
            return {**receipt, 'duplicate':False}
        except BaseException:
            self.data['status']='blocked'
            receipt['status']='blocked'
            self.save()
            raise

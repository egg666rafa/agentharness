"""Single-user loopback workbench. Runtime owns execution; HTTP owns no agent logic.

No cloud hosting, host path API, shell, database, CORS, or credentials in the browser.
Cursor polling is deliberately used instead of persistent SSE connections.
"""
import asyncio
from dataclasses import asdict
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path, PureWindowsPath
import re
import secrets
import threading
from urllib.parse import parse_qs, urlsplit
import uuid

from .config import ModelConfig, Limits, PROFILE_DEFAULTS
from .context import ContextSettings
from .control import RunControl, RunPaused, queue_instruction
from .persistence import atomic_json, load_checkpoint, read_atomic_json
from .provider import make_provider
from .runtime import Runtime, source_version
from .tasks import get_task
from .tools import check_no_links, check_root, safe_tree, ToolFailure

ROOT = Path(__file__).resolve().parents[2]
ASSETS = Path(__file__).with_name('web_assets')
ID = re.compile(r'[a-f0-9]{32}\Z')
MAX_BODY = 700000


def read_json(path):
    return read_atomic_json(path)


def valid_id(identifier):
    if not isinstance(identifier, str) or not ID.fullmatch(identifier):
        raise ValueError('Invalid run ID')
    return identifier


class RunManager:
    """One active worker per workbench; requests never own its lifetime."""
    def __init__(self, storage=None, provider_factory=None):
        self.storage = Path(storage or ROOT/'runs/web').absolute()
        check_no_links(self.storage)
        self.storage.mkdir(parents=True, exist_ok=True)
        for folder in ('registry', 'inputs'):
            path = self.storage/folder
            check_no_links(path)
            path.mkdir(exist_ok=True)
        self.provider_factory = provider_factory  # offline tests only, never an HTTP option
        self.lock = threading.RLock()
        self.active = {}

    def path(self, identifier):
        valid_id(identifier)
        path = self.storage/identifier
        check_no_links(path)
        return path

    def metadata(self, identifier):
        valid_id(identifier)
        return read_json(self.storage/'registry'/(identifier+'.json'))

    def profiles(self):
        result = []
        for name in PROFILE_DEFAULTS:
            try:
                cfg = ModelConfig.from_environment(profile=name)
                cfg.key(profile=name)
                configured = True
            except ValueError:
                cfg = ModelConfig(**PROFILE_DEFAULTS[name])
                configured = False
            result.append({'name':name, 'model':cfg.model, 'configured':configured})
        return result

    def provider(self, profile, saved=None):
        if profile not in PROFILE_DEFAULTS:
            raise ValueError('Choose relay or deepseek')
        if self.provider_factory:
            config = ModelConfig(**PROFILE_DEFAULTS[profile])
            if saved is not None and saved != asdict(config):
                raise ValueError('Original model/profile must be preserved')
            return self.provider_factory(profile), asdict(config)
        cfg = ModelConfig.from_environment(profile=profile)
        if saved is not None and saved != asdict(cfg):
            raise ValueError('Original model/profile must be preserved')
        return make_provider(cfg,cfg.key(profile=profile)), asdict(cfg)

    def create(self, data):
        identifier = valid_id(data.get('request_id'))
        instruction = data.get('instruction','')
        if not isinstance(instruction,str) or len(instruction)>4000:
            raise ValueError('Instruction must be at most 4000 characters')
        profile = data.get('profile','deepseek')
        if profile not in PROFILE_DEFAULTS:
            raise ValueError('Unknown profile')
        mode = data.get('mode','a')
        if mode not in {'a','b','audit','document'}:
            raise ValueError('Unknown task mode')
        pause = data.get('pause_after_tools',0)
        if type(pause) is not int or not 0<=pause<=40:
            raise ValueError('Pause count must be 0–40')
        files = data.get('files',[])
        if not isinstance(files,list) or len(files)>12:
            raise ValueError('At most 12 text files')
        if mode=='document' and (not files or not instruction.strip()):
            raise ValueError('Select text files and enter a document task')
        if mode!='document' and files:
            raise ValueError('Demo inputs cannot be replaced by uploaded files')
        normalized, names, total = [], set(), 0
        for item in files:
            if not isinstance(item,dict):
                raise ValueError('Invalid text file')
            name, text = item.get('name'), item.get('text')
            if (not isinstance(name,str) or not 1<=len(name)<=100 or
                any(c in name for c in '/\\:\x00') or any(ord(c)<32 for c in name) or name.startswith('.') or
                name.endswith((' ','.')) or PureWindowsPath(name).is_reserved() or
                Path(name).suffix.lower() not in {'.md','.txt','.csv'} or
                any(x in name.lower() for x in ('config.local','secret','credential','private_key'))):
                raise ValueError('Only plainly named .md/.txt/.csv files are accepted')
            if name.casefold() in names or not isinstance(text,str):
                raise ValueError('Duplicate file name or invalid UTF-8 text')
            names.add(name.casefold())
            size = len(text.encode('utf-8'))
            total += size
            if size>128*1024 or total>256*1024:
                raise ValueError('Each file <=128 KiB, total <=256 KiB')
            normalized.append((name,text))
        fingerprint = hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        with self.lock:
            meta_path = self.storage/'registry'/(identifier+'.json')
            if meta_path.exists():
                if self.metadata(identifier)['request_hash'] != fingerprint:
                    raise ValueError('Request ID already belongs to different content')
                return identifier  # network retry is not a second paid run
            if self.active:
                raise ValueError('Only one active task; finish or cancel it first')
            # Fail missing credentials before accepting/creating a paid task.
            if not self.provider_factory:
                ModelConfig.from_environment(profile=profile).key(profile=profile)
            inputs = self.storage/'inputs'/identifier
            inputs.mkdir(exist_ok=False)
            if mode=='document':
                for name,text in normalized:
                    (inputs/name).write_text(text,encoding='utf-8')
            else:
                import shutil
                original=ROOT/'demos'/mode/'inputs'
                for source in safe_tree(original):
                    target=inputs/source.relative_to(original)
                    target.parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(source,target)
            safe_tree(inputs)
            metadata={'id':identifier,'profile':profile,'mode':mode,
                      'task_id':'document' if mode=='document' else 'release-audit' if mode=='audit' else 'inventory',
                      'instruction':instruction,'request_hash':fingerprint,
                      'title':normalized[0][0] if normalized else '演示 '+mode,
                      'input_names':sorted(p.name for p in inputs.iterdir()),'worker_error':None}
            atomic_json(meta_path,metadata)
            self._launch(identifier,pause=pause)
        return identifier

    def _launch(self, identifier, *, resume=False, pause=0, retry=False):
        if self.active:
            raise ValueError('Only one active task at a time')
        control=RunControl()
        thread=threading.Thread(target=self._worker,args=(identifier,control,resume,pause,retry),daemon=True)
        self.active[identifier]={'control':control,'thread':thread}
        thread.start()

    def _worker(self, identifier, control, resume, pause, retry):
        async def execute():
            meta=self.metadata(identifier)
            run=self.path(identifier)
            saved=load_checkpoint(run)['model_config'] if resume else None
            provider,config=self.provider(meta['profile'],saved)
            count=0
            def callback(event):
                nonlocal count
                if event['type']=='tool_result':
                    count+=1
                    if pause and count>=pause:
                        raise RunPaused()
            try:
                if resume:
                    runtime=Runtime.from_checkpoint(provider,run,model_config=config,on_event=callback,retry_pending_write=retry)
                    runtime.control=control
                else:
                    runtime=Runtime(provider,self.storage/'inputs'/identifier,run,
                        limits=Limits(),model_config=config,live=self.provider_factory is None,
                        task=get_task(meta['task_id']),instruction=meta['instruction'],control=control,
                        on_event=callback,model_retries=3,context_settings=ContextSettings())
                await runtime.run()
            finally:
                close=getattr(provider,'close',None)
                if close:
                    await close()
        try:
            asyncio.run(execute())
        except Exception:
            # Never put SDK exceptions, request bodies, or credentials on HTTP/logs.
            with self.lock:
                meta=self.metadata(identifier)
                meta['worker_error']='执行未启动或恢复被拒绝；请检查配置、源码/输入变化及原检查点。未自动换模型或重跑。'
                atomic_json(self.storage/'registry'/(identifier+'.json'),meta)
        finally:
            with self.lock:
                self.active.pop(identifier,None)

    def resume(self, identifier, *, retry=False):
        with self.lock:
            meta=self.metadata(identifier)
            cp=load_checkpoint(self.path(identifier))
            if bool(cp['live']) != (self.provider_factory is None):
                raise ValueError('Test-double runs cannot invoke a real provider')
            if cp['source_sha256']!=source_version():
                raise ValueError('Source changed; create a new task, do not migrate checkpoints')
            if cp['phase']=='stopped' and cp['state']!='INTERRUPTED':
                raise ValueError('Terminal task cannot be resumed; create a new task')
            if self.active:
                raise ValueError('A task is already active')
            meta['worker_error']=None
            atomic_json(self.storage/'registry'/(identifier+'.json'),meta)
            self._launch(identifier,resume=True,retry=retry)

    def cancel(self, identifier):
        with self.lock:
            self.metadata(identifier)
            active=self.active.get(identifier)
            if not active:
                raise ValueError('Task is not active; cancellation did not run')
            active['control'].cancel()
        return {'accepted':True,'note':'取消已请求；以后台终态为准，已完成产物保留'}

    def supplement(self, identifier, text):
        with self.lock:
            self.metadata(identifier)
            view=self.view(identifier)
            if not view['active'] and view['state'] not in {'PAUSED','INTERRUPTED','WAITING_USER'}:
                raise ValueError('This task cannot accept a supplement; start a new task')
            cp=load_checkpoint(self.path(identifier))
            if cp['phase']=='final_received':
                raise ValueError('Final response already received; start a new task')
            queued=queue_instruction(self.path(identifier),text)
            return {'instruction_id':queued,'status':'QUEUED',
                    'note':'已排队；在下一次模型请求前生效，不追改已执行动作。若本轮已结束则不会生效。'}

    def view(self, identifier):
        with self.lock:
            meta=self.metadata(identifier)
            run=self.path(identifier)
            cp=read_json(run/'checkpoint.json') if (run/'checkpoint.json').is_file() else {}
            summary=read_json(run/'summary.json') if (run/'summary.json').is_file() else {}
            active=identifier in self.active
            state='RUNNING' if active else summary.get('state',cp.get('state','NOT_STARTED'))
            if not active and state=='RUNNING':
                state='INTERRUPTED'
            if meta.get('worker_error'):
                state='ERROR'
            can_resume=(not active and bool(cp) and (cp.get('phase')!='stopped' or cp.get('state')=='INTERRUPTED')
                        and cp.get('source_sha256')==source_version())
            artifacts=[]
            output=run/'artifacts'
            if output.is_dir():
                for path in sorted(output.iterdir()):
                    check_no_links(path)
                    if path.is_file() and path.suffix in {'.md','.json','.txt'} and path.stat().st_size<=262144:
                        artifacts.append(path.name)
            pending=[]
            for path in sorted((run/'control').glob('user-*.json')):
                item=read_json(path)
                pending.append({'id':item['id'],'text':item['text'],
                                'applied':item['id'] in cp.get('applied_instructions',[])})
            return {**{k:meta[k] for k in ('id','title','mode','profile','instruction','input_names','worker_error')},
                    'active':active,'state':state,'can_resume':can_resume,
                    'model_calls':cp.get('calls',0),'tool_calls':cp.get('tool_calls',0),
                    'resume_count':cp.get('resume_count',0),'limits':cp.get('limits',asdict(Limits())),
                    'checkpoint_phase':cp.get('phase'),'summary':summary if not active else None,
                    'artifacts':artifacts,'supplements':pending,
                    'version_matches':not cp or cp.get('source_sha256')==source_version()}

    def list_runs(self):
        with self.lock:
            paths=sorted((self.storage/'registry').glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:50]
            return [self.view(p.stem) for p in paths]

    def events(self, identifier, after):
        self.metadata(identifier)
        path=self.path(identifier)/'events.jsonl'
        if not path.is_file():
            return []
        check_no_links(path)
        if path.stat().st_size>16*1024*1024:
            raise ValueError('Event log is too large')
        result=[]
        # Only consume newline-terminated records: a read can race a UTF-8 append.
        lines=path.read_bytes().split(b'\n')[:-1]
        for line in lines:
            try:
                event=json.loads(line.decode('utf-8'))
            except (ValueError,UnicodeError):
                raise ValueError('Corrupt complete audit record; no cursor advanced') from None
            if event['seq']>after:
                result.append(event)
            if len(result)>=100:
                break
        return result

    def artifact(self, identifier, name):
        self.metadata(identifier)
        if not name or Path(name).name!=name or any(c in name for c in '/\\:'):
            raise ValueError('Invalid artifact name')
        path=self.path(identifier)/'artifacts'/name
        check_no_links(path)
        if path.suffix not in {'.md','.txt','.json'} or not path.is_file() or path.stat().st_size>262144:
            raise ValueError('Artifact unavailable')
        return path.read_text(encoding='utf-8')

    def close(self):
        with self.lock:
            workers=list(self.active.values())
            for item in workers:
                item['control'].cancel()
        for item in workers:
            item['thread'].join(timeout=3)


class WorkbenchServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self, port=8765, manager=None):
        self.manager=manager or RunManager()
        self.session=secrets.token_urlsafe(32)
        super().__init__(('127.0.0.1',port),WorkbenchHandler)
        self.origin=f'http://127.0.0.1:{self.server_port}'
        self.cookie_name=f'ah_session_{self.server_port}'


class WorkbenchHandler(BaseHTTPRequestHandler):
    server_version='AgentHarnessLocal/1'
    def log_message(self,*args):
        pass  # no request contents, query strings, or credentials in logs

    def reply(self, status, data, content_type='application/json; charset=utf-8', *, cookie=False):
        body=json.dumps(data,ensure_ascii=False).encode('utf-8') if content_type.startswith('application/json') else data.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if cookie:
            self.send_header('Set-Cookie',f'{self.server.cookie_name}={self.server.session}; HttpOnly; SameSite=Strict; Path=/')
        self.end_headers()
        self.wfile.write(body)

    def guard(self, api=False, mutation=False):
        if self.headers.get('Host')!=urlsplit(self.server.origin).netloc:
            raise PermissionError('Invalid loopback Host')
        if self.headers.get('Sec-Fetch-Site')=='cross-site':
            raise PermissionError('Cross-site request denied')
        if self.headers.get('Origin') not in (None,self.server.origin):
            raise PermissionError('Cross-origin request denied')
        if mutation and self.headers.get('Origin')!=self.server.origin:
            raise PermissionError('Mutation requires same-origin browser request')
        if api:
            cookies=SimpleCookie()
            try:
                cookies.load(self.headers.get('Cookie',''))
                value=cookies[self.server.cookie_name].value
            except (KeyError,ValueError):
                raise PermissionError('Open the local workbench first') from None
            if not secrets.compare_digest(value,self.server.session) or self.headers.get('X-Harness-UI')!='1':
                raise PermissionError('Invalid workbench session')

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

    def dispatch(self, mutation):
        try:
            parsed=urlsplit(self.path)
            path=parsed.path
            api=path.startswith('/api/')
            self.guard(api,mutation)
            if not api and not mutation:
                mapping={'/':('index.html','text/html; charset=utf-8'),
                         '/app.js':('app.js','text/javascript; charset=utf-8'),
                         '/style.css':('style.css','text/css; charset=utf-8')}
                if path not in mapping:
                    return self.reply(404,{'error':'Not found'})
                name,mime=mapping[path]
                return self.reply(200,(ASSETS/name).read_text(encoding='utf-8'),mime,cookie=path=='/')
            manager=self.server.manager
            if mutation:
                if self.headers.get('Content-Type','').split(';')[0]!='application/json' or self.headers.get('Transfer-Encoding'):
                    raise ValueError('Only bounded JSON bodies are accepted')
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=MAX_BODY:
                    raise ValueError('Request body must be 1–700000 bytes')
                self.connection.settimeout(5)
                data=json.loads(self.rfile.read(length).decode('utf-8'))
                if not isinstance(data,dict):
                    raise ValueError('JSON object required')
            if path=='/api/config' and not mutation:
                return self.reply(200,{'profiles':manager.profiles(),'active_limit':1,
                    'note':'模型资料会发送到所选供应商；网页不接收/显示 API Key。只上传愿意发送的无敏感文本。'})
            if path=='/api/runs':
                if mutation:
                    identifier=manager.create(data)
                    return self.reply(202,{'id':identifier})
                return self.reply(200,{'runs':manager.list_runs()})
            parts=path.strip('/').split('/')
            if len(parts)<3 or parts[:2]!=['api','runs']:
                return self.reply(404,{'error':'Not found'})
            identifier=valid_id(parts[2])
            if len(parts)==3 and not mutation:
                return self.reply(200,manager.view(identifier))
            if len(parts)==4:
                action=parts[3]
                query=parse_qs(parsed.query)
                if action=='events' and not mutation:
                    after=int(query.get('after',['0'])[0])
                    if after<0:
                        raise ValueError('Invalid cursor')
                    events=manager.events(identifier,after)
                    return self.reply(200,{'events':events,'cursor':events[-1]['seq'] if events else after})
                if action=='artifact' and not mutation:
                    return self.reply(200,{'name':query.get('name',[''])[0],
                        'text':manager.artifact(identifier,query.get('name',[''])[0])})
                if action=='cancel' and mutation:
                    return self.reply(202,manager.cancel(identifier))
                if action=='resume' and mutation:
                    retry=data.get('retry_pending_write',False)
                    if type(retry) is not bool:
                        raise ValueError('Explicit boolean retry authorization required')
                    manager.resume(identifier,retry=retry)
                    return self.reply(202,{'accepted':True})
                if action=='instruction' and mutation:
                    return self.reply(202,manager.supplement(identifier,data.get('text')))
            self.reply(404,{'error':'Not found'})
        except PermissionError:
            self.reply(403,{'error':'访问被拒绝：仅允许本地同源会话。请从终端地址重新打开页面。'})
        except FileNotFoundError:
            self.reply(404,{'error':'任务或文件不存在'})
        except (ValueError,ToolFailure) as exc:
            self.reply(400,{'error':str(exc)})
        except (BrokenPipeError,ConnectionResetError):
            pass  # closing/refreshing the page never cancels the worker
        except Exception:
            self.reply(500,{'error':'本地服务错误；未自动重试付费任务，未输出私密异常内容。'})


def serve(port=8765):
    if type(port) is not int or not 0<=port<=65535:
        raise ValueError('Invalid loopback port')
    server=WorkbenchServer(port)
    print(f'AgentHarness 本地工作台：{server.origin}',flush=True)
    print('仅本机访问；关闭网页不取消任务。关闭此服务前请先取消任务。Docker 不运行。',flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.manager.close()
        server.server_close()
    return 0

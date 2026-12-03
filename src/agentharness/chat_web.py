"""Single-user FastAPI transport. No execution loop or credentials in the browser."""
import asyncio
from contextlib import asynccontextmanager
import json
import re
from pathlib import Path
import secrets
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from .sessions import ChatManager
from .tools import ToolFailure
from .workbench_inputs import MESSAGE_HTTP_BYTES

ROOT=Path(__file__).resolve().parents[2]
ASSETS=Path(__file__).with_name('web_assets')/'chat'
VUE_ASSETS=ROOT/'frontend'/'workbench'/'dist'


def create_app(manager=None,port=8765,*,workbench_config=None,vue_assets=None):
    manager=manager or ChatManager(ROOT/'runs/chat')
    from .chat_models import ModelCatalog
    manager.model_catalog=ModelCatalog(manager.storage)
    if workbench_config is not None:
        from .model_workbench import Workbench
        manager.workbench=Workbench(manager,workbench_config)
    wb=getattr(manager,'workbench',None)
    vue=Path(vue_assets) if vue_assets is not None else VUE_ASSETS
    token=secrets.token_urlsafe(32)
    hosts={f'127.0.0.1:{port}',f'localhost:{port}'}
    @asynccontextmanager
    async def lifespan(app):
        await manager.start()
        try:yield
        finally:
            if wb:await wb.close()
            await manager.close()
    app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    app.state.manager=manager
    @app.middleware('http')
    async def boundary(request,call_next):
        host=request.headers.get('host','')
        origin=request.headers.get('origin')
        if request.headers.get('sec-fetch-site')=='cross-site' or host not in hosts or (origin and origin!=f'http://{host}'):
            return JSONResponse({'error':'Only this loopback origin is allowed'},403)
        if request.url.path.startswith(('/api/','/preview-frame/')):
            if not secrets.compare_digest(request.cookies.get('ah_chat',''),token):
                return JSONResponse({'error':'请刷新本机页面建立会话'},403)
            if request.method not in {'GET','HEAD'}:
                if request.headers.get('x-agentharness')!='local' or request.headers.get('content-type','').split(';')[0]!='application/json':
                    return JSONResponse({'error':'Explicit local JSON request required'},403)
                try:length=int(request.headers.get('content-length','-1'))
                except ValueError:length=-1
                chat_message=bool(wb and wb.sidecar and request.method=='POST'
                    and re.fullmatch(r'/api/sessions/[a-f0-9]{32}/messages',request.url.path))
                cap=MESSAGE_HTTP_BYTES if chat_message else 64000 if request.url.path=='/api/preferences' else 16000
                if not 0<=length<=cap:return JSONResponse({'error':'Request must have a bounded content length'},413)
        response=await call_next(request)
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'})
        if not request.url.path.startswith('/preview-frame/'):
            response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; frame-src http://"+host+"/preview-frame/"
        if request.url.path in {'/','/workbench/'}:
            response.set_cookie('ah_chat',token,httponly=True,samesite='strict')
        return response
    @app.exception_handler(ValueError)
    async def value_error(request,exc):return JSONResponse({'error':str(exc)[:240]},400)
    @app.exception_handler(ToolFailure)
    async def tool_error(request,exc):return JSONResponse({'error':exc.message},400)
    async def body(request):
        try:
            value=await request.json()
            if not isinstance(value,dict):raise ValueError()
            return value
        except (ValueError,UnicodeError):raise ValueError('Expected a JSON object') from None
    @app.get('/api/preferences')
    async def preferences():return manager.preferences.read()
    @app.post('/api/preferences')
    async def save_preferences(request:Request):
        data=await body(request)
        if set(data)!={'data','revision'}:raise ValueError('需要 data 和 revision')
        projects=data.get('data',{}).get('projects',{}) if isinstance(data.get('data'),dict) else {}
        if isinstance(projects,dict):
            for workspace_id in projects:
                manager.store.one('SELECT id FROM workspaces WHERE id=?',(workspace_id,))
        result=manager.preferences.save(data['data'],data['revision'])
        manager.changed()
        return result
    @app.get('/api/index')
    async def index():
        result=manager.index()
        try:result['profiles'].extend(manager.model_catalog.profiles())
        except ValueError as exc:result['model_catalog_error']=str(exc)
        if wb:result['workbench']=wb.index()
        return result
    @app.post('/api/chat-models/discover')
    async def discover_models(request:Request):
        data=await body(request)
        if set(data)!={'base_url','api_key'}:raise ValueError('需要 API 地址与 API Key')
        return await manager.model_catalog.discover(data['base_url'],data['api_key'])
    @app.post('/api/chat-models/add')
    async def add_models(request:Request):
        data=await body(request)
        if set(data)!={'discovery_id','models'}:raise ValueError('需要本次获取的列表与所选模型')
        result=manager.model_catalog.add(data['discovery_id'],data['models'])
        if result['added']:manager.changed()
        return result
    @app.post('/api/search/check')
    async def search_check(request:Request):
        data=await body(request)
        if data:raise ValueError('Search check accepts an empty object; no private query is sent')
        if getattr(app.state,'search_check_busy',False):raise ValueError('搜索自检正在进行，请等待')
        from .search import SearchService
        service=SearchService()
        app.state.search_check_busy=True
        try:
            result=await service.search('Python official documentation',3)
            return {'status':'PASS' if result['results'] else 'EMPTY','search':service.public(),
                    'retrieved_at':result['retrieved_at'],'results':result['results'],
                    'scope':'一次真实搜索连通性检查，不代表调研质量或未来可用性；未调用模型'}
        finally:app.state.search_check_busy=False
    @app.post('/api/workspaces')
    async def workspace(request:Request):
        data=await body(request)
        return manager.bind_workspace(data.get('path'))
    @app.post('/api/sessions')
    async def session(request:Request):
        data=await body(request)
        return manager.create_session(data.get('workspace_id'),data.get('profile'),data.get('mode','general'))
    @app.get('/api/sessions/{key}')
    async def detail(key:str):
        value=manager.detail(key)
        return wb.project(value) if wb else value
    @app.post('/api/sessions/{key}/fork')
    async def fork(key:str,request:Request):
        data=await body(request)
        return manager.fork(key,data.get('turn_id'),data.get('request_id'))
    @app.get('/api/sessions/{key}/inherited/{turn}/source')
    async def inherited_source(key:str,turn:str,record:str):
        from .forks import seed
        data=seed(manager,key)
        if not data or record not in data.get('records',{}).get(turn,{}):raise ValueError('没有此继承读取记录')
        return data['records'][turn][record]
    @app.get('/api/sessions/{key}/inherited/{turn}/artifact')
    async def inherited_artifact(key:str,turn:str,path:str,start:int=1,download:bool=False):
        from .forks import artifact
        from urllib.parse import quote
        if not 1<=start<=100000:raise ValueError('Invalid page start')
        raw=artifact(manager,key,turn,path)
        if download:
            return Response(raw,media_type='application/octet-stream',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(Path(path).name,safe='')})
        if Path(path).suffix.lower() in {'.pdf','.docx','.xlsx','.png','.jpg','.jpeg','.webp'}:
            return {'path':path,'preview_kind':'binary_metadata','lines':[{'line':1,'text':f'继承二进制产物 · {len(raw)} 字节，请下载查看'}],'total_lines':1,'next_line':None}
        try:lines=raw.decode('utf-8-sig').splitlines()
        except UnicodeError:raise ValueError('历史产物不是 UTF-8 文本') from None
        return {'path':path,'lines':[{'line':i+1,'text':line} for i,line in enumerate(lines) if start-1<=i<start+79],
                'total_lines':len(lines),'next_line':start+80 if len(lines)>=start+80 else None}
    @app.post('/api/sessions/{key}/settings')
    async def settings(key:str,request:Request):
        return manager.update_session(key,await body(request))
    @app.get('/api/turns/{key}/source')
    async def source(key:str,record:str):
        if not 1<=len(record)<=200:raise ValueError('Invalid read receipt')
        return manager.read_receipt(key,record)
    @app.get('/api/turns/{key}/download')
    async def download(key:str,path:str):
        from urllib.parse import quote
        raw=manager.download_artifact(key,path)
        return Response(raw,media_type='application/octet-stream',headers={
            'Content-Disposition':"attachment; filename*=UTF-8''"+quote(Path(path).name,safe='')})
    @app.post('/api/sessions/{key}/messages')
    async def message(key:str,request:Request):
        data=await body(request)
        from .task_options import message_arguments
        feature=data.pop('orchestration',None)
        if feature is not None:
            if not wb:raise ValueError('Workbench orchestration is not enabled for this instance')
            turn=manager.submit(key,**message_arguments(data),workbench_options=feature)
            return {name:turn[name] for name in ('id','session_id','state','created')}
        return manager.submit(key,**message_arguments(data))
    @app.post('/api/turns/{key}/workbench-actions')
    async def workbench_action(key:str,request:Request):
        if not wb:raise ValueError('Workbench orchestration is not enabled for this instance')
        return await wb.action(key,await body(request))
    @app.get('/api/turns/{key}/workbench-artifact')
    async def workbench_evidence(key:str,path:str,start:int=1):
        if not wb:raise ValueError('Workbench orchestration is not enabled for this instance')
        return wb.evidence(key,path,start)
    def project_memory():
        if manager.project_memory is None:raise ValueError('项目经验记忆实验尚未启用')
        return manager.project_memory
    @app.get('/api/project-memory')
    async def project_memory_index(workspace_id:str):return {'entries':project_memory().list(workspace_id)}
    @app.get('/api/project-memory/{key}')
    async def project_memory_source(key:str):return project_memory().get(key)
    @app.post('/api/project-memory/{key}')
    async def project_memory_update(key:str,request:Request):
        result=project_memory().update(key,await body(request));manager.changed();return result
    @app.post('/api/turns/{key}/project-memory/capture')
    async def project_memory_retry(key:str):
        result=project_memory().capture(key)
        if result is None:raise ValueError('该轮未选择项目经验记忆，不能补扫旧聊天')
        error=manager.path(key)/'project-memory-error.json'
        if error.exists():error.unlink()
        manager.changed();return result
    def knowledge():
        if manager.knowledge is None:raise ValueError('语义知识未启用')
        return manager.knowledge
    @app.get('/api/skills')
    async def skills_index():
        if manager.skills is None:raise ValueError('技能层未启用')
        value=manager.skills.freeze()
        return {'entries':[{k:e[k] for k in ('id','description','version','path')} for e in value['entries']]}
    @app.get('/api/knowledge')
    async def knowledge_index(workspace_id:str):return {'entries':knowledge().list(workspace_id)}
    @app.post('/api/knowledge/proposals')
    async def knowledge_propose(request:Request):
        data=await body(request)
        if set(data)!={'workspace_id','proposal'}:raise ValueError('需要 workspace_id/proposal')
        result=knowledge().propose(data['workspace_id'],data['proposal']);manager.changed();return result
    @app.post('/api/knowledge/distill')
    async def knowledge_distill(request:Request):
        data=await body(request)
        if set(data)!={'memory_id'}:raise ValueError('需要 memory_id')
        result=knowledge().distill(data['memory_id']);manager.changed();return result
    @app.post('/api/knowledge/{key}')
    async def knowledge_update(key:str,request:Request):
        result=knowledge().update(key,await body(request));manager.changed();return result
    @app.get('/api/memory')
    async def memory_index():return {'entries':manager.memory.list()}
    @app.post('/api/memory')
    async def memory_save(request:Request):
        result=manager.memory.save(await body(request));manager.changed();return result
    @app.post('/api/memory/{key}/delete')
    async def memory_delete(key:str,request:Request):
        data=await body(request)
        if set(data)!={'revision'}:raise ValueError('需要记忆 revision')
        result=manager.memory.delete(key,data['revision']);manager.changed();return result
    @app.get('/api/sessions/{key}/git')
    async def git_index(key:str):return {'commits':manager.git_history.list(key)}
    @app.get('/api/sessions/{key}/git/preview')
    async def git_preview(key:str,commit:str):return manager.git_history.preview(key,commit)
    @app.post('/api/sessions/{key}/git/restore')
    async def git_restore(key:str,request:Request):
        data=await body(request)
        if set(data)!={'commit','expected_current'}:raise ValueError('需要 commit 与 expected_current')
        return manager.git_history.restore(key,data['commit'],data['expected_current'])
    @app.get('/api/task-events')
    async def task_events(after:int=0,limit:int=50,session_id:str|None=None,latest:bool=False):
        return manager.task_events(after,limit,session_id,latest)
    @app.get('/api/turns/{key}/work-version')
    async def work_version_preview(key:str,version:str):
        from .verification import restore_preview
        return restore_preview(manager,key,version)[2]
    @app.post('/api/turns/{key}/work-version')
    async def work_version_restore(key:str,request:Request):
        from .verification import restore_version
        data=await body(request)
        if set(data)!={'version','expected_current'}:raise ValueError('需要版本和预览时当前 work 的哈希')
        return restore_version(manager,key,data['version'],data['expected_current'])
    @app.post('/api/turns/{key}/cancel')
    async def cancel(key:str):return manager.cancel(key)
    @app.post('/api/turns/{key}/supplements')
    async def supplement(key:str,request:Request):
        data=await body(request)
        return manager.supplement(key,data.get('text'),data.get('request_id'))
    @app.post('/api/turns/{key}/resume')
    async def resume(key:str):return manager.resume(key)
    @app.post('/api/turns/{key}/replace-execution')
    async def replace_execution(key:str,request:Request):
        data=await body(request)
        if set(data)!={'request_id'}:raise ValueError('只接受环境替换请求，不接受权限、路径或镜像参数')
        return await manager.replace_execution(key,data['request_id'])
    @app.post('/api/turns/{key}/extend-budget')
    async def extend_budget(key:str,request:Request):
        data=await body(request)
        if set(data)!={'request_id'}:raise ValueError('只接受显式追加请求，不接受自定义权限或预算参数')
        return manager.extend_budget(key,data['request_id'])
    @app.get('/api/sessions/{key}/file')
    async def preview(key:str,path:str,start:int=1):
        if not 1<=start<=100000:raise ValueError('Invalid page start')
        return manager.preview(key,path,start)
    @app.get('/api/turns/{key}/artifact')
    async def artifact(key:str,path:str,start:int=1):
        if not 1<=start<=100000:raise ValueError('Invalid page start')
        return manager.artifact(key,path,start)
    @app.get('/api/sessions/{key}/events')
    async def events(key:str,request:Request):
        manager.session(key)
        async def stream():
            # Every reconnect starts with a current snapshot. GET never starts/resumes a run.
            revision=-1;heartbeat=0;last_health=None;last_metric=None
            while not await request.is_disconnected():
                health=wb.channels_view() if wb and heartbeat%5==0 else last_health
                if revision!=manager.revision or health!=last_health:
                    if revision==manager.revision:manager.changed()
                    revision=manager.revision;last_health=health
                    snapshot=manager.detail(key)
                    if wb:snapshot=wb.project(snapshot)
                    yield f'id: {revision}\nevent: snapshot\ndata: '+json.dumps(snapshot,ensure_ascii=False)+'\n\n'
                if wb and heartbeat%5==0:
                    sample=wb.metric(key)
                    if sample is None and last_metric is not None:
                        sample={**last_metric,'output_tps':None,'source':'unavailable'}
                    if sample is not None and sample!=last_metric:
                        yield 'event: workbench.metrics\ndata: '+json.dumps(sample,ensure_ascii=False)+'\n\n'
                    last_metric=sample
                heartbeat+=1
                if heartbeat%50==0:yield ': keepalive\n\n'
                await asyncio.sleep(.2)
        return StreamingResponse(stream(),media_type='text/event-stream',headers={'X-Accel-Buffering':'no'})
    @app.get('/workbench/')
    async def vue_home():
        if not (vue/'index.html').is_file():
            return JSONResponse({'error':'Vue workbench not built; npm --prefix frontend/workbench run build'},503)
        return FileResponse(vue/'index.html')
    if (vue/'assets').is_dir():
        app.mount('/workbench/assets',StaticFiles(directory=vue/'assets'),name='vue-assets')
    @app.get('/')
    async def home():
        if not (ASSETS/'index.html').is_file():return JSONResponse({'error':'Frontend not built; run npm run build in frontend'},503)
        return FileResponse(ASSETS/'index.html')
    if (ASSETS/'assets').is_dir():app.mount('/assets',StaticFiles(directory=ASSETS/'assets'),name='assets')
    from .projects import register_routes
    register_routes(app,manager)
    from .workcopy import register_routes as workcopy_routes
    workcopy_routes(app,manager)
    from .agent_control import register_routes as control_routes
    control_routes(app,manager)
    from .task_web import register_routes as task_routes
    task_routes(app,manager)
    from .learning import register_routes as learning_routes
    learning_routes(app,manager)
    return app


def serve(port=8765,execution_image=None,max_concurrent_tasks=2,learning_resources_enabled=False,storage=None,workbench_config=None):
    if type(port) is not int or not 1024<=port<=65535:raise ValueError('Port must be 1024–65535')
    if workbench_config and (storage is None or Path(storage).resolve()==(ROOT/'runs/chat').resolve()):
        raise ValueError('Workbench orchestration requires a non-default instance storage directory')
    import uvicorn
    manager=ChatManager(Path(storage) if storage is not None else ROOT/'runs/chat',execution_image=execution_image,max_concurrent_tasks=max_concurrent_tasks,learning_resources_enabled=learning_resources_enabled)
    print(f'AgentHarness 聊天工作台 http://127.0.0.1:{port}  ·  仅本机；执行仅在显式选择镜像且真实自检通过后开放',flush=True)
    config=None
    if workbench_config:
        from .model_workbench import load
        config=load(workbench_config)
    uvicorn.run(create_app(manager,port=port,workbench_config=config),host='127.0.0.1',port=port,access_log=False)
    return 0

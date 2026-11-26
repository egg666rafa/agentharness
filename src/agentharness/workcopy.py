"""Explicit operator-owned text import into an empty, session-scoped work copy.

Preview tokens freeze the selected source; no model instruction can import files.
Baselines/receipts live outside work and are never mounted into containers.
Publish is recoverable by explicit retry, never by replaying uncertain writes.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path
from .agenttools import valid_segments
from .persistence import atomic_json, read_atomic_json
from .tools import ToolFailure, check_no_links, _linked, MAX_FILE_BYTES
from .workspace import WorkspaceTools, WORKSPACE_TEXT_SUFFIXES, WORK_TEXT_SUFFIXES
from .tasks import get_task

MAX_COPY_FILES = 200
MAX_COPY_BYTES = 8 * 1024 * 1024
MAX_ENTRIES = 5000
MAX_DIFF_CHARS = 64000

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def token(data):
    return digest(json.dumps({k:v for k,v in data.items() if k!='preview_sha256'},sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8'))

def tools_for(manager, session):
    if not session['workspace_path']:
        raise ValueError('Bind an explicit workspace before importing a work copy')
    return WorkspaceTools(manager.storage/'inputs',manager.storage/'preview',get_task('chat').policy,session['workspace_path'])

def scan(root, tools, *, source=False, keep_bytes=False):
    check_no_links(root)
    files=[];raws={};skipped=entries=total=0
    def visit(folder,depth=0):
        nonlocal skipped,entries,total
        if depth>12:raise ValueError('Work-copy depth limit exceeded')
        children=[]
        with os.scandir(folder) as iterator:
            for entry in iterator:
                entries+=1
                if entries>MAX_ENTRIES:raise ValueError('Work-copy traversal limit exceeded; select a smaller directory')
                children.append(Path(entry.path))
        for path in sorted(children):
            rel=path.relative_to(root).as_posix()
            hidden_rel=path.relative_to(tools.root).as_posix() if source else rel
            if tools.hidden(hidden_rel):skipped+=1;continue
            valid_segments('work/'+rel,'work/')
            if _linked(path):
                if source:skipped+=1;continue
                raise ValueError('Work-copy contains a link; change inspection is blocked')
            check_no_links(path)
            if path.is_dir():visit(path,depth+1);continue
            allowed=WORKSPACE_TEXT_SUFFIXES if source else WORK_TEXT_SUFFIXES
            if not path.is_file() or path.suffix.lower() not in allowed:skipped+=1;continue
            if path.stat().st_size>MAX_FILE_BYTES:raise ValueError('Work-copy per-file limit exceeded')
            raw=path.read_bytes()
            if len(raw)>MAX_FILE_BYTES:raise ValueError('Work-copy per-file limit exceeded')
            try:raw.decode('utf-8-sig')
            except UnicodeError:raise ValueError('Work-copy text must be UTF-8; no partial import') from None
            if b'\x00' in raw:raise ValueError('Work-copy source is not text')
            total+=len(raw)
            if total>MAX_COPY_BYTES or len(files)>=MAX_COPY_FILES:raise ValueError('Work-copy size/file limit exceeded; select a smaller directory')
            files.append({'path':rel,'bytes':len(raw),'sha256':digest(raw)})
            if keep_bytes:raws[rel]=raw
    if root.exists():visit(root)
    return {'files':sorted(files,key=lambda r:r['path']),'bytes':total,'skipped':skipped},raws

def source_snapshot(manager,session,source_path,keep_bytes=False):
    if not isinstance(source_path,str) or not source_path or len(source_path)>500:raise ValueError('Use a bounded workspace-relative directory or .')
    tools=tools_for(manager,session)
    if source_path!='.':valid_segments('work/'+source_path,'work/')
    source=tools.root if source_path=='.' else tools.resolve('workspace/'+source_path)
    if not source.is_dir():raise ValueError('Select an existing source directory')
    data,raws=scan(source,tools,source=True,keep_bytes=keep_bytes)
    if not data['files']:raise ValueError('No supported text files to import')
    data.update(source_path=source_path,workspace_id=session['workspace_id'],workspace_path=session['workspace_path'])
    data['preview_sha256']=token(data)
    return data,raws

def preview(manager,key,source_path='.'):
    session=manager.session(key)
    return source_snapshot(manager,session,source_path)[0]

def record_dir(manager,key):
    manager.session(key)
    root=manager.storage/'workcopies'/key
    check_no_links(root)
    return root

def receipt(manager,key):
    path=record_dir(manager,key)/'manifest.json'
    if not path.exists():return None
    data=read_atomic_json(path)
    if not isinstance(data,dict) or not isinstance(data.get('baseline'),dict):raise ValueError('Invalid work-copy receipt')
    baseline=data['baseline']
    if (data.get('state') not in {'prepared','committed'} or data.get('session_id')!=key or baseline.get('preview_sha256')!=token(baseline)):
        raise ValueError('Work-copy receipt changed; no import or replay started')
    return data

def require_idle(manager,key):
    session=manager.session(key)
    if session.get('archived'):raise ValueError('Unarchive the session before importing')
    busy=manager.store.rows("SELECT id FROM turns WHERE session_id=? AND state IN ('QUEUED','RUNNING','WAITING_USER','PAUSED','INTERRUPTED')",(key,))
    if busy or any(p['state'] in {'starting','running','stopping','unknown_after_restart','cleanup_failed'} for p in (manager.processes.list(key) if manager.processes else [])):
        raise ValueError('Session must be idle with no queued/recoverable turns or active processes')
    return session

def matches(root,tools,baseline):
    current,_=scan(root,tools)
    return current['files']==baseline['files'] and current['skipped']==0

def publish(manager,key,data):
    root=record_dir(manager,key);work=manager.storage/'work'/key;stage=root/'staged-work'
    check_no_links(work);check_no_links(stage)
    baseline=data['baseline'];tools=tools_for(manager,manager.session(key))
    if work.exists() and any(work.iterdir()):
        if not matches(work,tools,baseline):raise ValueError('Import outcome uncertain: work changed; no files overwritten or replayed')
    else:
        if not stage.is_dir() or not matches(stage,tools,baseline):raise ValueError('Import outcome uncertain: staged copy unavailable; no replay')
        work.parent.mkdir(parents=True,exist_ok=True)
        if work.exists():work.rmdir()  # Only the explicitly checked empty session work directory.
        try:os.replace(stage,work)
        except OSError:raise ValueError('Import is pending publication; retry the same preview explicitly') from None
    data={**data,'state':'committed'}
    try:atomic_json(root/'manifest.json',data)
    except OSError:raise ValueError('Import is pending confirmation; retry the same preview explicitly') from None
    manager.changed()
    return {'state':'committed','baseline_sha256':baseline['preview_sha256'],'source_path':baseline['source_path'],'files':len(baseline['files']),'bytes':baseline['bytes']}

def commit(manager,key,source_path,preview_sha256):
    session=require_idle(manager,key)
    if not isinstance(preview_sha256,str) or len(preview_sha256)!=64:raise ValueError('Preview the source before importing')
    existing=receipt(manager,key)
    if existing:
        baseline=existing['baseline']
        if baseline['preview_sha256']!=preview_sha256 or baseline['source_path']!=source_path:raise ValueError('Session already has another import; create a new session instead of overwriting')
        if existing['state']=='committed':return {'state':'committed','baseline_sha256':preview_sha256,'source_path':source_path,'files':len(baseline['files']),'bytes':baseline['bytes']}
        return publish(manager,key,existing)
    baseline,raws=source_snapshot(manager,session,source_path,keep_bytes=True)
    if baseline['preview_sha256']!=preview_sha256:raise ValueError('Source changed after preview; preview again')
    work=manager.storage/'work'/key;check_no_links(work)
    if work.exists() and any(work.iterdir()):raise ValueError('Import requires an empty work copy; existing work is never overwritten')
    root=record_dir(manager,key)
    if root.exists():raise ValueError('Incomplete import staging exists; inspect it before retrying, no overwrite')
    root.mkdir(parents=True)
    # All bytes are validated before any copying. Ordinary preparation failures
    # remove only this operation's explicitly tracked files/empty directories.
    written=[];created=[]
    try:
        for area in ('base','staged-work'):
            for rel,raw in raws.items():
                p=root/area/rel;missing=[];parent=p.parent
                while not parent.exists():missing.append(parent);parent=parent.parent
                p.parent.mkdir(parents=True,exist_ok=True);created.extend(reversed(missing))
                written.append(p)
                with p.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        data={'format':1,'session_id':key,'state':'prepared','baseline':baseline}
        atomic_json(root/'manifest.json',data)
    except OSError:
        for p in reversed(written):
            if p.exists():p.unlink()
        for p in reversed(created):
            if p.exists():p.rmdir()
        root.rmdir()
        raise ValueError('Import preparation failed; no work copy published') from None
    return publish(manager,key,data)

def status(manager,key):
    session=manager.session(key);data=receipt(manager,key)
    backend=manager.execution.public() if manager.execution else {'backend':'docker-work','validated':False,'blocked_reason':manager.execution_error or 'Not explicitly enabled'}
    if not data:return {'state':'not_imported','changes':[],'execution':backend}
    baseline=data['baseline'];result={'state':data['state'],'baseline_sha256':baseline['preview_sha256'],'source_path':baseline['source_path'],'files':len(baseline['files']),'bytes':baseline['bytes'],'changes':[],'execution':backend}
    if data['state']!='committed':return result
    tools=tools_for(manager,session);work=manager.storage/'work'/key
    current,raws=scan(work,tools,keep_bytes=True)
    before={r['path']:r for r in baseline['files']};after={r['path']:r for r in current['files']};budget=MAX_DIFF_CHARS
    for rel in sorted(before.keys()|after.keys()):
        a,b=before.get(rel),after.get(rel)
        if a==b:continue
        old=b''
        if a:
            valid_segments('work/'+rel,'work/')
            p=record_dir(manager,key)/'base'/rel;check_no_links(p)
            if not p.is_file() or p.stat().st_size>MAX_FILE_BYTES:raise ValueError('Work-copy baseline unavailable')
            old=p.read_bytes()
            if digest(old)!=a['sha256']:raise ValueError('Work-copy baseline changed; diff blocked')
        new=raws.get(rel,b'')
        diff=''.join(difflib.unified_diff(old.decode('utf-8-sig').splitlines(keepends=True),new.decode('utf-8-sig').splitlines(keepends=True),fromfile='base/'+rel,tofile='work/'+rel))
        size=min(8000,max(0,budget));shown=diff[:size];budget-=len(shown)
        result['changes'].append({'path':rel,'action':'created' if a is None else 'deleted' if b is None else 'modified','before_sha256':a['sha256'] if a else None,'sha256':b['sha256'] if b else None,'diff':shown,'truncated':len(diff)>len(shown)})
    result['skipped']=current['skipped']
    result['changes_status']='OBSERVED_NOT_TESTED'
    return result

def guidance(manager,key):
    data=receipt(manager,key)
    if not data:return ''
    baseline=data['baseline']
    if data['state']!='committed':raise ValueError('Work-copy import pending; confirm explicit import retry before starting a turn')
    return ('\nThe operator explicitly imported a read-only source snapshot into work/. '
            'Modify ONLY work/, never workspace/. Baseline SHA256: '+baseline['preview_sha256']+
            '. Imported files: '+str(len(baseline['files']))+'. Import/diff is NOT verification; '
            'use real run_command exit codes when available, and report tests as NOT_RUN otherwise.\n')

def register_routes(app,manager):
    from fastapi import Request
    @app.get('/api/sessions/{key}/work-copy')
    async def work_status(key:str):return status(manager,key)
    @app.get('/api/sessions/{key}/work-copy/download')
    async def work_download(key:str):
        import io,zipfile
        from fastapi.responses import Response
        session=require_idle(manager,key)
        data=receipt(manager,key)
        if not data or data['state']!='committed':raise ValueError('Import a work copy before exporting')
        current,raws=scan(manager.storage/'work'/key,tools_for(manager,session),keep_bytes=True)
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
            for rel,raw in sorted(raws.items()):archive.writestr('work/'+rel,raw)
        return Response(stream.getvalue(),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="work-copy.zip"','X-Work-Copy-SHA256':token(current)})
    @app.post('/api/sessions/{key}/work-copy/preview')
    async def work_preview(key:str,request:Request):
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'source_path'}:raise ValueError('Expected source_path')
        return preview(manager,key,body['source_path'])
    @app.post('/api/sessions/{key}/work-copy/import')
    async def work_import(key:str,request:Request):
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'source_path','preview_sha256'}:raise ValueError('Expected source_path and preview_sha256')
        return commit(manager,key,body['source_path'],body['preview_sha256'])
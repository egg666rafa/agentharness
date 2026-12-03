"""Bounded Git objects + linked worktrees in private turn storage, never the source gitdir."""
from pathlib import Path
import difflib
import json
import os
import re
import shutil
import subprocess

from .agenttools import apply_patch, valid_segments
from .file_delivery_gate import FileDeliveryGate, canonical
from .persistence import atomic_json
from .tools import ToolFailure, check_no_links
from .workspace import EXCLUDED, WORKSPACE_TEXT_SUFFIXES, WorkspaceTools
from .tasks import get_task

PEEK_BYTES = 16_000
PATH = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_][A-Za-z0-9_.-]*)*\.[A-Za-z0-9]{1,8}')
MAX_OBJECT_BYTES = 64 * 1024 * 1024


def safe_path(value):
    if (not isinstance(value,str) or len(value)>180 or not PATH.fullmatch(value)
            or any(p.lower() in EXCLUDED or re.search(r'(?:secret|credential|token|api.?key|config\.local|^\.env)',p,re.I)
                   for p in value.split('/')) or Path(value).suffix.lower() not in WORKSPACE_TEXT_SUFFIXES):
        raise ValueError('模型节点仅接受明确、有界的非私密文本文件路径')
    valid_segments('work/'+value,'work/')
    return value


def _git(folder, *args):
    exe = shutil.which('git')
    if not exe:
        raise ValueError('git_missing')
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0',
               GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='file', GIT_NO_REPLACE_OBJECTS='1')
    cmd=[exe,'-c','core.autocrlf=false','-c','core.symlinks=false','-c','core.hooksPath='+os.devnull,
         '-c','maintenance.auto=false','-c','submodule.recurse=false','-C',str(folder),*args]
    try:
        run=subprocess.run(cmd,env=env,capture_output=True,timeout=10,check=True)
    except (OSError,subprocess.SubprocessError):
        raise ValueError('git_operation_failed') from None
    return run.stdout


def baseline(source):
    path=check_no_links(Path(source)).resolve()
    if not (path/'.git').is_dir():
        raise ValueError('节点试用暂只支持有独立 .git 目录的工作区')
    check_no_links(path/'.git')
    value=_git(path,'rev-parse','--verify','HEAD^{commit}').decode('ascii').strip()
    if not re.fullmatch('[0-9a-f]{40}',value):
        raise ValueError('节点试用暂只支持 SHA-1 Git 仓库')
    return value


def mirror(root, source, commit):
    # Refuse large or linked trees before fetch/checkout. Do not copy dirty files,
    # submodules, ignored files, local config, hooks, or credential files from disk.
    rows=_git(source,'ls-tree','-rlz',commit).split(b'\0')[:-1]
    total=0
    if len(rows)>4000:
        raise ValueError('git_tree_too_large')
    for item in rows:
        meta,filename=item.split(b'\t',1)
        mode,kind,_,size=meta.split()
        if mode not in {b'100644',b'100755'} or kind!=b'blob' or b'\\' in filename:
            raise ValueError('git_tree_has_unsupported_entry')
        total+=int(size)
    if total>MAX_OBJECT_BYTES:
        raise ValueError('git_tree_too_large')
    repo=check_no_links(root/'mirror.git')
    if repo.is_dir():
        if _git(repo,'rev-parse','--verify','refs/heads/frozen').decode().strip()!=commit:
            raise ValueError('frozen_baseline_changed')
        return repo
    repo.mkdir()
    _git(repo,'init','--bare','--template=')
    _git(repo,'fetch','--no-tags','--no-recurse-submodules','--depth=1','--',str(source),commit)
    _git(repo,'update-ref','refs/heads/frozen',commit)
    return repo


def create(repo, root, branch, commit):
    target=check_no_links(root/'worktree')
    _git(repo,'worktree','add','-b',branch,str(target),commit)
    return target


def read_files(tree,paths):
    result={}
    for path in paths:
        dest=check_no_links(tree/safe_path(path))
        if not dest.exists():
            result[path]=None
        else:
            if not dest.is_file() or dest.stat().st_size > PEEK_BYTES:
                raise ValueError('node_input_limit')
            result[path]=dest.read_bytes().decode('utf-8')
    if len(json.dumps(result,ensure_ascii=False)) > PEEK_BYTES:
        raise ValueError('node_input_limit')
    return result


def artifact(root,name,contents):
    path=check_no_links(root/name)
    path.parent.mkdir(parents=True,exist_ok=True)
    if isinstance(contents,str):
        # Reference .txt so the existing paged artifact endpoint can render it.
        with path.open('x', encoding='utf-8', newline='') as stream:
            stream.write(contents)
    else:
        atomic_json(path,contents)
    return name


def scope_check(tree, allowed):
    rows=_git(tree,'status','--porcelain=v1','-z','--untracked-files=all','--no-renames').split(b'\0')[:-1]
    paths=[]
    for row in rows:
        code,path=row[:2],row[3:].decode('utf-8')
        if code not in {b' M',b'??'} or path not in allowed:
            raise ValueError('unauthorized_state_diff')
        paths.append(path)
    if set(paths)!=set(allowed):
        raise ValueError('actual_changes_differ_from_plan')
    return sorted(paths)


async def candidate(manager, tree, node_root, outputs, prefix, baseline, planned, before, patch, preset, on_stage, control, *, expected_after=None):
    write={p:before[p] for p in planned}
    outputs=check_no_links(outputs);outputs.mkdir(exist_ok=True)
    tools=WorkspaceTools(manager.storage/'inputs',outputs, get_task('chat').policy,control=control,work_root=tree)
    plan_ref=artifact(outputs,prefix+'/plan.json',{'planned':planned,'baseline':baseline})
    state={'planned':planned,'actual':[],'status':'pending','plan_ref':plan_ref}
    on_stage(state)
    gate=None
    try:
        if preset:
            shadow=node_root/'gate-work';shadow.mkdir()
            for p,v in write.items():
                if v is not None:
                    dest=shadow/p;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(v.encode('utf-8'))
            locked=WorkspaceTools(manager.storage/'inputs',outputs,get_task('chat').policy,control=control,work_root=shadow)
            gate=FileDeliveryGate(locked,node_root/'verify',entry=planned[0],
                permitted=[('work/'+planned[0],'created' if write[planned[0]] is None else 'modified')],cases=preset['cases'])
            # Gate's baseline is host-measured. Provider cannot manufacture scope or checks.
            import hashlib
            gate.approve_plan(canonical({'baseline_sha256':gate.baseline_sha256,'changes':[
                {'path':'work/'+p,'action':'created' if v is None else 'modified',
                 'before_sha256':None if v is None else hashlib.sha256(v.encode('utf-8')).hexdigest()}
                for p,v in write.items()],'check_ids':list(gate.check_ids)}))
        def authorize(rows):
            if sorted(r['path'] for r in rows)!=sorted('work/'+p for p in planned):
                raise ToolFailure('patch_out_of_scope','Patch does not match the frozen write set')
        # This is the first possible write; callers mark it durably before entry.
        if gate:gate.apply_patch(patch)
        if read_files(tree,planned)!=write:raise ValueError('candidate_changed_before_apply')
        apply_patch(tools,patch,authorize=authorize)
        import asyncio
        actual=await asyncio.to_thread(scope_check,tree,planned)
        after=read_files(tree,actual)
        if expected_after is not None and after!=expected_after:raise ValueError('candidate_and_private_stage_differ')
        diff=''.join(''.join(difflib.unified_diff((before[p] or '').splitlines(keepends=True),
            (after[p] or '').splitlines(keepends=True),fromfile='a/'+p if before[p] is not None else '/dev/null',tofile='b/'+p)) for p in actual)
        state.update(actual=actual,diff_ref=artifact(outputs,prefix+'/diff.txt',diff))
        on_stage(state)
        if gate:
            if read_files(shadow,planned)!=after:raise ValueError('candidate_and_checks_differ')
            if not manager.execution or not manager.execution.ready:raise ValueError('execution_unavailable')
            executor=manager.execution.fork()
            try:result=await gate.verify(executor)
            finally:
                if not executor.ready:manager.execution.ready=False
            if read_files(tree,planned)!=after or await asyncio.to_thread(scope_check,tree,planned)!=actual:
                raise ValueError('candidate_changed_after_checks')
            state['status']={'PASS':'passed','FAIL':'failed','VIOLATION':'blocked'}.get(result['status'],'blocked')
            state['receipt_ref']=artifact(outputs,prefix+'/check.json',result)
            if state['status']!='passed':state['reason_code']=result.get('reason','delivery_rejected')
        else:
            state['status']='not_checked'
    except (ToolFailure,ValueError,OSError) as exc:
        state.update(status='blocked',reason_code=exc.code if isinstance(exc,ToolFailure) else 'candidate_scope_or_io')
        state['receipt_ref']=artifact(outputs,prefix+'/check.json',{'status':'VIOLATION','reason':state['reason_code']})
    on_stage(state)
    return state
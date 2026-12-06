"""Read-only Dulwich object/index access. No Repo config stacks, hooks, filters or Git subprocesses."""
import base64
import difflib
from pathlib import Path
import re
from dulwich.index import Index
from dulwich.object_store import DiskObjectStore
from dulwich.objects import Blob, Tree, Commit
from capability_worker import reject


def head_id(git):
    value=(git/'HEAD').read_bytes().strip()
    if value.startswith(b'ref: '):
        ref=value[5:]
        if not re.fullmatch(rb'refs/[A-Za-z0-9_./-]+',ref) or b'..' in ref or any(not p for p in ref.split(b'/')):
            reject('path_denied','Invalid symbolic HEAD')
        path=git/ref.decode('ascii')
        if path.is_file():
            value=path.read_bytes().strip()
        elif (git/'packed-refs').is_file():
            value=next((l.split(b' ',1)[0] for l in (git/'packed-refs').read_bytes().splitlines()
                        if l.endswith(b' '+ref)),b'')
        else:
            return None
    if not value:
        return None
    if not re.fullmatch(rb'[a-fA-F0-9]{40}',value):
        reject('feature_unavailable','Only SHA-1 repositories with ordinary local refs are supported')
    return value.lower()


def tree_entries(store, sha, prefix=b'', depth=0):
    if depth>12:
        reject('input_limit','Git tree nesting limit reached')
    tree=store[sha]
    if not isinstance(tree,Tree):
        reject('invalid_document','Git tree object expected')
    for item in tree.iteritems():
        path=prefix+item.path
        if item.mode & 0o170000 == 0o040000:
            yield from tree_entries(store,item.sha,path+b'/',depth+1)
        else:
            yield path, item.sha


def git_action(request):
    git=Path(request['git_dir'])
    # Parent validated ordinary local .git, all metadata paths and absent alternates.
    store=DiskObjectStore(git/'objects',alternates=[],loose_object_size_limit=2*1024*1024,
                          packed_git_limit=64*1024*1024,delta_base_cache_limit=8*1024*1024)
    try:
        head=head_id(git)
        if request['operation']=='git_log':
            from dulwich.walk import Walker
            if head is None:
                return {'commits':[],'next_offset':None,'unborn':True}
            offset,limit=request.get('offset',0),request.get('limit',10)
            commits=[]
            for i,entry in enumerate(Walker(store,include=[head],max_entries=offset+limit+1)):
                if i<offset:continue
                c=entry.commit
                commits.append({'sha':c.id.decode('ascii'),'parents':[p.decode('ascii') for p in c.parents],
                                'time':c.commit_time,'message':c.message.decode('utf-8',errors='replace')[:1200]})
            more=len(commits)>limit
            return {'commits':commits[:limit],'next_offset':offset+limit if more else None,'head':head.decode()}
        index=Index(git/'index')
        if len(index)>20000:
            reject('input_limit','Git index entry limit exceeded')
        if any(not hasattr(entry,'sha') for _,entry in index.items()):
            reject('feature_unavailable','Unmerged/conflicted Git index is not supported; no deletion was inferred')
        indexed={p:entry.sha for p,entry in index.items()}
        tree={}
        if head is not None:
            for path,sha in tree_entries(store,store[head].tree):
                if len(tree)>=20000:reject('input_limit','Git tracked path limit exceeded')
                tree[path]=sha
        if request['operation']=='git_status':
            from dulwich.ignore import IgnoreFilterManager,IgnoreFilter
            root=str(git.parent)
            local_filters=[]
            exclude=git/'info/exclude'
            if exclude.is_file():local_filters.append(IgnoreFilter(exclude.read_bytes().splitlines()))
            ignores=IgnoreFilterManager(root,local_filters,ignorecase=False)
            working=request['working']; items=[]
            for path in sorted(set(tree)|set(indexed)|{p.encode('utf-8') for p in working}):
                label=path.decode('utf-8',errors='replace')
                before,staged=tree.get(path),indexed.get(path)
                if path not in indexed and label in working and ignores.is_ignored(label):continue
                current=working.get(label)
                staged_state=('added' if before is None else 'deleted' if staged is None else 'modified') if before!=staged else None
                unstaged=('deleted' if current is None else 'modified') if staged is not None and (current is None or current['git_sha']!=staged.decode('ascii')) else None
                if staged_state or unstaged or (path not in indexed and current is not None):
                    items.append({'path':label,'staged':staged_state,'unstaged':unstaged,
                                  'untracked':path not in indexed and current is not None,
                                  'index_sha':staged.decode('ascii') if staged else None})
            return {'changes':items,'head':head.decode() if head else None,
                    'scope':'raw file/blob comparison; local .gitignore/info-exclude supported; modes, hooks, filters, global excludes and autocrlf are not inspected'}
        path=request['file_path'].encode('utf-8')
        def content(sha):
            if sha is None:return b''
            obj=store[sha]
            if not isinstance(obj,Blob):reject('feature_unavailable','Diff supports ordinary file blobs only')
            if len(obj.data)>262144:reject('input_limit','Git blob exceeds 256 KiB diff limit')
            return obj.data
        if request.get('staged',False):
            old,new=content(tree.get(path)),content(indexed.get(path))
        else:
            old=content(indexed.get(path))
            new=base64.b64decode(request.get('raw','')) if request.get('exists',False) else b''
        if b'\x00' in old or b'\x00' in new:
            reject('feature_unavailable','Binary diff is not supported')
        try: a,b=old.decode('utf-8-sig'),new.decode('utf-8-sig')
        except UnicodeError:reject('feature_unavailable','Diff requires UTF-8 text')
        lines=difflib.unified_diff(a.splitlines(True),b.splitlines(True),fromfile='a/'+request['file_path'],tofile='b/'+request['file_path'])
        result='';truncated=False
        for line in lines:
            if len(result)+len(line)>12000:
                truncated=True;break
            result+=line
        return {'path':request['file_path'],'diff':{'unified':result,'truncated':truncated},'staged':request.get('staged',False)}
    finally:
        store.close()

"""Host-owned local Git history for bounded text work copies, never source repos.

Direct object writes: no hooks/config/filter execution, shell, remote, checkout or
history rewrite. Restore reuses the existing staged/CAS/displaced-work protocol.
"""
import json
import re
import time
import uuid
from pathlib import Path
from dulwich.repo import Repo
from dulwich.objects import Blob,Commit
from dulwich.index import commit_tree
from .persistence import RunLease,read_atomic_json,atomic_json
from .tools import check_no_links,ToolFailure
from .verification import WorkVersions,tree,digest

class GitHistory:
    def __init__(self,manager):
        self.manager=manager;self.store=manager.store
        with self.store.lock,self.store.db:
            self.store.db.execute('''CREATE TABLE IF NOT EXISTS work_git_commits(
              id TEXT PRIMARY KEY,session_id TEXT NOT NULL,turn_id TEXT NOT NULL,phase TEXT NOT NULL,
              version TEXT NOT NULL,created INTEGER NOT NULL,UNIQUE(session_id,turn_id,phase))''')
        self.root=check_no_links(manager.storage/'git-history');self.root.mkdir(exist_ok=True)
    def folder(self,session_id,*,create=True):
        from .sessions import identifier
        path=check_no_links(self.root/identifier(session_id))
        if create:path.mkdir(exist_ok=True)
        return path
    def tools(self,session):
        from .workspace import WorkspaceTools
        from .tasks import get_task
        return WorkspaceTools(self.manager.storage/'inputs',self.manager.storage/'preview',get_task('chat').policy,
                              session['workspace_path'],work_root=self.manager.work_root(session['id']))
    def versions(self,session_id):return WorkVersions(self.folder(session_id))
    def repo(self,session_id):
        path=check_no_links(self.folder(session_id)/'repository.git')
        # Refuse linked metadata, including links introduced after a previous run.
        if path.exists():
            import os
            for root,dirs,files in os.walk(path):
                for name in dirs+files:check_no_links(Path(root)/name)
            return Repo(str(path))
        return Repo.init_bare(str(path),mkdir=True)
    def capture(self,session_id,turn_id,phase):
        session=self.manager.session(session_id)
        with self.store.lock:
            old=self.store.rows('SELECT * FROM work_git_commits WHERE session_id=? AND turn_id=? AND phase=?',(session_id,turn_id,phase))
            if old:return old[0]
            tools=self.tools(session);manifest,raws=tree(tools);version=self.versions(session_id).save(manifest,raws)
            repo=self.repo(session_id)
            try:
                entries=[]
                for rel,raw in raws.items():
                    blob=Blob.from_string(raw);repo.object_store.add_object(blob);entries.append((rel.encode(),blob.id,0o100644))
                tree_id=commit_tree(repo.object_store,entries)
                commit=Commit();commit.tree=tree_id
                previous=repo.refs.read_ref(b'refs/heads/main')
                commit.parents=[previous] if previous else []
                commit.author=commit.committer=b'AgentHarness <local@agentharness.invalid>'
                commit.author_time=commit.commit_time=int(time.time());commit.author_timezone=commit.commit_timezone=0
                commit.message=json.dumps({'session':session_id,'turn':turn_id,'phase':phase,'work_version':version},sort_keys=True).encode()
                repo.object_store.add_object(commit)
                if previous:
                    if not repo.refs.set_if_equals(b'refs/heads/main',previous,commit.id):raise ValueError('Git head changed; retry after inspection')
                elif not repo.refs.add_if_new(b'refs/heads/main',commit.id):raise ValueError('Git head changed')
                repo.refs.set_symbolic_ref(b'HEAD',b'refs/heads/main')
                record=(commit.id.decode(),session_id,turn_id,phase,version,commit.commit_time)
                with self.store.db:self.store.db.execute('INSERT INTO work_git_commits VALUES(?,?,?,?,?,?)',record)
                return self.store.one('SELECT * FROM work_git_commits WHERE id=?',(record[0],))
            finally:repo.close()
    def list(self,session_id):
        self.manager.session(session_id)
        return self.store.rows('SELECT * FROM work_git_commits WHERE session_id=? ORDER BY rowid DESC LIMIT 100',(session_id,))
    def preview(self,session_id,commit_id):
        from .workcopy import require_idle
        if not isinstance(commit_id,str) or not re.fullmatch('[0-9a-f]{40}',commit_id):raise ValueError('Invalid Git commit')
        session=require_idle(self.manager,session_id)
        row=self.store.one('SELECT * FROM work_git_commits WHERE session_id=? AND id=?',(session_id,commit_id))
        versions=self.versions(session_id);target,raws=versions.read(row['version'])
        # Verify Git objects independently match the CAS snapshot before restore.
        repo=self.repo(session_id)
        try:
            from dulwich.objects import Tree,Blob,Commit
            value=repo.object_store[commit_id.encode()]
            if not isinstance(value,Commit):raise ValueError('Invalid commit object')
            seen={}
            def visit(sha,prefix='',depth=0):
                if depth>12 or len(seen)>200:raise ValueError('Git tree bounds exceeded')
                value=repo.object_store[sha]
                if not isinstance(value,Tree):raise ValueError('Invalid Git tree')
                for entry in value.iteritems():
                    rel=prefix+entry.path.decode('utf8')
                    if entry.mode==0o040000:visit(entry.sha,rel+'/',depth+1)
                    elif entry.mode==0o100644:
                        blob=repo.object_store[entry.sha]
                        if not isinstance(blob,Blob) or rel not in raws or blob.data!=raws[rel]:raise ValueError('Git/CAS content mismatch')
                        seen[rel]=digest(blob.data)
                    else:raise ValueError('Unsupported Git entry')
            visit(value.tree)
            if seen!=target:raise ValueError('Git/CAS tree mismatch')
        finally:repo.close()
        current,current_raws=tree(self.tools(session));identity=versions.save(current,current_raws)
        journal=versions.root/'restore-journal.json'
        if journal.exists() and read_atomic_json(journal).get('state')!='completed':raise ValueError('上次恢复未完成，请先检查恢复日志；现有目录全部保留')
        import difflib
        changes=[]
        for path in sorted(set(target)|set(current)):
            if current.get(path)==target.get(path):continue
            patch=''.join(difflib.unified_diff(current_raws.get(path,b'').decode('utf-8-sig').splitlines(True),
                        raws.get(path,b'').decode('utf-8-sig').splitlines(True),fromfile='current/'+path,tofile='restore/'+path))
            changes.append({'path':path,'action':'add' if path not in current else 'delete' if path not in target else 'modify','diff':patch[:4000]})
        return {'commit':commit_id,'version':row['version'],'expected_current':identity,'changes':changes,
                'scope':'仅会话 work；包含新增和删除的文本文件，原工作区及历史产物不变；回退前内容保留'}
    def restore(self,session_id,commit_id,expected_current):
        from .verification import publish_restore
        with self.store.lock:
            # Same mutex as submit prevents queued tasks racing the directory swap.
            preview=self.preview(session_id,commit_id)
            if preview['expected_current']!=expected_current:raise ValueError('预览后 work 已改变，请重新预览')
            folder=self.folder(session_id)
            with RunLease(folder):
                tag=uuid.uuid4().hex
                self.capture(session_id,tag,'before_restore')
                result=publish_restore(self.manager,self.versions(session_id),self.tools(self.manager.session(session_id)),preview,expected_current)
                # The completed restore journal is already authoritative, even if
                # publishing an optional post-restore Git record subsequently fails.
                try:
                    record=self.capture(session_id,tag,'restored')
                except (ValueError,ToolFailure,OSError) as exc:
                    self.manager.changed()
                    return {**result,'git_commit_saved':False,'warning':'文件已恢复且原副本保留，但恢复后 Git 记录未保存：'+str(exc)[:240]}
                self.manager.changed()
                return {**result,'commit':record['id'],'git_commit_saved':True}
    def guidance(self,session_id):
        path=check_no_links(self.folder(session_id,create=False)/'verification'/'restore-journal.json')
        if not path.exists():return ''
        journal=read_atomic_json(path)
        if journal.get('state')!='completed':raise ValueError('上次 Git 恢复未完成；保留所有目录，请先检查恢复日志，不能在不确定的 work 上开始新任务')
        if not journal.get('restored'):return ''
        notice={k:journal[k] for k in ('commit','version','expected_current') if k in journal}
        return '\n[工作区已由用户执行 Git 恢复]\n'+json.dumps(notice,ensure_ascii=False)+'\n历史工具结果/观察/测试不代表恢复后的现场。请重新读取相关文件再修改或验证；不重放未知副作用。\n'


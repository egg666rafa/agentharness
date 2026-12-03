"""Private per-node tools; a model cannot widen the frozen grants."""
import difflib
from pathlib import Path
from tempfile import TemporaryDirectory

from . import workbench_git as git
from .agenttools import apply_patch
from .tasks import get_task
from .tools import ToolFailure,check_no_links
from .workspace import WorkspaceTools

TEST_COMMAND='python -X utf8 -m unittest discover -s tests'
MAX_FILE=16_000


class NodeTools:
    def __init__(self,manager,folder,before,writes,control,*,checks=False,research=None,remote=None):
        self.manager,self.folder,self.before,self.control=manager,folder,before,control
        self.writes=set(writes);self.checks=checks
        self.research=research;self.remote={}
        if remote and remote.get('files'):
            import hashlib
            imported=folder/'private-import';imported.mkdir()
            for name,content in remote['files'].items():
                # Digest filenames avoid case, Windows device names and directory aliasing.
                disk=imported/(hashlib.sha256(name.encode('utf-8')).hexdigest()+'.txt')
                disk.write_bytes(content.encode('utf-8'))
                self.remote[name]=disk
        self.stage=folder/'private-work';self.stage.mkdir()
        for path,content in before.items():
            if content is not None:self._put(path,content)
        self.workspace=WorkspaceTools(manager.storage/'inputs',folder,get_task('chat').policy,work_root=self.stage,control=control)

    def specs(self):
        items={}
        if self.before:
            items.update(read_file={'path':'string'},search_code={'query':'string'})
        if self.writes:
            items.update(write_file={'path':'string','content':'string'},apply_patch={'patch':'string'})
        if self.checks and self.manager.execution and self.manager.execution.ready:
            items['run_checks']={}
        if self.research is not None:items['research_excerpt']={}
        if self.remote:items.update(repo_search={'query':'string'},repo_read={'path':'string'})
        return [{'type':'function','function':{'name':name,'description':{
            'read_file':'Read a granted workspace-relative file in this private stage.',
            'search_code':'Search only granted files, literal text.',
            'write_file':'Replace an explicitly write-authorized UTF-8 text file in this private stage.',
            'apply_patch':'Apply an exact unified diff to explicitly granted work/ paths only.',
            'run_checks':'Run fixed Python unittest discovery over explicitly granted local files only, in a disposable offline container.',
            'research_excerpt':'Read the public excerpt fetched by the authorized /research request.',
            'repo_search':'Search the separately imported, read-only pinned GitHub snapshot.',
            'repo_read':'Read a file from the pinned public snapshot (cannot execute or modify it).',
        }[name],'parameters':{'type':'object','properties':{p:{'type':t} for p,t in schema.items()},
                              'required':list(schema),'additionalProperties':False}}} for name,schema in items.items()]

    def _put(self,path,content):
        dest=check_no_links(self.stage/git.safe_path(path));dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(content.encode('utf-8'))

    def _read(self,path):
        if path not in self.before:raise ValueError('read_scope_denied')
        return git.read_files(self.stage,[path])[path]

    @staticmethod
    def _search(files,query):
        if not 1<=len(query)<=120:raise ValueError('invalid_query')
        matches=[]
        for path,content in files.items():
            for i,line in enumerate((content or '').splitlines(),1):
                if query.casefold() in line.casefold():matches.append({'path':path,'line':i,'text':line[:240]})
                if len(matches)==12:return {'matches':matches}
        return {'matches':matches}

    async def _test(self):
        # Never mount the candidate/worktree or run a model-generated command.
        # Test files remain the original frozen bytes, even if an explicit write grant exists elsewhere.
        if not any(name.startswith('tests/') and name.endswith('.py') and self.before[name] is not None for name in self.before):
            raise ValueError('no_granted_test_files')
        with TemporaryDirectory(dir=self.folder,prefix='check-') as folder:
            root=Path(folder)
            for name,original in self.before.items():
                content=original if name.startswith('tests/') else self._read(name)
                if content is not None:
                    dest=root/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(content.encode('utf-8'))
            launcher=self.manager.execution.fork()
            result=await launcher.run(TEST_COMMAND,root,18)
        return {'exit_code':result['exit_code'],'output':result['output'][:1800],'truncated':result['truncated'] or len(result['output'])>1800}

    async def call(self,name,args):
        self.control.raise_if_requested()
        permitted={s['function']['name']:s['function']['parameters']['required'] for s in self.specs()}
        if name not in permitted or not isinstance(args,dict) or set(args)!=set(permitted[name]) or not all(isinstance(v,str) for v in args.values()):
            return {'error':'tool_or_arguments_denied'}
        try:
            if name=='read_file':return {'text':(self._read(args['path']) or '')[:3500]}
            if name=='search_code':return self._search({p:self._read(p) for p in self.before},args['query'])
            if name=='repo_search':return self._search({p:d.read_text(encoding='utf-8') for p,d in self.remote.items()},args['query'])
            if name=='repo_read':return {'text':self.remote[args['path']].read_text(encoding='utf-8')[:3500]} if args['path'] in self.remote else {'error':'repo_path_not_found'}
            if name=='research_excerpt':return self.research
            if name=='run_checks':return await self._test()
            if name=='write_file':
                path=args['path'];content=args['content'];old=self.before.get(path)
                if path not in self.writes or '\x00' in content or not content.strip() or len(content.encode('utf-8'))>MAX_FILE:
                    return {'error':'write_scope_or_size_denied'}
                newline='\r\n' if old and '\r\n' in old and '\n' not in old.replace('\r\n','') else '\n'
                self._put(path,newline.join(content.splitlines())+newline)
                return {'path':path,'status':'staged'}
            if name=='apply_patch':
                patch=args['patch']
                if len(patch)>16000:return {'error':'patch_size_limit'}
                def authorize(files):
                    if any(f['path'][5:] not in self.writes or f['bytes']>MAX_FILE for f in files):
                        raise ToolFailure('patch_out_of_scope','Patch exceeds frozen write scope or file limit')
                applied=apply_patch(self.workspace,patch,authorize=authorize)
                return {'applied':applied['applied']}
            return {'error':'tool_denied'}
        except ToolFailure as exc:return {'error':exc.code}
        except (KeyError,ValueError,OSError,UnicodeError):return {'error':'node_tool_input_or_io'}

    def staged_writes(self):
        return {path:self._read(path) for path in self.writes}

    def patch(self):
        out=[]
        for path in sorted(self.writes):
            before=self.before[path];after=self._read(path)
            if before==after:continue
            if not after or after.startswith('\ufeff') or (before or '').startswith('\ufeff'):
                raise ValueError('node_staged_encoding_or_empty_change')
            out.extend(difflib.unified_diff((before or '').splitlines(),after.splitlines(),
                fromfile='a/work/'+path if before is not None else '/dev/null',tofile='b/work/'+path,
                n=MAX_FILE,lineterm=''))
        patch='\n'.join(out)+'\n' if out else None
        if patch and len(patch)>16000:raise ValueError('node_staged_patch_limit')
        return patch

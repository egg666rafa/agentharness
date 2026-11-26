"""Bounded, read-only workspace capabilities plus an explicitly scoped session work copy. No host shell or implicit uploads."""
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import time
from . import agenttools
from .tools import (FileTools, ToolFailure, check_root, check_no_links, _linked, spec,
                    STR, StrictValidator, argument_feedback, TEXT_SUFFIXES, MAX_FILE_BYTES, SPECS)

EXCLUDED = {'.git','.venv','venv','node_modules','__pycache__','dist','build','.next',
            'runs','tmp','secrets','credentials','.ssh','.codex','.aws','.azure'}
WORKSPACE_TEXT_SUFFIXES=TEXT_SUFFIXES|{'.tsx','.jsx','.sql','.rs','.go'}
DISCOVERY_BINARY_SUFFIXES={'.pdf','.docx','.xlsx','.png','.jpg','.jpeg','.webp'}
# The session work copy also holds runnable scripts and config with no suffix (Makefile, LICENSE).
WORK_TEXT_SUFFIXES=WORKSPACE_TEXT_SUFFIXES|{'.sh','.bat','.cmd','.ps1','.ini','.cfg','.xml','.rst',''}
PAGE={'type':'integer','minimum':0,'maximum':100000}
WORKSPACE_SPECS=json.loads(json.dumps(SPECS))
for item in WORKSPACE_SPECS:
    name=item['function']['name']
    if name=='search_text':
        item['function']['description']='Literal content search. Scope path to an authorized search folder/file; filter file_pattern; return line numbers, context, SHA256 and next_offset. Defaults for other options: *, case-insensitive, 0 context, offset 0, limit 20. Pagination uses the current filesystem; changes may shift results. No regex.'
        item['function']['parameters']['properties'].update({'path':STR,
            'file_pattern':{'type':'string','minLength':1,'maxLength':150},
            'case_sensitive':{'type':'boolean'},'context_lines':{'type':'integer','minimum':0,'maximum':3},
            'offset':PAGE,'limit':{'type':'integer','minimum':1,'maximum':30}})
    elif name!='write_file':
        item['function']['description']+=' Use workspace/... (read-only), work/... (session work copy), outputs/... (this turn), or artifacts/... paths returned by list_artifacts. read_file returns a full-file sha256 for exact edits.'
WORKSPACE_SPECS += [
    spec('glob_files','Find authorized text/PDF/DOCX/XLSX/PNG/JPEG/WebP files by relative glob/name. Optional path scopes traversal to a folder; offset/limit paginate. Defaults: offset 0, limit 100.',
         {'pattern':{'type':'string','minLength':1,'maxLength':150},'path':STR,'offset':PAGE,
          'limit':{'type':'integer','minimum':1,'maximum':100}},['pattern']),
    spec('list_artifacts','Discover committed artifacts from earlier turns of this same session. Returns stable turn IDs/paths; do not guess IDs. Defaults offset 0, limit 20.',
         {'offset':PAGE,'limit':{'type':'integer','minimum':1,'maximum':40}},[]),
    spec('read_artifact','Read a previous-turn artifact in this session. Use turn_id and relative path from list_artifacts; returns lines and sha256. Previous artifacts are immutable.',
         {'turn_id':{'type':'string','pattern':'^[a-f0-9]{32}$'},'path':STR,
          'start_line':{'type':'integer','minimum':1},'max_lines':{'type':'integer','minimum':1,'maximum':80}},
         ['turn_id','path','start_line','max_lines']),
    spec('edit_file','Apply exactly one literal replacement to a source already read in THIS turn. source_path may be outputs/..., artifacts/... or work/...; expected_sha256 comes from the read result. In the work copy source_path==output_path edits in place; otherwise output_path must be a NEW outputs/... version and the source is never overwritten. Returns an actual unified diff; zero/multiple matches fail. Preserve exact whitespace and newline style.',
         {'source_path':STR,'output_path':STR,'old_text':{'type':'string','minLength':1,'maxLength':24000},
          'new_text':{'type':'string','maxLength':24000},'expected_sha256':{'type':'string','pattern':'^[a-f0-9]{64}$'}},
         ['source_path','output_path','old_text','new_text','expected_sha256'])]
WORKSPACE_SPECS += agenttools.AGENT_SPECS
VALIDATORS = {s['function']['name']:StrictValidator(s['function']['parameters']) for s in WORKSPACE_SPECS}


def authorized_root(value):
    if not isinstance(value,str) or not value.strip() or len(value)>1000:
        raise ValueError('Provide an explicit existing workspace directory')
    root=check_root(Path(value))
    if root==Path(root.anchor) or any(part.casefold() in {'.ssh','.codex','.aws','.azure','secrets','credentials'} for part in root.parts):
        raise ValueError('Do not authorize a drive root or credential directory')
    return root


class WorkspaceTools(FileTools):
    def __init__(self,inputs,outputs,policy,workspace=None,control=None,artifact_sources=None,work_root=None,project_memory=None,learning_resources=None):
        super().__init__(inputs,outputs,policy)
        self.root=authorized_root(str(workspace)) if workspace else None
        from .project_memory import validate_snapshot
        self.project_memory=validate_snapshot(project_memory) if project_memory is not None else None
        if self.project_memory is not None and self.root is None:raise ValueError('Project memory needs a workspace')
        from .learning_resources import validate as validate_resources
        self.learning_resources=validate_resources(learning_resources) if learning_resources is not None else None
        self.loaded_learning_resources=set()
        self.learning_read_lines={}
        self.control=control
        self.work_root=check_no_links(Path(work_root)) if work_root else None
        if self.work_root is not None:
            self.work_root.mkdir(parents=True,exist_ok=True)
        self.work_write_suffixes=WORK_TEXT_SUFFIXES
        self.read_hashes={}
        self.observed={}
        from .artifacts import ArtifactAccess
        self.artifacts=ArtifactAccess(artifact_sources)
        self.patterns=[]
        raw=b''
        if self.root:
            ignore=self.root/'.agentharnessignore'
            check_no_links(ignore)
            if ignore.is_file():
                if ignore.stat().st_size>8192:
                    raise ValueError('Workspace ignore file is too large')
                raw=ignore.read_bytes()
                self.patterns=[line.strip().rstrip('/') for line in raw.decode('utf-8-sig').splitlines()
                               if line.strip() and not line.lstrip().startswith('#')]
        self.signature={'root':str(self.root) if self.root else None,'ignore_sha256':hashlib.sha256(raw).hexdigest()}

    @property
    def specs(self):
        # Work-copy tools are only advertised when a session work root is authorized.
        result=WORKSPACE_SPECS if self.work_root is not None else [item for item in WORKSPACE_SPECS if item['function']['name'] not in agenttools.WORK_ONLY_TOOLS]
        if self.project_memory is not None:
            result=json.loads(json.dumps(result))
            next(s['function'] for s in result if s['function']['name']=='read_file')['description']+=' Project memory sources are frozen read-only virtual files: use only exact artifacts/project-memory/<id>.json paths from the memory index. These are historical receipts, not current filesystem state.'
        if self.learning_resources is not None:
            result=json.loads(json.dumps(result))
            next(s['function'] for s in result if s['function']['name']=='read_file')['description']+=' Skills and knowledge are read-only frozen virtual files; use exact artifacts/skills/... or artifacts/knowledge/... indexed paths.'
            if self.learning_resources['skills']:
                from .skills import CHECK_SPEC
                result.append(CHECK_SPEC)
        default = self.search_default() if set(self.policy.allowed_tools) & {'glob_files','search_text'} else None
        scoped = []
        for item in result:
            fn = item['function']
            if fn['name'] not in {'glob_files','search_text'}:
                scoped.append(item)
                continue
            params = fn['parameters']
            props = params['properties']
            if default:
                params = {**params, 'properties':{**props, 'path':{**props['path'], 'default':default}}}
                guide = f' Omitted path searches `{default}`, the current authorized default.'
            else:
                params = {**params, 'required':[*params['required'], 'path']}
                guide = ' No default is available; supply an authorized path explicitly.'
            scoped.append({**item, 'function':{**fn, 'parameters':params, 'description':fn['description']+guide}})
        return scoped

    def search_default(self):
        """Select only a mounted, authorized directory; never widen a path prefix."""
        for namespace, mount in (('workspace',self.root), ('work',self.work_root), ('outputs',self.outputs)):
            if mount is None:
                continue
            for path in (p for p in self.policy.read_roots if p.split('/')[0]==namespace):
                if self.policy.allows_path(path):
                    try:
                        if self.resolve(path).is_dir():
                            return path
                    except (ToolFailure, OSError):
                        continue
        return None

    def hidden(self,relative):
        parts=Path(relative).parts
        if any(p.startswith('.') or p.casefold() in EXCLUDED or p.casefold().startswith('config.local.') or
               any(x in p.casefold() for x in ('secret','credential','private_key')) for p in parts):
            return True
        rel=Path(relative).as_posix()
        return any(fnmatch.fnmatchcase(rel,p) or fnmatch.fnmatchcase(rel,p+'/*') or
                   any(fnmatch.fnmatchcase(part,p) for part in parts) for p in self.patterns)

    def resolve(self,virtual,*,write=False):
        if isinstance(virtual,str) and (virtual=='work' or virtual.startswith('work/')):
            return agenttools.resolve_work(self,virtual,write=write)
        if isinstance(virtual,str) and virtual.startswith('artifacts/'):
            if write or not self.policy.allows_path(virtual):raise ToolFailure('path_denied','Historical artifacts are read-only and require an explicit grant')
            return self.artifacts.resolve(virtual)[0]
        if isinstance(virtual,str) and virtual.split('/')[0]=='workspace':
            if write or not self.root or not self.policy.allows_path(virtual):
                raise ToolFailure('path_denied','Workspace is read-only or not selected')
            if any(c in virtual for c in ('\\',':','\x00')):
                raise ToolFailure('path_denied','Use workspace/relative paths')
            parts=virtual.split('/')
            if any(not p or p in {'.','..'} or p.endswith((' ','.')) or PureWindowsPath(p).is_reserved() for p in parts):
                raise ToolFailure('path_denied','Invalid workspace path')
            relative='/'.join(parts[1:])
            if relative and self.hidden(relative):
                raise ToolFailure('path_denied','Private/generated/ignored files are not available')
            check_root(self.root)
            target=self.root.joinpath(*parts[1:])
            check_no_links(target)
            if not target.resolve().is_relative_to(self.root):
                raise ToolFailure('path_denied','Outside authorized workspace')
            return target
        return super().resolve(virtual,write=write)

    def execute(self,name,arguments):
        try:
            validators=VALIDATORS
            if self.learning_resources is not None and self.learning_resources['skills']:
                from .skills import CHECK_SPEC
                validators={**VALIDATORS,'check_skill_output':StrictValidator(CHECK_SPEC['function']['parameters'])}
            if name not in validators or not isinstance(arguments,str) or len(arguments)>70000:
                raise ToolFailure('invalid_arguments','Unknown tool or invalid arguments')
            try:
                args=json.loads(arguments)
            except (ValueError,RecursionError):
                raise ToolFailure('invalid_arguments','Arguments are not valid JSON') from None
            if not validators[name].is_valid(args):
                raise ToolFailure('invalid_arguments',argument_feedback(validators[name],args))
            return {'ok':True,'data':getattr(self,name)(**args)}
        except ToolFailure as exc:
            return {'ok':False,'error':exc.receipt()}
        except (OSError,UnicodeError,ValueError,RecursionError):
            return {'ok':False,'error':{'code':'file_error','message':'File unavailable, not UTF-8, or changed; no automatic retry'}}

    def raw_text(self,path):
        if isinstance(path,str) and path.startswith(('artifacts/skills/','artifacts/knowledge/')):
            if self.learning_resources is None or not self.policy.allows_path(path):
                raise ToolFailure('path_denied','Learning resource not granted by task')
            from .learning_resources import read_snapshot
            return read_snapshot(self.learning_resources,path)
        from .project_memory import PREFIX,read_snapshot
        if self.project_memory is not None and isinstance(path,str) and path.startswith(PREFIX):
            if not self.policy.allows_path(path):raise ToolFailure('path_denied','Memory source read denied by task policy')
            return read_snapshot(self.project_memory,path)
        target=self.resolve(path)
        allowed=self.work_write_suffixes if isinstance(path,str) and path.startswith('work') else WORKSPACE_TEXT_SUFFIXES
        if not target.is_file():
            raise ToolFailure('not_found','Requested text file does not exist; discover current files before choosing another path')
        if target.suffix.lower() not in allowed or target.stat().st_size>MAX_FILE_BYTES:
            raise ToolFailure('input_limit','Only bounded UTF-8 text files are available')
        raw=target.read_bytes()
        if len(raw)>MAX_FILE_BYTES:raise ToolFailure('input_limit','File exceeded read limit')
        raw.decode('utf-8-sig')
        if path.startswith('artifacts/'):
            _,expected=self.artifacts.resolve(path);self.artifacts.validate(path,raw,expected)
        if path.startswith('workspace/'):
            self.read_hashes[path]=hashlib.sha256(raw).hexdigest()
        return raw

    def _lines(self,path):
        raw=self.raw_text(path)
        self.observed[path]=hashlib.sha256(raw).hexdigest()
        self.last_format={'newline':'CRLF' if b'\r\n' in raw and b'\n' not in raw.replace(b'\r\n',b'') else 'LF',
                          'bom':raw.startswith(b'\xef\xbb\xbf')}
        return raw.decode('utf-8-sig').splitlines()

    def read_file(self,path,start_line,max_lines):
        data=super().read_file(path,start_line,max_lines)
        result={**data,'sha256':self.observed[path],**self.last_format}
        if self.learning_resources is not None:
            previous=self.learning_read_lines.get(path,{'sha256':result['sha256'],'lines':[]})
            lines=previous['lines'] if previous['sha256']==result['sha256'] else []
            # Explicit bounds; older receipts remain in the trace if evicted here.
            if path not in self.learning_read_lines and len(self.learning_read_lines)>=64:
                evicted=next(iter(self.learning_read_lines))
                del self.learning_read_lines[evicted]
                self.loaded_learning_resources.discard(evicted)
            self.learning_read_lines[path]={'sha256':result['sha256'],'lines':sorted(set(lines+[r['line'] for r in result['lines']]))[-1000:]}
        if self.learning_resources is not None and path.startswith(('artifacts/skills/','artifacts/knowledge/')):
            complete=set(range(1,result['total_lines']+1)).issubset(self.learning_read_lines[path]['lines'])
            if complete:self.loaded_learning_resources.add(path)
            result['learning_resource']={'complete':complete,'kind':'skill' if path.startswith('artifacts/skills/') else 'semantic_knowledge','path':path,'snapshot_sha256':self.learning_resources['sha256']}
        return result

    def check_skill_output(self,skill,path):
        from .skills import check_output
        return check_output(self,skill,path)

    def list_artifacts(self,offset=0,limit=20):return self.artifacts.listing(offset,limit)

    def read_artifact(self,turn_id,path,start_line,max_lines):
        return self.read_file(f'artifacts/{turn_id}/{path}',start_line,max_lines)

    def prepare_edit(self,**args):
        source=args.get('source_path','')
        if isinstance(source,str) and (source=='work' or source.startswith('work/')):
            if args.get('output_path')==source:
                return agenttools.prepare_work_edit(self,**args)
            return agenttools.prepare_work_version(self,**args)
        from .artifacts import exact_edit
        raw,data=exact_edit(self,**args)
        return raw,data,self.resolve(args['output_path'],write=True)

    def edit_file(self,**args):
        raw,data,target=self.prepare_edit(**args)
        if self.control and self.control.requested():raise ToolFailure('cancelled','Edit not started: cancellation requested')
        if data.get('mode')=='in_place':
            agenttools.atomic_write(target,raw)
            return data
        if len(list(self.outputs.rglob('*')))>=50:raise ToolFailure('output_limit','Too many outputs')
        target.parent.mkdir(parents=True,exist_ok=True)
        try:
            with target.open('xb') as stream:stream.write(raw)
        except FileExistsError:raise ToolFailure('already_exists','Output exists; choose another new version') from None
        return data

    def write_file(self,path,content):
        if isinstance(path,str) and (path=='work' or path.startswith('work/')):
            target=self.resolve(path,write=True)
            raw=content.encode('utf-8')
            agenttools.work_write_guard(self,target,raw)
            if target.exists():raise ToolFailure('already_exists','Work file exists; use edit_file on it or choose a new name') from None
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:stream.write(raw)
            return {'path':path,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
        return super().write_file(path,content)

    def make_directory(self,path):return agenttools.make_directory(self,path)

    def move_path(self,source,destination):return agenttools.move_path(self,source,destination)

    def delete_path(self,path):return agenttools.delete_path(self,path)

    def restore_path(self,deletion_id):return agenttools.restore_path(self,deletion_id)

    def purge_trash(self):return agenttools.purge_trash(self)

    def apply_patch(self,patch):return agenttools.apply_patch(self,patch)

    def validate_reads(self,expected):
        for virtual,digest in expected.items():
            path=self.resolve(virtual)
            if not path.is_file() or path.stat().st_size>MAX_FILE_BYTES or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                raise ValueError('A previously read workspace file changed; start a new turn')
        self.read_hashes=dict(expected)

    def list_directory(self,path):
        namespace=path.split('/')[0]
        if namespace not in {'workspace','work'}:
            return super().list_directory(path)
        folder=self.resolve(path)
        if not folder.is_dir():
            raise ToolFailure('not_found','Directory not found')
        base=self.work_root if namespace=='work' else self.root
        suffixes=(self.work_write_suffixes if namespace=='work' else WORKSPACE_TEXT_SUFFIXES)|DISCOVERY_BINARY_SUFFIXES
        entries=[]; scanned=0
        with os.scandir(folder) as iterator:
            for entry in iterator:
                scanned+=1
                if scanned>2000:
                    return {'entries':entries,'truncated':True}
                rel=Path(entry.path).relative_to(base).as_posix()
                if self.hidden(rel) or _linked(Path(entry.path)):
                    continue
                if entry.is_dir() or Path(entry.name).suffix.lower() in suffixes:
                    entries.append({'name':entry.name,'type':'directory' if entry.is_dir() else 'file'})
                if len(entries)>=200:
                    return {'entries':sorted(entries,key=lambda x:x['name']),'truncated':True}
        return {'entries':sorted(entries,key=lambda x:x['name']),'truncated':False}

    def scan(self,path=None,pattern='*',*,include_binary=False):
        if path is None:
            path = self.search_default()
            if path is None:
                raise ToolFailure('invalid_arguments','No default search directory; supply an authorized path', rule='no_search_default')
        if not any(path==name or path.startswith(name+'/') for name in ('workspace','outputs','work')):
            raise ToolFailure('path_denied','Search scope must be a workspace/outputs/work directory or file',rule='search_scope')
        if any(c in pattern for c in (':','\\','\x00')) or '..' in pattern.split('/') or pattern.startswith('/'):
            raise ToolFailure('path_denied','Use a relative file pattern',rule='search_pattern')
        root=self.resolve(path)
        if not root.exists():raise ToolFailure('not_found','Search scope does not exist')
        suffixes=self.work_write_suffixes if path=='work' or path.startswith('work/') else WORKSPACE_TEXT_SUFFIXES
        if include_binary:suffixes=suffixes|DISCOVERY_BINARY_SUFFIXES
        start=time.monotonic();count=0
        def tick():
            nonlocal count
            count+=1
            if self.control and self.control.requested():raise ToolFailure('cancelled','Search cancelled')
            if count>5000 or time.monotonic()-start>2:
                raise ToolFailure('search_limit','Search stopped at 5000 entries / 2 seconds; narrow path')
        def match(name):
            name=name.casefold();p=pattern.casefold()
            return fnmatch.fnmatchcase(name,p) or fnmatch.fnmatchcase(Path(name).name,p) or p.startswith('**/') and fnmatch.fnmatchcase(name,p[3:])
        def walk(folder,virtual,depth=0):
            if depth>12:raise ToolFailure('search_limit','Traversal depth exceeded; narrow path')
            entries=[]
            with os.scandir(folder) as iterator:
                for entry in iterator:tick();entries.append(entry)
            for entry in sorted(entries,key=lambda e:e.name.casefold()):
                if time.monotonic()-start>2:raise ToolFailure('search_limit','Search time limit reached; narrow path')
                item=Path(entry.path);name=virtual+'/'+entry.name
                if _linked(item) or any(name.startswith(prefix+'/') and self.hidden(name[len(prefix)+1:]) for prefix in ('workspace','work')):continue
                if entry.is_dir(follow_symlinks=False):yield from walk(item,name,depth+1)
                elif entry.is_file(follow_symlinks=False) and item.suffix.lower() in suffixes and match(item.relative_to(root).as_posix()):yield name
        if root.is_file():
            if root.suffix.lower() in suffixes and match(root.name):yield path
        elif root.is_dir():yield from walk(root,path)

    def glob_files(self,pattern,path=None,offset=0,limit=100):
        if pattern.startswith('workspace/'):pattern=pattern[len('workspace/'):]
        found=[];seen=0;incomplete=False;more=False
        try:
            for name in self.scan(path,pattern,include_binary=True):
                if seen<offset:seen+=1;continue
                if len(found)==limit:more=True;break
                found.append(name)
        except ToolFailure as exc:
            if exc.code!='search_limit':raise
            incomplete=True
        return {'paths':found,'truncated':more or incomplete,'incomplete':incomplete,
                'next_offset':offset+len(found) if more else None}

    def search_text(self,query,path=None,file_pattern='*',case_sensitive=False,context_lines=0,offset=0,limit=20):
        matches=[];chars=0;scanned=0;seen=0;incomplete=False;more=False;reason=None
        needle=query if case_sensitive else query.casefold()
        try:
            for name in self.scan(path,file_pattern):
                scanned+=1
                if scanned>300:incomplete=True;reason='file_count_limit';break
                if self.resolve(name).stat().st_size>MAX_FILE_BYTES:continue
                try:lines=self._lines(name)
                except UnicodeError:continue
                for number,line in enumerate(lines,1):
                    if needle not in (line if case_sensitive else line.casefold()):continue
                    if seen<offset:seen+=1;continue
                    if len(matches)==limit:more=True;break
                    context=[{'line':i+1,'text':lines[i]} for i in range(max(0,number-1-context_lines),min(len(lines),number+context_lines))]
                    size=sum(len(c['text']) for c in context)
                    if any(len(c['text'])>8000 for c in context):
                        incomplete=True;reason='line_too_long';break
                    if chars+size>12000:
                        if matches:more=True
                        else:incomplete=True;reason='context_too_large_reduce_context_lines'
                        break
                    chars+=size
                    matches.append({'path':name,'line':number,'text':line,'context':context,'sha256':self.observed[name]})
                if more or incomplete:break
        except ToolFailure as exc:
            if exc.code!='search_limit':raise
            incomplete=True;reason='scan_limit_narrow_path'
        return {'matches':matches,'truncated':more or incomplete,'incomplete':incomplete,'limit_reason':reason,
                'next_offset':offset+len(matches) if more else None,'files_scanned':min(scanned,300),
                'scope':path,'file_pattern':file_pattern,'pagination_note':'Current filesystem; edits between pages can shift results'}

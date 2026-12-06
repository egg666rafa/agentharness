"""Thin adapters for mature network/Git/document/table components.
The Dispatcher owns capability checks, run budget, cancellation and error decisions.
"""
import asyncio
import base64
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import uuid

from .tools import ToolFailure, StrictValidator, spec, STR, check_no_links, MAX_FILE_BYTES
from . import public_web

NUMBER={'type':'integer','minimum':0,'maximum':100000}
CHARS={'type':'integer','minimum':100,'maximum':12000}
SHA={'type':'string','pattern':'^[a-f0-9]{64}$'}
SCALAR={'type':['string','number','boolean','null'],'maxLength':4000}
ROW={'type':'array','maxItems':40,'items':SCALAR}
REPO={'type':'string','enum':['workspace','work']}
CAPABILITY_SPECS=[
 spec('read_image','Read actual local PNG/JPEG/WebP pixels for the explicitly configured vision-capable model. <=256 KiB source, <=4 million pixels; first frame, EXIF oriented, metadata stripped, resized <=512px. Unsupported vision is an explicit error. At most two most recent images per model request. Never infer image contents from filename.',
      {'path':STR},['path']),
 spec('browser_navigate','Navigate project-owned, no-login Chromium to public HTTP(S) or an operator-allowlisted local developer origin. No private network, auth, cookies, downloads or public POST. Returns real snapshot with bounded untrusted text and element refs. Current-run session only.',
      {'url':{'type':'string','minLength':1,'maxLength':3000}},['url']),
 spec('browser_snapshot','Read current real browser page text and visible interactive element refs. Replaces previous refs. If session was lost, navigate explicitly; never replay prior clicks.',{},[]),
 spec('browser_click','Click exactly an element ref from the latest snapshot. Side effects are NOT replayed on failure/resume. Public mutation requests are blocked. Returns a fresh snapshot; inspect uncertain outcomes before deciding next action.',
      {'ref':{'type':'string','pattern':'^[a-f0-9]{12}-[0-9]{1,2}$'}},['ref']),
 spec('browser_fill','Fill an ordinary text input/textarea from the latest snapshot. No password/file/hidden inputs. Returns fresh snapshot. Do not send private files, keys or chat history to pages.',
      {'ref':{'type':'string','pattern':'^[a-f0-9]{12}-[0-9]{1,2}$'},'value':{'type':'string','maxLength':4000}},['ref','value']),
 spec('browser_screenshot','Create a NEW outputs/*.jpg viewport screenshot from actual browser pixels. Never overwrites. Downloadable and readable with read_image if vision is enabled.',{'path':STR},['path']),
 spec('browser_close','Close the current run browser and all its network work. Other browser sessions are never used.',{},[]),
 spec('web_fetch','Read a PUBLIC HTTP(S) HTML/text/JSON page or PDF text layer (<=256 KiB, no OCR). No login, cookies, private/local addresses or compressed downloads. Returns final URL, extracted untrusted text and truncation. offset pages current content; use expected_sha256 to detect changes.',
      {'url':{'type':'string','minLength':1,'maxLength':3000},'offset':NUMBER,'max_chars':CHARS,'expected_sha256':SHA},['url']),
 spec('web_search','Search the operator-configured public search service. Only send short public queries, NEVER private files, keys or chat history. Results include URLs and untrusted excerpts; fetch important sources before factual conclusions. On failure, explain the gap; do not invent results or repeatedly retry.',
      {'query':{'type':'string','minLength':1,'maxLength':300},'limit':{'type':'integer','minimum':1,'maximum':10}},['query']),
 spec('read_document','LOCAL FILE ONLY: path is workspace/..., work/... or inputs/..., never an HTTP URL. Use web_fetch for public PDF URLs. Extract PDF text layer or DOCX main body and tables, <=256 KiB source. No OCR/cloud services. Character pagination; returns hash, scope and extraction/truncation limits. Use expected_sha256 for stable subsequent pages.',
      {'path':STR,'offset':NUMBER,'max_chars':CHARS,'expected_sha256':SHA},['path']),
 spec('export_document','Create a NEW outputs/*.docx formal document from a title and paragraphs. Never overwrites. Returns downloadable artifact path and hash. No arbitrary template or executable content.',
      {'path':STR,'title':{'type':'string','maxLength':200},'paragraphs':{'type':'array','minItems':1,'maxItems':200,'items':{'type':'string','maxLength':4000}}},['path','paragraphs']),
 spec('read_table','Read UTF-8 CSV or XLSX <=256 KiB, <=40 columns and 5000 data rows; page rows. Optional aggregate uses Python Decimal on the FULL bounded numeric column (zero-based), never Excel cached formulas. Source formulas are NOT evaluated.',
      {'path':STR,'sheet':{'type':'string','minLength':1,'maxLength':31},'header':{'type':'boolean'},'offset':NUMBER,
       'limit':{'type':'integer','minimum':1,'maximum':100},'expected_sha256':SHA,
       'aggregate':{'type':'object','properties':{'column':{'type':'integer','minimum':0,'maximum':39},'operation':{'type':'string','enum':['sum','mean','min','max','count']}},'required':['column','operation'],'additionalProperties':False}},['path']),
 spec('write_table','Create NEW outputs/*.csv or *.xlsx from actual cell values. Strings in XLSX are literal, not formulas; unsafe CSV formula-like strings are refused. Does not calculate Excel formulas; use read_table aggregate for programmatic calculations.',
      {'path':STR,'headers':ROW,'rows':{'type':'array','maxItems':1000,'items':ROW}},['path','rows']),
 spec('git_status','Read-only ordinary local SHA-1 Git repository at authorized workspace or work root. No Git command/config stacks/hooks/filters; local ignore rules only, file modes not inspected. Reports staged/raw worktree/untracked changes and start-of-turn baseline attribution; ignored/generated/private paths are omitted. Does not implement global Git ignore or autocrlf.',
      {'repo':REPO,'offset':NUMBER,'limit':{'type':'integer','minimum':1,'maximum':50}},[]),
 spec('git_diff','Read-only UTF-8 diff for ONE relative file selected from git_status, staged index vs HEAD or raw worktree vs index. No hooks/filters/autocrlf or binary diff. Returns bounded actual unified diff.',
      {'repo':REPO,'file_path':STR,'staged':{'type':'boolean'}},['file_path']),
 spec('git_log','Read-only HEAD history of ordinary local SHA-1 repo, paginated. No remotes, hooks, credentials or Git subprocess. No automatic commit/push/reset.',
      {'repo':REPO,'offset':{'type':'integer','minimum':0,'maximum':100},'limit':{'type':'integer','minimum':1,'maximum':20}},[]),
]
VALIDATORS={s['function']['name']:StrictValidator(s['function']['parameters']) for s in CAPABILITY_SPECS}
NAMES=frozenset(VALIDATORS)
BINARY_SUFFIXES={'.pdf','.docx','.xlsx','.png','.jpg','.jpeg','.webp'}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_capability_bytes(tools, path, suffixes):
    target=tools.resolve(path)
    if not target.is_file():
        raise ToolFailure('not_found','Authorized file not found')
    if target.suffix.lower() not in suffixes:
        raise ToolFailure('unsupported_format','File suffix is not supported by this tool')
    if target.stat().st_size>MAX_FILE_BYTES:
        raise ToolFailure('input_limit','Capability input exceeds 256 KiB limit')
    with target.open('rb') as stream:
        raw=stream.read(MAX_FILE_BYTES+1)
    if len(raw)>MAX_FILE_BYTES:
        raise ToolFailure('input_limit','Capability input grew beyond 256 KiB limit')
    if path.startswith('artifacts/'):
        _,expected=tools.artifacts.resolve(path)
        tools.artifacts.validate(path,raw,expected)
    if path.startswith('workspace/'):
        tools.read_hashes[path]=digest(raw)
    tools.observed[path]=digest(raw)
    return raw


def csv_bytes(headers, rows):
    """Serialize validated, bounded cells only; never read files or evaluate formulas."""
    table = [headers, *rows] if headers is not None else rows
    for row in table:
        for cell in row:
            if isinstance(cell, str) and cell.lstrip().startswith(('=', '+', '-', '@')):
                raise ToolFailure('invalid_arguments', 'CSV formula-like strings are refused; use XLSX to preserve them as literal text')
            if isinstance(cell, float) and not math.isfinite(cell):
                raise ToolFailure('invalid_arguments', 'CSV cells must contain finite numbers')
    output = io.StringIO(newline='')
    csv.writer(output).writerows(table)
    try:
        return output.getvalue().encode('utf-8-sig')
    except UnicodeEncodeError:
        raise ToolFailure('invalid_document', 'CSV cells must contain valid UTF-8 text') from None


async def fixed_worker(request, temp_root):
    """One fixed parser executable, no inherited API keys and no model-supplied code."""
    wire=json.dumps(request,ensure_ascii=True,allow_nan=False).encode('ascii')
    if len(wire)>2*1024*1024:
        raise ToolFailure('input_limit','Parser request exceeds limit')
    temp=check_no_links(Path(temp_root)/'capabilities');temp.mkdir(exist_ok=True)
    env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC'}}
    env.update({'TEMP':str(temp),'TMP':str(temp)})
    creating=asyncio.create_task(asyncio.create_subprocess_exec(
        sys.executable,'-I',str(Path(__file__).with_name('capability_worker.py')),
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,
        env=env,cwd=str(temp),**({'creationflags':0x08000000} if os.name=='nt' else {})))
    process=None
    async def cleanup():
        if process is not None and process.returncode is None:
            try:process.kill()
            except ProcessLookupError:pass
            await asyncio.wait_for(process.wait(),5)
    try:
        process=await asyncio.shield(creating)
        output,_=await process.communicate(wire)
        if process.returncode!=0 or len(output)>1024*1024:
            raise ToolFailure('parser_failed','Parser failed or exceeded result limit')
        result=json.loads(output)
        if not result.get('ok'):
            error=result['error'];raise ToolFailure(error['code'],error['message'])
        return result['data']
    except asyncio.CancelledError:
        if process is None:
            process=await creating
        raise
    finally:
        task=asyncio.create_task(cleanup())
        try:await asyncio.shield(task)
        except asyncio.CancelledError:
            await task
            raise


class CapabilityAdapters:
    def __init__(self,tools):
        self.tools=tools
        self.state=tools.outputs.parent/'capabilities'
        self.baselines={}
        from .image_inputs import ImageStore
        self.images=ImageStore(self.state)
        self.vision_available=False
        from .search import SearchService
        self.search = SearchService()
        self.web_failures = {}
        self.browser=None
        if hasattr(tools,'hidden'):
            for name,root in [('workspace',getattr(tools,'root',None)),('work',getattr(tools,'work_root',None))]:
                if root and (root/'.git').is_dir() and tools.policy.allows_path(name):
                    # Baseline captured before any model tools, not first Git request.
                    try:
                        git=self.git_directory(name)
                        working,incomplete=self.scan_worktree(name)
                        from dulwich.index import Index
                        index=Index(git/'index')
                        stage={os.fsdecode(k):getattr(v,'sha',b'').decode('ascii') for k,v in index.items()}
                        file=check_no_links(self.state/('git-baseline-'+name+'.json'))
                        self.state.mkdir(exist_ok=True)
                        if file.exists():
                            if file.stat().st_size>262144:raise ValueError()
                            baseline=json.loads(file.read_text(encoding='utf-8'))
                        else:
                            baseline={'working':working,'index':stage,'incomplete':incomplete}
                            with file.open('x',encoding='utf-8') as stream:json.dump(baseline,stream)
                        self.baselines[name]=baseline
                    except Exception:
                        # A corrupt/unsupported baseline must not break ordinary chat.
                        # Git status explicitly marks attribution unknown in this case.
                        self.baselines[name]=None

    def parse(self,name,arguments):
        if not isinstance(arguments,str) or len(arguments)>70000:
            raise ToolFailure('invalid_arguments','Expected bounded JSON arguments')
        try:
            args=json.loads(arguments,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        except (ValueError,RecursionError):
            raise ToolFailure('invalid_arguments','Arguments must be finite JSON values') from None
        if not VALIDATORS[name].is_valid(args):
            from .tools import argument_feedback
            raise ToolFailure('invalid_arguments',argument_feedback(VALIDATORS[name],args))
        return args

    async def worker(self,name,args,raw=b''):
        request={**args,'operation':name,'raw':base64.b64encode(raw).decode('ascii')}
        return await fixed_worker(request,self.tools.outputs.parent)

    async def close(self):
        if self.browser:
            browser,self.browser=self.browser,None
            await browser.close()

    async def execute(self,name,args):
        if name in {'export_document','write_table'}:
            path=args.get('path','')
            if path and not any(c in path for c in '/\\:') and not path.startswith('.'):
                # A missing namespace is a correctable argument, not a request to access
                # another granted root. Never silently choose or rewrite its destination.
                raise ToolFailure('invalid_arguments','导出路径缺少 outputs/ 前缀；请使用 outputs/文件名.docx、outputs/文件名.csv 或 outputs/文件名.xlsx。尚未写入任何文件。')
        if name in {'read_document','read_table'} and str(args.get('path','')).startswith(('http://','https://')):
            raise ToolFailure('invalid_arguments','此工具只接受已授权的本地文件路径；公开网页/PDF URL 应使用 web_fetch。尚未读取任何文件。')
        if name=='read_image':
            if not self.vision_available:
                raise ToolFailure('vision_unavailable','当前所选模型未启用经过验证的视觉能力，图片未读取，也未发送任何像素。请告知用户当前无法识图，不要根据文件名或历史元信息猜测。可在界面选择已验证支持视觉的供应商/模型后重新发送任务，或请用户提供文字内容；不要自行切换模型或重试此图片调用。AGENTHARNESS_VISION_MODELS 仅用于管理员显式声明已验证的模型，不会赋予模型视觉能力。')
            from .image_inputs import IMAGE_SUFFIXES
            raw=read_capability_bytes(self.tools,args['path'],IMAGE_SUFFIXES)
            data=await self.worker('read_image',{},raw)
            normalized=base64.b64decode(data.pop('raw'),validate=True)
            ref=self.images.save(normalized)
            return {**data,'path':args['path'],'sha256':digest(raw),'bytes':len(raw),'image_ref':ref,
                    'image_scope':self.images.scope,'image_sha256':digest(normalized),'attachment_bytes':len(normalized),'attachment_registered':True,'transmission':'pending next model request, subject to budget and two-image limit',
                    'source_untrusted':True,'scope':'At most two recent images; new turns must explicitly reread historical artifacts'}
        if name.startswith('browser_'):
            from .browser_tools import BrowserAdapter
            if self.browser is None:self.browser=BrowserAdapter(self.state)
            if name=='browser_screenshot':
                if not args['path'].startswith('outputs/') or Path(args['path']).suffix.lower() not in {'.jpg','.jpeg'}:
                    raise ToolFailure('path_denied','Screenshot requires a NEW outputs/*.jpg or *.jpeg path')
                if self.tools.resolve(args['path'],write=True).exists():raise ToolFailure('already_exists','Screenshot never overwrites')
            data=await self.browser.execute(name,args)
            if name=='browser_screenshot':return self.publish(args['path'],data.pop('raw'),data)
            return data
        if name=='web_fetch':return await self.web_fetch(**args)
        if name=='web_search':return await self.web_search(**args)
        if name.startswith('git_'):return await self.git(name,args)
        if name in {'read_document','read_table'}:
            suffixes={'.pdf','.docx'} if name=='read_document' else {'.csv','.xlsx'}
            raw=read_capability_bytes(self.tools,args['path'],suffixes)
            sha=digest(raw)
            if args.get('expected_sha256',sha)!=sha:
                raise ToolFailure('stale_file','Source changed; restart pagination from the current hash')
            data=await self.worker(name,{**args,'suffix':Path(args['path']).suffix.lower()},raw)
            return {**data,'path':args['path'],'sha256':sha,'bytes':len(raw),'source_untrusted':True}
        path=args['path']
        suffix=Path(path).suffix.lower()
        allowed={'.docx'} if name=='export_document' else {'.csv','.xlsx'}
        if not path.startswith('outputs/'):
            raise ToolFailure('path_denied','Export must be a NEW outputs file with the selected document/table suffix')
        # Resolve authority before returning format guidance, including traversal/links.
        self.tools.resolve(path,write=True)
        if suffix not in allowed:
            raise ToolFailure('invalid_arguments','导出格式不支持；export_document 使用 outputs/*.docx，write_table 使用 outputs/*.csv 或 outputs/*.xlsx。需要 Markdown 时可使用 write_file。尚未导出。')
        target=self.tools.resolve(path,write=True)
        if target.exists():
            raise ToolFailure('already_exists','Export never overwrites existing files')
        if name == 'write_table' and suffix == '.csv':
            raw = csv_bytes(args.get('headers'), args['rows'])
            return self.publish(path, raw, {'row_count': len(args['rows'])})
        data=await self.worker(name,{**args,'suffix':suffix})
        raw=base64.b64decode(data.pop('raw'),validate=True)
        return self.publish(path,raw,data)

    def publish(self,path,raw,data):
        suffix=Path(path).suffix.lower()
        if len(raw)>MAX_FILE_BYTES or len(list(self.tools.outputs.rglob('*')))>=50:
            raise ToolFailure('output_limit','Export exceeds file/count budget')
        if self.tools.control and self.tools.control.requested():
            raise ToolFailure('cancelled','Export not committed: cancellation requested')
        target=self.tools.resolve(path,write=True)
        target.parent.mkdir(parents=True,exist_ok=True)
        self.state.mkdir(exist_ok=True)
        pending=check_no_links(self.state/(uuid.uuid4().hex+'.partial'))
        try:
            with pending.open('xb') as stream:stream.write(raw)
            # Atomic create-only publish on the same filesystem. Never os.replace a user file.
            os.link(pending,target)
        except FileExistsError:
            raise ToolFailure('already_exists','Export target appeared; existing bytes preserved') from None
        finally:
            pending.unlink(missing_ok=True)
        return {**data,'path':path,'bytes':len(raw),'sha256':digest(raw),'format':suffix[1:],'created':True}

    async def web_fetch(self,url,offset=0,max_chars=12000,expected_sha256=None):
        # Validate even a cached failure before any request; authorization errors stay fatal.
        canonical = str(public_web.public_url(url))
        if canonical in self.web_failures:
            raise ToolFailure('web_source_unavailable',
                '该来源本轮已读取失败，未重复请求；请换具体来源或说明证据不足。原因：' + self.web_failures[canonical])
        try:
            return await self._web_fetch(canonical,offset,max_chars,expected_sha256)
        except ToolFailure as exc:
            if exc.code not in {'document_no_text','unsupported_format','network_error','tool_timeout',
                                'not_found','invalid_document','input_limit','web_access_challenge','web_dynamic_shell'}:
                raise
            self.web_failures[canonical] = exc.code
            raise ToolFailure('web_source_unavailable',
                '该公开来源不可读或未提取到正文（' + exc.code + '）；本轮不重复请求此链接。'
                '可读取其他具体报告页或明确说明证据缺口，不得把失败来源当作已核实资料。') from None

    async def _web_fetch(self,url,offset=0,max_chars=12000,expected_sha256=None):
        downloaded=await public_web.download(url)
        raw=downloaded.pop('raw');sha=digest(raw)
        if expected_sha256 and expected_sha256!=sha:
            raise ToolFailure('stale_file','Webpage content changed; restart pagination')
        if downloaded['content_type']=='application/pdf':
            if downloaded['download_truncated']:
                raise ToolFailure('input_limit','Public PDF exceeds 256 KiB; incomplete bytes were not parsed. Find an HTML report or a smaller authorized source.')
            parsed=await self.worker('read_document',{'suffix':'.pdf','offset':offset,'max_chars':max_chars},raw)
            return {**downloaded,**parsed,'url':url,'title':'','sha256':sha,
                    'received_bytes':len(raw),'source_untrusted':True}
        if downloaded['content_type'] in {'text/html','application/xhtml+xml'}:
            parsed=await self.worker('html_text',{'encoding':downloaded.get('encoding')},raw)
            text=parsed['text'];title=parsed['title'];clipped=parsed['extraction_truncated']
            # A 200 response is not a source read when it is only an access challenge
            # or a short JS loading shell. Do not infer this from arbitrary long articles.
            if len(text.strip()) < 800:
                compact=''.join(text.split()).casefold()
                challenge=('正在进行安全检测','系统正在检测当前网络环境','请完成安全验证',
                           '请完成验证后继续访问','请拖动滑块完成验证','verifyyouarehuman',
                           'checkingyourbrowser','justamoment...')
                if any(marker in compact for marker in challenge):
                    raise ToolFailure('web_access_challenge','公开页面返回访问校验而非正文；未尝试绕过')
                if compact in {'加载中，请稍候','加载中，请稍候...','加载中','正在加载...',
                               'loading...','pleaseenablejavascripttocontinue.'}:
                    raise ToolFailure('web_dynamic_shell','公开页面只有动态加载占位，尚未读取正文')
        else:
            try:text=raw.decode(downloaded.get('encoding') or 'utf-8-sig')
            except (LookupError,UnicodeError):
                raise ToolFailure('unsupported_format','Plain text character encoding is invalid; no replacement text invented') from None
            title='';clipped=False
        if not text.strip():
            raise ToolFailure('document_no_text','Public response has no readable body')
        end=min(len(text),offset+max_chars)
        return {**downloaded,'url':url,'title':title,'text':text[offset:end],'offset':offset,
                'next_offset':end if end<len(text) else None,'sha256':sha,'received_bytes':len(raw),
                'truncated':downloaded['download_truncated'] or clipped or end<len(text),
                'extraction_truncated':clipped,'source_untrusted':True}

    async def web_search(self,query,limit=5):
        return await self.search.search(query,limit)

    def git_directory(self,repo):
        root=self.tools.resolve(repo)
        if not root.is_dir():raise ToolFailure('not_found','Repository root not found')
        git=check_no_links(root/'.git')
        if not git.is_dir():
            raise ToolFailure('feature_unavailable','Expected an ordinary local .git directory; external gitdirs/worktrees/bare repos are unsupported')
        if (git/'reftable').exists():
            raise ToolFailure('feature_unavailable','Reftable repositories are not supported by this bounded reader')
        for value in ('commondir','objects/info/alternates','objects/info/http-alternates'):
            if (git/value).exists():
                raise ToolFailure('path_denied','External/common Git object directories are forbidden')
        count=total=0
        for folder,dirs,files in os.walk(git,followlinks=False):
            if len(Path(folder).relative_to(git).parts)>12:
                raise ToolFailure('input_limit','Git metadata nesting exceeds limit')
            for name in [*dirs,*files]:
                item=check_no_links(Path(folder)/name)
                count+=1
                if count>5000:raise ToolFailure('input_limit','Git metadata entry limit exceeded')
                if not item.is_file() and not item.is_dir():
                    raise ToolFailure('path_denied','Non-regular Git metadata is forbidden')
                if item.is_file():
                    size=item.stat().st_size;total+=size
                    if size>64*1024*1024 or total>128*1024*1024:
                        raise ToolFailure('input_limit','Git metadata size limit exceeded')
        exclude=git/'info/exclude'
        if exclude.is_file() and exclude.stat().st_size>8192:
            raise ToolFailure('input_limit','Local Git exclude file exceeds 8 KiB')
        for name in ('HEAD','index','packed-refs'):
            target=git/name
            if target.is_file() and target.stat().st_size>2*1024*1024:
                raise ToolFailure('input_limit','Git ref/index size limit exceeded')
        return git

    def scan_worktree(self,repo):
        root=self.tools.resolve(repo);files={};total=0;entries=0;incomplete=False
        for folder,dirs,names in os.walk(root,followlinks=False):
            ignore=check_no_links(Path(folder)/'.gitignore')
            if ignore.exists() and (not ignore.is_file() or ignore.stat().st_size>8192):
                raise ToolFailure('input_limit','Local .gitignore must be a bounded regular file')
            relative=Path(folder).relative_to(root).as_posix()
            if len(Path(folder).relative_to(root).parts)>12:
                dirs[:]=[];incomplete=True;continue
            dirs[:]=sorted(d for d in dirs if not self.tools.hidden((relative+'/' if relative!='.' else '')+d))
            for name in sorted(names):
                entries+=1
                if entries>2000:return files,True
                path=Path(folder)/name;rel=path.relative_to(root).as_posix()
                if self.tools.hidden(rel):continue
                try:target=self.tools.resolve(repo+'/'+rel)
                except ToolFailure:continue
                if not target.is_file() or target.stat().st_size>MAX_FILE_BYTES:
                    incomplete=True;continue
                with target.open('rb') as stream:raw=stream.read(MAX_FILE_BYTES+1)
                total+=len(raw)
                if len(raw)>MAX_FILE_BYTES or len(files)>=500 or total>8*1024*1024:
                    return files,True
                git_sha=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\x00'+raw).hexdigest()
                files[rel]={'sha256':digest(raw),'git_sha':git_sha}
        return files,incomplete

    async def git(self,name,args):
        if not hasattr(self.tools,'hidden'):
            raise ToolFailure('feature_unavailable','Git needs explicit workspace/work capability')
        repo=args.get('repo','workspace');directory=self.git_directory(repo)
        request={**args,'git_dir':str(directory)}
        if name=='git_status':
            working,incomplete=self.scan_worktree(repo)
            request['working']=working
        elif name=='git_diff':
            file=args['file_path']
            target=self.tools.resolve(repo+'/'+file)
            if target.is_dir():raise ToolFailure('invalid_arguments','Select one file, not a directory')
            raw=b''
            if target.exists():
                if not target.is_file():raise ToolFailure('path_denied','Diff requires a regular file')
                if target.stat().st_size>MAX_FILE_BYTES:raise ToolFailure('input_limit','Diff source exceeds 256 KiB')
                with target.open('rb') as stream:raw=stream.read(MAX_FILE_BYTES+1)
                if len(raw)>MAX_FILE_BYTES:raise ToolFailure('input_limit','Diff source grew beyond limit')
            request.update({'raw':base64.b64encode(raw).decode('ascii'),'exists':target.exists()})
        # Preserve raw only for the fixed diff operation; parser cannot address user paths.
        raw=base64.b64decode(request.pop('raw',''))
        data=await self.worker(name,request,raw)
        data['repo']=repo
        if name=='git_status':
            visible=[];omitted=False;baseline=self.baselines.get(repo)
            for change in data.pop('changes'):
                try:self.tools.resolve(repo+'/'+change['path'])
                except ToolFailure:
                    omitted=True;continue
                now=working.get(change['path'])
                candidate=self.tools.resolve(repo+'/'+change['path'])
                if now is None and candidate.exists() and change.get('unstaged')=='deleted':
                    change['unstaged']='not_scanned'
                if baseline is None or baseline.get('incomplete'):
                    origin='unknown_baseline'
                elif now==baseline['working'].get(change['path']) and change['index_sha']==baseline['index'].get(change['path']):
                    origin='present_at_turn_start'
                else:origin='changed_since_turn_start'
                change['origin']=origin;visible.append(change)
            offset,limit=args.get('offset',0),args.get('limit',30)
            data.update({'changes':visible[offset:offset+limit],'total':len(visible),
                'next_offset':offset+limit if offset+limit<len(visible) else None,
                'incomplete':incomplete or omitted,'truncated':incomplete or omitted or offset+limit<len(visible),
                'baseline':'turn_start' if baseline else 'unavailable',
                'ignore_scope':'Authorization exclusions plus local .gitignore/info-exclude; no user/global Git configuration'})
        return data

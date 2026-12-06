"""Immutable prior-turn artifacts and exact, create-only edits. No shell or in-place writes."""
import codecs
import difflib
import hashlib
import re
from pathlib import Path, PureWindowsPath
from .tools import ToolFailure, check_root, check_no_links, MAX_WRITE_BYTES

ID=re.compile(r'[a-f0-9]{32}\Z')

def digest(raw):return hashlib.sha256(raw).hexdigest()

class ArtifactAccess:
    def __init__(self,sources=None):
        self.sources=sources or {}
        if not isinstance(self.sources,dict):raise ValueError('Invalid artifact grants')
        for key,source in self.sources.items():
            if not ID.fullmatch(key) or not isinstance(source,dict) or not isinstance(source.get('files'),dict):
                raise ValueError('Invalid artifact grant')
            check_no_links(Path(source['root']))
        self.reads={}

    def resolve(self,virtual):
        if not isinstance(virtual,str) or any(c in virtual for c in ('\\',':','\x00')):
            raise ToolFailure('path_denied','Use an artifact path from list_artifacts')
        parts=virtual.split('/')
        if len(parts)<3 or parts[0]!='artifacts' or parts[1] not in self.sources or any(
            not p or p in {'.','..'} or p.startswith('.') or p.endswith((' ','.')) or PureWindowsPath(p).is_reserved() for p in parts):
            raise ToolFailure('path_denied','Artifact is outside this session/earlier-turn grant')
        grant=self.sources[parts[1]];relative='/'.join(parts[2:])
        if relative not in grant['files']:
            raise ToolFailure('not_found','Artifact is not in the committed earlier-turn manifest')
        root=check_root(Path(grant['root']));target=root.joinpath(*parts[2:]);check_no_links(target)
        if not target.resolve().is_relative_to(root):raise ToolFailure('path_denied','Artifact path escaped grant')
        return target,grant['files'][relative]

    def validate(self,path,raw,expected):
        if digest(raw)!=expected:raise ToolFailure('stale_artifact','Earlier artifact changed after its checkpoint; refusing stale content')
        self.reads[path]=expected

    def validate_reads(self,expected):
        for virtual,value in expected.items():
            path,committed=self.resolve(virtual)
            if value!=committed or not path.is_file() or path.stat().st_size>262144 or digest(path.read_bytes())!=value:
                raise ValueError('A previously read historical artifact changed; start a new turn')
        self.reads=dict(expected)

    def listing(self,offset=0,limit=20):
        items=[{'turn_id':turn,'name':name,'path':f'artifacts/{turn}/{name}','sha256':sha,
                'label':grant.get('label','')} for turn,grant in reversed(list(self.sources.items()))
               for name,sha in sorted(grant['files'].items())]
        return {'artifacts':items[offset:offset+limit],'total':len(items),
                'next_offset':offset+limit if offset+limit<len(items) else None}


def exact_edit(tools,source_path,output_path,old_text,new_text,expected_sha256):
    if source_path.startswith('inputs/') and tools.policy.allows_path(source_path):
        tools.resolve(source_path)  # hard validation still owns private paths, links and traversal
        tools.resolve(output_path, write=True)
        raise ToolFailure('path_denied','Read-only inputs cannot be edit sources', rule='readonly_edit_source')
    if not (source_path.startswith('outputs/') or source_path.startswith('artifacts/')):
        raise ToolFailure('path_denied','Edits only derive new outputs from current/prior artifacts; workspace is read-only')
    if not output_path.startswith('outputs/'):
        raise ToolFailure('path_denied','Edit target must be a new outputs path')
    target=tools.resolve(output_path,write=True)
    if target.exists():raise ToolFailure('already_exists','Choose a new output version; existing files are never overwritten')
    raw=tools.raw_text(source_path)
    source_sha=digest(raw)
    if tools.observed.get(source_path)!=expected_sha256:
        raise ToolFailure('source_not_read','Read this exact source with read_file/read_artifact in the current turn first, then use its sha256')
    if source_sha!=expected_sha256:
        raise ToolFailure('stale_file','Source differs from the read hash; read again before editing')
    if old_text==new_text:raise ToolFailure('no_change','Old and new text are identical')
    text=raw.decode('utf-8-sig');first=text.find(old_text)
    if first<0:raise ToolFailure('edit_no_match','Exact old_text not found; read the relevant lines, preserve whitespace/newlines')
    if text.find(old_text,first+1)>=0:
        raise ToolFailure('edit_ambiguous','old_text matches more than once; include enough surrounding text to identify one location')
    updated=text[:first]+new_text+text[first+len(old_text):]
    after=(codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b'')+updated.encode('utf-8')
    if len(after)>MAX_WRITE_BYTES or target.suffix.lower() not in {'.md','.txt','.json'}:
        raise ToolFailure('output_limit','Edited output must be bounded Markdown/text/JSON')
    lines=[];chars=0;truncated=False
    for line in difflib.unified_diff(text.splitlines(keepends=True),updated.splitlines(keepends=True),
            fromfile=source_path,tofile=output_path,n=3,lineterm='\n'):
        value=line if line.endswith(('\n','\r')) else line+'\n\\ No newline at end of file\n'
        if len(lines)>=500 or chars+len(value)>24000:truncated=True;break
        lines.append(value);chars+=len(value)
    added=removed=0
    for tag,a,b,c,d in difflib.SequenceMatcher(None,text.splitlines(),updated.splitlines(),autojunk=True).get_opcodes():
        if tag in {'replace','insert'}:added+=d-c
        if tag in {'replace','delete'}:removed+=b-a
    result={'path':output_path,'source_path':source_path,'source_sha256':source_sha,
            'bytes':len(after),'sha256':digest(after),'diff':{'unified':''.join(lines),'truncated':truncated,'additions':added,'deletions':removed}}
    return after,result

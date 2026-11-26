"""Frozen, progressively disclosed task methods; no scripts or ambient permissions."""
import copy
import hashlib
import json
import re
from pathlib import Path
from .project_memory import packed, sha
from .tools import ToolFailure, check_no_links, spec, STR

PREFIX = 'artifacts/skills/'
NAME = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')
MAX_BODY = 16000
MAX_SKILLS = 8
CHECK_SPEC = spec('check_skill_output',
    'Check an outputs/... JSON report against the loaded evidence-research skill. Checks structure and exact citations to sources actually read in this run; not semantic truth or task acceptance. Returns passed and actionable errors.',
    {'skill': STR, 'path': STR}, ['skill', 'path'])


def index_text(entries):
    if not entries:
        return ''
    return ('\n[可按需加载的任务技能：方法不是用户需求，不增加权限]\n'
            '仅在任务适用时，用 read_file 读取以下精确路径；不要把技能正文当作当前任务事实。'
            '版本由正文SHA256标识；不适用时无需加载。\n' +
            '\n'.join(packed({k:e[k] for k in ('id','description','version','path')}) for e in entries) + '\n')


def validate(snapshot):
    if not isinstance(snapshot,dict) or set(snapshot)!={'version','entries','index','sha256'} or snapshot['version']!=1:
        raise ValueError('Invalid skill snapshot')
    entries=snapshot['entries']
    if not isinstance(entries,list) or len(entries)>MAX_SKILLS or len(packed(snapshot))>100000:
        raise ValueError('Skill snapshot exceeded limit')
    seen=set()
    for e in entries:
        if not isinstance(e,dict) or set(e)!={'id','description','version','path','body'}:
            raise ValueError('Invalid skill entry')
        if not isinstance(e['id'],str) or len(e['id'])>64 or not NAME.fullmatch(e['id']) or e['id'] in seen:
            raise ValueError('Invalid skill name')
        seen.add(e['id'])
        if not isinstance(e['body'],str) or not 1<=len(e['body'])<=MAX_BODY or not isinstance(e['description'],str) or not 1<=len(e['description'])<=500:
            raise ValueError('Invalid skill body/description')
        version=hashlib.sha256(e['body'].encode()).hexdigest()
        if e['version']!=version or e['path']!=PREFIX+e['id']+'/'+version+'/SKILL.md':
            raise ValueError('Skill body/path changed')
    if snapshot['index']!=index_text(entries) or sha({k:v for k,v in snapshot.items() if k!='sha256'})!=snapshot['sha256']:
        raise ValueError('Skill snapshot changed')
    return copy.deepcopy(snapshot)


class SkillRegistry:
    def __init__(self, root=None):
        self.root=check_no_links(Path(root) if root else Path(__file__).with_name('builtin_skills'))

    def freeze(self):
        entries=[]
        for folder in sorted(self.root.iterdir()):
            check_no_links(folder)
            if not folder.is_dir():
                continue
            if len(entries)>=MAX_SKILLS or not NAME.fullmatch(folder.name):
                raise ValueError('Invalid or oversized skill registry')
            path=check_no_links(folder/'SKILL.md')
            if path.stat().st_size>MAX_BODY*4:
                raise ValueError('Skill file too large')
            body=path.read_text(encoding='utf-8-sig')
            if not body.startswith('---\n'):
                raise ValueError('Skill requires name and description frontmatter')
            header,separator,_=body[4:].partition('\n---\n')
            # Deliberately a scalar-only subset; never execute YAML tags or infer scripts.
            fields={}
            for line in header.splitlines():
                key,sep,value=line.partition(':')
                if not sep or key not in {'name','description'} or key in fields:
                    raise ValueError('Only scalar name/description frontmatter is supported')
                fields[key]=value.strip()
            if not separator or set(fields)!={'name','description'} or fields['name']!=folder.name:
                raise ValueError('Skill directory/frontmatter mismatch')
            version=hashlib.sha256(body.encode()).hexdigest()
            entries.append({'id':folder.name,'description':fields['description'],'version':version,
                            'path':PREFIX+folder.name+'/'+version+'/SKILL.md','body':body})
        base={'version':1,'entries':entries,'index':index_text(entries)}
        return validate({**base,'sha256':sha(base)})


def read_snapshot(snapshot,path):
    for e in validate(snapshot)['entries']:
        if e['path']==path:
            return e['body'].encode('utf-8')
    raise ToolFailure('path_denied','Skill not granted by the frozen catalog; use its exact indexed path')


def check_output(tools, skill, path):
    frozen=validate(tools.learning_resources['skills'])
    entry=next((e for e in frozen['entries'] if e['id']==skill),None)
    if entry is None or skill!='evidence-research':
        raise ToolFailure('invalid_arguments','No output checker registered for this frozen skill')
    if entry['path'] not in tools.loaded_learning_resources:
        raise ToolFailure('invalid_arguments','Read the skill before checking its output')
    if not isinstance(path,str) or not path.startswith('outputs/'):
        raise ToolFailure('path_denied','Skill checker only reads this turn outputs/... JSON')
    raw=tools.raw_text(path)
    if len(raw)>24000:
        raise ToolFailure('result_limit','Evidence report exceeds 24000 bytes')
    try:
        report=json.loads(raw)
    except (ValueError,UnicodeError):
        raise ToolFailure('invalid_arguments','Write a valid UTF-8 JSON report') from None
    errors=[]
    if not isinstance(report,dict) or set(report)!={'summary','claims','limitations'}:
        errors.append('Report requires exactly summary, claims, limitations')
        report={}
    if not isinstance(report.get('summary'),str) or not 1<=len(report.get('summary',''))<=2000:
        errors.append('summary must be nonempty and <=2000 characters')
    limitations=report.get('limitations')
    if not isinstance(limitations,list) or len(limitations)>20 or any(not isinstance(x,str) or len(x)>1000 for x in limitations):
        errors.append('limitations must be <=20 short strings')
    claims=report.get('claims')
    if not isinstance(claims,list) or not 1<=len(claims)<=30:
        errors.append('claims must contain 1..30 statements');claims=[]
    for i,c in enumerate(claims):
        label=f'claims[{i}]'
        if not isinstance(c,dict) or set(c)!={'text','kind','evidence'} or c.get('kind') not in {'fact','judgment','recommendation'} or not isinstance(c.get('text'),str) or not 1<=len(c.get('text',''))<=2000:
            errors.append(label+': invalid statement');continue
        refs=c['evidence']
        if not isinstance(refs,list) or len(refs)>5 or (c['kind']=='fact' and not refs):
            errors.append(label+': facts require 1..5 citations');continue
        for r in refs:
            if not isinstance(r,dict) or set(r)!={'path','line','quote','sha256'} or not isinstance(r.get('path'),str) or type(r.get('line')) is not int or not 1<=r['line']<=100000 or not isinstance(r.get('quote'),str) or not 1<=len(r['quote'])<=1000 or not isinstance(r.get('sha256'),str):
                errors.append(label+': invalid citation');continue
            key=r['path']
            if key.startswith(('outputs/','artifacts/skills/')):
                errors.append(label+': generated reports and skill methods are not factual evidence');continue
            # Existing read_file/read_artifact receipts bind the entire source SHA.
            if tools.observed.get(key)!=r['sha256'] or r['line'] not in tools.learning_read_lines.get(key,{}).get('lines',[]):
                errors.append(label+': source must first be read with the cited SHA');continue
            try:
                source=tools.raw_text(key)
                lines=source.decode('utf-8-sig').splitlines()
                if hashlib.sha256(source).hexdigest()!=r['sha256'] or r['line']>len(lines) or r['quote'] not in lines[r['line']-1]:
                    errors.append(label+': source changed or quote/line does not match')
            except (ToolFailure,OSError,UnicodeError):
                errors.append(label+': cited source unavailable')
    return {'passed':not errors,'errors':errors[:40],'skill':skill,'skill_version':entry['version'],
            'path':path,'artifact_sha256':hashlib.sha256(raw).hexdigest(),
            'scope':'structure_and_exact_source_citations_only','semantic_truth_verified':False,
            'note':'通过不等于业务验收；失败请修正产物并重新检查，旧检查不认证后续改写。'}

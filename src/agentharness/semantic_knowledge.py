"""Project-scoped semantic assertions, not transcripts or model self-certification.

Narrow deterministic JSON facts are derived from complete successful read receipts.
Generalized rules remain source-backed candidates until explicitly confirmed.
No extra model calls, embeddings, or training are performed.
"""
import copy
import json
import math
import re
import time
import uuid
from .project_memory import packed, sha, CREDENTIAL, STOP
from .task_contract import terms
from .tools import ToolFailure
from .user_memory import SECRET

PREFIX='artifacts/knowledge/'
MAX_ENTRIES=4
MAX_SNAPSHOT=30000
KNOWLEDGE_STOP=STOP|{'workspace','work','artifacts','inputs','outputs','json','memory','knowledge','semantic','知识','语义','事实','属性'}
STATES={'candidate','active','conflicted','revoked'}


def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('Ambiguous duplicate JSON key')
        result[key]=value
    return result


def text(value,limit,label):
    if not isinstance(value,str) or not 1<=len(value.strip())<=limit or SECRET.search(value) or CREDENTIAL.search(value):
        raise ValueError('Invalid or credential-like '+label)
    return value.strip()


def assertion(data):
    if not isinstance(data,dict) or set(data)!={'subject','predicate','value','conditions','evidence'}:
        raise ValueError('Knowledge requires subject, predicate, value, conditions, evidence')
    subject=text(data['subject'],200,'subject');predicate=text(data['predicate'],200,'predicate')
    value=data['value']
    if not (value is None or type(value) in {str,int,float,bool}) or (type(value) is float and not math.isfinite(value)) or len(packed(value))>600:
        raise ValueError('Knowledge value must be a bounded finite scalar, not a transcript')
    if isinstance(value,str):text(value,500,'value')
    conditions=data['conditions']
    if not isinstance(conditions,list) or not 1<=len(conditions)<=8:
        raise ValueError('Knowledge needs 1..8 applicability conditions')
    conditions=sorted(set(text(c,200,'condition') for c in conditions))
    refs=data['evidence']
    if not isinstance(refs,list) or not 1<=len(refs)<=4:
        raise ValueError('Knowledge needs 1..4 exact source receipts')
    for ref in refs:
        if not isinstance(ref,dict) or set(ref)!={'memory_id','source_sha256','receipt_index','quote'} or not isinstance(ref['memory_id'],str) or not re.fullmatch('[a-f0-9]{32}',ref['memory_id']) or not isinstance(ref['source_sha256'],str) or not re.fullmatch('[a-f0-9]{64}',ref['source_sha256']) or type(ref['receipt_index']) is not int or not 0<=ref['receipt_index']<6:
            raise ValueError('Invalid knowledge evidence reference')
        text(ref['quote'],900,'source quote')
    return {'subject':subject,'predicate':predicate,'value':value,'conditions':conditions,'evidence':copy.deepcopy(refs)}


def logical_key(data):
    return sha({k:data[k] for k in ('subject','predicate','conditions')})


def json_facts(memory):
    """Abstract source observations to S/P/O; partial pages and claims are not facts."""
    result=[]
    for i,receipt in enumerate(memory['source']['receipts']):
        if receipt.get('tool')!='read_file' or receipt.get('ok') is not True:
            continue
        try:
            args=json.loads(receipt['arguments_excerpt']);wire=json.loads(receipt['receipt_excerpt'])
            data=wire['data'];path=args['path'];lines=data['lines']
            if wire.get('ok') is not True or data['path']!=path or not path.startswith('workspace/') or not path.endswith('.json') or data.get('next_line') is not None or not isinstance(lines,list) or not lines or data['total_lines']!=len(lines) or any(row['line']!=n+1 or not isinstance(row['text'],str) for n,row in enumerate(lines)):
                continue
            source_sha=data['sha256']
            if not isinstance(source_sha,str) or not re.fullmatch('[a-f0-9]{64}',source_sha):continue
            joined='\n'.join(row['text'] for row in lines)
            newline='\r\n' if data.get('newline')=='CRLF' else '\n'
            original=newline.join(row['text'] for row in lines)
            prefix=b'\xef\xbb\xbf' if data.get('bom') is True else b''
            import hashlib
            if source_sha not in {hashlib.sha256(prefix+(original+ending).encode('utf-8')).hexdigest() for ending in ('',newline)}:
                continue
            document=json.loads(joined,object_pairs_hook=unique_object)
        except (KeyError,ValueError,TypeError,RecursionError):
            continue
        if not isinstance(document,dict):continue
        def visit(value, pointer='',depth=0):
            if depth>4:return
            if isinstance(value,dict):
                for key,child in value.items():
                    if len(result)>=24:return
                    if not isinstance(key,str) or re.search(r'key|secret|token|password|credential|authorization',key,re.I):continue
                    visit(child,pointer+'/'+key.replace('~','~0').replace('/','~1'),depth+1)
            elif value is None or type(value) in {str,int,float,bool}:
                candidate={'subject':path,'predicate':'json:'+pointer,'value':value,
                    'conditions':['仅此绑定项目','历史来源观测；使用前重读当前源文件'],
                    'evidence':[{'memory_id':memory['id'],'source_sha256':memory['source_sha256'],
                                 'receipt_index':i,'quote':receipt['receipt_excerpt']}]}
                try:assertion(candidate)
                except ValueError:return
                result.append((candidate,{'method':'complete_json_receipt','source_path':path,
                                         'file_sha256':source_sha,'json_pointer':pointer}))
        visit(document)
    return result


def index_text(entries,withheld):
    lines=['\n[结构化语义知识：有条件的历史事实／已确认规则，不是当前状态或权限]',
           '仅在相关时 read_file 读取冻结知识及其证据。易变事实必须重读当前文件；未确认、冲突、过期或撤销条目不作为有效知识。']
    for e in entries:
        lines.append(packed({'id':e['id'],'revision':e['revision'],'subject':e['subject'],
                             'predicate':e['predicate'],'kind':e['kind'],'path':e['path']}))
    if withheld:lines.append(packed({'withheld':withheld}))
    lines.append('本轮允许在完成用户任务后，把确有复用价值的规律写成 outputs/knowledge-candidates.json 数组；不是必交产物，不为凑知识扩大任务或增加反思请求。每项含 subject/predicate/value（短标量）/conditions（适用条件数组）/evidence。evidence 可用 [{"tool_call_id":"本轮实际调用ID","quote":"工具结果精确短引"}]；也可引用已读项目经验的 memory_id/source_sha256/receipt_index/quote。宿主只登记规则候选，不因助手声明或完成标签认证成功。')
    return '\n'.join(lines)+'\n'


def validate(snapshot):
    if not isinstance(snapshot,dict) or set(snapshot)!={'version','workspace_id','workspace_path','entries','withheld','index','sha256'} or snapshot['version']!=1:
        raise ValueError('Invalid semantic knowledge snapshot')
    if not isinstance(snapshot['workspace_id'],str) or not re.fullmatch('[a-f0-9]{32}',snapshot['workspace_id']) or not isinstance(snapshot['workspace_path'],str):
        raise ValueError('Invalid knowledge scope')
    if not isinstance(snapshot['entries'],list) or len(snapshot['entries'])>MAX_ENTRIES or not isinstance(snapshot['withheld'],list) or len(snapshot['withheld'])>8 or len(packed(snapshot))>MAX_SNAPSHOT:
        raise ValueError('Knowledge snapshot exceeded limit')
    ids=set()
    for e in snapshot['entries']:
        if not isinstance(e,dict) or e.get('status')!='active' or e.get('workspace_id')!=snapshot['workspace_id'] or not isinstance(e.get('id'),str) or not re.fullmatch('[a-f0-9]{32}',e['id']) or e['id'] in ids or type(e.get('revision')) is not int or e['revision']<1:
            raise ValueError('Invalid knowledge entry')
        ids.add(e['id'])
        assertion({k:e[k] for k in ('subject','predicate','value','conditions','evidence')})
        if e.get('kind') not in {'fact','rule'} or e.get('path')!=PREFIX+e['id']+'.json':
            raise ValueError('Invalid knowledge kind/path')
    if snapshot['index']!=index_text(snapshot['entries'],snapshot['withheld']) or sha({k:v for k,v in snapshot.items() if k!='sha256'})!=snapshot['sha256']:
        raise ValueError('Knowledge snapshot changed')
    return copy.deepcopy(snapshot)


def read_snapshot(snapshot,path):
    for e in validate(snapshot)['entries']:
        if e['path']==path:return json.dumps(e,ensure_ascii=False,indent=2).encode('utf-8')
    raise ToolFailure('path_denied','Knowledge not granted by this frozen task')


class SemanticKnowledge:
    def __init__(self,manager):
        self.manager=manager;self.store=manager.store
        if manager.project_memory is None:raise ValueError('Knowledge requires project memory evidence')
        with self.store.lock,self.store.db:
            self.store.db.executescript('''
                CREATE TABLE IF NOT EXISTS semantic_knowledge(
                    id TEXT PRIMARY KEY,workspace_id TEXT NOT NULL REFERENCES workspaces(id),
                    logical_key TEXT NOT NULL,value_hash TEXT NOT NULL,revision INTEGER NOT NULL,payload TEXT NOT NULL,
                    UNIQUE(workspace_id,logical_key,value_hash));
                CREATE TABLE IF NOT EXISTS semantic_knowledge_revisions(
                    id TEXT NOT NULL,revision INTEGER NOT NULL,payload TEXT NOT NULL,
                    PRIMARY KEY(id,revision));
            ''')

    def list(self,workspace_id):
        self.manager.project_memory.scope(workspace_id)
        with self.store.lock:
            return [json.loads(r['payload']) for r in self.store.rows('SELECT payload FROM semantic_knowledge WHERE workspace_id=? ORDER BY id',(workspace_id,))]

    def get(self,key):
        from .sessions import identifier
        return json.loads(self.store.one('SELECT payload FROM semantic_knowledge WHERE id=?',(identifier(key),))['payload'])

    def verify_evidence(self,workspace_id,refs):
        for ref in refs:
            memory=self.manager.project_memory.get(ref['memory_id'])
            if memory['workspace_id']!=workspace_id or memory['status']!='active' or memory['source_sha256']!=ref['source_sha256']:
                raise ValueError('Knowledge source is out of scope, changed, or revoked')
            receipts=memory['source']['receipts']
            if ref['receipt_index']>=len(receipts) or ref['quote'] not in receipts[ref['receipt_index']]['receipt_excerpt']:
                raise ValueError('Knowledge quote must match an actual tool receipt, not an assistant claim')

    def _write(self,row):
        raw=packed(row)
        self.store.db.execute('INSERT INTO semantic_knowledge VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload',
            (row['id'],row['workspace_id'],logical_key(row),sha(row['value']),row['revision'],raw))
        self.store.db.execute('INSERT INTO semantic_knowledge_revisions VALUES(?,?,?)',(row['id'],row['revision'],raw))

    def propose(self,workspace_id,data):
        """A generalized model/operator assertion is ALWAYS a candidate."""
        return self._save(workspace_id,assertion(data),'rule',{'method':'source_backed_proposal'},'candidate')

    def _save(self,workspace_id,data,kind,derivation,status):
        with self.store.lock,self.store.db:
            self.manager.project_memory.scope(workspace_id)
            self.verify_evidence(workspace_id,data['evidence'])
            old=self.store.rows('SELECT payload FROM semantic_knowledge WHERE workspace_id=? AND logical_key=? AND value_hash=?',
                (workspace_id,logical_key(data),sha(data['value'])))
            if old:
                row=json.loads(old[0]['payload'])
                # Refresh support for the same observed fact, never promote/revive statuses.
                if kind=='fact' and row['kind']=='fact' and row['status']!='revoked' and row['evidence']!=data['evidence']:
                    row['evidence']=copy.deepcopy(data['evidence']);row['derivation']=copy.deepcopy(derivation)
                    if row['status']!='candidate':
                        for peer in self.list(workspace_id):
                            if peer['id']!=row['id'] and logical_key(peer)==logical_key(row) and peer['status']=='active':
                                peer['status']='conflicted';peer['revision']+=1;peer['updated']=time.time();self._write(peer)
                                row['status']='conflicted'
                    row['revision']+=1;row['updated']=time.time();self._write(row)
                return row
            records=self.list(workspace_id)
            if len(records)>=300:raise ValueError('Knowledge capacity reached; no automatic deletion')
            peers=[r for r in records if logical_key(r)==logical_key(data) and r['status'] not in {'revoked'}]
            row={'id':uuid.uuid4().hex,'workspace_id':workspace_id,'revision':1,**copy.deepcopy(data),
                 'kind':kind,'status':status,'derivation':derivation,'confirmation_note':'',
                 'expires_at':None,'created':time.time(),'updated':time.time()}
            # Unconfirmed proposals do not disable observed facts; competing active facts do.
            if status=='active':
                for peer in peers:
                    if peer['status'] in {'active','conflicted'}:
                        peer['status']='conflicted';peer['revision']+=1;peer['updated']=time.time();self._write(peer)
                        row['status']='conflicted'
            self._write(row)
            return copy.deepcopy(row)

    def distill(self,memory_id):
        memory=self.manager.project_memory.get(memory_id)
        if memory['status']!='active':raise ValueError('Cannot distill revoked project memory')
        derived=json_facts(memory)
        rows=[self._save(memory['workspace_id'],data,'fact',method,'active') for data,method in derived]
        return {'entries':rows,'derived':len(rows),'source_memory':memory_id,
                'note':'仅从完整成功JSON文件读取提取标量事实；不从助手断言或不完整摘录提炼；有效性为历史来源支持，不是当前状态认证。'}

    def update(self,key,data):
        if not isinstance(data,dict) or set(data)!={'revision','status','note','expires_at'} or type(data['revision']) is not int or data['status'] not in {'active','revoked'}:
            raise ValueError('Knowledge update requires revision/status/note/expires_at')
        note=text(data['note'],800,'confirmation/revocation note')
        expires=data['expires_at']
        if expires is not None and (type(expires) not in {int,float} or not math.isfinite(expires) or expires<=time.time()):
            raise ValueError('Expiry must be a future timestamp or null')
        with self.store.lock,self.store.db:
            row=self.get(key)
            if row['revision']!=data['revision']:raise ValueError('Knowledge revision changed; refresh before updating')
            if data['status']=='active':
                self.verify_evidence(row['workspace_id'],row['evidence'])
                for peer in self.list(row['workspace_id']):
                    if peer['id']!=key and logical_key(peer)==logical_key(row) and peer['status']=='active':
                        raise ValueError('Revoke competing active assertion before confirming this one')
            row.update(status=data['status'],confirmation_note=note,expires_at=expires,revision=row['revision']+1,updated=time.time())
            self._write(row)
            return row

    def freeze(self,session,query):
        scope=self.manager.project_memory.scope(session.get('workspace_id'))
        q=terms(query)-KNOWLEDGE_STOP;ranked=[];withheld=[];chosen=[]
        for row in self.list(scope):
            score=len(q & (terms(row['subject']+' '+row['predicate']+' '+packed(row['value'])+' '+' '.join(row['conditions']))-KNOWLEDGE_STOP))
            if not score:continue
            reason=None
            if row['status']!='active':reason=row['status']
            elif row['expires_at'] is not None and row['expires_at']<=time.time():reason='expired'
            else:
                try:self.verify_evidence(scope,row['evidence'])
                except ValueError:reason='source_changed_or_revoked'
            if reason:
                if len(withheld)<8:withheld.append({'id':row['id'],'reason':reason})
            else:ranked.append((score,row['updated'],row['id'],row))
        for _,_,_,row in sorted(ranked,key=lambda r:r[:3],reverse=True):
            item={**row,'path':PREFIX+row['id']+'.json'}
            if len(packed(chosen+[item]))>MAX_SNAPSHOT-4000:continue
            chosen.append(item)
            if len(chosen)==MAX_ENTRIES:break
        base={'version':1,'workspace_id':scope,'workspace_path':session['workspace_path'],
              'entries':chosen,'withheld':withheld,'index':index_text(chosen,withheld)}
        return validate({**base,'sha256':sha(base)})

    def import_candidates(self,turn,current_memory=None):
        """Optional normal-worker output; no reflection request or eval access."""
        from .tools import check_no_links
        path=check_no_links(self.manager.path(turn['id'])/'artifacts'/'knowledge-candidates.json')
        if not path.exists():return {'imported':0}
        if path.stat().st_size>12000:raise ValueError('Knowledge candidate artifact exceeds limit')
        proposals=json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(proposals,list) or len(proposals)>6:raise ValueError('Expected <=6 knowledge candidates')
        session=self.manager.session(turn['session_id'])
        # Validate all candidates first so malformed files cannot be half-imported.
        prepared=[]
        for proposal in proposals:
            proposal=copy.deepcopy(proposal)
            if isinstance(proposal,dict) and isinstance(proposal.get('evidence'),list):
                normalized=[]
                for ref in proposal['evidence']:
                    if isinstance(ref,dict) and set(ref)=={'tool_call_id','quote'}:
                        if current_memory is None or current_memory['source_turn']!=turn['id']:
                            raise ValueError('Current-task proposal requires its captured source')
                        found=[i for i,r in enumerate(current_memory['source']['receipts']) if r['tool_call_id']==ref['tool_call_id']]
                        if len(found)!=1:raise ValueError('Current-task receipt omitted or unknown; cannot infer evidence')
                        ref={'memory_id':current_memory['id'],'source_sha256':current_memory['source_sha256'],
                             'receipt_index':found[0],'quote':ref['quote']}
                    normalized.append(ref)
                proposal['evidence']=normalized
            prepared.append(assertion(proposal))
        frozen=json.loads(turn['preferences'])['behavior']
        granted={e['id']:e['source_sha256'] for e in frozen.get('project_memory',{}).get('entries',[])}
        if current_memory is not None and current_memory['source_turn']==turn['id']:
            granted[current_memory['id']]=current_memory['source_sha256']
        for p in prepared:
            for e in p['evidence']:
                if granted.get(e['memory_id'])!=e['source_sha256']:
                    raise ValueError('Candidate source not granted to this task')
            self.verify_evidence(session['workspace_id'],p['evidence'])
        with self.store.lock,self.store.db:
            rows=[self.propose(session['workspace_id'],p) for p in prepared]
        return {'imported':len(rows),'ids':[r['id'] for r in rows],'status':'candidate_only'}

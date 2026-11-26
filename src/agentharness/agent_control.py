"""Durable agent plans/questions; answers belong to the local operator only.

A question is not a capability grant. File, shell, network and sandbox policies
remain unchanged. Stable tool-call receipts make control recovery idempotent.
"""
import hashlib,json,re
from pathlib import Path
from .persistence import atomic_json,read_atomic_json
from .tools import check_no_links,spec,StrictValidator

CONTROL_SPECS=[
    spec('update_plan','Persist a concise task plan. At most one step may be in_progress. This is progress metadata, not proof of completion or tests.',
         {'steps':{'type':'array','minItems':1,'maxItems':12,'items':{'type':'object','properties':{'step':{'type':'string','minLength':1,'maxLength':240},'status':{'type':'string','enum':['pending','in_progress','completed']}},'required':['step','status'],'additionalProperties':False}}},['steps']),
    spec('ask_user','Ask the operator one necessary question and PAUSE this turn durably. Other calls in the same batch will not start. Optional choices guide the answer, never grant capabilities. Resume uses the same turn and remaining budget.',
         {'question':{'type':'string','minLength':1,'maxLength':1000},'choices':{'type':'array','maxItems':5,'uniqueItems':True,'items':{'type':'string','minLength':1,'maxLength':160}}},['question'])
]
NAMES={x['function']['name'] for x in CONTROL_SPECS}
VALIDATORS={x['function']['name']:StrictValidator(x['function']['parameters']) for x in CONTROL_SPECS}

class AgentControls:
    def __init__(self,run_dir):
        self.path=Path(run_dir)/'control/agent-state.json';check_no_links(self.path)
        self.call_id=None
    def load(self):
        if not self.path.exists():return {'format':1,'revision':0,'plan':[],'questions':{},'receipts':{}}
        data=read_atomic_json(self.path)
        if (not isinstance(data,dict) or data.get('format')!=1 or not isinstance(data.get('plan'),list) or not isinstance(data.get('questions'),dict) or not isinstance(data.get('receipts'),dict)):
            raise ValueError('Invalid agent control record; no automatic replay')
        return data
    def save(self,data):
        self.path.parent.mkdir(exist_ok=True);atomic_json(self.path,data)
    def view(self):
        data=self.load()
        return {'revision':data['revision'],'plan':data['plan'],'questions':list(data['questions'].values())}
    def execute(self,name,args,call_id):
        if name not in VALIDATORS or not VALIDATORS[name].is_valid(args):raise ValueError('Control arguments do not match schema')
        if not isinstance(call_id,str) or not call_id or len(call_id)>200:raise ValueError('Control tool needs a bounded stable call ID')
        if name=='update_plan' and (sum(s['status']=='in_progress' for s in args['steps'])>1 or any(not s['step'].strip() for s in args['steps'])):
            raise ValueError('Plan needs nonempty steps and at most one in_progress step')
        if name=='ask_user' and (not args['question'].strip() or any(not c.strip() for c in args.get('choices',[]))):raise ValueError('Question and choices must be nonempty')
        data=self.load();key=hashlib.sha256(call_id.encode()).hexdigest();previous=data['receipts'].get(key)
        if previous:
            if previous['name']!=name or previous['args']!=args:raise ValueError('Control call ID already used for different arguments')
            if name=='ask_user':
                q=data['questions'][previous['result']['question_id']]
                return {'question_id':q['id'],'waiting_for_user':q['status']=='pending','answer':q.get('answer')}
            return previous['result']
        if len(data['receipts'])>=128:raise ValueError('Control receipt limit reached')
        if name=='update_plan':
            data['plan']=args['steps'];result={'plan':args['steps'],'persisted':True}
        else:
            if len(data['questions'])>=20 or any(q['status']=='pending' for q in data['questions'].values()):raise ValueError('Answer the existing question before asking another')
            qid='q-'+key[:20]
            data['questions'][qid]={'id':qid,'question':args['question'],'choices':args.get('choices',[]),'status':'pending'}
            result={'question_id':qid,'waiting_for_user':True}
        data['revision']+=1;data['receipts'][key]={'name':name,'args':args,'result':result};self.save(data)
        return result


def answer_turn(manager,key,question_id,text,request_id):
    from .control import queue_instruction
    turn=manager.turn(key);controls=AgentControls(manager.path(key));data=controls.load();q=data['questions'].get(question_id)
    if not q:raise ValueError('Question not found in this turn')
    if not isinstance(text,str) or not text.strip() or len(text)>2000:raise ValueError('Answer must be 1-2000 characters')
    if not isinstance(request_id,str) or not re.fullmatch(r'[\w-]{8,80}',request_id):raise ValueError('Invalid answer request ID')
    text=text.strip()
    if q['status']=='answered':
        if q.get('answer')!=text or q.get('request_id')!=request_id:raise ValueError('Question already answered; retries must keep the same answer and request ID')
        if turn['state']=='WAITING_USER' and turn['reason']=='awaiting_user_answer':manager.resume(key)
        return {'accepted':True,'question_id':question_id,'state':manager.turn(key)['state']}
    if turn['state'] not in {'WAITING_USER','PAUSED','INTERRUPTED'}:raise ValueError('Only a blocked turn with this pending question can be answered; cancelled turns stay cancelled')
    manager._check_resume(key)
    # Queue first. A failure before the answer receipt is safe to retry under the
    # same stable ID; resume cannot cross an unanswered question.
    instruction='[Operator answer to '+question_id+']\nQuestion: '+q['question']+'\nAnswer: '+text+'\nThis answer does not expand capability policy.'
    queue_instruction(manager.path(key),instruction,request_id='answer-'+question_id)
    q.update(status='answered',answer=text,request_id=request_id);data['revision']+=1;controls.save(data)
    manager.resume(key)
    return {'accepted':True,'question_id':question_id,'state':manager.turn(key)['state']}


def register_routes(app,manager):
    from fastapi import Request
    @app.get('/api/turns/{key}/agent-control')
    async def control_state(key:str):
        manager.turn(key)
        return AgentControls(manager.path(key)).view()
    @app.post('/api/turns/{key}/answer')
    async def answer(key:str,request:Request):
        body=await request.json()
        if not isinstance(body,dict) or set(body)!={'question_id','answer','request_id'}:raise ValueError('Expected question_id, answer and request_id')
        return answer_turn(manager,key,body['question_id'],body['answer'],body['request_id'])
"""Small reusable task contract, deterministic context selection and progress signals.

No planning model, tool retries, permission changes or mastery inference live here.
"""
import hashlib
import json
import re


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def freeze_contract(goal, intent):
    if not isinstance(goal,str) or not goal.strip() or len(goal)>2000:
        raise ValueError('学习目标须为1至2000字符')
    criteria=[
        {'id':'record','description':'提交合法的当前动作与学习记录'},
        {'id':'intent','description':'只执行用户明确请求的学习动作，不把追问当作答案'},
        {'id':'frozen_rubric','description':'题目与评分规则冻结，按同一规则逐项计分'},
        {'id':'provenance','description':'教学依据绑定已提供或实际读取的原文行与SHA256'},
        {'id':'answer_binding','description':'得分对应用户原答片段，不能补写用户未表达的内容'},
    ]
    value={'goal':goal.strip(),'intent':intent,'criteria':criteria,
           'non_goals':['不自动增加掌握次数','不修改旧学习卡','不把教师演示记为用户实操']}
    return {'id':digest(value),**value}


def terms(value):
    # Deliberately lexical, not a semantic retriever or an embedding system.
    words=set(re.findall(r'[a-zA-Z_][a-zA-Z_0-9]{1,}|[\u4e00-\u9fff]{2,}',value.lower()))
    for run in re.findall(r'[\u4e00-\u9fff]{2,}',value):
        words.update(run[i:i+2] for i in range(len(run)-1))
    return words


def select_context(spec, max_chars=4000):
    """Freeze relevant exact slices; required current-question sources win ranking."""
    state=spec['state'];active=state.get('active_question')
    old=state.get('last_assessment') if spec['intent']=='challenge' else None
    question=active or (old or {}).get('question')
    query=spec['task']['goal']+' '+spec['user_message']+' '+json.dumps(question or {},ensure_ascii=False)
    tokens=terms(query)
    required=set((question or {}).get('sources',[]))
    required_chars=sum(len(s['text']) for s in state['sources'] if s['id'] in required)
    if required_chars>14000:raise ValueError('当前题的必要来源超出上下文上限，请缩小学习目标或新建会话')
    max_chars=max(max_chars,required_chars)
    ranked=[]
    for pos,source in enumerate(state['sources']):
        path=source['path']
        score=20*len(tokens&terms(path))+len(tokens&terms(source['text']))
        priority=100000 if source['id'] in required else 10000 if any(
            name in path for name in ('ROADMAP','PROTOCOL')) else 0
        ranked.append((-(priority+score),pos,source))
    selected=[];used=0
    for _,_,source in sorted(ranked):
        size=len(source['text'])
        if used+size<=max_chars:
            selected.append(source['id']);used+=size
    if not required<=set(selected):
        raise ValueError('当前题的必要来源超出上下文上限，请缩小学习目标或新建会话')
    return {'algorithm':'lexical-priority-v2','source_ids':selected,'source_chars':used,
            'max_source_chars':max_chars,'catalog_count':len(state['sources']),
            'meaning':'确定性原文选择，不是LLM摘要或语义检索'}


class TaskProgress:
    """Advisory A/B-cycle detection plus verifier delta, persisted by Runtime.

    New observations are exploration, NOT proof that acceptance conditions passed.
    Exempt long-process polling and planning calls; never replay or veto a tool.
    """
    excluded={'process_status','read_process_output','list_processes','update_plan','ask_user'}
    def __init__(self,state=None):
        self.state=state or {'seen':[],'stalled':0,'observations':0,'checks':{},'attempts':0}
        s=self.state
        if (not isinstance(s,dict) or set(s)!={'seen','stalled','observations','checks','attempts'}
            or not isinstance(s['seen'],list) or len(s['seen'])>256
            or any(not isinstance(x,str) or not re.fullmatch('[0-9a-f]{64}',x) for x in s['seen'])
            or any(type(s[k]) is not int or s[k]<0 for k in ('stalled','observations','attempts'))
            or not isinstance(s['checks'],dict) or len(s['checks'])>32
            or any(not isinstance(k,str) or v not in {'PASS','FAIL'} for k,v in s['checks'].items())):
            raise ValueError('Invalid task progress checkpoint')

    def observe(self,name,args,result):
        if name in self.excluded:return None
        if not isinstance(result,dict):return None
        data=result.get('data',{})
        if not result.get('ok'):
            evidence={'error_code':result.get('error',{}).get('code')}
        elif isinstance(data,dict) and isinstance(data.get('sha256'),str):
            evidence={k:data.get(k) for k in ('path','sha256','lines','next_line','next_offset') if k in data}
        else:
            # Ignore volatile operational timing, not actual result text or page cursors.
            def stable(value):
                if isinstance(value,dict):return {k:stable(v) for k,v in value.items() if k not in {'time','timestamp','elapsed_seconds','duration_ms'}}
                if isinstance(value,list):return [stable(v) for v in value]
                return value
            evidence=stable(data if result.get('ok') else result)
        key=digest([name,evidence])
        if key in self.state['seen']:
            self.state['stalled']+=1
        else:
            self.state['seen']=(self.state['seen']+[key])[-256:]
            self.state['observations']+=1;self.state['stalled']=0
        count=self.state['stalled']
        if count not in (4,8,12):return None
        return {'kind':'stalled_observations','count':count,
                'message':f'[任务进展提醒] 连续{count}次操作没有新增观察（可能是多工具循环）。已有结果不等于验收通过；请对照当前完成条件，换取证/修复方法，缺信息则提问，无法完成则明确未完成项。不得重放副作用或自行增加预算。'}

    def verify(self,checks):
        previous=self.state['checks']
        current={c['name']:c['status'] for c in checks}
        fixed=[k for k,v in current.items() if v=='PASS' and previous.get(k)=='FAIL']
        regressed=[k for k,v in current.items() if v=='FAIL' and previous.get(k)=='PASS']
        remaining=[k for k,v in current.items() if v=='FAIL']
        self.state['checks']=current;self.state['attempts']+=1
        return {'attempt':self.state['attempts'],'fixed':fixed,'regressed':regressed,'remaining':remaining,
                'no_improvement':bool(previous and remaining and not fixed),
                'meaning':'程序验收项变化；不是学习掌握度'}

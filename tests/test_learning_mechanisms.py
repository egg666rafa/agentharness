"""Five mechanisms: deterministic engineering verification, not learning-outcome eval."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from agentharness.learning import configure_mechanisms,current,prepare
from agentharness.learning_mechanisms import (check,upgrade_spec,prompt,verify_record,evidence_sources,
                                            context_payload,validate_record,validate_spec)
from agentharness.task_contract import freeze_contract,select_context,TaskProgress
from agentharness.sessions import ChatManager
from agentharness.chat_web import create_app
from agentharness.control import RunPaused
from conftest import ScriptedProvider,call,tool_reply,final
from test_learning import setup,record,send,settle


def spec_for(tmp_path,intent='chat'):
    m,sid,root=setup(tmp_path)
    configure_mechanisms(m,sid,True,'理解Agent循环与工具结果回填，不考预算边角题')
    if intent!='chat':
        state=current(m,sid);revision=state.pop('revision')
        state['active_question']=record()['question']
        if intent=='challenge':
            state['last_assessment']={'question':record()['question'],'answer':'日志不等于请求，结果需要进入下一次调用',
                                      'assessment':record('feedback')['assessment']}
        m.store.write('UPDATE learning_sessions SET state=? WHERE session_id=?',(json.dumps(state,ensure_ascii=False),sid))
    message={'chat':'请接着讲','answer':'/作答 日志不等于请求，结果需要进入下一次调用','challenge':'/质疑 第二项没有按原文判断'}[intent]
    return m,sid,root,prepare(m,sid,message)


def claim(spec,source=None):
    s=source or evidence_sources(spec)[0]
    return {'claim':'这是本次学习所依据的记录','source_id':s['id'],'sha256':s['sha256'],
            'start_line':s['start_line'],'end_line':s['start_line'],'quote':s['text'].splitlines()[0]}


def rec2(spec,action='question',source=None):
    r=record(action);r['version']=2;r['evidence']=[claim(spec,source)]
    if action=='question':r['question']['sources']=[r['evidence'][0]['source_id']]
    if action in {'feedback','revision'}:
        r['assessment']['items'][0]['answer_quote']='日志不等于请求'
        r['assessment']['items'][1]['answer_quote']='进入下一次调用'
    return r


def scripted(r,name='learning.json',reads=None):
    return ScriptedProvider([*(reads or []),tool_reply(call('save','write_file',path='outputs/'+name,content=json.dumps(r,ensure_ascii=False))),final('模型原始回复不能代替计分/证据')])


def test_task_contract_goal_context_and_freeze(tmp_path):
    m,sid,root,spec=spec_for(tmp_path)
    assert spec['version']==2 and spec['repair_attempts']==2
    assert spec['task']==freeze_contract('理解Agent循环与工具结果回填，不考预算边角题','chat')
    assert [c['id'] for c in spec['task']['criteria']]==['record','intent','frozen_rubric','provenance','answer_binding']
    body=prompt(spec)
    assert '任务账本' in body and '不考预算边角题' in body
    assert 'last_verification' not in body
    assert 'weaknesses' not in context_payload(spec) # only relevant recent state is projected
    assert current(m,sid)['goal']==spec['task']['goal']
    changed=copy.deepcopy(spec);changed['task']['goal']='改变目标'
    with pytest.raises(ValueError):validate_spec(changed)
    m.store.close()


@pytest.mark.parametrize('field,value',[
    ('source_id','not-read'),('sha256','0'*64),('start_line',False),('end_line',9000),('quote','伪造原文'),
    ('quote',''),('claim',''),('source_id',[]),
])
def test_exact_evidence_rejects_wrong_source_hash_line_and_quote(tmp_path,field,value):
    m,_,_,spec=spec_for(tmp_path);r=rec2(spec);r['evidence'][0][field]=value
    verdict=verify_record(r,spec,evidence_sources(spec))
    assert not verdict['passed']
    assert any(c['name']=='provenance' and c['status']=='FAIL' for c in verdict['checks'])
    m.store.close()


def test_missing_and_unbound_claims_rejected(tmp_path):
    m,_,_,spec=spec_for(tmp_path);r=rec2(spec)
    r['evidence']=[]
    assert not verify_record(r,spec,evidence_sources(spec))['passed']
    r=rec2(spec);r['question']['sources']=['s999']
    assert not verify_record(r,spec,evidence_sources(spec))['passed']
    m.store.close()


@pytest.mark.parametrize('quote',['参考答案不是用户写的','',None,True])
def test_awarded_score_requires_exact_user_answer_quote(tmp_path,quote):
    m,_,_,spec=spec_for(tmp_path,'answer');r=rec2(spec,'feedback')
    r['assessment']['items'][0]['answer_quote']=quote
    verdict=verify_record(r,spec,evidence_sources(spec))
    assert not verdict['passed']
    assert 'answer_binding' in [c['name'] for c in verdict['checks'] if c['status']=='FAIL']
    m.store.close()


def test_multi_check_feedback_and_zero_point_absence(tmp_path):
    m,_,_,spec=spec_for(tmp_path,'answer');r=rec2(spec,'feedback')
    r['assessment']['items'][0].update(points=0,answer_quote=None)
    assert verify_record(r,spec,evidence_sources(spec))['passed']
    r['assessment']['items'][1].update(points=10,answer_quote='捏造')
    r['evidence'][0]['quote']='捏造'
    verdict=verify_record(r,spec,evidence_sources(spec))
    failed={c['name'] for c in verdict['checks'] if c['status']=='FAIL'}
    assert {'frozen_rubric','provenance','answer_binding'}<=failed
    m.store.close()


def test_challenge_uses_old_answer_not_current_challenge_text(tmp_path):
    m,_,_,spec=spec_for(tmp_path,'challenge');r=rec2(spec,'revision')
    assert verify_record(r,spec,evidence_sources(spec))['passed']
    r['assessment']['items'][0]['answer_quote']='第二项没有按原文判断'
    assert not verify_record(r,spec,evidence_sources(spec))['passed']
    m.store.close()


def test_current_disk_change_does_not_forge_or_replace_frozen_proof(tmp_path):
    m,_,root,spec=spec_for(tmp_path);r=rec2(spec)
    source=evidence_sources(spec)[0]
    path=root/source['path'].split('workspace/',1)[1]
    path.write_text('已修改的当前磁盘',encoding='utf-8')
    assert verify_record(r,spec,evidence_sources(spec))['passed']
    r['evidence'][0]['quote']='已修改的当前磁盘'
    assert not verify_record(r,spec,evidence_sources(spec))['passed']
    m.store.close()


def test_paired_receipts_only_and_snapshot_exclusion(tmp_path):
    m,_,_,spec=spec_for(tmp_path)
    s=spec['state']['sources'][0]
    receipt={'id':'read-1','path':'workspace/extra.md','sha256':'f'*64,
             'lines':[{'line':7,'text':'真实读取片段'}],'total_lines':12}
    actual=evidence_sources(spec,[receipt])
    assert len(actual)==len(evidence_sources(spec))+1
    r=rec2(spec,source=actual[-1])
    assert not verify_record(r,spec,evidence_sources(spec))['passed']
    assert verify_record(r,spec,actual)['passed']
    assert evidence_sources(spec,[{**receipt,'path':'outputs/learning.json'}])==evidence_sources(spec)
    m.store.close()


def test_context_has_bounded_original_slices_not_all_history(tmp_path):
    m,_,_,spec=spec_for(tmp_path)
    # Add many irrelevant sources; unselected catalog entries aren't readable evidence.
    for i in range(12):
        spec['state']['sources'].append({'id':'long'+str(i),'path':'workspace/old/'+str(i)+'.md',
            'sha256':'c'*64,'start_line':1,'end_line':1,'total_lines':1,'text':'旧课程无关素材'*800})
    spec['context']=select_context(spec)
    assert spec['context']['source_chars']<=14000
    selected=context_payload(spec)['sources']
    assert sum(len('\n'.join(x['text'] for x in s['lines'])) for s in selected)<=14000
    excluded=next(s for s in spec['state']['sources'] if s['id'] not in spec['context']['source_ids'])
    r=rec2(spec,source=excluded)
    assert not verify_record(r,spec,evidence_sources(spec))['passed']
    m.store.close()


def test_progress_detects_ab_cycle_but_not_polling_or_new_pages():
    p=TaskProgress()
    for i in range(2):assert p.observe('read_file',{}, {'ok':True,'data':{'path':str(i),'sha256':str(i)}}) is None
    notes=[]
    for i in range(8):
        n=p.observe('read_file',{}, {'ok':True,'data':{'path':str(i%2),'sha256':str(i%2)}})
        if n:notes.append(n)
    assert [n['count'] for n in notes]==[4,8]
    before=copy.deepcopy(p.state)
    for _ in range(20):assert p.observe('process_status',{}, {'ok':True,'data':{}}) is None
    assert p.state==before
    assert p.observe('read_file',{}, {'ok':True,'data':{'path':'0','sha256':'0','lines':[{'line':20,'text':'下一页'}]}}) is None
    assert p.state['stalled']==0
    restored=TaskProgress(json.loads(json.dumps(p.state)));assert restored.state==p.state


def test_verification_progress_tracks_fixed_remaining_regression():
    p=TaskProgress()
    p.verify([{'name':'quote','status':'FAIL'},{'name':'score','status':'PASS'}])
    delta=p.verify([{'name':'quote','status':'PASS'},{'name':'score','status':'FAIL'}])
    assert delta['fixed']==['quote'] and delta['regressed']==['score'] and delta['remaining']==['score']
    repeated=p.verify([{'name':'quote','status':'PASS'},{'name':'score','status':'FAIL'}])
    assert repeated['no_improvement'] is True


def test_end_to_end_repair_grade_and_restart(tmp_path):
    async def run():
        m,sid,root,spec=spec_for(tmp_path)
        q=rec2(spec);bad=copy.deepcopy(q);bad['evidence'][0]['quote']='不存在的原文'
        scripts=[]
        scripts.append(ScriptedProvider([
            tool_reply(call('bad','write_file',path='outputs/learning.json',content=json.dumps(bad,ensure_ascii=False))),final('第一次'),
            tool_reply(call('fixed','write_file',path='outputs/learning-2.json',content=json.dumps(q,ensure_ascii=False))),final('修复')]))
        def factory(*_):return scripts.pop(0)
        m.factory=factory;await m.start()
        try:
            t=await send(m,sid,'请出题','five-question')
            state=current(m,sid)
            assert state['phase']=='awaiting_answer' and state['last_assessment'] is None
            assert all(c['status']=='PASS' for c in state['last_verification']['checks'])
            assert state['last_verification']['progress']['fixed']==['provenance']
            assert '已核对的原文依据' in t['response']
        finally:await m.close()
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        try:
            assert current(m,sid)['active_question']==q['question']
            frozen=prepare(m,sid,'/作答 日志不等于请求，结果需要进入下一次调用')
            feedback=rec2(frozen,'feedback')
            scripts.append(scripted(feedback))
            t=await send(m,sid,'/作答 日志不等于请求，结果需要进入下一次调用','five-answer')
            state=current(m,sid)
            assert state['last_assessment']['score']==9
            assert '本轮任务与程序核验' in t['response']
            assert 'answer_binding: PASS' in t['response']
            assert not list(root.glob('**/learning*.json'))
        finally:await m.close()
    asyncio.run(run())


def test_actual_read_evidence_survives_question_into_next_turn(tmp_path):
    async def run():
        m,sid,root,spec=spec_for(tmp_path)
        raw='新原文，工具结果需回填再发请求。\n';(root/'extra.md').write_text(raw,encoding='utf-8')
        sha=hashlib.sha256((root/'extra.md').read_bytes()).hexdigest()
        source={'id':'read:actual','path':'workspace/extra.md','sha256':sha,'start_line':1,'end_line':1,'text':raw.strip()}
        q=rec2(spec,source=source)
        m.factory=lambda *_:scripted(q,reads=[tool_reply(call('actual','read_file',path='workspace/extra.md',start_line=1,max_lines=80))])
        await m.start()
        try:
            t=await send(m,sid,'请出题','five-read-question')
            state=current(m,sid)
            assert any(s['id']=='read:actual' for s in state['sources'])
            next_spec=prepare(m,sid,'/作答 日志不等于请求，结果需要进入下一次调用')
            assert 'read:actual' in next_spec['context']['source_ids']
            proof=rec2(next_spec,'feedback',next(s for s in evidence_sources(next_spec) if s['id']=='read:actual'))
            assert verify_record(proof,next_spec,evidence_sources(next_spec))['passed']
        finally:await m.close()
    asyncio.run(run())


def test_pause_after_source_read_restores_proof_and_budget(tmp_path):
    async def run():
        m,sid,root,spec=spec_for(tmp_path)
        raw='真实材料\n';(root/'extra.md').write_text(raw,encoding='utf-8')
        source={'id':'read:actual','path':'workspace/extra.md','sha256':hashlib.sha256((root/'extra.md').read_bytes()).hexdigest(),
                'start_line':1,'end_line':1,'text':raw.strip()}
        q=rec2(spec,source=source)
        m.factory=lambda *_:ScriptedProvider([tool_reply(call('actual','read_file',path='workspace/extra.md',start_line=1,max_lines=80))])
        def event(tid,e):
            if e['type']=='tool_result':raise RunPaused()
        m.on_event=event;await m.start()
        t=m.submit(sid,'请出题','five-paused')
        row=await settle(m,t['id']);assert row['state']=='PAUSED'
        assert current(m,sid)['last_assessment'] is None
        await m.close()
        m=ChatManager(tmp_path/'chat',lambda *_:scripted(q));await m.start()
        try:
            m.resume(t['id']);row=await settle(m,t['id'])
            assert row['state']=='COMPLETED',row
            assert row['resume_count']==1 and row['tool_calls']==2 and row['model_calls']==3
            assert current(m,sid)['last_verification']['evidence'][0]['source_id']=='read:actual'
            cp=json.loads((m.path(t['id'])/'checkpoint.json').read_text(encoding='utf-8'))
            assert cp['task_progress']['observations']==2
        finally:await m.close()
    asyncio.run(run())


def test_configure_goal_and_http_reject_pending_goal_change(tmp_path):
    m,sid,_=setup(tmp_path)
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as c:
        c.get('/');url=f'/api/sessions/{sid}/learning';h={'X-AgentHarness':'local'}
        result=c.post(url,json={'strengthened':True,'goal':'学习上下文组织'},headers=h)
        assert result.status_code==200,result.text
        assert result.json()['learning']['strengthened'] is True
        state=current(m,sid);state.pop('revision');state['active_question']=record()['question']
        m.store.write('UPDATE learning_sessions SET state=? WHERE session_id=?',(json.dumps(state,ensure_ascii=False),sid))
        response=c.post(url,json={'goal':'切换目标'},headers=h)
        assert response.status_code==400
        assert current(m,sid)['goal']=='学习上下文组织'


def test_newest_invalid_version_does_not_fallback(tmp_path):
    m,_,_,spec=spec_for(tmp_path);out=tmp_path/'outputs';out.mkdir()
    (out/'learning.json').write_text(json.dumps(rec2(spec)),encoding='utf-8')
    (out/'learning-3.json').write_text('broken',encoding='utf-8')
    assert not check(spec,out)['passed']
    m.store.close()


def test_repair_exhaustion_never_commits_or_resets_budget(tmp_path):
    async def run():
        m,sid,_,spec=spec_for(tmp_path)
        bad=rec2(spec);bad['evidence'][0]['quote']='invented'
        replies=[]
        for i,name in enumerate(('learning.json','learning-2.json','learning-3.json')):
            replies.extend([tool_reply(call('save'+str(i),'write_file',path='outputs/'+name,content=json.dumps(bad,ensure_ascii=False))),final('done')])
        m.factory=lambda *_:ScriptedProvider(replies);await m.start()
        try:
            t=m.submit(sid,'请出题','five-exhaustion');row=await settle(m,t['id'])
            assert row['state']=='FAILED' and row['reason']=='artifact_verification_failed'
            summary=json.loads((m.path(t['id'])/'summary.json').read_text(encoding='utf-8'))
            assert summary['delivery_state']['repairs']==2 and summary['delivery_state']['attempts']==3
            assert row['model_calls']==6 and row['tool_calls']==3
            assert current(m,sid)['active_question'] is None
            assert not m.store.rows('SELECT * FROM learning_events')
        finally:await m.close()
    asyncio.run(run())


def test_cancel_after_candidate_write_does_not_commit(tmp_path):
    async def run():
        m,sid,_,spec=spec_for(tmp_path);m.factory=lambda *_:scripted(rec2(spec))
        def event(tid,e):
            if e['type']=='tool_result' and e['tool']=='write_file':m.cancel(tid)
        m.on_event=event;await m.start()
        try:
            t=m.submit(sid,'请出题','five-cancel');row=await settle(m,t['id'])
            assert row['state']=='CANCELLED'
            assert (m.path(t['id'])/'artifacts/learning.json').is_file()
            assert current(m,sid)['last_assessment'] is None and current(m,sid)['active_question'] is None
            assert not m.store.rows('SELECT * FROM learning_events')
        finally:await m.close()
    asyncio.run(run())


def test_cycle_reminder_waits_full_batch_and_survives_resume(tmp_path):
    async def run():
        m,sid,_,spec=spec_for(tmp_path)
        # Two distinct observations, then four repeats form an A/B loop.
        reads=[call('loop'+str(i),'read_file',path='workspace/'+('README.md' if i%2==0 else 'ROADMAP.md'),start_line=1,max_lines=1) for i in range(6)]
        m.factory=lambda *_:ScriptedProvider([tool_reply(*reads)])
        def event(tid,e):
            if e['type']=='tool_result' and e['call_id']=='loop5':raise RunPaused()
        m.on_event=event;await m.start()
        t=m.submit(sid,'请出题','five-cycle-resume');row=await settle(m,t['id'])
        assert row['state']=='PAUSED' and row['tool_calls']==6
        cp=json.loads((m.path(t['id'])/'checkpoint.json').read_text(encoding='utf-8'))
        assert cp['task_progress']['stalled']==4 and len(cp['task_progress_notes'])==1
        assert not any('[任务进展提醒]' in str(x.get('content')) for x in cp['messages'])
        await m.close()
        m=ChatManager(tmp_path/'chat',lambda *_:scripted(rec2(spec)));await m.start()
        try:
            m.resume(t['id']);row=await settle(m,t['id'])
            assert row['state']=='COMPLETED' and row['tool_calls']==7 and row['model_calls']==3
            cp=json.loads((m.path(t['id'])/'checkpoint.json').read_text(encoding='utf-8'))
            notes=[i for i,x in enumerate(cp['messages']) if x.get('role')=='user' and '[任务进展提醒]' in str(x.get('content'))]
            assert len(notes)==1
            previous=cp['messages'][notes[0]-6:notes[0]]
            assert [x.get('tool_call_id') for x in previous]==['loop'+str(i) for i in range(6)]
            assert cp['task_progress']['observations']==3
        finally:await m.close()
    asyncio.run(run())


def test_strengthened_request_replay_does_not_mutate_contract(tmp_path):
    m,sid,_=setup(tmp_path)
    first=m.submit(sid,'/学习 强化','five-replay-id')
    state=current(m,sid)
    assert m.submit(sid,'/学习 强化','five-replay-id')['id']==first['id']
    assert current(m,sid)==state
    m.cancel(first['id']);m.store.close()


def test_structure_failure_does_not_claim_unrun_checks_pass(tmp_path):
    m,_,_,spec=spec_for(tmp_path)
    result=verify_record({'version':2},spec,evidence_sources(spec))
    assert not result['passed'] and result['checks']==[{'name':'record','status':'FAIL','code':'record','detail':'顶层仅接受version/action/message/question/assessment/evidence六字段'}]
    m.store.close()


def test_model_context_contains_host_numbered_exact_lines(tmp_path):
    m,_,_,spec=spec_for(tmp_path)
    payload=context_payload(spec)
    original={s['id']:s for s in spec['state']['sources']}
    for s in payload['sources']:
        assert 'text' not in s  # one representation, not duplicated full text
        assert s['lines']==[{'line':original[s['id']]['start_line']+i,'text':text}
                            for i,text in enumerate(original[s['id']]['text'].splitlines())]
    assert '不得只在message里写题目' in prompt(spec)
    m.store.close()


def test_task_history_archives_past_tool_arguments_without_touching_current_batch(tmp_path):
    from agentharness.learning_mechanisms import model_history
    from agentharness.context import ContextManager
    context=ContextManager(tmp_path)
    history=[{'role':'system','content':'冻结当前题、原答与标准'},
             {'role':'user','content':'保持一种特殊约束'},
             {'role':'assistant','content':None,'tool_calls':[call('old','write_file',path='outputs/learning.json',content='旧材料'*5000)]},
             {'role':'tool','tool_call_id':'old','content':'{"ok":true}'},
             {'role':'assistant','content':'上轮结果'},
             {'role':'user','content':'当前请求'},
             {'role':'assistant','content':None,'tool_calls':[call('now','read_file',path='workspace/a.md')]},
             {'role':'tool','tool_call_id':'now','content':'当前原文'}]
    original=copy.deepcopy(history)
    projected=model_history(history,5,context.archive)
    assert history==original and projected[2:]==history[5:]
    assert len(json.dumps(projected,ensure_ascii=False))<len(json.dumps(history,ensure_ascii=False))/10
    note=json.loads(projected[1]['content'])
    assert len(note['refs'])==4
    restored=[json.loads((context.root/(ref+'.txt')).read_text(encoding='utf-8')) for ref in note['refs']]
    assert restored==history[1:5]
    assert model_history(history,5,context.archive)==projected


def test_context_prefers_goal_card_and_reserves_frozen_question_sources(tmp_path):
    m,_,_,spec=spec_for(tmp_path)
    sources=[{'id':str(i),'path':'workspace/'+name,'sha256':'f'*64,'start_line':1,'end_line':1,'text':text}
             for i,(name,text) in enumerate([
                ('ROADMAP.md','当前路线'*300),('AI-FOUNDATION-PROTOCOL.md','当前规则'*200),
                ('learning-records/0057-工具结果回填.md','工具结果回填'*150),
                ('learning-records/滚动记录.md','其他历史讨论'*600),
                ('learning-records/00_索引.md','旧目录'*400)])]
    spec['state']['sources']=sources;selected=select_context(spec)
    assert selected['source_chars']<=4000 and '2' in selected['source_ids']
    # A frozen question keeps its provided source even when larger than default,
    # without silently widening the hard cap or dropping the original evidence.
    sources[2]['text']='真实材料'*1200;spec['state']['active_question']={'sources':['2']}
    selected=select_context(spec)
    assert selected['source_ids']==['2'] and selected['max_source_chars']==4800
    sources[2]['text']='巨大来源'*4000
    with pytest.raises(ValueError,match='上限'):select_context(spec)
    m.store.close()

"""Learning workflow tests use protocol doubles, never imply teaching/model accuracy."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from agentharness.sessions import ChatManager
from agentharness.chat_web import create_app
from agentharness.learning import (configure,current,prepare,validate_record,source_snapshot,
                                  check,read_record,finish)
from agentharness.persistence import load_checkpoint
from agentharness.tools import ToolFailure
from conftest import ScriptedProvider,call,tool_reply,final


def sources(tmp_path):
    root=tmp_path/'workspace'; records=root/'learning-records';records.mkdir(parents=True)
    (root/'README.md').write_text('# 学习入口\n只读资料\n',encoding='utf-8')
    (root/'ROADMAP.md').write_text('# 当前课\n累计7/7，当日1题；0056未收口\n',encoding='utf-8')
    (root/'AI-FOUNDATION-PROTOCOL.md').write_text('# 本线规则\n提示后不算独立通过\n',encoding='utf-8')
    (records/'00_AI专业学习知识库索引.md').write_text('# 当前\n0056进行中，0044以当前版为准\n',encoding='utf-8')
    (records/'0056-current.md').write_text('# 0056\n10/10但有注释提示，没有用户运行证据\n',encoding='utf-8')
    (records/'0044-old.md').write_text('status: superseded\n本卡待答（失效）\n',encoding='utf-8')
    (records/'0044-current.md').write_text('# 0044\n当前版\n',encoding='utf-8')
    (records/'2026-10-19_AI全栈系统设计与交付判断-01.md').write_text('# 当前\n待答：为何日志不等于模型输入？\n',encoding='utf-8')
    return root


def setup(tmp_path,factory=None):
    root=sources(tmp_path)
    m=ChatManager(tmp_path/'chat',factory or (lambda *_:pytest.fail('No model expected')))
    w=m.bind_workspace(str(root)); s=m.create_session(w['id'])
    return m,s['id'],root


def record(action='question'):
    return {'version':1,'action':action,'message':'先结合资料解释。',
       'question':{'id':'q1','text':'为何工具日志不等于模型收到内容？',
           'rubric':[{'id':'r1','criterion':'区分日志与模型输入','max_points':6},
                     {'id':'r2','criterion':'说明下一次请求','max_points':4}], 'sources':['s1']} if action=='question' else None,
       'assessment':{'question_id':'q1','items':[{'id':'r1','points':6,'reason':'说明了日志不是请求'},
                                              {'id':'r2','points':3,'reason':'尚缺一处连接'}],
                      'reference_answer':'工具结果需要进入下一次模型请求。','weaknesses':['区分本地回填与发送']} if action in {'feedback','revision'} else None}


def provider(rec):
    return ScriptedProvider([tool_reply(call('save','write_file',path='outputs/learning.json',content=json.dumps(rec,ensure_ascii=False))),final('原模型回复不能代替程序计分')])


async def settle(m,tid):
    for _ in range(500):
        row=m.turn(tid)
        if row['state'] not in {'QUEUED','RUNNING'}:return row
        await asyncio.sleep(.01)
    pytest.fail('turn did not settle')


async def send(m,sid,message,request):
    t=m.submit(sid,message,request)
    row=await settle(m,t['id'])
    assert row['state']=='COMPLETED',row
    return row


def test_import_preserves_original_status_and_skips_replaced_card(tmp_path):
    m,sid,root=setup(tmp_path)
    before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*.md')}
    state=configure(m,sid)
    assert state['active_question'] is None and state['last_assessment'] is None
    assert any('10/10' in s['text'] and '没有用户运行' in s['text'] for s in state['sources'])
    assert not any(s['path'].endswith('0044-old.md') for s in state['sources'])
    assert any('忽略' in n for n in state['notices'])
    assert before=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*.md')}
    m.store.close()


def test_two_unmarked_current_cards_are_rejected(tmp_path):
    m,sid,root=setup(tmp_path)
    (root/'learning-records/0044-extra.md').write_text('# extra',encoding='utf-8')
    with pytest.raises(ValueError,match='多个'):configure(m,sid)
    assert current(m,sid) is None
    m.store.close()


@pytest.mark.parametrize('base',['../secret','C:/private','.codex','learning-records/../..'])
def test_source_path_boundary(tmp_path,base):
    m,sid,_=setup(tmp_path)
    with pytest.raises((ValueError,ToolFailure)):
        source_snapshot(m,sid,base)
    assert current(m,sid) is None
    m.store.close()


def test_full_cycle_restart_discussion_grade_revision_and_idempotency(tmp_path):
    async def run():
        scripts=iter([record(),record('discussion'),record('feedback'),record('revision')])
        factory=lambda *_:provider(next(scripts))
        m,sid,root=setup(tmp_path,factory);await m.start()
        try:
            q=await send(m,sid,'/学习 接续','learning-start')
            assert '尚无成绩' in q['response']
            assert current(m,sid)['phase']=='awaiting_answer'
            assert current(m,sid)['last_assessment'] is None
            original=m.submit(sid,'/学习 接续','learning-start')
            assert original['id']==q['id'] and current(m,sid)['revision']==1
        finally:await m.close()
        # Actual manager/database reopen, not merely loading the Python object again.
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        try:
            assert current(m,sid)['active_question']['id']=='q1'
            assert current(m,sid)['last_assessment'] is None
            await send(m,sid,'先解释一下区别','learning-discuss')
            assert current(m,sid)['assisted'] is True
            assert current(m,sid)['last_assessment'] is None
            answer='因为日志与实际发送的请求不同；需要下一次调用。'
            graded=await send(m,sid,'/作答 '+answer,'learning-answer')
            assessment=current(m,sid)['last_assessment']
            assert assessment['answer']==answer and assessment['score']==9
            assert assessment['evidence']=='期间有追问、讨论或重复提交，不认定无提示独立作答'
            assert answer in graded['response'] and '9/10' in graded['response']
            await send(m,sid,'/质疑 我认为第二项也答到了','learning-challenge')
            assert current(m,sid)['last_assessment']['answer']==answer
            assert len(m.store.rows('SELECT * FROM learning_events'))==4
            frozen=json.loads(m.turn(graded['id'])['preferences'])['delivery']
            assert frozen['state']['active_question']['rubric'][0]['max_points']==6
            assert not list(root.glob('**/learning.json'))
        finally:await m.close()
    asyncio.run(run())


def make_spec(tmp_path,intent='chat'):
    m,sid,_=setup(tmp_path);configure(m,sid)
    state=current(m,sid)
    if intent!='chat':
        state['active_question']=record()['question']
        state['last_assessment']={'question':record()['question']} if intent=='challenge' else None
    spec={'kind':'learning','version':1,'revision':0,'intent':intent,'user_message':'/作答 原话',
          'state':state,'repair_attempts':1}
    return m,sid,spec


@pytest.mark.parametrize('mutate',[
    lambda r:r.update(action='feedback',question=None,assessment=record('feedback')['assessment']),
    lambda r:r.update(assessment=record('feedback')['assessment']),
    lambda r:r.update(total=10),
    lambda r:r['question'].update(sources=['invented']),
    lambda r:r['question']['rubric'][0].update(max_points=True),
    lambda r:r['question']['rubric'][0].update(max_points=10),
    lambda r:r['question']['rubric'][1].update(id='r1'),
])
def test_reject_phantom_score_source_and_invalid_rubric(tmp_path,mutate):
    m,_,spec=make_spec(tmp_path);r=record();mutate(r)
    with pytest.raises(ValueError):validate_record(r,spec)
    m.store.close()


@pytest.mark.parametrize('mutate',[
    lambda r:r['assessment']['items'][0].update(points=7),
    lambda r:r['assessment']['items'][0].update(points=True),
    lambda r:r['assessment'].update(question_id='different'),
    lambda r:r.update(question=record()['question']),
    lambda r:r['assessment'].update(items=[]),
])
def test_scoring_uses_frozen_rubric(tmp_path,mutate):
    m,_,spec=make_spec(tmp_path,'answer');r=record('feedback');mutate(r)
    with pytest.raises(ValueError):validate_record(r,spec)
    m.store.close()


def test_invalid_model_record_fails_without_learning_event(tmp_path):
    async def run():
        # Both attempts return no required artifact; no pretend success/grade.
        m,sid,_=setup(tmp_path,lambda *_:ScriptedProvider([final('你已掌握，10分'),final('依然口头确认')]))
        await m.start()
        try:
            t=m.submit(sid,'/学习 接续','learning-invalid')
            row=await settle(m,t['id'])
            assert row['state']=='FAILED'
            assert current(m,sid)['revision']==0
            assert m.store.rows('SELECT * FROM learning_events')==[]
        finally:await m.close()
    asyncio.run(run())


def test_learning_serializes_pending_turn_and_request_retry(tmp_path):
    m,sid,_=setup(tmp_path)
    a=m.submit(sid,'/学习 接续','learning-queued')
    assert m.submit(sid,'/学习 接续','learning-queued')['id']==a['id']
    with pytest.raises(ValueError,match='排队'):m.submit(sid,'重复开始','learning-queued2')
    with pytest.raises(ValueError,match='排队'):configure(m,sid,enabled=False)
    m.cancel(a['id'])
    assert current(m,sid)['revision']==0
    assert not m.store.rows('SELECT * FROM learning_events')
    m.store.close()


def test_no_answer_no_grade_and_no_external_learning_contract(tmp_path):
    m,sid,_=setup(tmp_path)
    configure(m,sid)
    with pytest.raises(ValueError,match='待答题'):m.submit(sid,'/作答 伪造','learning-noquestion')
    with pytest.raises(ValueError,match='讲评'):m.submit(sid,'/质疑 分数','learning-noreview')
    with pytest.raises(ValueError,match='宿主'):m.submit(sid,'test','learning-forged',delivery={'kind':'learning'})
    m.store.close()


def test_http_enable_and_status_use_existing_origin_boundary(tmp_path):
    m,sid,_=setup(tmp_path)
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as c:
        url=f'/api/sessions/{sid}/learning'
        assert c.post(url,json={}).status_code==403
        c.get('/')
        assert c.post(url,json={},headers={'X-AgentHarness':'local'}).status_code==200
        result=c.get(url).json()
        assert result['learning']['phase']=='ready' and result['events']==[]
        assert c.post(url,json={'enabled':'false'},headers={'X-AgentHarness':'local'}).status_code==400
        assert c.post(url,json={'enabled':False},headers={'X-AgentHarness':'local'}).json()['learning']['enabled'] is False


def test_duplicate_json_keys_rejected(tmp_path):
    m,_,spec=make_spec(tmp_path)
    out=tmp_path/'out';out.mkdir()
    (out/'learning.json').write_text('{"version":1,"version":1}',encoding='utf-8')
    assert not check(spec,out)['passed']
    m.store.close()


def test_pause_after_artifact_restart_resume_does_not_replay_write(tmp_path):
    from agentharness.control import RunPaused
    async def run():
        m,sid,_=setup(tmp_path,lambda *_:provider(record()))
        triggered=False
        def event(tid,e):
            nonlocal triggered
            if e['type']=='tool_result' and not triggered:
                triggered=True
                raise RunPaused()
        m.on_event=event
        await m.start()
        t=m.submit(sid,'/学习 接续','learning-pause')
        row=await settle(m,t['id'])
        assert row['state']=='PAUSED'
        target=m.path(t['id'])/'artifacts/learning.json'; stamp=target.stat().st_mtime_ns
        assert current(m,sid)['revision']==0
        await m.close()
        resumed=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final('结束')]))
        await resumed.start()
        try:
            resumed.resume(t['id'])
            row=await settle(resumed,t['id'])
            assert row['state']=='COMPLETED',row
            assert row['resume_count']==1 and row['tool_calls']==1 and row['model_calls']==2
            assert target.stat().st_mtime_ns==stamp
            assert current(resumed,sid)['revision']==1
            assert len(resumed.store.rows('SELECT * FROM learning_events'))==1
            summary=json.loads((resumed.path(t['id'])/'summary.json').read_text())
            resumed._finish(t['id'],summary)
            assert len(resumed.store.rows('SELECT * FROM learning_events'))==1
        finally:await resumed.close()
    asyncio.run(run())


def test_cancelled_discussion_does_not_erase_possible_hint_exposure(tmp_path):
    async def run():
        m,sid,_=setup(tmp_path,lambda *_:provider(record()));await m.start()
        try:
            await send(m,sid,'/学习 接续','learning-initial')
            t=m.submit(sid,'请解释这道题','learning-hintcancel')
            assert current(m,sid)['assisted'] is True
            m.cancel(t['id'])
            assert current(m,sid)['active_question']['id']=='q1'
            assert current(m,sid)['last_assessment'] is None
            assert len(m.store.rows('SELECT * FROM learning_events'))==1
        finally:await m.close()
    asyncio.run(run())


def test_post_verification_file_drift_does_not_commit_learning(tmp_path):
    async def run():
        m,sid,_=setup(tmp_path,lambda *_:provider(record()));await m.start()
        def event(tid,e):
            if e['type']=='run_finished' and e.get('state')=='COMPLETED':
                (m.path(tid)/'artifacts/learning.json').write_text(json.dumps(record('discussion')),encoding='utf-8')
        m.on_event=event
        try:
            t=m.submit(sid,'/学习 接续','learning-drift')
            row=await settle(m,t['id'])
            assert row['state']=='FAILED',row
            assert current(m,sid)['revision']==0
            assert m.store.rows('SELECT * FROM learning_events')==[]
        finally:await m.close()
    asyncio.run(run())


def test_inplace_artifact_repair_is_rejected_without_state_commit(tmp_path):
    async def run():
        bad=record();bad['message_note']='not allowed'
        raw=json.dumps(bad,ensure_ascii=False)
        fixed=json.dumps(record(),ensure_ascii=False)
        sha=hashlib.sha256(raw.encode('utf-8')).hexdigest()
        script=[tool_reply(call('save','write_file',path='outputs/learning.json',content=raw)),final('提交'),
                tool_reply(call('read','read_file',path='outputs/learning.json',start_line=1,max_lines=80)),
                tool_reply(call('fix','edit_file',source_path='outputs/learning.json',output_path='outputs/learning.json',
                                expected_sha256=sha,old_text=raw,new_text=fixed)),final('修复提交')]
        m,sid,_=setup(tmp_path,lambda *_:ScriptedProvider(script));await m.start()
        try:
            t=m.submit(sid,'/学习 接续','learning-repair')
            row=await settle(m,t['id'])
            # outputs are immutable, so editing in-place is deliberately NOT allowed.
            # The host must never turn this failed correction into a successful record.
            assert row['state']!='COMPLETED'
            assert current(m,sid)['revision']==0
        finally:await m.close()
    asyncio.run(run())


def test_host_feedback_drives_new_version_repair_before_commit(tmp_path):
    async def run():
        bad=record();bad['message_note']='not allowed'
        script=[tool_reply(call('save','write_file',path='outputs/learning.json',content=json.dumps(bad))),final('提交'),
                tool_reply(call('fix','write_file',path='outputs/learning-2.json',content=json.dumps(record()))),final('修复提交')]
        m,sid,_=setup(tmp_path,lambda *_:ScriptedProvider(script));await m.start()
        try:
            t=m.submit(sid,'/学习 接续','learning-repair-new')
            row=await settle(m,t['id'])
            assert row['state']=='COMPLETED',row
            assert current(m,sid)['revision']==1
            summary=json.loads((m.path(t['id'])/'summary.json').read_text(encoding='utf-8'))
            assert summary['delivery_state']['repairs']==1
            assert (m.path(t['id'])/'artifacts/learning.json').is_file()
            assert (m.path(t['id'])/'artifacts/learning-2.json').is_file()
        finally:await m.close()
    asyncio.run(run())


def test_invalid_latest_artifact_does_not_fall_back_to_old_valid_one(tmp_path):
    m,_,spec=make_spec(tmp_path)
    out=tmp_path/'out';out.mkdir()
    (out/'learning.json').write_text(json.dumps(record()),encoding='utf-8')
    (out/'learning-2.json').write_text('{broken',encoding='utf-8')
    assert not check(spec,out)['passed']
    m.store.close()


def test_failed_answer_then_retry_never_becomes_independent_evidence(tmp_path):
    async def run():
        scripts=iter([provider(record()),ScriptedProvider([final('参考答案已经流出'),final('仍没有合法记录')]),provider(record('feedback'))])
        m,sid,_=setup(tmp_path,lambda *_:next(scripts));await m.start()
        try:
            await send(m,sid,'/学习 接续','learning-attempt-start')
            t=m.submit(sid,'/作答 首次回答','learning-attempt-failed')
            failed=await settle(m,t['id'])
            assert failed['state']=='FAILED'
            assert current(m,sid)['answer_attempts']==1
            assert current(m,sid)['last_assessment'] is None
            await send(m,sid,'/作答 第二次回答','learning-attempt-retry')
            state=current(m,sid)
            assert state['answer_attempts']==2
            assert '不认定无提示' in state['last_assessment']['evidence']
        finally:await m.close()
    asyncio.run(run())

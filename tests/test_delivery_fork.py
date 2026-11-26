"""Focused host-level checks; scripted providers are explicitly not Live evaluations."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.control import RunPaused
from agentharness.delivery import validate, check
from agentharness.persistence import load_checkpoint, atomic_json
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider, call, tool_reply, final

SPEC={'path':'outputs/report.md','headings':['# 总结','## 下一步']}
TEXT='# 总结\n完成的内容\n## 下一步\n继续核验'

def manager(path,factory=None,**kw):
    return ChatManager(path,factory or (lambda *_:ScriptedProvider([final('done')])),**kw)

async def wait(m,key,states=('COMPLETED','FAILED','PAUSED','CANCELLED','LIMITED')):
    for _ in range(1000):
        t=m.turn(key)
        if t['state'] in states:return t
        await asyncio.sleep(.01)
    raise AssertionError('did not finish')

def writer(text=TEXT):
    return ScriptedProvider([tool_reply(call('write','write_file',path='outputs/report.md',content=text)),final('口头完成')])

@pytest.mark.parametrize('bad',[{}, {'path':'workspace/x.md','headings':[]}, {'path':'outputs/../x.md','headings':[]},
 {'path':'outputs/.hidden.md','headings':[]},{'path':'outputs/NUL.md','headings':[]}, {'path':'outputs/x.md','headings':['总结']},
 {'path':'outputs/x.md','headings':['# 同名','# 同名']}, {'path':'outputs/x.md','headings':['# A\n## B']}])
def test_contract_validation(bad):
    with pytest.raises(ValueError):validate(bad)

@pytest.mark.parametrize('text,ok',[ (TEXT,True), ('# 总结\n````md\n## 下一步\n````',False),
 ('# 总结\n~~~\n## 下一步\n~~~',False), ('# 总结\n> ## 下一步',False),
 ('# 总结\n### 下一步',False), ('# 总结 #\n## 下一步 ##',True), ('',False)])
def test_exact_headings_not_mentioned_or_fenced(tmp_path,text,ok):
    (tmp_path/'report.md').write_text(text,encoding='utf-8')
    result=check(SPEC,tmp_path)
    assert result['passed'] is ok
    assert result['status']==('PASS' if ok else 'FAIL')

@pytest.mark.parametrize('kind',['missing','binary','oversize'])
def test_file_read_failures(tmp_path,kind):
    if kind=='binary':(tmp_path/'report.md').write_bytes(b'\xff\xfe')
    if kind=='oversize':(tmp_path/'report.md').write_bytes(b'a'*262145)
    assert check(SPEC,tmp_path)['status']=='FAIL'

@pytest.mark.parametrize('text,expected',[(TEXT,'COMPLETED'),('# 总结\n缺少后半部分','FAILED'),(None,'FAILED')])
def test_contract_checks_actual_files_and_persists(tmp_path,text,expected):
    providers=[]
    def factory(*_):
        p=writer(text) if text is not None else ScriptedProvider([final('已完成所有要求')]);providers.append(p);return p
    async def run():
        m=manager(tmp_path/'chat',factory);s=m.create_session();t=m.submit(s['id'],'请交付','delivery-001',delivery=SPEC)
        SPEC['headings'].append('## MUTATION')
        try:
            await m.start();r=await wait(m,t['id']);assert r['state']==expected
            d=m.detail(s['id'])['turns'][0];assert d['verification']['status']==('PASS' if expected=='COMPLETED' else 'FAIL')
            assert d['delivery']['headings']==['# 总结','## 下一步']
            assert '# 总结' in providers[0].requests[0][0]['content']
            assert load_checkpoint(m.path(t['id']))['delivery']['headings']==['# 总结','## 下一步']
        finally:SPEC['headings'].pop();await m.close()
    asyncio.run(run())


def test_contract_optional_and_idempotency(tmp_path):
    m=manager(tmp_path/'chat');s=m.create_session();t=m.submit(s['id'],'hi','delivery-dedup',delivery=SPEC)
    assert m.submit(s['id'],'hi','delivery-dedup',delivery=copy.deepcopy(SPEC))['id']==t['id']
    with pytest.raises(ValueError,match='delivery'):m.submit(s['id'],'hi','delivery-dedup')
    ordinary=m.submit(s['id'],'普通问答','ordinary-001');assert json.loads(ordinary['preferences'])['delivery'] is None
    m.store.close()


def test_contract_pause_restart_uses_same_conditions_and_no_second_write(tmp_path):
    paused=False;providers=[]
    def factory(turn,_):
        p=ScriptedProvider([final('恢复后结束')]) if turn['resume'] else writer();providers.append(p);return p
    def event(_,e):
        nonlocal paused
        if e['type']=='tool_result' and not paused:paused=True;raise RunPaused()
    async def run():
        m=manager(tmp_path/'chat',factory,on_event=event);s=m.create_session();t=m.submit(s['id'],'交付','delivery-pause',delivery=SPEC)
        await m.start();assert (await wait(m,t['id']))['state']=='PAUSED'
        assert m.detail(s['id'])['turns'][0]['verification']['status']=='NOT_RUN'
        before=load_checkpoint(m.path(t['id']));await m.close()
        m=manager(tmp_path/'chat',factory);await m.start();m.resume(t['id']);r=await wait(m,t['id'])
        assert r['state']=='COMPLETED' and r['tool_calls']==1 and r['model_calls']==2
        assert load_checkpoint(m.path(t['id']))['delivery']==before['delivery']==SPEC
        assert m.detail(s['id'])['turns'][0]['verification']['status']=='PASS'
        await m.close()
    asyncio.run(run())


def test_contract_cancel_after_write_is_not_pass(tmp_path):
    def event(key,e):
        if e['type']=='tool_result':m.cancel(key)
    async def run():
        nonlocal m
        m=manager(tmp_path/'chat',lambda *_:writer(),on_event=event);s=m.create_session();t=m.submit(s['id'],'交付','delivery-cancel',delivery=SPEC)
        await m.start();assert (await wait(m,t['id']))['state']=='CANCELLED'
        d=m.detail(s['id'])['turns'][0];assert d['verification']['status']=='NOT_RUN'
        assert (m.path(t['id'])/'artifacts/report.md').is_file();await m.close()
    m=None;asyncio.run(run())


def test_fork_fixed_prefix_restart_independent_work_and_original_unchanged(tmp_path):
    providers=[]
    def factory(t,_):
        p=writer() if t['message']=='first' else ScriptedProvider([final('reply-'+t['message'])]);providers.append(p);return p
    async def run():
        m=manager(tmp_path/'chat',factory);s=m.create_session(mode='creator')
        t=m.submit(s['id'],'first','parent-first');await m.start();await wait(m,t['id'])
        work=m.work_root(s['id']);(work/'draft.txt').write_text('PARENT_WORK')
        original=(m.path(t['id'])/'messages.json').read_bytes()
        later=m.submit(s['id'],'LATER_MUST_NOT_LEAK','parent-later');await wait(m,later['id'])
        child=m.fork(s['id'],t['id'],'fork-request1')
        assert len(providers)==2 and not m.store.rows('SELECT * FROM turns WHERE session_id=?',(child['id'],))
        assert m.fork(s['id'],t['id'],'fork-request1')['id']==child['id']
        d=m.detail(child['id']);assert len(d['turns'])==1 and d['turns'][0]['inherited']
        assert d['totals']['model_calls']==0 and d['session']['fork']['work_policy']=='empty_independent'
        assert not list(m.work_root(child['id']).iterdir())
        (m.work_root(child['id'])/'draft.txt').write_text('CHILD_WORK')
        assert (work/'draft.txt').read_text()=='PARENT_WORK'
        with pytest.raises(ValueError):m.fork(s['id'],later['id'],'fork-request1')
        await m.close()
        m=manager(tmp_path/'chat',factory);await m.start();n=m.submit(child['id'],'child-followup','child-next');r=await wait(m,n['id'])
        assert r['state']=='COMPLETED'
        sent=json.dumps(providers[-1].requests,ensure_ascii=False)
        assert 'first' in sent and 'LATER_MUST_NOT_LEAK' not in sent and 'PARENT_WORK' not in sent
        cp=load_checkpoint(m.path(n['id']));assert set(cp['artifact_sources'])=={t['id']}
        from agentharness.forks import artifact
        assert artifact(m,child['id'],t['id'],'report.md').decode()==TEXT
        assert (m.path(t['id'])/'messages.json').read_bytes()==original
        grand=m.fork(child['id'],n['id'],'grand-child1');assert len(m.detail(grand['id'])['turns'])==2
        await m.close()
    asyncio.run(run())


def test_fork_rejects_nonterminal_cross_session_and_unfinished_prefix(tmp_path):
    m=manager(tmp_path/'chat');s=m.create_session();other=m.create_session();t=m.submit(s['id'],'pending','pending-one')
    with pytest.raises(ValueError):m.fork(s['id'],t['id'],'fork-invalid1')
    with pytest.raises(ValueError):m.fork(other['id'],t['id'],'fork-invalid2')
    t2=m.submit(s['id'],'cancel queued','pending-two');m.cancel(t2['id'])
    with pytest.raises(ValueError):m.fork(s['id'],t2['id'],'fork-invalid3')
    assert not m.store.rows('SELECT * FROM session_forks');m.store.close()


def test_fork_commit_failure_is_atomic_retry_reuses_published_seed(tmp_path,monkeypatch):
    import agentharness.forks as forks
    async def run():
        m=manager(tmp_path/'chat');s=m.create_session();t=m.submit(s['id'],'first','first-turn');await m.start();await wait(m,t['id'])
        commit=forks._commit
        def broken(*_):raise OSError('simulated persistence failure')
        monkeypatch.setattr(forks,'_commit',broken)
        with pytest.raises(ValueError,match='保存失败'):m.fork(s['id'],t['id'],'retry-fork1')
        assert len(m.index()['sessions'])==1 and not m.store.rows('SELECT * FROM session_forks')
        monkeypatch.setattr(forks,'_commit',commit)
        child=m.fork(s['id'],t['id'],'retry-fork1');assert len(m.index()['sessions'])==2
        assert m.fork(s['id'],t['id'],'retry-fork1')['id']==child['id'];await m.close()
    asyncio.run(run())


def test_fork_archive_copied_by_hash_and_tamper_refuses(tmp_path):
    from agentharness.context import ContextManager
    async def run():
        m=manager(tmp_path/'chat');s=m.create_session();t=m.submit(s['id'],'first','archived-first');await m.start();await wait(m,t['id'])
        cm=ContextManager(m.path(t['id']));ref=cm.archive('原始归档内容')
        cp=load_checkpoint(m.path(t['id']));cp['context_refs']=cm.refs;atomic_json(m.path(t['id'])/'checkpoint.json',cp)
        child=m.fork(s['id'],t['id'],'archive-fork')
        copied=m.storage/'forks'/child['id']/'context'/(ref+'.txt');assert copied.read_text(encoding='utf-8')=='原始归档内容'
        (cm.root/(ref+'.txt')).write_text('parent changed',encoding='utf-8');assert copied.read_text(encoding='utf-8')=='原始归档内容'
        manifest=copied.parent.parent/'seed.json';manifest.write_text('{}',encoding='utf-8')
        with pytest.raises(ValueError,match='快照'):m.detail(child['id'])
        await m.close()
    asyncio.run(run())


def test_http_contract_and_fork_csrf(tmp_path):
    m=manager(tmp_path/'chat',lambda *_:writer());headers={'X-AgentHarness':'local'}
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as c:
        c.get('/');s=c.post('/api/sessions',json={},headers=headers).json()
        response=c.post('/api/sessions/'+s['id']+'/messages',json={'message':'create','request_id':'http-delivery','delivery':SPEC},headers=headers)
        assert response.status_code==200;t=response.json()
        import time
        for _ in range(400):
            if m.turn(t['id'])['state'] in {'COMPLETED','FAILED'}:break
            time.sleep(.01)
        assert m.turn(t['id'])['state']=='COMPLETED'
        path='/api/sessions/'+s['id']+'/fork';payload={'turn_id':t['id'],'request_id':'http-fork1'}
        assert c.post(path,json=payload).status_code==403
        child=c.post(path,json=payload,headers=headers);assert child.status_code==200;child=child.json()
        assert c.post(path,json=payload,headers=headers).json()['id']==child['id']
        artifact='/api/sessions/'+child['id']+'/inherited/'+t['id']+'/artifact'
        assert c.get(artifact,params={'path':'report.md'}).json()['total_lines']==4
        assert c.get(artifact,params={'path':'report.md','download':'true'}).content.decode()==TEXT
        assert c.get(artifact,params={'path':'../messages.json'}).status_code==400

def test_fork_sql_transaction_rollback_and_retry(tmp_path):
    async def run():
        m=manager(tmp_path/'chat');s=m.create_session();t=m.submit(s['id'],'first','sql-first');await m.start();await wait(m,t['id'])
        m.store.db.execute("CREATE TRIGGER fail_fork BEFORE INSERT ON session_forks BEGIN SELECT RAISE(ABORT,'injected'); END;")
        import sqlite3
        with pytest.raises(sqlite3.IntegrityError):m.fork(s['id'],t['id'],'sql-failure1')
        assert len(m.index()['sessions'])==1
        assert len(m.store.rows('SELECT * FROM session_preferences'))==1
        m.store.db.execute('DROP TRIGGER fail_fork')
        assert m.fork(s['id'],t['id'],'sql-failure1')['id']!=s['id'];await m.close()
    asyncio.run(run())


def test_process_death_after_seed_publication_can_retry_without_auto_run(tmp_path):
    import subprocess,sys,os
    async def prepare():
        m=manager(tmp_path/'chat');s=m.create_session();t=m.submit(s['id'],'first','crash-first');await m.start();await wait(m,t['id']);await m.close();return s,t
    s,t=asyncio.run(prepare())
    script='''
import os,sys
from pathlib import Path
import agentharness.config as config
config.LOCAL_CONFIG_PATH=Path(sys.argv[1])/'no-key-config.json'
from agentharness.sessions import ChatManager
import agentharness.forks as forks
m=ChatManager(Path(sys.argv[1]),provider_factory=lambda *_:None)
forks._commit=lambda *_:os._exit(73)
m.fork(sys.argv[2],sys.argv[3],'death-fork1')
'''
    result=subprocess.run([sys.executable,'-c',script,str(tmp_path/'chat'),s['id'],t['id']],capture_output=True,timeout=30)
    assert result.returncode==73
    m=manager(tmp_path/'chat');assert len(m.index()['sessions'])==1
    child=m.fork(s['id'],t['id'],'death-fork1')
    assert len(m.detail(child['id'])['turns'])==1
    assert not m.store.rows('SELECT * FROM turns WHERE session_id=?',(child['id'],))
    assert m.fork(s['id'],t['id'],'death-fork1')['id']==child['id'];m.store.close()


def test_fork_readonly_artifact_stale_hash_fails_and_sources_are_snapshots(tmp_path):
    providers=[]
    def factory(*_):
        p=ScriptedProvider([tool_reply(call('read','read_file',path='workspace/doc.md',start_line=1,max_lines=2)),
             tool_reply(call('write','write_file',path='outputs/report.md',content=TEXT)),final('done')]);providers.append(p);return p
    async def run():
        w=tmp_path/'project';w.mkdir();(w/'doc.md').write_text('ORIGINAL_READ',encoding='utf-8')
        m=manager(tmp_path/'chat',factory);ws=m.bind_workspace(str(w));s=m.create_session(ws['id']);t=m.submit(s['id'],'first','source-first')
        await m.start();await wait(m,t['id']);child=m.fork(s['id'],t['id'],'source-fork1')
        from agentharness.forks import seed,artifact
        inherited=seed(m,child['id']);record=next(iter(inherited['records'][t['id']].values()))
        assert 'ORIGINAL_READ' in json.dumps(record)
        (w/'doc.md').write_text('CHANGED',encoding='utf-8');assert 'ORIGINAL_READ' in json.dumps(seed(m,child['id'])['records'])
        (m.path(t['id'])/'artifacts/report.md').write_text('tampered',encoding='utf-8')
        from agentharness.tools import ToolFailure
        with pytest.raises(ToolFailure,match='changed'):artifact(m,child['id'],t['id'],'report.md')
        with pytest.raises(ValueError,match='哈希'):m.fork(s['id'],t['id'],'stale-fork1')
        await m.close()
    asyncio.run(run())


def test_final_received_resume_needs_no_new_model_request(tmp_path):
    paused=False
    def event(_,e):
        nonlocal paused
        if e['type']=='verification' and not paused:paused=True;raise RunPaused()
    async def run():
        m=manager(tmp_path/'chat',lambda *_:writer(),on_event=event);s=m.create_session();t=m.submit(s['id'],'make','final-receipt',delivery=SPEC)
        await m.start();assert (await wait(m,t['id']))['state']=='PAUSED'
        cp=load_checkpoint(m.path(t['id']));assert cp['phase']=='final_received';await m.close()
        calls=[]
        def factory(*_):calls.append(1);return ScriptedProvider([])
        m=manager(tmp_path/'chat',factory);await m.start();m.resume(t['id']);r=await wait(m,t['id'])
        assert r['state']=='COMPLETED' and r['model_calls']==2 and r['response']=='口头完成'
        assert m.detail(s['id'])['turns'][0]['verification']['status']=='PASS';await m.close()
    asyncio.run(run())

def test_provider_failure_does_not_mislabel_delivery_check(tmp_path):
    from agentharness.provider import ProviderFailure
    async def run():
        m=manager(tmp_path/'chat',lambda *_:ScriptedProvider([ProviderFailure('authentication')]))
        s=m.create_session();t=m.submit(s['id'],'deliver','provider-fail',delivery=SPEC);await m.start()
        r=await wait(m,t['id']);assert r['state']=='FAILED'
        v=m.detail(s['id'])['turns'][0]['verification'];assert v['status']=='NOT_RUN' and not v['passed']
        await m.close()
    asyncio.run(run())

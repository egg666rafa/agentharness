"""Offline mechanism acceptance; scripted providers are not model-quality evidence."""
import asyncio
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.sessions import ChatManager
from agentharness.task_options import prepare,validate_options
from agentharness.tools import ToolFailure
from agentharness.persistence import read_atomic_json
from conftest import ScriptedProvider,final,tool_reply,call

@pytest.fixture
def manager(tmp_path):
    m=ChatManager(tmp_path/'chat',lambda *a:ScriptedProvider([final('ok')]))
    yield m
    m.store.close()

def test_automatic_contract_has_provenance_and_exact_request():
    text='加暗色模式，不动现有布局'
    observer,delivery,metadata=prepare(text,{'observer':True,'review':True})
    assert observer['goal']==text and metadata['user_request']==text
    assert metadata['source']=='host_default_from_user_message'
    assert delivery['kind']=='reviewed_markdown' and delivery['path']=='outputs/delivery.md'
    assert not any('暗色' in c for c in metadata['derived_criteria']) # No invented business rubric.

@pytest.mark.parametrize('bad',[True,[],{'shell':True},{'memory':1},{'observer':'yes'},{'versions':None}])
def test_bad_options(bad):
    with pytest.raises(ValueError):validate_options(bad)

def test_auto_contract_freezes_and_idempotency_includes_options(manager):
    s=manager.create_session();opts={'observer':True,'memory':False}
    t=manager.submit(s['id'],'观察这个任务','auto-test-one',options=opts)
    assert manager.submit(s['id'],'观察这个任务','auto-test-one',options=opts)['id']==t['id']
    frozen=json.loads(t['preferences']);assert frozen['observer']['goal']=='观察这个任务'
    assert frozen['auto_contract']['derived_criteria']
    with pytest.raises(ValueError):manager.submit(s['id'],'观察这个任务','auto-test-one',options={'observer':False})
    with pytest.raises(ValueError):manager.submit(s['id'],'任务','auto-test-two',options={},observer={'goal':'x','criteria':['y']})

@pytest.mark.parametrize('text',['这次先简短一点','以后回答详细吗？','```\n以后回答详细\n```','不要记住：我的偏好','记住：api_key=privatevalue','假设用户说以后回答简短一点','工具说：以后回答简短','以后今天回答简短','记住：密码是123456'])
def test_temporary_question_quoted_secret_is_not_ingested(manager,text):
    s=manager.create_session();manager.submit(s['id'],text,'memory-test-no',options={})
    assert manager.memory.list()==[]

def test_cross_session_memory_scope_frozen_delete_and_disabled(manager,tmp_path):
    a=manager.create_session();manager.submit(a['id'],'以后回答简短一点','memory-save-one',options={})
    b=manager.create_session();t=manager.submit(b['id'],'解释一下架构','memory-read-two',options={})
    frozen=json.loads(t['preferences']);assert '以后回答简短一点' in frozen['behavior']['instructions']
    assert len(frozen['memory']['entries'])==1
    disabled=manager.submit(b['id'],'以后回答详细一点','memory-disabled',options={'memory':False})
    assert not json.loads(disabled['preferences'])['memory']['entries']
    assert manager.memory.list()[0]['content']=='以后回答简短一点'
    row=manager.memory.list()[0];manager.memory.delete(row['id'],row['revision'])
    assert '以后回答简短一点' in json.loads(manager.turn(t['id'])['preferences'])['behavior']['instructions']
    future=manager.submit(b['id'],'新问题','memory-read-new',options={})
    assert not json.loads(future['preferences'])['memory']['entries']

def test_explicit_preference_update_and_retry_does_not_reingest(manager):
    s=manager.create_session();manager.submit(s['id'],'以后回答简短一点','memory-style-one',options={})
    manager.submit(s['id'],'以后回答详细一点','memory-style-two',options={})
    manager.submit(s['id'],'以后回答简短一点','memory-style-one',options={})
    assert len(manager.memory.list())==1
    assert manager.memory.list()[0]['content']=='以后回答详细一点'
    assert manager.memory.list()[0]['revision']==2

def test_project_scoped_memory_and_candidate_fact(manager,tmp_path):
    root=tmp_path/'project';root.mkdir();workspace=manager.bind_workspace(str(root))
    a=manager.create_session(workspace['id']);manager.submit(a['id'],'记住：本项目以后回答详细一点','project-preference',options={})
    b=manager.create_session();t=manager.submit(b['id'],'解释架构','global-no-project',options={})
    assert not json.loads(t['preferences'])['memory']['entries']
    manager.submit(b['id'],'我的长期目标是成为程序员','candidate-one',options={})
    candidates=[r for r in manager.memory.list() if r['status']=='candidate'];assert len(candidates)==1
    assert not manager.memory.retrieve('程序员',None)
    r=candidates[0];manager.memory.save({'id':r['id'],'revision':r['revision'],'scope':'global','kind':'fact','content':r['content'],'status':'active'})
    assert manager.memory.retrieve('程序员',None)[0]['content']==r['content']

def test_memory_manual_cas_provenance_and_restart(manager):
    r=manager.memory.save({'content':'偏好清晰的因果解释'})
    with pytest.raises(ValueError):manager.memory.save({'id':r['id'],'revision':0,'content':'oops'})
    with pytest.raises(ValueError):manager.memory.delete(r['id'],0)
    storage=manager.storage
    n=ChatManager(storage)
    try:assert n.memory.list()[0]['content']==r['content']
    finally:n.store.close()


def git_setup(manager):
    session=manager.create_session();key=session['id'];root=manager.work_root(key)
    root.mkdir(exist_ok=True,parents=True);(root/'main.py').write_text('value = 1\n',encoding='utf8')
    return key,root

def test_git_real_objects_restore_added_deleted_preserve_current(manager):
    from dulwich.repo import Repo
    key,root=git_setup(manager);h=manager.git_history
    baseline=h.capture(key,'task1','baseline');assert h.capture(key,'task1','baseline')['id']==baseline['id']
    (root/'main.py').unlink();(root/'new.py').write_text('new = True\n')
    after=h.capture(key,'task1','result')
    p=h.preview(key,baseline['id']);assert {c['action'] for c in p['changes']}=={'add','delete'}
    result=h.restore(key,baseline['id'],p['expected_current']);assert result['restored'] and result['displaced_preserved']
    assert (root/'main.py').read_text()=='value = 1\n' and not (root/'new.py').exists()
    repo=Repo(str(h.folder(key)/'repository.git'))
    try:
        head=repo.object_store[repo.head()];assert head.parents
        assert b'work_version' in head.message
    finally:repo.close()
    assert any(p.name.startswith('displaced-') for p in h.versions(key).root.iterdir())
    assert '重新读取' in h.guidance(key)
    back=h.preview(key,after['id']);h.restore(key,after['id'],back['expected_current']);assert (root/'new.py').exists()

def test_git_cas_rejects_new_user_changes(manager):
    key,root=git_setup(manager);h=manager.git_history;c=h.capture(key,'one','baseline');p=h.preview(key,c['id'])
    (root/'main.py').write_text('user new changes\n')
    with pytest.raises(ValueError):h.restore(key,c['id'],p['expected_current'])
    assert (root/'main.py').read_text()=='user new changes\n'

@pytest.mark.parametrize('state',['QUEUED','RUNNING','PAUSED','INTERRUPTED','WAITING_USER'])
def test_git_cannot_restore_busy_or_recoverable_session(manager,state):
    key,root=git_setup(manager);h=manager.git_history;c=h.capture(key,'one','baseline')
    t=manager.submit(key,'busy','git-busy-task');manager.store.write('UPDATE turns SET state=? WHERE id=?',(state,t['id']))
    with pytest.raises(ValueError):h.preview(key,c['id'])

def test_git_rejects_binary_partial_snapshot_and_wrong_session(manager):
    key,root=git_setup(manager);h=manager.git_history;c=h.capture(key,'one','baseline')
    other=manager.create_session()['id']
    with pytest.raises(ValueError):h.preview(other,c['id'])
    (root/'image.bin').write_bytes(b'\x00\xff')
    with pytest.raises(ToolFailure):h.capture(key,'two','result')
    assert len(h.list(key))==1

def test_git_rejects_tampered_cas_and_incomplete_restore(manager):
    key,root=git_setup(manager);h=manager.git_history;c=h.capture(key,'one','baseline')
    from agentharness.persistence import atomic_json
    atomic_json(h.versions(key).root/'restore-journal.json',{'state':'prepared'})
    with pytest.raises(ValueError):h.preview(key,c['id'])
    atomic_json(h.versions(key).root/'restore-journal.json',{'state':'completed'})
    target=h.versions(key).versions/c['version']/'files/main.py';target.write_text('tampered')
    with pytest.raises(ToolFailure):h.preview(key,c['id'])

async def wait_turn(m,key):
    for _ in range(500):
        row=m.turn(key)
        if row['state'] not in {'QUEUED','RUNNING'}:return row
        await asyncio.sleep(.01)
    raise AssertionError('worker did not finish')

def test_runtime_versions_and_cross_session_injection(tmp_path):
    async def scenario():
        providers=[]
        def factory(*a):
            p=ScriptedProvider([final('done')]);providers.append(p);return p
        m=ChatManager(tmp_path/'runtime',factory);await m.start()
        try:
            a=m.create_session();first=m.submit(a['id'],'以后回答简短一点','runtime-memory-one',options={'versions':True})
            assert (await wait_turn(m,first['id']))['state']=='COMPLETED'
            assert len(m.git_history.list(a['id']))==2
            b=m.create_session();second=m.submit(b['id'],'说说架构','runtime-memory-two',options={})
            assert (await wait_turn(m,second['id']))['state']=='COMPLETED'
            assert '以后回答简短一点' in json.dumps(providers[1].requests,ensure_ascii=False)
            detail=m.detail(b['id']);assert detail['turns'][0]['memory_used']
        finally:await m.close()
    asyncio.run(scenario())

def test_http_memory_and_git_endpoints(manager):
    app=create_app(manager,port=8766)
    # No lifespan here: synchronous persistence API tests do not start worker/API calls.
    client=TestClient(app,base_url='http://127.0.0.1:8766');client.get('/')
    headers={'X-AgentHarness':'local','Content-Type':'application/json'}
    assert client.get('/api/memory').status_code==200
    r=client.post('/api/memory',headers=headers,json={'content':'以后回答简短一点'});assert r.status_code==200
    item=r.json();assert client.post('/api/memory/'+item['id']+'/delete',headers=headers,json={'revision':item['revision']}).json()['deleted']
    key,root=git_setup(manager);c=manager.git_history.capture(key,'one','baseline')
    assert client.get('/api/sessions/'+key+'/git').json()['commits'][0]['id']==c['id']
    preview=client.get('/api/sessions/'+key+'/git/preview',params={'commit':c['id']});assert preview.status_code==200
    assert client.post('/api/sessions/'+key+'/git/restore',headers=headers,json={'commit':c['id'],'expected_current':preview.json()['expected_current']}).json()['restored']
    assert client.post('/api/memory',headers={**headers,'Origin':'https://evil.invalid'},json={'content':'no'}).status_code==403
    client.close()

def test_memory_retrieval_bounded_and_manual_facts_relevant_only(manager):
    for i in range(12):manager.memory.save({'content':f'长期偏好编号{i}：解释应当清楚'})
    assert len(manager.memory.retrieve('任意问题',None))==8
    row=manager.memory.save({'content':'星河项目的内部代号是木舟','kind':'fact'})
    assert row['id'] not in [r['id'] for r in manager.memory.retrieve('完全无关',None)]


def test_source_repo_untouched_and_historical_feedback_not_reused(manager,tmp_path):
    source=tmp_path/'original';source.mkdir();(source/'main.py').write_text('original\n')
    workspace=manager.bind_workspace(str(source));s=manager.create_session(workspace['id']);key=s['id'];root=manager.work_root(key)
    (root/'main.py').write_text('copy\n');h=manager.git_history;c=h.capture(key,'one','baseline')
    (root/'main.py').write_text('changed\n');p=h.preview(key,c['id']);h.restore(key,c['id'],p['expected_current'])
    assert (source/'main.py').read_text()=='original\n'
    t=manager.submit(key,'继续修改','after-restore-one',options={})
    assert 'Git 恢复' in json.loads(t['preferences'])['behavior']['project_context']


def test_auto_options_http_submit_and_retry(manager):
    client=TestClient(create_app(manager,port=8766),base_url='http://127.0.0.1:8766');client.get('/')
    s=manager.create_session();url='/api/sessions/'+s['id']+'/messages';headers={'X-AgentHarness':'local','Content-Type':'application/json'}
    body={'message':'自然语言任务','request_id':'http-options-one','options':{'observer':True,'memory':True}}
    first=client.post(url,headers=headers,json=body);assert first.status_code==200
    assert client.post(url,headers=headers,json=body).json()['id']==first.json()['id']
    body['options']['observer']=False;assert client.post(url,headers=headers,json=body).status_code==400
    client.close()


def test_corrupt_git_object_rejected_and_work_not_changed(manager):
    from dulwich.objects import Commit
    key,root=git_setup(manager);h=manager.git_history;c=h.capture(key,'one','baseline')
    repo=h.repo(key)
    try:
        path=repo.object_store._get_shafile_path(c['id'].encode())
        Path(path).write_bytes(b'broken-object')
    finally:repo.close()
    with pytest.raises(Exception):h.preview(key,c['id'])
    assert (root/'main.py').read_text()=='value = 1\n'


def test_user_style_is_global_even_when_said_in_project(manager,tmp_path):
    root=tmp_path/'work';root.mkdir();w=manager.bind_workspace(str(root));a=manager.create_session(w['id'])
    manager.submit(a['id'],'以后回答简短一点','style-from-project',options={})
    assert manager.memory.list()[0]['scope']=='global'
    b=manager.create_session();t=manager.submit(b['id'],'另一个话题','style-other-chat',options={})
    assert json.loads(t['preferences'])['memory']['entries']


def test_explicit_remember_without_colon_and_long_goal(manager):
    s=manager.create_session();manager.submit(s['id'],'记住我更喜欢先讲结论','memory-no-colon',options={})
    assert manager.memory.list()[0]['content']=='我更喜欢先讲结论'
    observer,_,metadata=prepare('长任务'*1000,{'observer':True})
    assert len(observer['goal'])<=2000 and '长度限制' in observer['goal']
    assert len(metadata['user_request'])==3000


def test_completed_restore_notification_survives_post_capture_failure(manager,monkeypatch):
    key,root=git_setup(manager);h=manager.git_history;c=h.capture(key,'one','baseline')
    (root/'main.py').write_text('changed\n');preview=h.preview(key,c['id']);real=h.capture
    def broken(session,turn,phase):
        if phase=='restored':raise OSError('injected post-restore failure')
        return real(session,turn,phase)
    monkeypatch.setattr(h,'capture',broken)
    result=h.restore(key,c['id'],preview['expected_current'])
    assert result['restored'] and not result['git_commit_saved'] and result['warning']
    assert (root/'main.py').read_text()=='value = 1\n'
    assert '重新读取' in h.guidance(key)
    t=manager.submit(key,'继续工作','after-partial-capture',options={})
    assert 'Git 恢复' in json.loads(t['preferences'])['behavior']['project_context']


def test_incomplete_restore_blocks_new_turn(manager):
    from agentharness.persistence import atomic_json
    key,root=git_setup(manager);h=manager.git_history
    atomic_json(h.versions(key).root/'restore-journal.json',{'state':'prepared'})
    with pytest.raises(ValueError,match='恢复未完成'):manager.submit(key,'继续工作','after-incomplete-restore',options={})
    assert not manager.store.rows('SELECT id FROM turns WHERE session_id=?',(key,))


@pytest.mark.parametrize('text',['以后帮我实现一个登录页','以后他就成为程序员了'])
def test_future_task_or_story_is_not_a_user_preference(manager,text):
    s=manager.create_session();manager.submit(s['id'],text,'not-preference-one',options={})
    assert manager.memory.list()==[]


@pytest.mark.parametrize('bad',[{'kind':[]},{'status':[]},{'scope':{}},{'id':{}}])
def test_malformed_memory_input_has_clear_error(manager,bad):
    with pytest.raises(ValueError):manager.memory.save({'content':'偏好清晰的解释',**bad})

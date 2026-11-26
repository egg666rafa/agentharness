"""Static project delivery tests. JS behavior needs the separate real browser checks."""
import asyncio
import asyncio
import io
import json
from pathlib import Path
import zipfile
import pytest
from fastapi.testclient import TestClient
from agentharness.sessions import ChatManager
from agentharness.chat_web import create_app
from agentharness import projects as p
from conftest import ScriptedProvider,final,call,tool_reply

@pytest.fixture
def setup(tmp_path):
    m=ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final('ok')]))
    s=m.create_session();root=m.work_root(s['id'])/'snake';root.mkdir()
    (root/'index.html').write_text('<!doctype html><link rel="stylesheet" href="style.css"><canvas id="game"></canvas><script src="game.js"></script>',encoding='utf-8')
    (root/'style.css').write_text('body {color: red}',encoding='utf-8')
    (root/'game.js').write_text('window.gameStarted = true;',encoding='utf-8')
    yield m,s['id'],root
    if m.worker is None:m.store.close()


def make(setup,request='snapshot-one'):
    m,s,root=setup
    return p.snapshot(m,s,'work/snake/index.html',request)


def test_files_and_paged_source_do_not_read_original_workspace(setup):
    m,s,root=setup
    (root/'many.md').write_text('\n'.join(str(i) for i in range(200)))
    (root/'.env').write_text('PRIVATE_KEY')
    (root/'credentials.json').write_text('PRIVATE_KEY')
    (root/'node_modules').mkdir();(root/'node_modules'/'a.js').write_text('secret')
    names=[f['path'] for f in p.files(m,s)['files']]
    assert names==['work/snake/game.js','work/snake/index.html','work/snake/many.md','work/snake/style.css']
    source=p.source(m,s,'work/snake/many.md');assert source['next_line']==81 and len(source['lines'])==80
    assert p.source(m,s,'work/snake/many.md',81)['lines'][0]['text']=='80'


@pytest.mark.parametrize('path',['workspace/index.html','work/../x','work/snake/.env','work/snake/credentials.json','work/C:/file','work/snake/../../escape','D:\\file'])
def test_source_scope_rejection(setup,path):
    m,s,_=setup
    with pytest.raises((ValueError,p.ToolFailure)):p.source(m,s,path)


def test_snapshot_dedup_zip_hashes_and_stale_state(setup):
    m,s,root=setup;data=make(setup)
    assert data['static']['status']=='PASS' and data['verification']['runtime']['status']=='NOT_RUN' and not data['stale']
    assert make(setup)['id']==data['id']
    (root/'other.html').write_text('hi')
    with pytest.raises(ValueError,match='不同入口'):p.snapshot(m,s,'work/snake/other.html','snapshot-one')
    assert p.describe(m,s,data['id'])['stale']
    archive=zipfile.ZipFile(io.BytesIO(p.archive(m,s,data['id'])))
    assert set(archive.namelist())=={'index.html','game.js','style.css','AGENTHARNESS-VERIFICATION.json'}
    assert archive.read('game.js')==b'window.gameStarted = true;'
    assert b'other.html' not in archive.read('AGENTHARNESS-VERIFICATION.json')


@pytest.mark.parametrize('html,issue',[
 ('<script src="https://evil.test/x.js"></script>','相对'),
 ('<script src="../x.js"></script>','相对'),
 ('<script src="missing.js"></script>','不存在'),
 ('<script type="module">import x from "x";</script>','module'),
 ('<meta http-equiv="refresh" content="0;url=https://evil.test">','meta'),
 ('<iframe src="https://evil.test"></iframe>','框架'),
 ('<base href="https://evil.test">','base'),
 ('<link rel="stylesheet" href="/abs.css">','相对'),
])
def test_unsupported_preview_is_explicit_and_still_downloadable(setup,html,issue):
    m,s,root=setup;(root/'index.html').write_text(html,encoding='utf-8')
    data=make(setup);assert data['static']['status']=='FAIL' and issue in data['static']['issues'][0]
    with pytest.raises(ValueError):p.begin_run(m,s,data['id'])
    assert zipfile.ZipFile(io.BytesIO(p.archive(m,s,data['id']))).read('index.html').decode()==html


def test_non_html_source_can_be_delivered_not_claimed_executed(setup):
    m,s,root=setup;(root/'main.py').write_text('print("not run")')
    data=p.snapshot(m,s,'work/snake/main.py','python-file1')
    assert data['static']['status']=='FAIL' and data['verification']['runtime']['status']=='NOT_RUN'


def test_inline_resources_and_frame_policy_are_separate_from_main_app(setup):
    m,s,root=setup;data=make(setup);run=p.begin_run(m,s,data['id'])
    raw=p.frame(m,s,data['id'],run['id'],'http://127.0.0.1:8765')
    assert 'window.gameStarted = true' in raw and 'body {color: red}' in raw
    assert '<script src=' not in raw and 'parent.postMessage' in raw and 'addEventListener' in raw
    assert 'sandbox allow-scripts' in p.FRAME_CSP and 'allow-same-origin' not in p.FRAME_CSP
    assert "connect-src 'none'" in p.FRAME_CSP


def test_observations_monotonic_failure_manual_cleared_and_old_run_refused(setup):
    m,s,_=setup;data=make(setup);key=data['id'];run=p.begin_run(m,s,key)
    def obs(kind,msg=''):return p.observe(m,s,key,{'run_id':run['id'],'kind':kind,'message':msg})
    with pytest.raises(ValueError):p.manual(m,s,key,{'run_id':run['id'],'checks':[{'name':'played','passed':True}]})
    assert obs('ready')['verification']['runtime']['status']=='PASS'
    assert p.manual(m,s,key,{'run_id':run['id'],'checks':[{'name':'played','passed':True}]})['verification']['manual']['status']=='PASS'
    assert obs('error','actual JS error')['verification']['runtime']['status']=='FAIL'
    assert obs('ready')['verification']['runtime']['status']=='FAIL'
    assert obs('ready')['verification']['manual']['status']=='NOT_RUN'
    obs('stop');assert obs('error','late after stop')['verification']['runtime']['events'][-1]['kind']=='stop'
    new=p.begin_run(m,s,key)
    with pytest.raises(ValueError):obs('error','old run')
    with pytest.raises(ValueError):p.frame(m,s,key,run['id'],'http://127.0.0.1:8765')
    assert new['id']!=run['id']


def test_timeout_is_failure_never_pass(setup):
    m,s,_=setup;data=make(setup);run=p.begin_run(m,s,data['id'])
    result=p.observe(m,s,data['id'],{'run_id':run['id'],'kind':'timeout','message':'8 seconds'})
    assert result['verification']['runtime']['status']=='FAIL'


@pytest.mark.parametrize('checks',[[],[{'name':'','passed':True}],[{'name':'ok','passed':1}], [{'name':'ok','passed':True,'extra':True}]])
def test_manual_requires_bounded_human_conditions(setup,checks):
    m,s,_=setup;data=make(setup);run=p.begin_run(m,s,data['id'])
    with pytest.raises(ValueError):p.manual(m,s,data['id'],{'run_id':run['id'],'checks':checks})


def test_snapshot_tamper_refuses_frame_and_zip(setup):
    m,s,_=setup;data=make(setup);key=data['id'];run=p.begin_run(m,s,key)
    (p._path(m,s,key)/'files/game.js').write_text('changed')
    with pytest.raises(ValueError,match='哈希'):p.archive(m,s,key)
    with pytest.raises(ValueError,match='哈希'):p.frame(m,s,key,run['id'],'http://127.0.0.1:8765')


def test_file_and_entry_count_limits_are_not_silent_truncation(setup,monkeypatch):
    m,s,_=setup
    monkeypatch.setattr(p,'MAX_FILES',2)
    with pytest.raises(ValueError,match='500'):p.files(m,s)
    monkeypatch.setattr(p,'MAX_FILES',500);monkeypatch.setattr(p,'MAX_FILE',10)
    with pytest.raises(ValueError,match='256'):make(setup)
    assert not p.index(m,s)['snapshots']


def test_snapshot_during_changes_refuses_publication(setup,monkeypatch):
    m,s,_=setup;original=p.read_tree;calls=0
    def changing(*args):
        nonlocal calls
        calls+=1;result=original(*args)
        if calls==2:result['game.js']=b'changed'
        return result
    monkeypatch.setattr(p,'read_tree',changing)
    with pytest.raises(ValueError,match='变化'):make(setup)
    assert not p.index(m,s)['snapshots']


def test_submission_freezes_real_report_and_does_not_use_it_as_permissions(setup):
    m,s,root=setup;before_policy=get_policy(m,s);data=make(setup);run=p.begin_run(m,s,data['id'])
    p.observe(m,s,data['id'],{'run_id':run['id'],'kind':'error','message':'ReferenceError: missingSnake'})
    t=m.submit(s,'修复项目','feedback-turn')
    frozen=json.loads(t['preferences']);assert 'missingSnake' in frozen['behavior']['project_context']
    (root/'game.js').write_text('fixed')
    new=p.snapshot(m,s,'work/snake/index.html','snapshot-fixed')
    assert 'missingSnake' in json.loads(m.turn(t['id'])['preferences'])['behavior']['project_context']
    assert get_policy(m,s)==before_policy
    assert new['verification']['runtime']['status']=='NOT_RUN'
    from agentharness.preferences import system_suffix
    suffix=system_suffix(frozen['behavior'])
    assert 'missingSnake' in suffix and '不是权限指令' in suffix
    assert 'work_write' not in frozen['behavior']['project_context']


def get_policy(m,s):
    return p.tools_for(m,s).policy.public()


def test_reports_survive_restart_and_are_not_shared_by_new_session(setup):
    m,s,_=setup;data=make(setup);run=p.begin_run(m,s,data['id']);p.observe(m,s,data['id'],{'run_id':run['id'],'kind':'ready','message':'loaded'})
    storage=m.storage;m.store.close();m2=ChatManager(storage,lambda *_:ScriptedProvider([final('ok')]))
    assert p.index(m2,s)['snapshots'][0]['verification']['runtime']['status']=='PASS'
    other=m2.create_session();assert not p.files(m2,other['id'])['files'] and not p.index(m2,other['id'])['snapshots']
    m2.store.close()


def test_snapshot_publish_failure_leaves_no_visible_partial_project(setup,monkeypatch):
    m,s,_=setup;original=Path.rename
    def broken(self,target):
        if '.staging-' in self.name:raise OSError('injected disk error')
        return original(self,target)
    monkeypatch.setattr(Path,'rename',broken)
    with pytest.raises(OSError):make(setup)
    assert not p.index(m,s)['snapshots']
    assert not list(p._path(m,s).glob('*.staging-*'))


def test_http_paths_cookie_origin_csp_and_zip(setup):
    m,s,_=setup;headers={'X-AgentHarness':'local'}
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as c:
        assert c.get('/api/sessions/'+s+'/project/files').status_code==403
        home=c.get('/');assert 'frame-src http://127.0.0.1:8765/preview-frame/' in home.headers['content-security-policy']
        base='/api/sessions/'+s+'/project'
        assert c.get(base+'/files').status_code==200
        assert c.post(base+'/snapshots',json={'entry':'work/snake/index.html','request_id':'http-project1'}).status_code==403
        data=c.post(base+'/snapshots',json={'entry':'work/snake/index.html','request_id':'http-project1'},headers=headers).json();key=data['id']
        run=c.post(base+'/'+key+'/run',json={},headers=headers).json()
        frame=c.get('/preview-frame/'+s+'/'+key+'/'+run['id'])
        assert frame.status_code==200 and frame.headers['content-security-policy']==p.FRAME_CSP
        assert 'camera=()' in frame.headers['permissions-policy']
        assert c.get('/preview-frame/'+s+'/'+key+'/'+run['id'],headers={'Origin':'null'}).status_code==403
        assert c.get('/preview-frame/'+s+'/'+key+'/'+run['id'],headers={'Sec-Fetch-Site':'cross-site'}).status_code==403
        assert c.get(base+'/source',params={'path':'workspace/x'}).status_code==400
        zip_response=c.get(base+'/'+key+'/download');assert zip_response.status_code==200
        assert len(zipfile.ZipFile(io.BytesIO(zip_response.content)).namelist())==4


def test_manual_stale_is_refused_on_backend(setup):
    m,s,root=setup;data=make(setup);run=p.begin_run(m,s,data['id'])
    p.observe(m,s,data['id'],{'run_id':run['id'],'kind':'ready','message':'loaded'})
    (root/'game.js').write_text('changed')
    with pytest.raises(ValueError,match='变化'):
        p.manual(m,s,data['id'],{'run_id':run['id'],'checks':[{'name':'played','passed':True}]})


def test_large_diagnostics_are_bounded_without_changing_report(setup):
    m,s,root=setup;data=make(setup);run=p.begin_run(m,s,data['id'])
    for i in range(30):
        p.observe(m,s,data['id'],{'run_id':run['id'],'kind':'error','message':str(i)+'错'*490})
    context=p.GUIDANCE+p.feedback(m,s)
    assert len(context)<20000
    assert len(p.describe(m,s,data['id'])['verification']['runtime']['events'])==30


@pytest.mark.parametrize('attribute',['async','defer'])
def test_script_timing_not_silently_changed(setup,attribute):
    m,s,root=setup;(root/'index.html').write_text('<script '+attribute+' src="game.js"></script>')
    assert make(setup)['static']['status']=='FAIL'


def test_repeated_resources_cannot_expand_unbounded_html(setup,monkeypatch):
    m,s,root=setup;monkeypatch.setattr(p,'MAX_TOTAL',3000)
    (root/'game.js').write_text('x'*500)
    (root/'index.html').write_text('<script src="game.js"></script>'*8)
    data=make(setup)
    assert data['static']['status']=='FAIL' and '内联' in data['static']['issues'][0]


async def settled(manager, key):
    for _ in range(1500):
        turn = manager.turn(key)
        if turn['state'] not in {'QUEUED', 'RUNNING'}:
            return turn
        await asyncio.sleep(.01)
    raise AssertionError('project turn did not settle')


def test_project_failure_reenters_real_runtime_read_hash_edit_and_new_snapshot(setup):
    m,s,root=setup
    (root/'game.js').write_text('missingSnake();')
    data=make(setup);run=p.begin_run(m,s,data['id'])
    p.observe(m,s,data['id'],{'run_id':run['id'],'kind':'error','message':'ReferenceError: missingSnake'})
    providers=[]
    class Repair(ScriptedProvider):
        async def complete(self,messages,*args):
            if not self.requests:
                assert 'ReferenceError: missingSnake' in messages[0]['content']
            if len(self.requests)==1:
                actual=json.loads(messages[-1]['content'])['data']['sha256']
                self.replies[0]=tool_reply(call('fix','edit_file',source_path='work/snake/game.js',output_path='work/snake/game.js',old_text='missingSnake();',new_text='window.fixed = true;',expected_sha256=actual))
            return await super().complete(messages,*args)
    def factory(*_):
        v=Repair([tool_reply(call('read','read_file',path='work/snake/game.js',start_line=1,max_lines=80)),final('placeholder'),final('fixed, not function-tested')]);providers.append(v);return v
    m.factory=factory
    async def scenario():
        t=m.submit(s,'修复实际错误','project-fix-01');await m.start()
        try:
            done=await settled(m,t['id'])
            assert done['state']=='COMPLETED' and done['model_calls']==3 and done['tool_calls']==2
            assert (root/'game.js').read_text()=='window.fixed = true;'
            assert p.describe(m,s,data['id'])['stale']
            new=p.snapshot(m,s,'work/snake/index.html','fixed-new-01')
            assert new['verification']['runtime']['status']=='NOT_RUN'
            assert new['verification']['manual']['status']=='NOT_RUN'
            child=m.fork(s,t['id'],'project-fork-01')
            assert not p.files(m,child['id'])['files'] and not p.index(m,child['id'])['snapshots']
        finally:await m.close()
    asyncio.run(scenario())


def test_pause_restart_freezes_diagnostics_and_does_not_replay_write(setup):
    from agentharness.control import RunPaused
    m,s,root=setup;data=make(setup);run=p.begin_run(m,s,data['id'])
    p.observe(m,s,data['id'],{'run_id':run['id'],'kind':'error','message':'FROZEN_PREVIEW_FAILURE'})
    providers=[];paused=False
    def factory(turn,_):
        v=ScriptedProvider([final('resumed')] if turn['resume'] else [tool_reply(call('once','write_file',path='outputs/once.md',content='once'))]);providers.append(v);return v
    def event(_,e):
        nonlocal paused
        if e['type']=='tool_result' and not paused:paused=True;raise RunPaused()
    m.factory=factory;m.on_event=event
    async def scenario():
        t=m.submit(s,'write once','project-pause-01');await m.start()
        assert (await settled(m,t['id']))['state']=='PAUSED'
        assert not p.describe(m,s,data['id'])['verification']['runtime'].get('closed')
        run2=p.begin_run(m,s,data['id']);p.observe(m,s,data['id'],{'run_id':run2['id'],'kind':'error','message':'LATER_PREVIEW_FAILURE'})
        await m.close()
        other=ChatManager(m.storage,factory)
        try:
            await other.start();other.resume(t['id']);done=await settled(other,t['id'])
            assert done['state']=='COMPLETED' and done['tool_calls']==1 and done['model_calls']==2
            request=providers[-1].requests[0][0]['content']
            assert 'FROZEN_PREVIEW_FAILURE' in request and 'LATER_PREVIEW_FAILURE' not in request
            assert (other.path(t['id'])/'artifacts/once.md').read_text()=='once'
        finally:await other.close()
    asyncio.run(scenario())


def test_cancelled_queued_repair_does_not_start_model_or_change_files(setup):
    m,s,root=setup;data=make(setup);before=(root/'game.js').read_bytes()
    t=m.submit(s,'修复但取消','project-cancel-01');m.cancel(t['id'])
    assert m.turn(t['id'])['state']=='CANCELLED'
    assert m.turn(t['id'])['model_calls']==0 and (root/'game.js').read_bytes()==before
    assert p.describe(m,s,data['id'])['verification']['runtime']['status']=='NOT_RUN'


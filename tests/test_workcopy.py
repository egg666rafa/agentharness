"""Operator import is explicit, bounded and source-read-only; no model API calls."""
import asyncio
import json
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.sessions import ChatManager
from agentharness.chat_web import create_app
from agentharness import workcopy
from agentharness.tools import ToolFailure
from conftest import ScriptedProvider, final

@pytest.fixture
def project(tmp_path):
    root=tmp_path/'project';root.mkdir()
    (root/'src').mkdir();(root/'src/a.py').write_text('VALUE = 1\n','utf-8')
    (root/'README.md').write_text('source\n','utf-8')
    (root/'config.local.json').write_text('DO_NOT_COPY','utf-8')
    (root/'.env').write_text('DO_NOT_COPY','utf-8')
    (root/'ignored.py').write_text('DO_NOT_COPY','utf-8')
    (root/'.agentharnessignore').write_text('ignored.py\n','utf-8')
    return root

@pytest.fixture
def bound(tmp_path,project):
    m=ChatManager(tmp_path/'chat',lambda *a:ScriptedProvider([final('done')]))
    s=m.create_session(m.bind_workspace(str(project))['id'])['id']
    yield m,s
    m.store.close()

def preview(m,s,path='.'):
    return workcopy.preview(m,s,path)

def commit(m,s,p):
    return workcopy.commit(m,s,p['source_path'],p['preview_sha256'])

def test_preview_read_only_and_ignores_private(bound,project):
    m,s=bound;p=preview(m,s)
    assert [f['path'] for f in p['files']]==['README.md','src/a.py']
    assert not (m.storage/'work'/s).exists()
    assert not (m.storage/'workcopies'/s).exists()
    assert p['skipped']>=3 and len(p['preview_sha256'])==64
    assert (project/'config.local.json').read_text()=='DO_NOT_COPY'

def test_import_nested_directory_and_idempotence(bound,project):
    m,s=bound;p=preview(m,s,'src');result=commit(m,s,p)
    assert result['state']=='committed'
    assert (m.work_root(s)/'a.py').read_bytes()==(project/'src/a.py').read_bytes()
    (project/'src/a.py').write_text('new source','utf-8')
    assert commit(m,s,p)['baseline_sha256']==result['baseline_sha256']
    with pytest.raises(ValueError):commit(m,s,preview(m,s))

def test_source_changed_between_preview_and_import(bound,project):
    m,s=bound;p=preview(m,s)
    (project/'src/a.py').write_text('VALUE = 2\n','utf-8')
    with pytest.raises(ValueError,match='changed'):commit(m,s,p)
    assert not (m.storage/'workcopies'/s/'manifest.json').exists()

def test_no_overwrite_existing_work(bound):
    m,s=bound;(m.work_root(s)/'keep.py').write_text('precious','utf-8')
    with pytest.raises(ValueError,match='empty'):commit(m,s,preview(m,s))
    assert (m.work_root(s)/'keep.py').read_text()=='precious'

@pytest.mark.parametrize('path',['../outside','/absolute','C:/Windows','src\\a.py','src/../src','.env','src//nested','src/'])
def test_import_path_denied(bound,path):
    m,s=bound
    with pytest.raises((ValueError,ToolFailure)) as error:preview(m,s,path)
    assert not isinstance(error.value,AssertionError)

@pytest.mark.parametrize('state',['RUNNING','QUEUED','PAUSED','WAITING_USER','INTERRUPTED'])
def test_pending_turn_blocks_import(bound,state):
    m,s=bound;p=preview(m,s)
    t=m.submit(s,'do not run','blocked-import')
    m.store.write('UPDATE turns SET state=? WHERE id=?',(state,t['id']))
    with pytest.raises(ValueError,match='idle'):commit(m,s,p)

def test_manifest_diff_never_rereads_changed_original(bound,project):
    m,s=bound;commit(m,s,preview(m,s));work=m.work_root(s)
    (project/'README.md').write_text('source edited outside','utf-8')
    (work/'README.md').write_text('work changed\n','utf-8')
    (work/'src/a.py').unlink();(work/'new.py').write_text('new\n','utf-8')
    changes=workcopy.status(m,s)['changes']
    assert {(x['path'],x['action']) for x in changes}=={('README.md','modified'),('src/a.py','deleted'),('new.py','created')}
    assert 'source edited outside' not in json.dumps(changes)
    diff=next(c['diff'] for c in changes if c['path']=='README.md')
    assert '-source' in diff and '+work changed' in diff
    assert (project/'src/a.py').read_text()=='VALUE = 1\n'

def test_empty_or_binary_source_fails_without_partial_import(bound,project):
    m,s=bound
    (project/'empty').mkdir();(project/'empty/blob.py').write_bytes(b'\xff\x00')
    with pytest.raises(ValueError):preview(m,s,'empty')
    assert not (m.storage/'workcopies'/s).exists()

def test_bounded_import_does_not_silently_drop_large_text(bound,project,monkeypatch):
    m,s=bound;monkeypatch.setattr(workcopy,'MAX_COPY_BYTES',3)
    with pytest.raises(ValueError,match='limit'):preview(m,s)

def test_failed_publish_is_durable_and_explicit_retry(bound,monkeypatch):
    m,s=bound;p=preview(m,s);real=os.replace
    def fail(src,dst):
        if Path(dst)==m.storage/'work'/s:raise OSError('fixture publishing failure')
        return real(src,dst)
    monkeypatch.setattr(os,'replace',fail)
    with pytest.raises(ValueError,match='pending'):commit(m,s,p)
    assert workcopy.status(m,s)['state']=='prepared'
    monkeypatch.setattr(os,'replace',real)
    assert commit(m,s,p)['state']=='committed'
    assert not workcopy.status(m,s)['changes']

def test_published_but_unconfirmed_import_is_not_replayed(bound,monkeypatch):
    m,s=bound;p=preview(m,s);real=workcopy.atomic_json
    def fail(path,data):
        if data.get('state')=='committed':raise OSError('fixture receipt failure')
        return real(path,data)
    monkeypatch.setattr(workcopy,'atomic_json',fail)
    with pytest.raises(ValueError,match='pending'):commit(m,s,p)
    (m.work_root(s)/'README.md').write_text('edited after crash','utf-8')
    monkeypatch.setattr(workcopy,'atomic_json',real)
    with pytest.raises(ValueError,match='uncertain'):commit(m,s,p)
    assert (m.work_root(s)/'README.md').read_text()=='edited after crash'

def test_api_requires_explicit_local_json(tmp_path,project):
    m=ChatManager(tmp_path/'http',lambda *a:ScriptedProvider([final()]))
    with TestClient(create_app(m),base_url="http://127.0.0.1:8765") as client:
        client.get('/')
        s=m.create_session(m.bind_workspace(str(project))['id'])['id'];base='/api/sessions/'+s+'/work-copy'
        assert client.post(base+'/preview',json={'source_path':'.'}).status_code==403
        h={'X-AgentHarness':'local'}
        p=client.post(base+'/preview',json={'source_path':'.'},headers=h);assert p.status_code==200
        body=p.json();r=client.post(base+'/import',json={'source_path':'.','preview_sha256':body['preview_sha256']},headers=h)
        assert r.status_code==200 and r.json()['state']=='committed'
        assert client.get(base).json()['state']=='committed'
        assert client.get('/api/index').json()['execution']['validated'] is False

def test_nested_import_respects_workspace_relative_ignore(bound,project):
    m,s=bound
    (project/'src/hidden.py').write_text('MUST_NOT_COPY','utf-8')
    (project/'.agentharnessignore').write_text('ignored.py\nsrc/hidden.py\n','utf-8')
    p=preview(m,s,'src')
    assert [f['path'] for f in p['files']]==['a.py']

def test_links_in_work_block_inspection_not_followed(bound,tmp_path):
    m,s=bound;commit(m,s,preview(m,s))
    outside=tmp_path/'outside';outside.mkdir();(outside/'outside.py').write_text('not authorized','utf-8')
    link=m.work_root(s)/'linked'
    if os.name=='nt':
        import subprocess
        subprocess.run(['powershell','-NoProfile','-Command',"New-Item -ItemType Junction -Path '"+str(link)+"' -Target '"+str(outside)+"' | Out-Null"],capture_output=True,check=True)
    else:link.symlink_to(outside,target_is_directory=True)
    with pytest.raises(ValueError,match='link'):workcopy.status(m,s)

def test_baseline_tampering_blocks_diff(bound):
    m,s=bound;commit(m,s,preview(m,s));(m.work_root(s)/'README.md').write_text('changed','utf-8')
    (m.storage/'workcopies'/s/'base/README.md').write_text('fake baseline','utf-8')
    with pytest.raises(ValueError,match='baseline changed'):workcopy.status(m,s)


def test_zip_exports_only_current_work_not_original(tmp_path,project):
    import io,zipfile
    m=ChatManager(tmp_path/'http',lambda *a:ScriptedProvider([final()]))
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as client:
        client.get('/');s=m.create_session(m.bind_workspace(str(project))['id'])['id']
        commit(m,s,preview(m,s));(m.work_root(s)/'README.md').write_text('edited copy','utf-8')
        response=client.get('/api/sessions/'+s+'/work-copy/download');assert response.status_code==200
        with zipfile.ZipFile(io.BytesIO(response.content)) as z:
            assert set(z.namelist())=={'work/README.md','work/src/a.py'}
            assert z.read('work/README.md')==b'edited copy'
        assert (project/'README.md').read_text()=='source\n'

def test_unknown_process_blocks_import(bound):
    from agentharness.execution import ProcessRegistry
    m,s=bound;m.processes=ProcessRegistry(m.storage)
    m.processes.items['proc-'+'0'*16]={'process_id':'proc-'+'0'*16,'session_id':s,'state':'unknown_after_restart'}
    with pytest.raises(ValueError,match='idle'):commit(m,s,preview(m,s))

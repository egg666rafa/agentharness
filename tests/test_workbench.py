"""Workbench metadata and provenance. No external API or execution backend."""
import asyncio
import json
import sqlite3
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.sessions import ChatManager,SessionStore
from agentharness.chat_web import create_app
from agentharness.workbench import read_receipts
from conftest import ScriptedProvider,call,tool_reply,final


def manager(tmp_path):return ChatManager(tmp_path/'chat',lambda *_:ScriptedProvider([final('ok')]))


def test_additive_migration_preserves_old_rows(tmp_path):
    db=tmp_path/'old.sqlite3';c=sqlite3.connect(db)
    c.executescript("CREATE TABLE sessions(id TEXT PRIMARY KEY,title TEXT NOT NULL,workspace_id TEXT,profile TEXT NOT NULL,created TEXT NOT NULL); INSERT INTO sessions VALUES('old','旧标题',NULL,'deepseek','yesterday');")
    before=c.execute('SELECT * FROM sessions').fetchall();c.close()
    for _ in range(2):
        s=SessionStore(db);assert s.rows('SELECT * FROM sessions')==[dict(zip(['id','title','workspace_id','profile','created'],before[0]))];s.close()


@pytest.mark.parametrize('data',[{}, {'unknown':True}, {'title':''}, {'title':'  '}, {'title':'x'*121}, {'title':'a\nb'}, {'title':'a\x00b'}, {'title':True}, {'pinned':1}, {'pinned':'true'}, {'archived':None}, {'archived':[]}, {'title':'合法','bad':1}])
def test_settings_validate_without_partial_update(tmp_path,data):
    m=manager(tmp_path);s=m.create_session();before=m.session(s['id'])
    with pytest.raises(ValueError):m.update_session(s['id'],data)
    assert m.session(s['id'])==before;m.store.close()


def test_settings_persist_and_unarchive_without_changing_turns(tmp_path):
    m=manager(tmp_path);s=m.create_session();key=s['id'];revision=m.revision
    m.update_session(key,{'title':'  中文项目  ','pinned':True,'archived':True})
    assert m.revision>revision;assert not m.store.rows('SELECT * FROM turns')
    with pytest.raises(ValueError,match='归档'):m.submit(key,'不会发送','request-workbench')
    m.store.close();m=manager(tmp_path);s=m.index()['sessions'][0]
    assert s['title']=='中文项目' and s['pinned']==1 and s['archived']==1
    m.update_session(key,{'archived':False});assert not m.session(key)['archived'];m.store.close()


@pytest.mark.parametrize('state',['QUEUED','RUNNING','PAUSED','WAITING_USER','INTERRUPTED'])
def test_unfinished_session_cannot_be_archived(tmp_path,state):
    m=manager(tmp_path);s=m.create_session();t=m.submit(s['id'],'task','request-workbench')
    m.store.write('UPDATE turns SET state=? WHERE id=?',(state,t['id']))
    assert m.index()['sessions'][0]['ui_state']==state
    with pytest.raises(ValueError,match='未结束'):m.update_session(s['id'],{'title':'不应写入','archived':True})
    assert m.session(s['id'])['title']=='task' and not m.session(s['id'])['archived']
    m.store.close()


def test_receipts_require_successfully_paired_reads():
    assistant=tool_reply(call('read','read_file',path='workspace/f.md',start_line=2,max_lines=1)).message
    data={'path':'workspace/f.md','lines':[{'line':2,'text':'当时的原文'}],'sha256':'a'*64,'total_lines':3}
    message={'role':'tool','tool_call_id':'read','content':json.dumps({'ok':True,'data':data})}
    assert read_receipts([message])==[]
    assert read_receipts([assistant,{**message,'content':'[]'}])==[]
    assert read_receipts([assistant,{**message,'content':'{bad'}])==[]
    assert read_receipts([assistant,{**message,'content':json.dumps({'ok':False,'data':data})}])==[]
    assert 'lines' not in read_receipts([assistant,message])[0]
    receipt=read_receipts([assistant,message],True)[0]
    assert receipt['lines']==data['lines'] and receipt['start_line']==2


async def settle(m,key):
    for _ in range(400):
        if m.turn(key)['state'] not in {'QUEUED','RUNNING'}:return m.turn(key)
        await asyncio.sleep(.01)
    pytest.fail('turn did not settle')


def prepare_run(tmp_path):
    workspace=tmp_path/'workspace';workspace.mkdir();source=workspace/'facts.md';source.write_text('标题\n当时读取的青竹\n',encoding='utf-8')
    def factory(*_):return ScriptedProvider([tool_reply(call('read','read_file',path='workspace/facts.md',start_line=2,max_lines=1)),tool_reply(call('write','write_file',path='outputs/中文产物.md',content='第一行\n第二行\n')),final('来源 workspace/facts.md:2')])
    async def run():
        m=ChatManager(tmp_path/'chat',factory);await m.start();w=m.bind_workspace(str(workspace));s=m.create_session(w['id']);t=m.submit(s['id'],'读取并生成','request-workbench');result=await settle(m,t['id']);assert result['state']=='COMPLETED';await m.close();return s['id'],t['id']
    return (*asyncio.run(run()),source)


def test_recorded_source_is_immutable_not_current_disk(tmp_path):
    sid,tid,source=prepare_run(tmp_path);m=manager(tmp_path)
    sources=m.detail(sid)['turns'][0]['sources'];assert len(sources)==1
    receipt=m.read_receipt(tid,sources[0]['id']);assert receipt['lines']==[{'line':2,'text':'当时读取的青竹'}]
    source.write_text('标题\n磁盘已经改变\n',encoding='utf-8')
    assert m.read_receipt(tid,'read')==receipt
    assert m.preview(sid,'workspace/facts.md',2)['lines'][0]['text']=='磁盘已经改变'
    with pytest.raises(ValueError,match='读取记录'):m.read_receipt(tid,'missing')
    other=m.create_session();other_t=m.submit(other['id'],'new','other-request')
    with pytest.raises((ValueError,OSError)):m.read_receipt(other_t['id'],'read')
    assert m.download_artifact(tid,'中文产物.md').decode()=='第一行\n第二行\n'
    m.store.close()


def test_http_settings_and_download_keep_origin_and_path_boundaries(tmp_path):
    sid,tid,source=prepare_run(tmp_path);m=ChatManager(tmp_path/'chat',lambda *_:pytest.fail('GET/settings must not call model'))
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as c:
        url=f'/api/sessions/{sid}/settings';h={'X-AgentHarness':'local'}
        assert c.post(url,json={'title':'测试'} ,headers=h).status_code==403;c.get('/')
        assert c.post(url,json={'title':'测试'}).status_code==403
        assert c.post(url,json={'title':'测试'},headers={**h,'Origin':'https://evil.test'}).status_code==403
        assert c.post(url,json={'title':'新标题','pinned':True,'archived':True},headers=h).status_code==200
        index=c.get('/api/index').json();assert index['sessions'][0]['title']=='新标题' and index['sessions'][0]['archived']==1
        receipt=c.get(f'/api/turns/{tid}/source',params={'record':'read'});assert receipt.status_code==200 and receipt.json()['lines'][0]['text']=='当时读取的青竹'
        assert c.get(f'/api/turns/{tid}/source',params={'record':'../../private'}).status_code==400
        result=c.get(f'/api/turns/{tid}/download',params={'path':'中文产物.md'});assert result.status_code==200 and result.content.decode()=='第一行\n第二行\n'
        assert "filename*=UTF-8''" in result.headers['content-disposition']
        for path in ['../checkpoint.json','../../sessions.sqlite3','C:/secret','中文产物.md:stream']:
            assert c.get(f'/api/turns/{tid}/download',params={'path':path}).status_code==400
        assert c.get(f'/api/sessions/{sid}').json()['totals']['model_calls']==3
        assert c.post(f'/api/sessions/{sid}/messages',json={'message':'no','request_id':'no'},headers=h).status_code==400
        assert c.post(url,json={'archived':False},headers=h).status_code==200

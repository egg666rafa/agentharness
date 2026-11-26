"""Modes and budgets: inspect actual model input, not model self-report."""
import asyncio
import copy
from dataclasses import asdict
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from agentharness.chat_web import create_app
from agentharness.config import Limits, ModelConfig
from agentharness.context import ContextManager, ConversationContext, ContextSettings, CONTEXT_SPEC, estimate
from agentharness.control import RunPaused
from agentharness.persistence import load_checkpoint
from agentharness.preferences import DEFAULTS, Preferences, model_key, validate
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, call, final, tool_reply


def manager(path, factory=None, **kwargs):
    return ChatManager(path, factory or (lambda *_: ScriptedProvider([final('离线完成')])), **kwargs)


def save(m, mutate):
    doc = m.preferences.read()
    data = doc['data']
    mutate(data)
    return m.preferences.save(data, doc['revision'])


async def wait_turn(m, key, states=('COMPLETED','FAILED','LIMITED','PAUSED','CANCELLED')):
    for _ in range(1000):
        turn = m.turn(key)
        if turn['state'] in states:
            return turn
        await asyncio.sleep(.01)
    raise AssertionError('turn did not finish')


@pytest.mark.parametrize('mode', ['general', 'creator', 'developer'])
def test_mode_changes_actual_request_without_changing_tools(tmp_path, mode):
    providers = []
    def factory(*_):
        p = ScriptedProvider([final('done')]);providers.append(p);return p
    async def scenario():
        m = manager(tmp_path/'chat', factory)
        save(m, lambda d: d.update(general='全局偏好测试口令：青竹'))
        session = m.create_session(mode=mode)
        turn = m.submit(session['id'], '直接回答', 'request-mode', mode=mode)
        await m.start()
        assert (await wait_turn(m, turn['id']))['state'] == 'COMPLETED'
        request = providers[0].requests[0]
        assert request[-1]['content'] == '直接回答'
        assert DEFAULTS['modes'][mode] in request[0]['content']
        assert '全局偏好测试口令：青竹' in request[0]['content']
        cp = load_checkpoint(m.path(turn['id']))
        assert cp['behavior']['mode'] == mode
        assert cp['task_signature'][2] == json.loads(json.dumps(get_task('chat').policy.public()))
        assert m.detail(session['id'])['turns'][0]['mode'] == mode
        assert m.session(session['id'])['mode'] == mode
        await m.close()
    asyncio.run(scenario())


def test_queued_snapshot_mode_switch_and_idempotent_retry(tmp_path):
    providers=[]
    def factory(*_):
        p=ScriptedProvider([final('done')]);providers.append(p);return p
    async def scenario():
        m=manager(tmp_path/'chat',factory)
        save(m,lambda d:d.update(general='OLD_FROZEN_RULE'))
        s=m.create_session()
        first=m.submit(s['id'],'first','request-first',mode='creator')
        save(m,lambda d:d.update(general='NEW_NEXT_RULE'))
        assert m.submit(s['id'],'first','request-first',mode='creator')['id']==first['id']
        with pytest.raises(ValueError,match='Request ID'):
            m.submit(s['id'],'first','request-first',mode='developer')
        second=m.submit(s['id'],'second','request-second',mode='developer')
        await m.start()
        assert (await wait_turn(m,second['id']))['state']=='COMPLETED'
        assert 'OLD_FROZEN_RULE' in providers[0].requests[0][0]['content']
        assert 'NEW_NEXT_RULE' not in providers[0].requests[0][0]['content']
        assert 'NEW_NEXT_RULE' in providers[1].requests[0][0]['content']
        assert 'OLD_FROZEN_RULE' not in providers[1].requests[0][0]['content']
        assert DEFAULTS['modes']['creator'] not in providers[1].requests[0][0]['content']
        assert sum(msg['content']=='first' for msg in providers[1].requests[0] if msg['role']=='user')==1
        await m.close()
    asyncio.run(scenario())


def test_restart_resume_uses_frozen_preferences_budget_and_single_write(tmp_path):
    paused=False;providers=[]
    def factory(turn,_):
        p=ScriptedProvider([final('恢复完成')] if turn['resume'] else [tool_reply(call('once','write_file',path='outputs/test.md',content='persist'))])
        providers.append(p);return p
    def event(_,e):
        nonlocal paused
        if e['type']=='tool_result' and not paused:paused=True;raise RunPaused()
    async def scenario():
        m=manager(tmp_path/'chat',factory,on_event=event)
        key=model_key(m.config('deepseek'))
        def initial(d):
            d['general']='PAUSED_OLD_RULE';d['models'][key]={'context_window':64000,'keep_recent_tokens':15000}
        save(m,initial)
        s=m.create_session(mode='creator');t=m.submit(s['id'],'write','pause-mode')
        await m.start();assert (await wait_turn(m,t['id']))['state']=='PAUSED'
        cp=load_checkpoint(m.path(t['id']))
        assert cp['limits']['max_context_estimated_tokens']==57600
        assert cp['context_settings']['keep_recent_tokens']==15000
        def changed(d):
            d['general']='NEW_RULE';d['models'][key]={'context_window':24000,'keep_recent_tokens':6000}
        save(m,changed)
        await m.close()
        m=manager(tmp_path/'chat',factory);await m.start();m.resume(t['id'])
        result=await wait_turn(m,t['id'])
        assert result['state']=='COMPLETED' and result['model_calls']==2 and result['tool_calls']==1
        assert 'PAUSED_OLD_RULE' in providers[-1].requests[0][0]['content']
        assert 'NEW_RULE' not in providers[-1].requests[0][0]['content']
        after=load_checkpoint(m.path(t['id']))
        assert after['limits']==cp['limits'] and after['context_settings']==cp['context_settings']
        assert (m.path(t['id'])/'artifacts/test.md').read_text()=='persist'
        events=m.events(t['id']);assert sum(e['type']=='tool_started' for e in events)==1
        await m.close()
    asyncio.run(scenario())


def test_project_convention_opt_in_root_only_and_freezes_content(tmp_path):
    workspace=tmp_path/'project';workspace.mkdir()
    (workspace/'AGENTS.md').write_text('PROJECT_ROOT_RULE',encoding='utf-8')
    (tmp_path/'AGENTS.md').write_text('PARENT_MUST_NOT_LOAD',encoding='utf-8')
    providers=[]
    def factory(*_):
        p=ScriptedProvider([final('done')]);providers.append(p);return p
    async def scenario():
        m=manager(tmp_path/'chat',factory)
        w=m.bind_workspace(str(workspace));s=m.create_session(w['id'])
        save(m,lambda d:d['projects'].update({w['id']:{'instructions':'SIDECAR_PROJECT','load_agents':True}}))
        turn=m.submit(s['id'],'go','project-freeze')
        (workspace/'AGENTS.md').write_text('CHANGED_LATER',encoding='utf-8')
        await m.start();assert (await wait_turn(m,turn['id']))['state']=='COMPLETED'
        system=providers[0].requests[0][0]['content']
        assert 'PROJECT_ROOT_RULE' in system and 'SIDECAR_PROJECT' in system
        assert 'PARENT_MUST_NOT_LOAD' not in system and 'CHANGED_LATER' not in system
        assert (workspace/'AGENTS.md').read_text()=='CHANGED_LATER'
        assert load_checkpoint(m.path(turn['id']))['behavior']['agents']['sha256']
        await m.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('damage',['missing','oversize','ignored'])
def test_opted_in_agents_failure_refuses_submission(tmp_path,damage):
    wpath=tmp_path/'project';wpath.mkdir()
    if damage!='missing':(wpath/'AGENTS.md').write_text('x'*9000 if damage=='oversize' else 'rule',encoding='utf-8')
    if damage=='ignored':(wpath/'.agentharnessignore').write_text('AGENTS.md',encoding='utf-8')
    m=manager(tmp_path/'chat');w=m.bind_workspace(str(wpath));s=m.create_session(w['id'])
    save(m,lambda d:d['projects'].update({w['id']:{'instructions':'','load_agents':True}}))
    with pytest.raises(ValueError,match='AGENTS.md'):m.submit(s['id'],'task','bad-agents')
    assert not m.store.rows('SELECT * FROM turns');m.store.close()


@pytest.mark.parametrize('mutate',[
    lambda d:d.update(extra=True),lambda d:d.update(version=True),lambda d:d.update(general='x'*6001),
    lambda d:d['modes'].update(bad='x'),lambda d:d['modes'].update(creator=None),
    lambda d:d['projects'].update({'../escape':{'instructions':'','load_agents':True}}),
    lambda d:d['models'].update({'https://evil.test|model':{'context_window':64000,'keep_recent_tokens':4000}}),
    lambda d:d['models'].update({'https://api.deepseek.com|x':{'context_window':True,'keep_recent_tokens':100}}),
    lambda d:d['models'].update({'https://api.deepseek.com|x':{'context_window':8192,'keep_recent_tokens':5000}}),
])
def test_invalid_settings_do_not_partially_write(tmp_path,mutate):
    prefs=Preferences(tmp_path);original=prefs.path.read_bytes();doc=prefs.read();mutate(doc['data'])
    with pytest.raises(ValueError):prefs.save(doc['data'],doc['revision'])
    assert prefs.path.read_bytes()==original


def test_external_file_edit_and_conflict_are_visible(tmp_path):
    prefs=Preferences(tmp_path);old=prefs.read();data=old['data'];data['general']='LOCAL_FILE_EDIT'
    prefs.path.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
    assert prefs.read()['data']['general']=='LOCAL_FILE_EDIT'
    with pytest.raises(ValueError,match='其他窗口'):prefs.save(DEFAULTS,old['revision'])
    prefs.path.write_text('{broken',encoding='utf-8')
    with pytest.raises(ValueError):prefs.read()
    assert prefs.path.read_text()=='{broken'


def test_model_exact_match_and_output_reserve(tmp_path):
    m=manager(tmp_path/'chat');config=m.config('deepseek');key=model_key(config)
    save(m,lambda d:d['models'].update({key:{'context_window':128000,'keep_recent_tokens':20000}}))
    t=m.submit(m.create_session()['id'],'hi','budget-exact');f=json.loads(t['preferences'])
    assert f['behavior']['budget_source']=='configured'
    assert f['limits']['max_context_estimated_tokens']==115200
    assert f['behavior']['context_output_reserve']==16384
    assert f['context_settings']['trigger_tokens']<115200-f['behavior']['context_output_reserve']
    tools=WorkspaceTools(m.storage/'inputs',m.storage/'preview',get_task('chat').policy,None)
    other=m.preferences.snapshot('general',None,tools,ModelConfig(model=config.model+'-other'),m.limits)
    assert other['behavior']['budget_source']=='local_default_not_provider_capacity'
    assert other['behavior']['context_window']==64000
    m.store.close()


def test_invalid_effective_budget_stops_before_queue(tmp_path):
    m=manager(tmp_path/'chat',limits=Limits(max_output_tokens=8000));key=model_key(m.config('deepseek'))
    save(m,lambda d:d['models'].update({key:{'context_window':8192,'keep_recent_tokens':100}}))
    with pytest.raises(ValueError,match='预算不足'):m.submit(m.create_session()['id'],'hi','small-window')
    assert not m.store.rows('SELECT * FROM turns');m.store.close()


def test_token_retention_keeps_more_than_six_small_groups(tmp_path):
    history=[{'role':'system','content':'s'}]
    for i in range(18):history.extend([{'role':'user','content':f'u{i}'},{'role':'assistant','content':f'a{i}'}])
    # Large old tool-independent answer triggers reduction without forcing a fixed six-group tail.
    history[2]['content']='old '*1500
    m=ConversationContext(tmp_path,ContextSettings(trigger_tokens=1200,keep_recent_tokens=1000))
    projected,stats=m.assemble(history,[CONTEXT_SPEC],10000)
    assert stats['compacted'] and len([x for x in projected if x['role']=='assistant'])>6
    assert projected[-2:]==history[-2:]
    assert history[2]['content']=='old '*1500


def test_token_retention_preserves_multi_tool_batch_pairing(tmp_path):
    history=[{'role':'system','content':'s'},{'role':'user','content':'task'}, {'role':'assistant','content':'old '*2000}]
    for i in range(8):
        history.append(tool_reply(call(f'a{i}','read_file',path='inputs/a.md',start_line=1,max_lines=1),call(f'b{i}','read_file',path='inputs/b.md',start_line=1,max_lines=1)).message)
        history.extend([{'role':'tool','tool_call_id':f'{c}{i}','content':'{"ok":true}'} for c in ['a','b']])
    m=ContextManager(tmp_path,ContextSettings(trigger_tokens=1600,keep_recent_tokens=1200))
    projected,stats=m.assemble(history,[CONTEXT_SPEC],10000)
    assert stats['compacted']
    pending=set()
    for message in projected:
        if message['role']=='assistant':assert not pending;pending={c['id'] for c in message.get('tool_calls',[])}
        elif message['role']=='tool':pending.remove(message['tool_call_id'])
        else:assert not pending
    assert not pending


def test_preferences_http_authorization_save_and_conflict(tmp_path):
    m=manager(tmp_path/'chat')
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as client:
        assert client.get('/api/preferences').status_code==403
        client.get('/')
        doc=client.get('/api/preferences').json();data=doc['data'];data['general']='HTTP_PERSISTED'
        assert client.post('/api/preferences',json={'data':data,'revision':doc['revision']}).status_code==403
        headers={'X-AgentHarness':'local'}
        saved=client.post('/api/preferences',json={'data':data,'revision':doc['revision']},headers=headers)
        assert saved.status_code==200
        assert client.post('/api/preferences',json={'data':DEFAULTS,'revision':doc['revision']},headers=headers).status_code==400
        assert client.get('/api/preferences',headers={'Origin':'https://evil.test'}).status_code==403
        assert client.get('/api/preferences').json()['data']['general']=='HTTP_PERSISTED'


def test_legacy_schema_migrates_without_changing_original_rows(tmp_path):
    root=tmp_path/'chat';root.mkdir();db=sqlite3.connect(root/'sessions.sqlite3')
    db.executescript('CREATE TABLE sessions(id TEXT PRIMARY KEY,title TEXT NOT NULL,workspace_id TEXT,profile TEXT NOT NULL,created TEXT NOT NULL);')
    db.execute('INSERT INTO sessions VALUES(?,?,?,?,?)',('a'*32,'old',None,'deepseek','then'));db.commit();db.close()
    m=manager(root)
    assert m.store.rows('SELECT * FROM sessions')==[{'id':'a'*32,'title':'old','workspace_id':None,'profile':'deepseek','created':'then'}]
    assert m.session('a'*32)['mode']=='general';m.store.close()


def test_active_task_ignores_later_edit_and_cancel_starts_no_tool(tmp_path):
    class Slow(ScriptedProvider):
        async def complete(self,*args):
            self.requests.append(copy.deepcopy(args[0]))
            await asyncio.sleep(30)
            return tool_reply(call('late','write_file',path='outputs/late.md',content='no'))
    provider=Slow([])
    async def scenario():
        m=manager(tmp_path/'chat',lambda *_:provider)
        save(m,lambda d:d.update(general='ACTIVE_FROZEN'))
        s=m.create_session(mode='developer');t=m.submit(s['id'],'slow','cancel-preferences')
        await m.start()
        for _ in range(200):
            if provider.requests:break
            await asyncio.sleep(.01)
        assert provider.requests
        save(m,lambda d:d.update(general='LATER_EDIT'))
        assert 'ACTIVE_FROZEN' in provider.requests[0][0]['content']
        assert 'LATER_EDIT' not in provider.requests[0][0]['content']
        m.cancel(t['id']);result=await wait_turn(m,t['id'])
        assert result['state']=='CANCELLED' and result['tool_calls']==0
        assert not (m.path(t['id'])/'artifacts/late.md').exists()
        await m.close()
    asyncio.run(scenario())


def test_budget_change_allows_more_original_history_before_compaction(tmp_path):
    history=[{'role':'system','content':'s'}]
    for i in range(14):history.extend([{'role':'user','content':f'request-{i} '+('x'*1300)}, {'role':'assistant','content':f'answer-{i} '+('y'*1300)}])
    # Match the effective thresholds used by configured 64k vs default 24k budgets.
    small=ConversationContext(tmp_path,ContextSettings(trigger_tokens=12000,keep_recent_tokens=6000))
    other=tmp_path/'larger';other.mkdir()
    large=ConversationContext(other,ContextSettings(trigger_tokens=45560,keep_recent_tokens=15000))
    a,sa=small.assemble(history,[CONTEXT_SPEC],17600)
    b,sb=large.assemble(history,[CONTEXT_SPEC],53600)
    assert sa['compacted'] and not sb['compacted']
    assert b==history and len(a)<len(b)


def test_preferences_endpoint_accepts_bounded_unicode_file_not_keys(tmp_path):
    m=manager(tmp_path/'chat')
    with TestClient(create_app(m),base_url='http://127.0.0.1:8765') as client:
        client.get('/');doc=client.get('/api/preferences').json()
        doc['data']['general']='中文偏好'*1400
        body=json.dumps({'data':doc['data'],'revision':doc['revision']},ensure_ascii=False).encode('utf-8')
        assert len(body)>16000
        response=client.post('/api/preferences',content=body,headers={'X-AgentHarness':'local','Content-Type':'application/json'})
        assert response.status_code==200
        doc=response.json();doc['data']['api_key']='not-supported'
        assert client.post('/api/preferences',json={'data':doc['data'],'revision':doc['revision']},headers={'X-AgentHarness':'local'}).status_code==400


def test_chat_defaults_fit_research_while_cli_and_explicit_limits_are_unchanged(tmp_path):
    m=manager(tmp_path/'chat')
    try:
        turn=m.submit(m.create_session()['id'],'write a report','chat-output-budget')
        limits=json.loads(turn['preferences'])['limits']
        assert limits['max_output_tokens']==32768 and limits['total_output_tokens']==131072
        assert json.loads(turn['preferences'])['behavior']['context_output_reserve']==16384
        assert limits['max_steps']==48
        assert limits['request_timeout']==120 and limits['max_seconds']==1200
        assert limits['max_model_calls']==48 and limits['max_tool_calls']==120
        assert limits['max_context_estimated_tokens']==57600
        assert json.loads(turn['preferences'])['behavior']['context_window']==64000
        assert Limits().max_output_tokens==4000 and Limits().total_output_tokens==16000
    finally:m.store.close()
    explicit=Limits(max_output_tokens=700,total_output_tokens=2000,max_seconds=15,request_timeout=5)
    other=manager(tmp_path/'explicit',limits=explicit)
    try:
        turn=other.submit(other.create_session()['id'],'short','explicit-budget')
        frozen=json.loads(turn['preferences'])['limits']
        assert frozen['max_output_tokens']==700 and frozen['total_output_tokens']==2000
        assert frozen['max_seconds']==15 and frozen['request_timeout']==5
    finally:other.store.close()


@pytest.mark.parametrize('window,keep,output_cap',[(24000,6000,5400),(1000000,32000,32768)])
def test_default_chat_output_fits_existing_model_window_without_rewriting_it(tmp_path,window,keep,output_cap):
    m=manager(tmp_path/'chat');key=model_key(m.config('deepseek'))
    try:
        save(m,lambda d:d['models'].update({key:{'context_window':window,'keep_recent_tokens':keep}}))
        before=m.preferences.path.read_bytes()
        turn=m.submit(m.create_session()['id'],'test model window','fit-existing-window')
        frozen=json.loads(turn['preferences'])
        assert frozen['limits']['max_output_tokens']==output_cap
        assert frozen['behavior']['context_window']==window
        assert frozen['context_settings']['keep_recent_tokens']==keep
        assert frozen['limits']['total_output_tokens']==131072
        assert m.preferences.path.read_bytes()==before
    finally:m.store.close()

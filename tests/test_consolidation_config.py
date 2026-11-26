"""New invocation defaults and explicit private sources; no live credentials or requests."""
import json
from dataclasses import asdict
import pytest
from agentharness import config, cli, chat_web
from agentharness.config import ModelConfig, use_config_file
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider, final


def private_file(tmp_path, **changes):
    path=tmp_path/'config.local.official.json'
    data={'base_url':'https://api.deepseek.com','model':'deepseek-flash',
          'api_key':'fake-consolidation-only','reasoning_effort':'high','reasoning_protocol':'deepseek'}
    data.update(changes)
    path.write_text(json.dumps(data),encoding='utf-8')
    return path


def test_only_new_known_official_route_defaults_high():
    assert ModelConfig().reasoning_effort=='off'  # Historical constructor/checkpoint semantics stay exact.
    assert ModelConfig.from_environment(profile='deepseek').reasoning_effort=='high'
    assert ModelConfig.from_environment(profile='deepseek').reasoning_protocol=='deepseek'
    assert ModelConfig.from_environment(profile='relay').reasoning_effort=='off'
    assert ModelConfig.from_environment(model='unverified-model').reasoning_effort=='off'


@pytest.mark.parametrize('effort',['off','low','high'])
def test_explicit_source_honors_reasoning_without_rewriting_file(tmp_path,effort):
    path=private_file(tmp_path,reasoning_effort=effort); before=path.read_bytes()
    with use_config_file(path):
        selected=ModelConfig.from_environment(profile='deepseek')
        assert selected.reasoning_effort==effort
        assert selected.key(profile='deepseek')=='fake-consolidation-only'
        assert 'fake-consolidation-only' not in json.dumps(asdict(selected))
    assert path.read_bytes()==before


def test_explicit_file_ignores_stale_process_route_and_key_and_resets(tmp_path,monkeypatch):
    path=private_file(tmp_path)
    monkeypatch.setenv('AGENTHARNESS_MODEL','foreign-model')
    monkeypatch.setenv('AGENTHARNESS_BASE_URL','https://api.yunsuisui.top/v1')
    monkeypatch.setenv('DEEPSEEK_API_KEY','foreign-key')
    with use_config_file(path):
        selected=ModelConfig.from_environment()
        assert selected.model=='deepseek-flash' and selected.key()=='fake-consolidation-only'
        other=ModelConfig.from_environment(profile='relay')
        with pytest.raises(ValueError):other.key(profile='relay')
    assert ModelConfig.from_environment().model=='foreign-model'


def test_web_cli_uses_formal_source_only_within_invocation(tmp_path,monkeypatch):
    path=private_file(tmp_path); seen={}; storage=tmp_path/'web'
    def serve(port,**kwargs):
        selected=ModelConfig.from_environment(profile='deepseek')
        seen.update(port=port,config=asdict(selected),key=selected.key(),**kwargs)
        return 0
    monkeypatch.setattr(chat_web,'serve',serve)
    assert cli.main(['web','--port','8779','--config',str(path),'--storage',str(storage),'--learning-resources'])==0
    assert seen['port']==8779 and seen['storage']==str(storage)
    assert seen['config']['reasoning_effort']=='high' and seen['learning_resources_enabled']
    assert not storage.exists()
    with pytest.raises(ValueError):ModelConfig.from_environment().key()


def test_missing_explicit_file_does_not_start_or_fallback(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(chat_web,'serve',lambda *a,**k:pytest.fail('must validate before serving'))
    assert cli.main(['web','--config',str(tmp_path/'missing.json')])!=0
    assert 'contents are not logged' in capsys.readouterr().err


def test_doctor_reports_actual_high_without_network_or_key(tmp_path,capsys):
    path=private_file(tmp_path)
    assert cli.main(['doctor','--config',str(path),'--profile','deepseek'])==0
    output=capsys.readouterr().out; data=json.loads(output)
    assert data['live']=='NOT_RUN' and data['key_configured']
    assert data['provider']['reasoning_effort']=='high'
    assert 'fake-consolidation-only' not in output


@pytest.mark.parametrize('changes',[{'reasoning_protocol':'none'}, {'reasoning_effort':'unsupported'}, {'model':'deepseek-flash','unexpected':'fake-secret'}])
def test_bad_explicit_config_is_redacted(tmp_path,changes):
    path=private_file(tmp_path,**changes)
    with pytest.raises(ValueError) as caught:
        with use_config_file(path):pass
    assert 'fake-consolidation-only' not in str(caught.value)
    assert 'fake-secret' not in str(caught.value)


def test_new_session_freezes_high_roles_but_legacy_constructor_remains_off(tmp_path):
    m=ChatManager(tmp_path/'chat',provider_factory=lambda *_:ScriptedProvider([final()]))
    try:
        s=m.create_session()
        t=m.submit(s['id'],'帮我完成任务','frozen-role',options={'observer':True,'memory':False})
        frozen=json.loads(t['preferences'])
        assert json.loads(t['model_config'])['reasoning_effort']=='high'
        assert frozen['role_configs']['observer']['reasoning_effort']=='high'
        p=m.preferences.read(); k='https://api.deepseek.com|deepseek-flash'
        p['data']['models'][k]={'context_window':64000,'keep_recent_tokens':6000,'reasoning_effort':'off','reasoning_protocol':'deepseek'}
        m.preferences.save(p['data'],p['revision'])
        assert json.loads(m.turn(t['id'])['preferences'])['role_configs']==frozen['role_configs']
        assert m.config('deepseek').reasoning_effort=='off'
    finally:m.store.close()


def test_task_and_chat_messages_share_options_and_idempotency(tmp_path):
    from fastapi.testclient import TestClient
    m=ChatManager(tmp_path/'http',provider_factory=lambda *_:ScriptedProvider([final('ok')]),learning_resources_enabled=True)
    s=m.create_session(); payload={'message':'读可用方法','request_id':'one-shared-message',
        'options':{'memory':False,'skills':True,'observer':False,'review':False,'versions':False}}
    with TestClient(chat_web.create_app(m,port=8779),base_url='http://127.0.0.1:8779') as client:
        client.get('/'); headers={'x-agentharness':'local'}
        a=client.post('/api/tasks/'+s['id']+'/messages',json=payload,headers=headers)
        b=client.post('/api/sessions/'+s['id']+'/messages',json=payload,headers=headers)
        assert a.status_code==b.status_code==200
        assert a.json()['id']==b.json()['id']
        frozen=json.loads(m.turn(a.json()['id'])['preferences'])
        assert frozen['task_options']['skills'] and frozen['task_options']['memory'] is False
        assert frozen['behavior']['learning_resources']['skills']['entries']
        assert len(m.store.rows('SELECT * FROM turns'))==1


@pytest.mark.parametrize('prefix',['tasks','sessions'])
def test_message_endpoints_reject_unknown_fields_without_queueing(tmp_path,prefix):
    from fastapi.testclient import TestClient
    m=ChatManager(tmp_path/'http',provider_factory=lambda *_:ScriptedProvider([final()]))
    s=m.create_session()
    with TestClient(chat_web.create_app(m,port=8779),base_url='http://127.0.0.1:8779') as client:
        client.get('/')
        r=client.post('/api/'+prefix+'/'+s['id']+'/messages',json={'message':'test','request_id':'invalid-field','hidden_option':True},headers={'x-agentharness':'local'})
        assert r.status_code==400
        assert not m.store.rows('SELECT * FROM turns')


def test_explicit_source_cannot_be_written_by_configure(tmp_path):
    path=private_file(tmp_path); original=path.read_bytes()
    with use_config_file(path):
        with pytest.raises(ValueError,match='read-only'):
            config.save_profile('deepseek','another-fake-key')
    assert path.read_bytes()==original


@pytest.mark.parametrize('command',['run','resume','models'])
def test_model_cli_commands_share_explicit_credential_source(tmp_path,monkeypatch,command):
    path=private_file(tmp_path); seen=[]
    async def routed(*_):
        c=ModelConfig.from_environment(profile='deepseek')
        seen.append((c.reasoning_effort,c.key(profile='deepseek')))
        return 0
    monkeypatch.setattr(cli,{'run':'execute','resume':'resume_run','models':'show_models'}[command],routed)
    args=[command,'--config',str(path)]
    if command=='run':args+=['--inputs',str(tmp_path/'inputs')]
    if command=='resume':args+=['--run-dir',str(tmp_path/'old-run')]
    assert cli.main(args)==0
    assert seen==[('high','fake-consolidation-only')]


def test_key_rotation_preserves_explicit_reasoning_choice(tmp_path):
    path=private_file(tmp_path,reasoning_effort='off')
    config.LOCAL_CONFIG_PATH.write_bytes(path.read_bytes())
    config.save_profile('deepseek','rotated-fake-key')
    selected=ModelConfig.from_environment(profile='deepseek')
    assert selected.reasoning_effort=='off' and selected.reasoning_protocol=='deepseek'
    assert selected.key(profile='deepseek')=='rotated-fake-key'

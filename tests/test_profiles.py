"""Named provider configuration; keys in this module are fake test-only markers."""
import json
import getpass
from dataclasses import asdict
import pytest
from agentharness import config, cli
from agentharness.config import ModelConfig, PROFILE_DEFAULTS, save_profile

RELAY = 'fake-relay-key-never-real'
OFFICIAL = 'fake-official-key-never-real'


def legacy():
    config.LOCAL_CONFIG_PATH.write_text(json.dumps({**PROFILE_DEFAULTS['relay'],'api_key':RELAY}),encoding='utf-8')


def test_legacy_relay_is_selectable_without_reentering_key():
    legacy()
    cfg=ModelConfig.from_environment(profile='relay')
    assert cfg.key(profile='relay')==RELAY and cfg.model=='gpt-6.1-sol'
    assert RELAY not in repr(cfg) and RELAY not in json.dumps(asdict(cfg))


def test_save_official_preserves_relay_and_current_default():
    legacy()
    result=save_profile('deepseek',OFFICIAL)
    assert result['default_profile']=='relay' and OFFICIAL not in str(result)
    assert ModelConfig.from_environment().base_url==PROFILE_DEFAULTS['relay']['base_url']
    for name,key in [('relay',RELAY),('deepseek',OFFICIAL)]:
        cfg=ModelConfig.from_environment(profile=name)
        assert cfg.base_url==PROFILE_DEFAULTS[name]['base_url'] and cfg.key(profile=name)==key
    assert not config.LOCAL_CONFIG_PATH.with_name('config.local.pending').exists()


def test_can_change_default_without_losing_other_profile():
    save_profile('relay',RELAY)
    save_profile('deepseek',OFFICIAL,model='operator-selected-official-model',make_default=True)
    cfg=ModelConfig.from_environment()
    assert cfg.model=='operator-selected-official-model' and cfg.key()==OFFICIAL
    assert ModelConfig.from_environment(profile='relay').key(profile='relay')==RELAY


@pytest.mark.parametrize('name,key',[('relay',RELAY),('deepseek',OFFICIAL)])
def test_explicit_profile_ignores_generic_stale_settings(monkeypatch,name,key):
    monkeypatch.setenv('AGENTHARNESS_API_KEY','fake-foreign-generic-key')
    monkeypatch.setenv('AGENTHARNESS_BASE_URL','https://api.yunsuisui.top')
    monkeypatch.setenv('AGENTHARNESS_MODEL','foreign-model')
    monkeypatch.setenv(config.PROFILE_KEYS[name],key)
    cfg=ModelConfig.from_environment(profile=name)
    assert cfg.model==PROFILE_DEFAULTS[name]['model'] and cfg.key(profile=name)==key


def test_missing_official_never_borrows_saved_relay_or_generic_key(monkeypatch):
    legacy(); monkeypatch.setenv('AGENTHARNESS_API_KEY',RELAY)
    cfg=ModelConfig.from_environment(profile='deepseek')
    with pytest.raises(ValueError,match='Live NOT_RUN'):
        cfg.key(profile='deepseek')


def test_profile_endpoint_mismatch_rejected():
    with pytest.raises(ValueError,match='do not match'):
        ModelConfig.from_environment(profile='deepseek',base_url='https://api.yunsuisui.top')
    with pytest.raises(ValueError,match='do not match'):
        ModelConfig().key(profile='relay')


@pytest.mark.parametrize('data',[
    {'default_profile':'relay','profiles':{}},
    {'default_profile':'deepseek','profiles':{'relay':{**PROFILE_DEFAULTS['relay'],'api_key':RELAY}}},
    {'default_profile':'deepseek','profiles':{'deepseek':{**PROFILE_DEFAULTS['relay'],'api_key':RELAY}}},
    {'default_profile':[],'profiles':{'deepseek':{**PROFILE_DEFAULTS['deepseek'],'api_key':OFFICIAL}}},
])
def test_invalid_profile_config_is_redacted(data):
    config.LOCAL_CONFIG_PATH.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError) as caught:
        ModelConfig.from_environment()
    assert RELAY not in str(caught.value) and OFFICIAL not in str(caught.value)


def test_configuration_cli_hidden_input_and_no_echo(monkeypatch,capsys):
    legacy(); monkeypatch.setattr(getpass,'getpass',lambda _:OFFICIAL)
    assert cli.main(['configure','--profile','deepseek'])==0
    output=capsys.readouterr().out
    assert OFFICIAL not in output and RELAY not in output
    assert ModelConfig.from_environment(profile='deepseek').key(profile='deepseek')==OFFICIAL
    assert cli.main(['doctor','--profile','relay'])==0
    assert cli.main(['doctor','--profile','deepseek'])==0
    output=capsys.readouterr().out
    assert 'key_configured' in output and OFFICIAL not in output and RELAY not in output


def test_doctor_official_does_not_make_network_call_or_borrow_relay(capsys):
    legacy()
    assert cli.main(['doctor','--profile','deepseek'])==2
    data=json.loads(capsys.readouterr().out)
    assert data['key_configured'] is False and data['live']=='NOT_RUN'
    assert data['provider']['base_url']=='https://api.deepseek.com'


def test_preexisting_pending_configuration_is_not_deleted():
    legacy()
    pending=config.LOCAL_CONFIG_PATH.with_name('config.local.pending')
    pending.write_text('user-owned-pending',encoding='utf-8')
    before=config.LOCAL_CONFIG_PATH.read_bytes()
    with pytest.raises(FileExistsError): save_profile('deepseek',OFFICIAL)
    assert pending.read_text(encoding='utf-8')=='user-owned-pending'
    assert config.LOCAL_CONFIG_PATH.read_bytes()==before


def test_named_default_does_not_borrow_generic_key_or_model(monkeypatch):
    save_profile('relay',RELAY)
    save_profile('deepseek',OFFICIAL,make_default=True)
    monkeypatch.setenv('AGENTHARNESS_API_KEY',RELAY)
    monkeypatch.setenv('AGENTHARNESS_MODEL','stale-relay-model')
    monkeypatch.setenv('AGENTHARNESS_BASE_URL','https://api.yunsuisui.top')
    cfg=ModelConfig.from_environment()
    assert cfg.base_url=='https://api.deepseek.com' and cfg.model=='deepseek-flash' and cfg.key()==OFFICIAL


def test_explicit_legacy_relay_key_still_works_after_official_profile_saved():
    legacy(); save_profile('deepseek',OFFICIAL)
    assert ModelConfig.from_environment(profile='relay').key(profile='relay')==RELAY

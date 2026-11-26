import json
from pathlib import Path
import pytest
from agentharness import config
from agentharness.config import ModelConfig
from agentharness.cli import main
from agentharness.tools import FileTools, ToolFailure

FAKE_SECRET = 'unit-test-placeholder-not-a-real-key'


def write_local(data=None):
    data = data or {'base_url': 'https://api.yunsuisui.top/v1', 'model': 'gpt-6.1-sol', 'api_key': FAKE_SECRET}
    config.LOCAL_CONFIG_PATH.write_text(json.dumps(data), encoding='utf-8-sig')


@pytest.fixture(autouse=True)
def no_process_credentials(monkeypatch):
    for name in ['AGENTHARNESS_API_KEY', 'DEEPSEEK_API_KEY', 'AGENTHARNESS_BASE_URL', 'AGENTHARNESS_MODEL']:
        monkeypatch.delenv(name, raising=False)


def test_local_config_selects_endpoint_model_and_key_without_env():
    write_local()
    selected = ModelConfig.from_environment()
    assert selected.base_url == 'https://api.yunsuisui.top/v1'
    assert selected.model == 'gpt-6.1-sol'
    assert selected.key() == FAKE_SECRET
    assert FAKE_SECRET not in repr(selected)


def test_explicit_environment_key_and_options_take_precedence(monkeypatch):
    write_local()
    monkeypatch.setenv('AGENTHARNESS_API_KEY', 'another-test-placeholder')
    monkeypatch.setenv('AGENTHARNESS_MODEL', 'explicit-model')
    selected = ModelConfig.from_environment()
    assert selected.model == 'explicit-model'
    assert selected.key() == 'another-test-placeholder'
    assert ModelConfig.from_environment(model='argument-model').model == 'argument-model'


def test_file_key_is_bound_to_its_endpoint():
    write_local()
    selected = ModelConfig.from_environment(base_url='https://api.deepseek.com')
    with pytest.raises(ValueError, match='different endpoint'):
        selected.key()


@pytest.mark.parametrize('content', ['{"api_key":"' + FAKE_SECRET + '"', '[]', '{}',
    '{"base_url":5,"model":"x","api_key":"x"}',
    '{"base_url":"x","model":"x","api_key":""}', 'x'*16385])
def test_malformed_local_config_errors_do_not_echo_contents(content):
    config.LOCAL_CONFIG_PATH.write_text(content, encoding='utf-8')
    with pytest.raises(ValueError) as caught:
        ModelConfig.from_environment()
    assert FAKE_SECRET not in str(caught.value)
    assert 'contents are not logged' in str(caught.value)


def test_doctor_accepts_local_config_but_never_prints_key(capsys):
    write_local()
    assert main(['doctor']) == 0
    output = capsys.readouterr().out
    assert FAKE_SECRET not in output
    assert json.loads(output)['key_configured'] is True


def test_no_local_key_in_serialized_public_run_config():
    from dataclasses import asdict
    write_local()
    selected = ModelConfig.from_environment()
    data = asdict(selected)
    # Thinking selection is public frozen run metadata, never credentials.
    assert set(data) == {'base_url', 'model', 'reasoning_effort', 'reasoning_protocol'}
    assert data['reasoning_effort']=='off' and data['reasoning_protocol']=='none'
    assert FAKE_SECRET not in json.dumps(data)


def test_file_tool_rejects_private_config_even_if_added_after_init(inputs, tmp_path):
    output = tmp_path/'output'; output.mkdir()
    tools = FileTools(inputs, output)
    (inputs/'config.local.json').write_text(FAKE_SECRET)
    result = tools.execute('read_file', json.dumps({'path':'inputs/config.local.json','start_line':1,'max_lines':5}))
    assert result['error']['code'] == 'path_denied'
    assert FAKE_SECRET not in json.dumps(result)
    with pytest.raises(ToolFailure):
        FileTools(inputs, output)


def test_private_config_is_already_ignored_by_git():
    root = Path(__file__).resolve().parents[1]
    assert 'config.local.*' in (root/'.gitignore').read_text(encoding='utf-8').splitlines()

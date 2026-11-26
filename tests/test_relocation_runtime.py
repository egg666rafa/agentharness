"""Regressions exposed when the project runs outside a Low-labeled workspace."""
import asyncio
import pytest
from agentharness.browser_tools import BrowserAdapter
from agentharness.execution import DockerWorkBackend
from agentharness.public_web import public_url
from agentharness.sandbox import docker_environment
from agentharness.tools import ToolFailure


@pytest.mark.parametrize('url', [
    'http://127.0.0.1', 'http://10.0.0.1', 'http://169.254.169.254',
    'http://[::1]', 'http://192.168.1.1', 'http://224.0.0.1',
    'http://[ff02::1]', 'http://[64:ff9b::a9fe:a9fe]', 'http://[2002:7f00:1::]',
])
def test_private_literal_rejected_before_browser_start(tmp_path, monkeypatch, url):
    monkeypatch.delenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS', raising=False)
    browser = BrowserAdapter(tmp_path)
    async def must_not_start():
        raise AssertionError('A disallowed literal must be rejected before allocating browser resources')
    monkeypatch.setattr(browser, 'start', must_not_start)
    with pytest.raises(ToolFailure) as caught:
        asyncio.run(browser.execute('browser_navigate', {'url': url}))
    assert caught.value.code == 'path_denied'
    assert browser.driver is None and browser.browser is None


@pytest.mark.parametrize('url', ['https://1.1.1.1', 'http://8.8.8.8', 'https://[2606:4700:4700::1111]'])
def test_public_literal_shape_remains_supported_without_network(url):
    assert str(public_url(url)).rstrip('/') == url


def test_work_container_starts_with_explicit_clean_environment(tmp_path, monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_API_KEY', 'PRIVATE_SENTINEL')
    monkeypatch.setenv('GPG_KEY', 'PRIVATE_SENTINEL')
    backend = DockerWorkBackend()
    backend.image_id = 'sha256:' + 'a' * 64
    backend.ready = True  # argv contract double only, never a real boundary PASS.
    args = backend.argv('test-environment', tmp_path, 'python --version')
    assert '--entrypoint=/usr/bin/env' in args
    command = args[args.index(backend.image_id) + 1:]
    assert command[0] == '-i'
    shell = command.index('/bin/sh')
    variables = dict(value.split('=', 1) for value in command[1:shell])
    assert variables == {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/tmp',
                         'TMPDIR': '/tmp', 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}
    assert command[shell:] == ['/bin/sh', '-c', 'python --version']
    assert '--network=none' in args and '--read-only' in args and '--cap-drop=ALL' in args
    assert '--user=65532:65532' in args and '--security-opt=no-new-privileges' in args
    assert 'PRIVATE_SENTINEL' not in str(args)
    assert 'AGENTHARNESS_API_KEY' not in docker_environment() and 'GPG_KEY' not in docker_environment()

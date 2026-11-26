"""Execution requires explicit startup intent and a real validated backend."""
import asyncio
import pytest
from agentharness.sessions import ChatManager
from agentharness.tools import ToolFailure
from agentharness.cli import main
import agentharness.execution as execution
from conftest import ScriptedProvider,final

def factory(*a):return ScriptedProvider([final()])

def test_default_start_never_probes_docker(tmp_path,monkeypatch):
    def forbidden(*a,**k):raise AssertionError('No automatic Docker probe')
    monkeypatch.setattr(execution,'DockerWorkBackend',forbidden)
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory);await m.start()
        assert not m.index()['execution']['validated'] and m.execution is None
        await m.close()
    asyncio.run(scenario())

def test_explicit_failed_probe_keeps_commands_disabled(tmp_path,monkeypatch):
    class Backend:
        ready=False
        def __init__(self,image):self.image=image
        async def prepare(self,path):raise ToolFailure('isolation_unavailable','fixture probe denied')
    monkeypatch.setattr(execution,'DockerWorkBackend',Backend)
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory,execution_image='local-image');await m.start()
        assert m.worker and not m.execution and not m.processes.backend
        assert m.index()['execution']['validated'] is False
        assert m.execution_error=='fixture probe denied'
        await m.close()
    asyncio.run(scenario())

def test_explicit_probe_is_awaited_before_worker_start(tmp_path,monkeypatch):
    calls=[]
    class Backend:
        ready=False
        def __init__(self,image):self.image=image
        async def prepare(self,path):
            assert not calls;await asyncio.sleep(.01);calls.append(str(path));self.ready=True
        def public(self):return {'validated':self.ready,'image':self.image}
    monkeypatch.setattr(execution,'DockerWorkBackend',Backend)
    async def scenario():
        m=ChatManager(tmp_path/'chat',factory,execution_image='local-image');await m.start()
        assert calls and m.processes.backend is m.execution
        assert m.index()['execution']['validated'] is True
        await m.close()
    asyncio.run(scenario())

def test_cannot_mix_injected_backend_and_image(tmp_path):
    with pytest.raises(ValueError,match='not both'):
        ChatManager(tmp_path/'chat',factory,execution=object(),execution_image='image')

def test_cli_explicit_image_is_forwarded(monkeypatch):
    import agentharness.chat_web as web
    seen=[]
    def serve(port,execution_image=None,max_concurrent_tasks=2,learning_resources_enabled=False,storage=None):
        seen.append((port,execution_image,max_concurrent_tasks,learning_resources_enabled,storage))
        return 0
    monkeypatch.setattr(web,'serve',serve)
    assert main(['web','--port','8779','--execution-image','python:3.12-slim'])==0
    assert seen==[(8779,'python:3.12-slim',2,False,None)]
    assert main(['web','--port','8779','--learning-resources','--storage','D:/trial'])==0
    assert seen[-1]==(8779,None,2,True,'D:/trial')
    assert main(['web','--legacy','--execution-image','image'])==2
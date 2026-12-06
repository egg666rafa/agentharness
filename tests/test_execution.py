"""Execution-layer tests: fake container backend through the real dispatcher, plus a
real subprocess ProcessRegistry. The Docker container boundary itself is NOT verified
here (engine unavailable on this machine); that stays NOT_RUN, not passed."""
import asyncio
import json
import sys
import time
from pathlib import Path
import pytest

from agentharness.dispatcher import ToolDispatcher
from agentharness.execution import DockerWorkBackend, ProcessRegistry, EXECUTION_SPECS
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure
from agentharness.control import RunControl
from agentharness.workspace import WorkspaceTools


class FakeBackend:
    """Container protocol double: records commands, returns scripted results."""

    def __init__(self, results=None, ready=True):
        self.ready = ready
        self.image_id = 'sha256:' + '0' * 64
        self.image = 'python:3.12-slim'
        self.results = results or []
        self.commands = []
        self.last_cleanup_confirmed = True

    def public(self):
        return {'backend': 'docker-work', 'validated': self.ready}

    def _remove(self, name):
        return True

    async def prepare(self, work_hint):
        self.ready = True
        return self.public()

    async def run(self, command, work_root, timeout):
        self.commands.append(command)
        if not self.results:
            return {'exit_code': 0, 'output': 'ok from container\n', 'truncated': False, 'seconds': 0.01}
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make_tools(tmp_path):
    inp = tmp_path / 'inputs'; inp.mkdir(parents=True); out = tmp_path / 'outputs'; out.mkdir()
    work = tmp_path / 'work'
    return WorkspaceTools(inp, out, get_task('chat').policy, work_root=work)


def make_dispatcher(tmp_path, execution=None, processes=None):
    control = RunControl()
    tools = make_tools(tmp_path)
    dispatcher = ToolDispatcher(tools, get_task('chat').policy, control, execution=execution, processes=processes)
    dispatcher.session_id = 's1'
    return dispatcher, tools, control


def call(dispatcher, name, **args):
    return asyncio.run(dispatcher.execute_async(name, json.dumps(args, ensure_ascii=False), 30))


# ---------------------------------------------------------------- specs gating

def test_specs_absent_without_backend(tmp_path):
    dispatcher, _, _ = make_dispatcher(tmp_path)
    names = {s['function']['name'] for s in dispatcher.specs}
    assert not names & {'run_command', 'start_process', 'process_status', 'stop_process'}


def test_specs_present_with_ready_backend(tmp_path):
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=FakeBackend(), processes=ProcessRegistry(tmp_path / 'reg'))
    names = {s['function']['name'] for s in dispatcher.specs}
    assert {'run_command', 'start_process', 'process_status', 'process_status', 'read_process_output',
            'stop_process', 'list_processes'} <= names


# ---------------------------------------------------------------- run_command through dispatcher

def test_run_command_real_exit_code_and_output(tmp_path):
    backend = FakeBackend(results=[{'exit_code': 3, 'output': 'boom\n', 'truncated': False, 'seconds': 0.01}])
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=backend)
    outcome = call(dispatcher, 'run_command', command='false', timeout_seconds=5)
    assert outcome.dispatched
    assert not outcome.result['ok'] and outcome.result['error']['code'] == 'command_failed'
    assert outcome.result['data']['exit_code'] == 3 and 'boom' in outcome.result['data']['output']
    assert outcome.result['error']['action'] == 'repair'
    assert outcome.result['data']['container_cleanup_confirmed'] is True


def test_run_command_success(tmp_path):
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=FakeBackend())
    outcome = call(dispatcher, 'run_command', command='python --version', timeout_seconds=10)
    assert outcome.result['ok'] and outcome.result['data']['exit_code'] == 0
    assert 'ok from container' in outcome.result['data']['output']


def test_run_command_refused_without_backend(tmp_path):
    dispatcher, _, _ = make_dispatcher(tmp_path)
    outcome = call(dispatcher, 'run_command', command='anything', timeout_seconds=5)
    assert not outcome.result['ok'] and outcome.result['error']['code'] == 'isolation_unavailable'
    assert outcome.result['error']['action'] == 'stop'


def test_run_command_confirmed_cleanup_timeout_allows_inspect_and_repair(tmp_path):
    class Slow(FakeBackend):
        async def run(self, *a, **k):
            await asyncio.sleep(5)
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=Slow())
    loop = asyncio.new_event_loop()
    outcome = loop.run_until_complete(dispatcher.execute_async('run_command', json.dumps(
        {'command': 'sleep 30', 'timeout_seconds': 1}), 1))
    loop.close()
    assert outcome.result['error']['code'] == 'command_failed'
    assert outcome.result['error']['action'] == 'repair'
    assert outcome.result['error']['cause'] == 'tool_timeout'
    assert outcome.result['container_cleanup_confirmed'] is True


# ---------------------------------------------------------------- process registry with real subprocesses

class LocalSpawnBackend(FakeBackend):
    """Runs a REAL local subprocess where the container would run; boundary itself unverified."""

    async def _spawn(self, name, work_root, command):
        return await asyncio.create_subprocess_exec(
            sys.executable, '-X', 'utf8', '-c', command, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT, cwd=str(work_root))

    async def _run(self, command, work_root, timeout):
        process = await self._spawn('name', work_root, command)
        output = await process.stdout.read()
        await process.wait()
        return {'exit_code': process.returncode, 'output': output.decode('utf-8', 'replace'),
                'truncated': False, 'seconds': 0.01}


def wait_state(registry, process_id, state, timeout=5):
    async def wait():
        for _ in range(int(timeout * 100)):
            item = registry.items[process_id]
            if item['state'] == state:
                return item
            await asyncio.sleep(.01)
        raise AssertionError(registry.items[process_id])
    return wait


def test_process_lifecycle_start_status_output_stop(tmp_path):
    async def scenario():
        backend = LocalSpawnBackend()
        registry = ProcessRegistry(tmp_path / 'reg')
        registry.bind(backend)
        work = tmp_path / 'work'; work.mkdir()
        started = registry.start('sess', "print('第一行',flush=True);import time;time.sleep(8)", work)
        pid = started['process_id']
        await asyncio.sleep(.6)
        assert registry.status('sess', pid)['state'] == 'running'
        page = registry.read_output('sess', pid, 0, 4000)
        assert '第一行' in page['text']
        stopped = await registry.stop('sess', pid)
        assert stopped['state'] == 'stopped' and stopped['container_cleanup_confirmed'] is True
        await asyncio.sleep(.05)
        assert registry.status('sess', pid)['state'] == 'stopped'
        assert registry.status('sess', pid)['exit_code'] is not None
    asyncio.run(scenario())


def _terminal_record(i, command='命令' * 100):
    return {'process_id': f'proc-{i:016x}', 'session_id': 'sess', 'command': command,
            'container': f'agentharness-work-{i:032x}', 'state': 'exited',
            'exit_code': 0, 'container_cleanup_confirmed': True}


def test_process_ledger_reopens_above_previous_limit(tmp_path):
    registry = ProcessRegistry(tmp_path)
    registry.items = {item['process_id']: item for item in (_terminal_record(i) for i in range(3000))}
    registry._save()
    assert 1024 * 1024 < registry.ledger.stat().st_size < 10 * 1024 * 1024
    assert ProcessRegistry(tmp_path).items == registry.items


def test_process_ledger_read_and_write_use_same_utf8_byte_limit(tmp_path, monkeypatch):
    registry = ProcessRegistry(tmp_path)
    item = _terminal_record(1)
    registry.items[item['process_id']] = item
    registry._save()
    before = registry.ledger.read_bytes()
    monkeypatch.setattr('agentharness.execution.MAX_PROCESS_LEDGER_BYTES', len(before), raising=False)
    assert ProcessRegistry(tmp_path).items == registry.items
    registry._save()  # The exact shared limit is accepted by both sides.
    item['command'] += '多'
    with pytest.raises(ToolFailure, match='ledger.*limit'):
        registry._save()
    assert registry.ledger.read_bytes() == before
    assert not registry.ledger.with_suffix('.json.pending').exists()
    registry.ledger.write_bytes(before + b' ')
    with pytest.raises(ToolFailure, match='ledger.*limit'):
        ProcessRegistry(tmp_path)


def test_process_ledger_full_rejects_start_without_losing_history(tmp_path, monkeypatch):
    async def scenario():
        registry = ProcessRegistry(tmp_path)
        registry.bind(LocalSpawnBackend())
        item = _terminal_record(1)
        registry.items[item['process_id']] = item
        registry._save()
        # A start could fit as-is, but not with room for the cleanup receipt.
        monkeypatch.setattr('agentharness.execution.MAX_PROCESS_LEDGER_BYTES',
                            registry.ledger.stat().st_size + 440, raising=False)
        before = registry.ledger.read_bytes()
        with pytest.raises(ToolFailure, match='ledger.*limit') as error:
            started = registry.start('other', "print('never started')", tmp_path)
            # Keep the assertion usable against the broken implementation too.
            await registry.tasks[started['process_id']]
        assert error.value.code == 'output_limit'
        assert registry.tasks == {} and registry.handles == {}
        assert registry.ledger.read_bytes() == before
        assert set(registry.items) == {item['process_id']}
        assert list(tmp_path.glob('process-*.log')) == []
    asyncio.run(scenario())


def test_process_ledger_persists_terminal_receipt_with_reserved_headroom(tmp_path, monkeypatch):
    from agentharness.execution import PROCESS_RECEIPT_HEADROOM

    async def scenario():
        registry = ProcessRegistry(tmp_path)
        registry.bind(LocalSpawnBackend())
        pid = registry.start('sess', "print('测试完成');raise SystemExit(7)", tmp_path)['process_id']
        monkeypatch.setattr('agentharness.execution.MAX_PROCESS_LEDGER_BYTES',
                            registry.ledger.stat().st_size + PROCESS_RECEIPT_HEADROOM)
        await registry.tasks[pid]
        record = ProcessRegistry(tmp_path).status('sess', pid)
        assert record['state'] == 'exited' and record['exit_code'] == 7
        assert record['container_cleanup_confirmed'] is True
    asyncio.run(scenario())


def test_process_completes_with_exit_code(tmp_path):
    async def scenario():
        backend = LocalSpawnBackend()
        registry = ProcessRegistry(tmp_path / 'reg')
        registry.bind(backend)
        work = tmp_path / 'work'; work.mkdir()
        pid = registry.start('sess', "print('done');raise SystemExit(7)", work)['process_id']
        item = await wait_state(registry, pid, 'exited')()
        assert item['exit_code'] == 7
        assert 'done' in registry.read_output('sess', pid, 0, 4000)['text']
    asyncio.run(scenario())


def test_process_isolated_per_session(tmp_path):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg')
        registry.bind(LocalSpawnBackend())
        work = tmp_path / 'work'; work.mkdir()
        pid = registry.start('sess-a', "import time;time.sleep(5)", work)['process_id']
        with pytest.raises(ToolFailure):
            registry.status('sess-b', pid)
        with pytest.raises(ToolFailure):
            registry.read_output('sess-b', pid, 0, 100)
        await registry.stop('sess-a', pid)
    asyncio.run(scenario())


def test_process_output_offset_pagination(tmp_path):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg')
        registry.bind(LocalSpawnBackend())
        work = tmp_path / 'work'; work.mkdir()
        pid = registry.start('sess', "print('X' * 100);print('Y' * 100)", work)['process_id']
        await wait_state(registry, pid, 'exited')()
        page1 = registry.read_output('sess', pid, 0, 50)
        assert len(page1['text']) == 50 and page1['next_offset'] == 50
        page2 = registry.read_output('sess', pid, 50, 50)
        assert page2['text'].startswith('X' * 50)
        with pytest.raises(ToolFailure):
            registry.read_output('sess', pid, 999999, 10)
    asyncio.run(scenario())


def test_registry_restart_marks_unknown(tmp_path):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg')
        registry.bind(LocalSpawnBackend())
        work = tmp_path / 'work'; work.mkdir()
        pid = registry.start('sess', "import time;time.sleep(5)", work)['process_id']
        registry._save()
        assert registry.items[pid]['state'] == 'running'
        revived = ProcessRegistry(tmp_path / 'reg')
        assert revived.status('sess', pid)['state'] == 'unknown_after_restart'
        await registry.stop('sess', pid)
    asyncio.run(scenario())


def test_start_process_through_dispatcher_and_unavailable(tmp_path):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg')
        registry.bind(LocalSpawnBackend())
        dispatcher, _, _ = make_dispatcher(tmp_path, execution=LocalSpawnBackend(), processes=registry)
        outcome = await dispatcher.execute_async('start_process', json.dumps({'command': "import time;time.sleep(5)"}), 30)
        assert outcome.result['ok'] and outcome.result['data']['state'] == 'running'
        pid = outcome.result['data']['process_id']
        listing = dispatcher.execute('list_processes', '{}')
        assert [p['process_id'] for p in listing.result['data']['processes']] == [pid]
        no_backend, _, _ = make_dispatcher(tmp_path / 'second', processes=ProcessRegistry(tmp_path / 'reg2'))
        outcome2 = await no_backend.execute_async('start_process', json.dumps({'command': 'x'}), 30)
        assert not outcome2.result['ok'] and outcome2.result['error']['code'] == 'isolation_unavailable'
        await registry.stop('s1', pid)
    asyncio.run(scenario())


# ---------------------------------------------------------------- Docker backend preflight honesty

def test_docker_backend_unreachable_is_honest(tmp_path, monkeypatch):
    # Force unavailable deterministically; never probe a real engine in unit tests.
    backend = DockerWorkBackend()
    monkeypatch.setattr(backend, 'docker', None)

    async def scenario():
        with pytest.raises(ToolFailure) as exc:
            await backend.prepare(tmp_path)
        assert 'no host fallback' in exc.value.message or 'Docker' in exc.value.message
        assert backend.ready is False and backend.blocked_reason
    asyncio.run(scenario())


# Regression tests use only protocol doubles / fixed Python children, never real Docker.
def test_start_process_sync_registry_contract(tmp_path):
    class Registry:
        def start(self, *args):
            return {'process_id': 'test-stub', 'state': 'running'}
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=FakeBackend(), processes=Registry())
    outcome = call(dispatcher, 'start_process', command='not-executed')
    assert outcome.result['ok'] and outcome.result['data']['process_id'] == 'test-stub'


def test_backend_probe_does_not_require_already_ready(tmp_path, monkeypatch):
    backend = DockerWorkBackend()
    backend.docker = 'protocol-double-not-docker'
    def metadata():
        backend.image_id = 'sha256:' + '0' * 64
    monkeypatch.setattr(backend, '_preflight', metadata)
    monkeypatch.setattr(backend, '_remove', lambda name: True)
    seen = []
    class Output:
        async def read(self, size):
            return b''
    class Process:
        stdout = Output()
        returncode = 0
        async def wait(self):
            return 0
    async def spawn(*argv, **kwargs):
        assert backend.ready is False
        assert '--network=none' in argv and '--pull=never' in argv
        seen.append(argv)
        return Process()
    monkeypatch.setattr(asyncio, 'create_subprocess_exec', spawn)
    assert asyncio.run(backend.prepare(tmp_path / 'probe'))['validated'] is True
    assert len(seen) == 1


def test_stop_during_another_spawn_does_not_kill_first_process(tmp_path):
    class Delayed(LocalSpawnBackend):
        async def _spawn(self, name, work_root, command):
            if command == 'DELAYED':
                await asyncio.sleep(30)
            return await super()._spawn(name, work_root, command)
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg')
        registry.bind(Delayed())
        work = tmp_path / 'work'; work.mkdir()
        first = registry.start('s', "print('alive',flush=True);import time;time.sleep(30)", work)['process_id']
        await asyncio.sleep(.2)
        second = registry.start('s', 'DELAYED', work)['process_id']
        try:
            await asyncio.sleep(.05)
            await registry.stop('s', second)
            await asyncio.sleep(.05)
            assert registry.status('s', first)['state'] == 'running'
        finally:
            await registry.stop('s', first)
            await registry.stop('s', second)
    asyncio.run(scenario())


def test_full_process_command_is_executed_not_ledger_preview(tmp_path):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg'); registry.bind(LocalSpawnBackend())
        work = tmp_path / 'work'; work.mkdir()
        command = 'padding=' + repr('x' * 240) + ";print('FULL_COMMAND',flush=True)"
        pid = registry.start('s', command, work)['process_id']
        await wait_state(registry, pid, 'exited')()
        assert registry.status('s', pid)['exit_code'] == 0
        assert 'FULL_COMMAND' in registry.read_output('s', pid, 0, 100)['text']
    asyncio.run(scenario())


def test_process_unicode_offsets_are_characters(tmp_path):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg'); registry.bind(LocalSpawnBackend())
        work = tmp_path / 'work'; work.mkdir()
        pid = registry.start('s', "print('青竹你好',end='',flush=True)", work)['process_id']
        await wait_state(registry, pid, 'exited')()
        first = registry.read_output('s', pid, 0, 2)
        second = registry.read_output('s', pid, first['next_offset'], 2)
        assert first['text'] == '青竹' and second['text'] == '你好'
    asyncio.run(scenario())


@pytest.mark.parametrize('name,args', [
    ('list_processes', {'unexpected': True}),
    ('process_status', {'process_id': []}),
    ('read_process_output', {'process_id':'x','offset':-1,'max_chars':999999}),
    ('stop_process', {'process_id':'x','extra':True}),
])
def test_process_dispatch_contract_is_strict(tmp_path, name, args):
    registry = ProcessRegistry(tmp_path / 'reg')
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=FakeBackend(), processes=registry)
    result = call(dispatcher, name, **args)
    assert result.result['error']['code'] == 'invalid_arguments'
    assert result.error_action == 'repair'


def test_registry_rejects_damaged_ledger(tmp_path):
    (tmp_path / 'processes.json').write_text('broken', encoding='utf-8')
    with pytest.raises(ToolFailure, match='ledger'):
        ProcessRegistry(tmp_path)


def test_registry_save_failure_starts_no_task(tmp_path, monkeypatch):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg'); registry.bind(LocalSpawnBackend())
        def fail(*args, **kwargs):
            raise OSError('test persistence failure')
        monkeypatch.setattr('agentharness.execution.atomic_json', fail)
        with pytest.raises(ToolFailure, match='Process ledger could not be persisted') as error:
            registry.start('s', 'not-executed', tmp_path)
        assert error.value.code == 'file_error'
        assert not registry.items and not registry.tasks
    asyncio.run(scenario())


def test_process_cleanup_failure_disables_backend(tmp_path):
    class Uncertain(LocalSpawnBackend):
        def _remove(self, name):
            return False
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg'); backend = Uncertain(); registry.bind(backend)
        work = tmp_path / 'work'; work.mkdir()
        pid = registry.start('s', "print('done')", work)['process_id']
        await asyncio.wait_for(registry.tasks[pid], 5)
        assert backend.ready is False
        assert registry.status('s', pid)['state'] == 'cleanup_failed'
        with pytest.raises(ToolFailure):
            await registry.stop('s', pid)
    asyncio.run(scenario())


def test_default_chat_start_never_probes_real_execution(tmp_path, monkeypatch):
    from agentharness.sessions import ChatManager
    async def forbidden(*args, **kwargs):
        raise AssertionError('Default startup must not probe Docker')
    monkeypatch.setattr(DockerWorkBackend, 'prepare', forbidden)
    async def scenario():
        manager = ChatManager(tmp_path / 'chat')
        await manager.start()
        try:
            await asyncio.sleep(.01)
            assert manager.execution is None
            assert 'no automatic Docker probe' in manager.execution_error
        finally:
            await manager.close()
    asyncio.run(scenario())


def test_backend_probe_flag_cannot_run_arbitrary_command(tmp_path):
    backend = DockerWorkBackend(); backend.image_id = 'sha256:' + '0'*64
    with pytest.raises(ToolFailure):
        backend.argv('test', tmp_path, 'not-the-fixed-probe', _probe=True)


def test_process_timeout_reaps_child_and_records_monotonic_duration(tmp_path):
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg'); registry.bind(LocalSpawnBackend())
        work = tmp_path / 'work'; work.mkdir()
        pid = registry.start('s', 'import time;time.sleep(30)', work, timeout_seconds=1)['process_id']
        await asyncio.wait_for(registry.tasks[pid], 5)
        state = registry.status('s', pid)
        assert state['state'] == 'timeout' and state['exit_code'] is not None
        assert state['container_cleanup_confirmed'] is True
        assert 0 < state['seconds'] < 5
        assert not registry.handles
    asyncio.run(scenario())


def test_process_output_cap_retains_exact_prefix(tmp_path):
    from agentharness.execution import MAX_PROCESS_OUTPUT_BYTES
    async def scenario():
        registry = ProcessRegistry(tmp_path / 'reg'); registry.bind(LocalSpawnBackend())
        work = tmp_path / 'work'; work.mkdir()
        command = "import sys;sys.stdout.write('X'*" + str(MAX_PROCESS_OUTPUT_BYTES+31) + ')'
        pid = registry.start('s', command, work)['process_id']
        await asyncio.wait_for(registry.tasks[pid], 5)
        raw = (registry.ledger.parent/('process-'+pid+'.log')).read_bytes()
        assert raw == b'X' * MAX_PROCESS_OUTPUT_BYTES
        assert registry.status('s', pid)['truncated'] is True
        assert registry.read_output('s', pid, 200000, 5)['text'] == 'XXXXX'
    asyncio.run(scenario())


def test_run_command_cancellation_awaits_teardown(tmp_path):
    class Slow(FakeBackend):
        finished = False
        async def run(self, *args):
            try:
                await asyncio.sleep(30)
            finally:
                self.finished = True
    async def scenario():
        backend = Slow()
        dispatcher, _, control = make_dispatcher(tmp_path, execution=backend)
        task = asyncio.create_task(dispatcher.execute_async('run_command',json.dumps({'command':'not-executed','timeout_seconds':30}),30))
        await asyncio.sleep(.02); control.cancel()
        outcome = await asyncio.wait_for(task, 2)
        assert outcome.result['error']['code'] == 'cancelled'
        assert backend.finished and outcome.error_action == 'stop'
    asyncio.run(scenario())


def test_start_with_exhausted_budget_has_no_side_effect(tmp_path):
    class Registry:
        def start(self,*args):
            raise AssertionError('No process should start')
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=FakeBackend(), processes=Registry())
    outcome = asyncio.run(dispatcher.execute_async('start_process',json.dumps({'command':'not-executed'}),0))
    assert not outcome.dispatched and outcome.result['error']['code'] == 'tool_timeout'


def test_process_terminal_state_is_persisted_after_cleanup(tmp_path):
    class SlowCleanup(LocalSpawnBackend):
        def _remove(self,name):
            time.sleep(.15)
            return True
    async def scenario():
        registry=ProcessRegistry(tmp_path/'reg');registry.bind(SlowCleanup())
        work=tmp_path/'work';work.mkdir()
        pid=registry.start('s',"print('done')",work)['process_id']
        state=await wait_state(registry,pid,'exited')()
        persisted=json.loads(registry.ledger.read_text(encoding='utf-8'))
        assert state['container_cleanup_confirmed'] is True
        assert persisted[0]['state']=='exited' and persisted[0]['exit_code']==0
    asyncio.run(scenario())


@pytest.mark.parametrize('ready', [True, False])
def test_command_spec_matches_dispatch_backend(tmp_path, ready):
    from types import SimpleNamespace

    backend = FakeBackend(ready=ready)
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=backend)
    dispatcher.sandbox = SimpleNamespace(ready=True, last_cleanup_confirmed=None)
    commands = [s for s in dispatcher.specs if s['function']['name'] == 'run_command']
    assert commands == ([EXECUTION_SPECS[0]] if ready else [])
    outcome = call(dispatcher, 'run_command', command='fixture', timeout_seconds=45)
    assert outcome.dispatched is ready
    assert backend.commands == (['fixture'] if ready else [])


@pytest.mark.parametrize('remaining', [0, 0.01])
def test_stop_process_respects_remaining_budget(tmp_path, remaining):
    class Registry:
        started = False

        async def stop(self, *args):
            self.started = True
            await asyncio.sleep(.08)
            return {'state': 'stopped'}

    registry = Registry()
    dispatcher, _, _ = make_dispatcher(tmp_path, execution=FakeBackend(), processes=registry)
    result = asyncio.run(dispatcher.execute_async('stop_process', '{"process_id":"fixture"}', remaining))
    assert result.result['error']['code'] == 'tool_timeout'
    assert registry.started == result.dispatched == (remaining > 0)

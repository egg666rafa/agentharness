"""Ports and lifecycle separation: real Runtime/storage, fake command backend.

No model API or host shell commands are executed by these tests. Scratch deletion
represents a disposable environment, NOT proof of real Docker isolation.
"""
import asyncio
import json
from pathlib import Path
import pytest
from agentharness.control import RunPaused
from agentharness.persistence import load_checkpoint, read_atomic_json
from agentharness.run_storage import LocalRunStateStore
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure
from conftest import ScriptedProvider, call, tool_reply, final


class RecordingStore(LocalRunStateStore):
    def __init__(self, root):
        super().__init__(root)
        self.records = []
        self.checkpoint_reads = 0
        self.event_count = 0

    def save_json(self, relative, data):
        self.records.append(relative)
        return super().save_json(relative, data)

    def load_checkpoint(self):
        self.checkpoint_reads += 1
        return super().load_checkpoint()

    def append_event(self, event):
        self.event_count += 1
        return super().append_event(event)


def setup(tmp_path):
    inputs = tmp_path/'inputs'
    inputs.mkdir()
    return inputs, tmp_path/'state/run', tmp_path/'work'


def test_runtime_persists_through_injected_state_port(tmp_path):
    inputs, root, work = setup(tmp_path)
    store = RecordingStore(root)
    provider = ScriptedProvider([tool_reply(call('write', 'write_file', path='outputs/proof.md', content='# Durable')), final()])
    result = asyncio.run(Runtime(provider, inputs, root, task=get_task('chat'), work_root=work,
                                 state_store=store, live=False).run())
    assert result['state'] == 'COMPLETED'
    assert {'checkpoint.json', 'messages.json', 'usage.json', 'summary.json', 'config.json',
            'input_hashes.json', 'request_contexts/0001.json'} <= set(store.records)
    assert store.event_count > 0
    assert read_atomic_json(root/'summary.json') == result
    assert (root/'artifacts/proof.md').read_text(encoding='utf8') == '# Durable'
    assert not (work/'checkpoint.json').exists()


@pytest.mark.parametrize('layout', ['same', 'work_ancestor', 'work_descendant', 'input_same', 'input_ancestor', 'input_descendant'])
def test_work_cannot_include_control_state_or_readonly_inputs(tmp_path, layout):
    inputs, root, _ = setup(tmp_path)
    work = {'same': root, 'work_ancestor': root.parent, 'work_descendant': root/'work',
            'input_same': inputs, 'input_ancestor': tmp_path, 'input_descendant': inputs/'work'}[layout]
    provider = ScriptedProvider([])
    with pytest.raises(ValueError, match='Execution work directory must be disjoint'):
        asyncio.run(Runtime(provider, inputs, root, task=get_task('chat'), work_root=work, live=False).run())
    assert not root.exists() and not provider.requests
    assert list(inputs.iterdir()) == []


@pytest.mark.parametrize('resuming', [False, True])
def test_wrong_store_identity_is_rejected_without_side_effects(tmp_path, resuming):
    inputs, root, _ = setup(tmp_path)
    store = LocalRunStateStore(tmp_path/'other')
    with pytest.raises(ValueError, match='State store must own'):
        if resuming:
            Runtime.from_checkpoint(ScriptedProvider([]), root, state_store=store)
        else:
            Runtime(ScriptedProvider([]), inputs, root, state_store=store)
    assert not root.exists() and not store.root.exists()


@pytest.mark.parametrize('record', ['../escape.json', '/absolute.json', 'a/../escape.json',
                                    'a\\escape.json', 'C:/escape.json', 'a//b.json', 'events.jsonl'])
def test_store_rejects_escaping_or_wrong_format_records(tmp_path, record):
    inputs, root, _ = setup(tmp_path)
    store = LocalRunStateStore(root)
    store.prepare(inputs, resume=False)
    with pytest.raises(ValueError):
        store.save_json(record, {})
    assert list(root.iterdir()) == []


def test_storage_failure_does_not_fallback_or_report_completion(tmp_path):
    class Broken(RecordingStore):
        def save_json(self, relative, data):
            if relative == 'checkpoint.json':
                raise OSError('fixture durable storage unavailable')
            return super().save_json(relative, data)
    inputs, root, work = setup(tmp_path)
    provider = ScriptedProvider([final()])
    with pytest.raises(OSError, match='durable storage unavailable'):
        asyncio.run(Runtime(provider, inputs, root, task=get_task('chat'), state_store=Broken(root),
                            work_root=work, live=False).run())
    assert not provider.requests
    assert not (root/'summary.json').exists()
    assert not (work/'checkpoint.json').exists()


def test_disposable_executor_is_replaceable_without_losing_session_or_replaying_command(tmp_path):
    inputs, root, work = setup(tmp_path)
    scratch = tmp_path/'scratch-environment'
    scratch.mkdir()
    token = scratch/'instance'
    token.write_text('ephemeral')
    class Backend:
        ready = True
        last_cleanup_confirmed = True
        def __init__(self): self.calls = []
        async def run(self, command, work_root, timeout):
            self.calls.append(command)
            assert work_root == work and root not in work_root.parents
            (work_root/'partial.md').write_text('durable tool result', encoding='utf8')
            token.unlink()
            scratch.rmdir()
            return {'exit_code': 0, 'output': 'environment disposed', 'truncated': False}
    old_backend = Backend()
    def pause(event):
        if event['type'] == 'tool_result' and event.get('call_id') == 'command':
            old_backend.ready = False
            raise RunPaused()
    provider = ScriptedProvider([
        tool_reply(call('report', 'write_file', path='outputs/report.md', content='# Preserved')),
        tool_reply(call('command', 'run_command', command='fixture-command', timeout_seconds=1))])
    store = RecordingStore(root)
    first = asyncio.run(Runtime(provider, inputs, root, task=get_task('chat'), instruction='Keep this task identity',
                                state_store=store, work_root=work, execution=old_backend,
                                on_event=pause, live=False).run())
    assert first['state'] == 'PAUSED' and not scratch.exists()
    checkpoint = load_checkpoint(root)
    assert checkpoint['calls'] == 2 and checkpoint['pending_index'] == 1
    before = (root/'artifacts/report.md').read_bytes()
    modified = (work/'partial.md').stat().st_mtime_ns
    new_backend = Backend()
    resumed_provider = ScriptedProvider([
        tool_reply(call('inspect', 'read_file', path='work/partial.md', start_line=1, max_lines=10)), final('Resumed')])
    new_store = RecordingStore(root)
    resumed = Runtime.from_checkpoint(resumed_provider, root, state_store=new_store, execution=new_backend)
    assert not new_backend.calls and not resumed_provider.requests
    second = asyncio.run(resumed.run())
    assert second['state'] == 'COMPLETED' and second['resume_count'] == 1
    assert second['model_calls'] == checkpoint['calls'] + 2
    assert second['tool_calls'] == checkpoint['tool_calls'] + 1
    assert second['model_final'] == 'Resumed' and second['model_calls'] > first['model_calls']
    assert load_checkpoint(root)['output_charged'] >= checkpoint['output_charged']
    assert new_store.checkpoint_reads == 2  # constructor + after writer lease
    assert old_backend.calls == ['fixture-command'] and new_backend.calls == []
    assert (root/'artifacts/report.md').read_bytes() == before
    assert (work/'partial.md').stat().st_mtime_ns == modified
    assert any(m.get('content') == 'Keep this task identity' for m in resumed_provider.requests[0])
    messages = read_atomic_json(root/'messages.json')
    assert len([m for m in messages if m.get('tool_call_id') == 'command']) == 1


def test_uncertain_execution_cleanup_preserves_durable_evidence_and_stops(tmp_path):
    inputs, root, work = setup(tmp_path)
    class Lost:
        ready = True
        last_cleanup_confirmed = False
        async def run(self, *args):
            raise ToolFailure('sandbox_cleanup_failed', 'fixture environment lost; cleanup unknown')
    backend = Lost()
    provider = ScriptedProvider([
        tool_reply(call('save', 'write_file', path='outputs/report.md', content='# Already saved')),
        tool_reply(call('lost', 'run_command', command='fixture-lost', timeout_seconds=1)),
        final('The execution environment failed; saved files remain, no command replay.')])
    result = asyncio.run(Runtime(provider, inputs, root, task=get_task('chat'), work_root=work,
                                 execution=backend, live=False).run())
    assert result['state'] == 'FAILED' and result['reason'] == 'tool_sandbox_cleanup_failed'
    assert (root/'artifacts/report.md').read_text(encoding='utf8') == '# Already saved'
    assert load_checkpoint(root)['state'] == 'FAILED'
    assert (root/'events.jsonl').is_file() and (root/'messages.json').is_file()
    assert result['tool_calls'] == 2
    rows = read_atomic_json(root/'messages.json')
    assert len([m for m in rows if m.get('tool_call_id') == 'lost']) == 1


def test_audit_tail_repair_is_storage_owned_and_not_event_replay(tmp_path):
    inputs, root, _ = setup(tmp_path)
    store = LocalRunStateStore(root)
    store.prepare(inputs, resume=False)
    store.append_event({'seq': 4, 'type': 'test', 'time': 'fixture'})
    with (root/'events.jsonl').open('ab') as f:
        f.write(b'{"seq":')
    assert store.recover_event_sequence(7) == 7
    assert len((root/'events.jsonl').read_text(encoding='utf8').splitlines()) == 1
    (root/'events.jsonl').write_text('bad\n{}\n', encoding='utf8')
    with pytest.raises(ValueError, match='non-trailing'):
        store.recover_event_sequence(7)


def test_storage_lease_prevents_two_runtime_writers(tmp_path):
    inputs, root, _ = setup(tmp_path)
    one = LocalRunStateStore(root)
    one.prepare(inputs, resume=False)
    two = LocalRunStateStore(root)
    with one.lease():
        with pytest.raises(ValueError, match='active in another process'):
            with two.lease():
                pytest.fail('Concurrent writer must not acquire the lease')

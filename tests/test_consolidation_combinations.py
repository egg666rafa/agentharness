"""C0/C5 cross-module contracts through ChatManager -> real Runtime -> SQLite.

Protocol doubles only: synthetic workspaces, no user chats, network, Docker, or
model-quality claims. A failing contract stays failing; do not paper over product
bugs with mocks of Runtime, resource freezing, capture, or persistence.
"""
import asyncio
import copy
import json
from contextlib import asynccontextmanager
from dataclasses import asdict
from types import SimpleNamespace

import pytest

from agentharness.config import Limits
from agentharness.learning import configure, current
from agentharness.orchestration import orchestration_bundle
from agentharness.persistence import read_atomic_json
from agentharness.policy_bundle import legacy_bundle
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider, call, final, tool_reply


OFF = dict(memory=False, observer=False, review=False, versions=False,
           project_memory=False, skills=False, knowledge=False)
COMBINED = {**OFF, 'memory': True, 'project_memory': True,
            'skills': True, 'knowledge': True}
QUERY = 'settings.json workers 历史配置'


class RecordingProvider(ScriptedProvider):
    def __init__(self, replies):
        super().__init__(replies)
        self.tool_menus = []

    async def complete(self, messages, tools, max_tokens, timeout):
        self.tool_menus.append(copy.deepcopy(tools))
        return await super().complete(messages, tools, max_tokens, timeout)


@asynccontextmanager
async def harness(tmp_path):
    plans, made, roles, events = {}, [], [], []

    def worker(turn, _config):
        request = turn['request_id']
        assert request in plans, f'Unexpected worker invocation: {request}'
        provider = plans.pop(request)
        made.append((turn['id'], provider))
        return provider

    def forbidden_role(*_args):
        roles.append('unexpected auxiliary role')
        raise AssertionError('No observer/reviewer/planner/leaf call authorized')

    manager = ChatManager(
        tmp_path/'chat', worker,
        limits=Limits(max_model_calls=12, max_steps=12, max_tool_calls=30,
                      max_seconds=30),
        reviewer_factory=forbidden_role, observer_factory=forbidden_role,
        graph_provider_factory=forbidden_role,
        project_memory_enabled=True, learning_resources_enabled=True,
        on_event=lambda tid, event: events.append((tid, copy.deepcopy(event))),
    )
    h = SimpleNamespace(m=manager, plans=plans, made=made, roles=roles, events=events)
    try:
        await manager.start()
        yield h
    finally:
        await manager.close()


def project(h, tmp_path, name='project'):
    root = tmp_path/name
    root.mkdir()
    (root/'settings.json').write_text('{"workers":2}', encoding='utf-8')
    workspace = h.m.bind_workspace(str(root))
    return h.m.create_session(workspace['id']), root


def submit(h, session, request, replies, *, text=QUERY, options=None, **kwargs):
    provider = RecordingProvider(replies)
    h.plans[request] = provider
    turn = h.m.submit(session['id'], text, request,
                      options=COMBINED if options is None else options, **kwargs)
    return turn, provider


async def settled(h, turn, expected='COMPLETED'):
    # Wait for the scheduler job as well as the terminal row: auxiliary writes
    # happen after Runtime's result has been committed.
    async with asyncio.timeout(15):
        while True:
            row = h.m.turn(turn['id'])
            if row['state'] not in {'QUEUED', 'RUNNING'} and turn['id'] not in h.m.running:
                assert row['state'] == expected, row
                assert not h.roles
                return row
            assert h.m.scheduler_error is None, h.m.scheduler_error
            await asyncio.sleep(.005)


def frozen(h, turn):
    return json.loads(h.m.turn(turn['id'])['preferences'])


def receipts(h, turn):
    cp = read_atomic_json(h.m.path(turn['id'])/'checkpoint.json')
    return {message['tool_call_id']: json.loads(message['content'])
            for message in cp['messages'] if message['role'] == 'tool'}


def text_of(receipt):
    return '\n'.join(line['text'] for line in receipt['data']['lines'])


async def seed(h, session):
    """Build the shared history by a real tool read and real finish/capture."""
    turn, _ = submit(h, session, 'synthetic-source', [
        tool_reply(call('source', 'read_file', path='workspace/settings.json',
                        start_line=1, max_lines=80)),
        final('历史读取已完成；这不是独立验收。'),
    ], options={**OFF, 'knowledge': True})
    await settled(h, turn)
    memories = h.m.project_memory.list(session['workspace_id'])
    facts = h.m.knowledge.list(session['workspace_id'])
    assert len(memories) == len(facts) == 1
    memory = h.m.project_memory.get(memories[0]['id'])
    fact = facts[0]
    assert fact['value'] == 2
    assert fact['evidence'][0]['memory_id'] == memory['id']
    assert fact['evidence'][0]['source_sha256'] == memory['source_sha256']
    return turn, memory, fact


def resource_entries(snapshot):
    behavior = snapshot['behavior']
    resources = behavior['learning_resources']
    return (behavior['project_memory']['entries'], resources['knowledge']['entries'],
            resources['skills']['entries'] if resources['skills'] else [])


def read_calls(entries):
    return [call(label, 'read_file', path=entry['path'], start_line=1, max_lines=80)
            for label, entry in entries]


def auxiliary_rows(h):
    tables = ('user_memories', 'project_memories', 'project_memory_sources',
              'semantic_knowledge', 'semantic_knowledge_revisions', 'learning_events')
    return {name: h.m.store.rows(f'SELECT * FROM {name} ORDER BY rowid') for name in tables}


def test_all_optional_off_uses_one_worker_and_no_auxiliary_writes(tmp_path):
    async def scenario():
        async with harness(tmp_path) as h:
            session, root = project(h, tmp_path)
            before = auxiliary_rows(h)
            turn, provider = submit(h, session, 'all-optional-off', [
                tool_reply(call('read', 'read_file', path='workspace/settings.json',
                                start_line=1, max_lines=80)), final('普通回复'),
            ], text='以后回答简短一点；读取 settings.json workers', options=OFF)
            result = await settled(h, turn)
            assert result['model_calls'] == len(provider.requests) == 2
            assert len(h.made) == 1
            assert auxiliary_rows(h) == before
            snapshot = frozen(h, turn)
            assert snapshot['memory']['entries'] == []
            assert snapshot['observer'] is None and snapshot['delivery'] is None
            assert 'project_memory' not in snapshot['behavior']
            assert 'learning_resources' not in snapshot['behavior']
            names = {spec['function']['name'] for spec in provider.tool_menus[0]}
            assert not names & {'check_skill_output', 'run_command', 'start_process'}
            assert (root/'settings.json').read_text(encoding='utf-8') == '{"workers":2}'
            folder = h.m.path(turn['id'])
            assert not any((folder/name).exists() for name in (
                'knowledge-result.json', 'knowledge-error.json', 'project-memory-error.json'))
    asyncio.run(scenario())


def test_combined_same_history_is_granted_frozen_and_not_current_truth(tmp_path):
    async def scenario():
        async with harness(tmp_path) as h:
            source, root = project(h, tmp_path)
            _, memory, fact = await seed(h, source)
            preference = h.m.memory.save({'content': '回答先结论后依据'})
            reader = h.m.create_session(source['workspace_id'])
            # No scheduling yield between submission and installing this script.
            turn, provider = submit(h, reader, 'four-resources-combined', [])
            snapshot = frozen(h, turn)
            memories, facts, skills = resource_entries(snapshot)
            assert [e['id'] for e in memories] == [memory['id']]
            assert [e['id'] for e in facts] == [fact['id']]
            assert len(skills) >= 1
            assert [e['id'] for e in snapshot['memory']['entries']] == [preference['id']]
            assert facts[0]['evidence'][0]['source_sha256'] == memories[0]['source_sha256']
            provider.replies = [
                tool_reply(*read_calls([('memory', memories[0]), ('fact', facts[0]),
                                        ('skill', skills[0])])),
                tool_reply(call('current', 'read_file', path='workspace/settings.json',
                                start_line=1, max_lines=80)), final('历史为2，当前为9。'),
            ]
            (root/'settings.json').write_text('{"workers":9}', encoding='utf-8')
            await settled(h, turn)
            result = receipts(h, turn)
            assert all(result[key]['ok'] for key in ('memory', 'fact', 'skill', 'current'))
            assert '"value": 2' in text_of(result['fact'])
            assert memory['source_sha256'] in text_of(result['memory'])
            assert '"workers":9' in text_of(result['current'])
            system = provider.requests[0][0]['content']
            # The source and derived knowledge are different views, each indexed
            # once; enabling both flags must not append either index twice.
            assert system.count(snapshot['behavior']['project_memory']['index']) == 1
            assert system.count(snapshot['behavior']['learning_resources']['index']) == 1
            assert '当前用户要求优先' in system and '历史' in system
            assert frozen(h, turn) == snapshot
            assert len(h.made) == 2  # One source worker and one combined worker.
    asyncio.run(scenario())


def test_revocation_changes_new_turn_not_queued_frozen_resources(tmp_path):
    async def scenario():
        async with harness(tmp_path) as h:
            source, _ = project(h, tmp_path)
            _, memory, fact = await seed(h, source)
            preference = h.m.memory.save({'content': '回答先结论后依据'})
            reader = h.m.create_session(source['workspace_id'])
            old, old_provider = submit(h, reader, 'before-resource-revoke', [])
            old_snapshot = frozen(h, old)
            memories, facts, skills = resource_entries(old_snapshot)
            old_provider.replies = [tool_reply(*read_calls([
                ('memory', memories[0]), ('fact', facts[0]), ('skill', skills[0])])), final()]
            h.m.project_memory.update(memory['id'], {
                'revision': memory['revision'], 'status': 'revoked', 'note': '测试撤销来源'})
            h.m.memory.delete(preference['id'], preference['revision'])
            # Submit the next turn before the old worker starts; then both run
            # through real Runtime from their respective submission snapshots.
            new, _ = submit(h, reader, 'after-resource-revoke', [
                tool_reply(*read_calls([('skill', skills[0])])),
                tool_reply(*read_calls([('denied-fact', facts[0])])),
            ])
            new_snapshot = frozen(h, new)
            new_memories, new_facts, new_skills = resource_entries(new_snapshot)
            assert not new_memories and not new_facts
            assert new_skills == skills and not new_snapshot['memory']['entries']
            withheld = new_snapshot['behavior']['learning_resources']['knowledge']['withheld']
            assert {'id': fact['id'], 'reason': 'source_changed_or_revoked'} in withheld
            await settled(h, old)
            new_result = await settled(h, new, expected='FAILED')
            assert new_result['reason'] == 'tool_path_denied'
            assert all(receipts(h, old)[key]['ok'] for key in ('memory', 'fact', 'skill'))
            assert not receipts(h, new)['denied-fact']['ok']
            assert receipts(h, new)['skill']['ok']
            assert frozen(h, old) == old_snapshot
            assert preference['id'] in json.dumps(old_snapshot['memory'])
    asyncio.run(scenario())


def learning_session(h, tmp_path):
    session, root = project(h, tmp_path)
    (root/'README.md').write_text('# 合成学习入口\n', encoding='utf-8')
    records = root/'learning-records'
    records.mkdir()
    (records/'00_AI专业学习知识库索引.md').write_text('# 合成索引\n', encoding='utf-8')
    configure(h.m, session['id'], base='')
    return session


@pytest.mark.parametrize('option,reason', [
    ('review', '学习契约'), ('observer', '过程观察'),
    ('project_memory', '不与学习契约叠加'), ('skills', '不与学习契约叠加'),
    ('knowledge', '不与学习契约叠加'),
], ids=['review', 'observer', 'project-memory', 'skills', 'knowledge'])
def test_learning_rejects_unsupported_options_before_queue_or_calls(tmp_path, option, reason):
    async def scenario():
        async with harness(tmp_path) as h:
            session = learning_session(h, tmp_path)
            before = auxiliary_rows(h)
            state = current(h.m, session['id'])
            with pytest.raises(ValueError, match=reason):
                h.m.submit(session['id'], '继续解释配置', 'reject-learning-option',
                           options={**OFF, option: True})
            await asyncio.sleep(.02)
            assert not h.m.store.rows('SELECT * FROM turns')
            assert auxiliary_rows(h) == before
            assert current(h.m, session['id']) == state
            assert not h.made and not h.roles and not h.events
    asyncio.run(scenario())


def test_learning_rejects_requested_graph_before_queue_or_calls(tmp_path):
    async def scenario():
        async with harness(tmp_path) as h:
            session = learning_session(h, tmp_path)
            bundle = orchestration_bundle(legacy_bundle(asdict(h.m.config('deepseek'))))
            before = auxiliary_rows(h)
            rejection = None
            try:
                h.m.submit(session['id'], '继续解释配置', 'reject-learning-graph', options=OFF,
                           policy_bundle=bundle,
                           graph_options={'decompose': True, 'input_refs': ['workspace/README.md']})
            except ValueError as exc:
                rejection = str(exc)
            # Inspect synchronously: a missing submission guard must not get as
            # far as invoking any provider, even while demonstrating the defect.
            queued = h.m.store.rows('SELECT state FROM turns')
            assert rejection is not None, f'Learning + requested graph was accepted: {queued}'
            assert '学习' in rejection or 'learning' in rejection
            await asyncio.sleep(.02)
            assert not h.m.store.rows('SELECT * FROM turns')
            assert auxiliary_rows(h) == before
            assert not h.made and not h.roles and not h.events
    asyncio.run(scenario())


def test_same_request_retry_does_not_repeat_preference_source_or_knowledge_writes(tmp_path):
    async def scenario():
        async with harness(tmp_path) as h:
            session, _ = project(h, tmp_path)
            message = '以后回答简短一点；读取 settings.json workers'
            turn, provider = submit(h, session, 'idempotent-combined-request', [
                tool_reply(call('source', 'read_file', path='workspace/settings.json',
                                start_line=1, max_lines=80)), final(),
            ], text=message)
            snapshot = frozen(h, turn)
            after_submit = auxiliary_rows(h)
            assert len(after_submit['user_memories']) == 1
            retry = h.m.submit(session['id'], message, 'idempotent-combined-request', options=COMBINED)
            assert retry['id'] == turn['id'] and auxiliary_rows(h) == after_submit
            await settled(h, turn)
            completed = auxiliary_rows(h)
            assert len(completed['project_memories']) == len(completed['project_memory_sources']) == 1
            assert len(completed['semantic_knowledge']) == len(completed['semantic_knowledge_revisions']) == 1
            capture = h.m.path(turn['id'])/'knowledge-result.json'
            capture_before = capture.read_bytes(), capture.stat().st_mtime_ns
            events_before = copy.deepcopy(h.events)
            for _ in range(2):
                assert h.m.submit(session['id'], message, 'idempotent-combined-request',
                                  options=COMBINED)['id'] == turn['id']
            with pytest.raises(ValueError, match='task options'):
                h.m.submit(session['id'], message, 'idempotent-combined-request', options=OFF)
            await asyncio.sleep(.02)
            assert auxiliary_rows(h) == completed
            assert (capture.read_bytes(), capture.stat().st_mtime_ns) == capture_before
            assert frozen(h, turn) == snapshot
            assert len(h.made) == 1 and len(provider.requests) == 2
            assert h.events == events_before
            assert len(h.m.store.rows('SELECT * FROM turns')) == 1
    asyncio.run(scenario())


def test_other_workspace_combination_cannot_enumerate_or_read_ungranted_history(tmp_path):
    async def scenario():
        async with harness(tmp_path) as h:
            source, _ = project(h, tmp_path, 'source-project')
            _, memory, fact = await seed(h, source)
            private = h.m.memory.save({'content': '源项目回答采用专用顺序', 'scope': source['workspace_id']})
            global_pref = h.m.memory.save({'content': '回答使用中文'})
            other, _ = project(h, tmp_path, 'other-project')
            skill = h.m.skills.freeze()['entries'][0]
            memory_path = 'artifacts/project-memory/'+memory['id']+'.json'
            fact_path = 'artifacts/knowledge/'+fact['id']+'.json'
            probes = [
                call('memory', 'read_file', path=memory_path, start_line=1, max_lines=80),
                call('fact', 'read_file', path=fact_path, start_line=1, max_lines=80),
                call('skill', 'read_file', path=skill['path'], start_line=1, max_lines=80),
                call('enumerate-memory', 'list_directory', path='artifacts/project-memory'),
                call('enumerate-knowledge', 'list_directory', path='artifacts/knowledge'),
            ]
            for index, probe in enumerate(probes):
                # Permission errors deliberately stop Runtime. Isolate each probe
                # in its own turn instead of expecting later calls to run after denial.
                reader = h.m.create_session(other['workspace_id'])
                turn, provider = submit(h, reader, f'ungranted-cross-project-{index}', [
                    tool_reply(probe),
                ], options={**COMBINED, 'skills': False})
                snapshot = frozen(h, turn)
                memories, facts, skills = resource_entries(snapshot)
                assert memory['id'] not in {entry['id'] for entry in memories}
                assert fact['id'] not in {entry['id'] for entry in facts}
                assert not skills
                assert snapshot['behavior']['project_memory']['workspace_id'] == other['workspace_id']
                assert [e['id'] for e in snapshot['memory']['entries']] == [global_pref['id']]
                result = await settled(h, turn, expected='FAILED')
                assert result['reason'] == 'tool_path_denied'
                results = receipts(h, turn)
                assert len(results) == 1 and not results[probe['id']]['ok']
                system = provider.requests[0][0]['content']
                assert all(value not in system for value in (memory['id'], fact['id'], private['content']))
                assert memory['id'] not in json.dumps(results) and fact['id'] not in json.dumps(results)
                assert 'check_skill_output' not in {s['function']['name'] for s in provider.tool_menus[0]}
    asyncio.run(scenario())

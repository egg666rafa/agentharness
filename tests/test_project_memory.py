"""Synthetic mechanism tests, not live-model or public benchmark scores."""
import asyncio
import copy
import json
import uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from agentharness.chat_web import create_app
from agentharness.config import Limits
from agentharness.persistence import atomic_json, read_atomic_json
from agentharness.project_memory import PREFIX, MAX_SNAPSHOT, packed, sha, validate_snapshot, read_snapshot, safe_text
from agentharness.sessions import ChatManager
from agentharness.tools import ToolFailure
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, final, tool_reply, call


@pytest.fixture
def manager(tmp_path):
    m = ChatManager(tmp_path/'chat', lambda *a: ScriptedProvider([final('fixture claim')]), project_memory_enabled=True)
    yield m
    m.store.close()


def session(m, tmp_path, name='project'):
    root = tmp_path/name
    root.mkdir(exist_ok=True)
    w = m.bind_workspace(str(root))
    return m.create_session(w['id'])


def seed(m, s, text='SQLite WAL 恢复', state='FAILED', claim='已修复（这只是助手声明）', observations=None, enabled=True):
    t = m.submit(s['id'], text, uuid.uuid4().hex, options={'project_memory': enabled, 'memory': False})
    messages = [{'role': 'assistant', 'content': 'previous history, not this turn'}]
    for i, (ok, excerpt) in enumerate(observations or [(False, 'SQLITE_BUSY before retry'), (True, 'read succeeded')]):
        messages += [
            {'role': 'assistant', 'content': None, 'tool_calls': [call('c'+str(i), 'read_file', path='workspace/state.txt', start_line=1, max_lines=20)]},
            {'role': 'tool', 'tool_call_id': 'c'+str(i), 'content': json.dumps({'ok': ok, 'data' if ok else 'error': excerpt})}]
    folder = m.path(t['id']);folder.mkdir(parents=True, exist_ok=True)
    atomic_json(folder/'checkpoint.json', {'format': 1, 'state': state, 'turn_start': 1, 'messages': messages})
    m.store.write('UPDATE turns SET state=?,response=?,reason=?,model_calls=2,tool_calls=2 WHERE id=?',
                  (state, claim, 'fixture_boundary', t['id']))
    return m.turn(t['id']), m.project_memory.capture(t['id'])


def freeze(m, s, query='SQLite WAL'):
    return m.project_memory.freeze(s, query)


def tools(m, s, frozen):
    return WorkspaceTools(m.storage/'inputs', m.storage/'preview', get_task('chat').policy, s['workspace_path'], project_memory=frozen)


def test_disabled_host_preserves_schema_and_refuses_opt_in(tmp_path):
    m = ChatManager(tmp_path/'off', lambda *a: ScriptedProvider([final('fixture')]))
    try:
        s = session(m, tmp_path)
        tables = {r['name'] for r in m.store.rows("SELECT name FROM sqlite_master WHERE type='table'")}
        assert not {'project_memories', 'project_memory_sources'} & tables
        with pytest.raises(ValueError, match='尚未启用'):
            m.submit(s['id'], 'SQLite', 'disabled-feature', options={'project_memory': True})
        t = m.submit(s['id'], 'SQLite', 'legacy-submit-1', options={})
        assert 'project_memory' not in json.loads(t['preferences'])['behavior']
        assert set(json.loads(t['preferences'])['task_options']) == {'memory', 'observer', 'review', 'versions'}
    finally:
        m.store.close()


def test_requires_workspace_and_boolean_option(manager):
    s = manager.create_session()
    with pytest.raises(ValueError, match='绑定'):
        manager.submit(s['id'], 'SQLite', 'no-scope-memory', options={'project_memory': True})
    with pytest.raises(ValueError):
        manager.submit(s['id'], 'SQLite', 'bad-flag-memory', options={'project_memory': 1})


def test_capture_is_opt_in_no_sweep_and_no_user_memory(manager, tmp_path):
    s = session(manager, tmp_path)
    _, row = seed(manager, s, enabled=False)
    assert row is None and manager.project_memory.list(s['workspace_id']) == []
    t, row = seed(manager, s)
    assert row['source_turn'] == t['id'] and row['source']['runtime_state'] == 'FAILED'
    assert row['source']['assistant_claim_not_verification'].startswith('已修复')
    assert row['source']['runtime_state_is_not_acceptance'] is True
    assert 'previous history' not in packed(row)
    assert manager.memory.list() == []
    assert row == manager.project_memory.capture(t['id'])


@pytest.mark.parametrize('state', ['COMPLETED', 'FAILED', 'LIMITED', 'CANCELLED', 'INTERRUPTED', 'PAUSED', 'WAITING_USER'])
def test_preserves_outcome_without_upgrading_acceptance(manager, tmp_path, state):
    s = session(manager, tmp_path)
    _, row = seed(manager, s, state=state)
    assert row['source']['runtime_state'] == state
    assert row['source']['runtime_state_is_not_acceptance']


def test_cross_session_scope_and_unrelated_retrieval(manager, tmp_path):
    a = session(manager, tmp_path)
    _, row = seed(manager, a)
    b = manager.create_session(a['workspace_id'])
    other = session(manager, tmp_path, 'other')
    assert freeze(manager, b)['entries'][0]['id'] == row['id']
    assert not freeze(manager, other)['entries']
    assert not freeze(manager, b, 'botanical orchids photosynthesis')['entries']


def test_note_correction_cas_revocation_and_frozen_history(manager, tmp_path):
    s = session(manager, tmp_path)
    _, row = seed(manager, s)
    old = freeze(manager, s)
    row = manager.project_memory.update(row['id'], {'revision': 1, 'status': 'active', 'note': '旧做法过期；新任务请先核对 journal mode'})
    assert row['revision'] == 2
    with pytest.raises(ValueError, match='已更新'):
        manager.project_memory.update(row['id'], {'revision': 1, 'status': 'revoked', 'note': ''})
    new = freeze(manager, s)
    assert new['entries'][0]['note'].startswith('旧做法过期')
    manager.project_memory.update(row['id'], {'revision': 2, 'status': 'revoked', 'note': '来源结论撤回'})
    assert not freeze(manager, s)['entries']
    assert old['entries'][0]['revision'] == 1 and old['entries'][0]['note'] == ''
    assert 'SQLite' in read_snapshot(old, old['entries'][0]['path']).decode()


def test_resumed_capture_revision_keeps_old_source_and_revocation(manager, tmp_path):
    s = session(manager, tmp_path)
    t, row = seed(manager, s)
    old_sha = row['source_sha256']
    manager.project_memory.update(row['id'], {'revision': 1, 'status': 'revoked', 'note': '撤回'})
    manager.store.write('UPDATE turns SET response=? WHERE id=?', ('resumed claim, still unverified', t['id']))
    newer = manager.project_memory.capture(t['id'])
    assert newer['revision'] == 3 and newer['status'] == 'revoked'
    assert newer['source_sha256'] != old_sha
    assert len(manager.store.rows('SELECT * FROM project_memory_sources')) == 2
    assert not freeze(manager, s)['entries']


def test_short_index_and_bounded_paged_read_with_sha(manager, tmp_path):
    s = session(manager, tmp_path)
    seed(manager, s)
    snapshot = freeze(manager, s)
    assert 'SQLITE_BUSY' not in snapshot['index']
    assert len(snapshot['index']) < 1200
    path = snapshot['entries'][0]['path'];w = tools(manager, s, snapshot)
    page = w.execute('read_file', json.dumps({'path': path, 'start_line': 1, 'max_lines': 80}))
    assert page['ok'] and page['data']['sha256']
    assert 'SQLITE_BUSY' in str(page['data'])
    assert any('project-memory' in spec['function']['description'] for spec in w.specs)
    assert not w.execute('read_file', json.dumps({'path': PREFIX+'f'*32+'.json', 'start_line': 1, 'max_lines': 80}))['ok']
    assert not w.execute('read_file', json.dumps({'path': PREFIX+'../checkpoint.json', 'start_line': 1, 'max_lines': 80}))['ok']
    with pytest.raises(ToolFailure):w.resolve(path, write=True)


@pytest.mark.parametrize('mutation', ['source', 'index', 'path', 'revision', 'workspace'])
def test_frozen_snapshot_tampering_rejected(manager, tmp_path, mutation):
    s = session(manager, tmp_path);seed(manager, s)
    snap = freeze(manager, s)
    if mutation == 'source':snap['entries'][0]['source']['runtime_state'] = 'COMPLETED'
    elif mutation == 'index':snap['index'] += 'injected'
    elif mutation == 'path':snap['entries'][0]['path'] = 'workspace/private'
    elif mutation == 'revision':snap['entries'][0]['revision'] = True
    else:snap['workspace_id'] = 'f'*32
    with pytest.raises(ValueError):validate_snapshot(snap)


def test_source_store_corruption_is_explicit_not_empty_retrieval(manager, tmp_path):
    s = session(manager, tmp_path);_, row = seed(manager, s)
    manager.store.write('UPDATE project_memory_sources SET content=? WHERE sha256=?', ('{}', row['source_sha256']))
    with pytest.raises(ValueError):freeze(manager, s)


@pytest.mark.parametrize('secret', ['sk-'+'X'*24, 'api_key=privatevalue', 'password=do-not-keep', 'Authorization: Bearer abcdefghijk', '{"api_key":"privatevalue"}', '{"password":"privatevalue"}'])
def test_secret_fragments_are_omitted_not_partial_redaction(manager, tmp_path, secret):
    s = session(manager, tmp_path)
    _, row = seed(manager, s, text='SQLite '+secret, claim=secret, observations=[(False, secret)])
    serialized = packed(row)
    assert secret not in serialized
    assert '已省略' in serialized
    assert safe_text(secret, 200).startswith('[已省略')
    with pytest.raises(ValueError):
        manager.project_memory.update(row['id'], {'revision': 1, 'status': 'active', 'note': secret})


def test_bounded_receipts_and_snapshot(manager, tmp_path):
    s = session(manager, tmp_path)
    for i in range(5):
        _, row = seed(manager, s, text='SQLite '+str(i), claim='x'*5000,
                      observations=[(i%2 == 0, 'x'*4000) for i in range(20)])
        assert len(row['source']['receipts']) == 6 and row['source']['omitted_receipts'] == 14
    snap = freeze(manager, s)
    assert len(snap['entries']) <= 3 and len(packed(snap)) <= MAX_SNAPSHOT


def test_submission_freezes_once_request_retry_and_new_source_not_retroactive(manager, tmp_path):
    s = session(manager, tmp_path);seed(manager, s)
    b = manager.create_session(s['workspace_id'])
    t = manager.submit(b['id'], 'SQLite WAL', 'frozen-cross-turn', options={'project_memory': True})
    before = json.loads(t['preferences'])['behavior']['project_memory']
    seed(manager, s, text='SQLite WAL newer evidence')
    same = manager.submit(b['id'], 'SQLite WAL', 'frozen-cross-turn', options={'project_memory': True})
    assert json.loads(same['preferences'])['behavior']['project_memory'] == before
    with pytest.raises(ValueError):manager.submit(b['id'], 'SQLite WAL', 'frozen-cross-turn', options={'project_memory': False})
    assert len(freeze(manager, b)['entries']) > len(before['entries'])


def test_restart_persistence_and_no_automatic_history_scan(manager, tmp_path):
    s = session(manager, tmp_path);_, row = seed(manager, s)
    other = ChatManager(manager.storage, project_memory_enabled=True)
    try:
        assert other.project_memory.get(row['id'])['source_sha256'] == row['source_sha256']
        assert len(other.project_memory.list(s['workspace_id'])) == 1
    finally:other.store.close()


def test_http_manage_source_and_no_legacy_capture(manager, tmp_path):
    s = session(manager, tmp_path);t, row = seed(manager, s)
    legacy, _ = seed(manager, s, enabled=False)
    client = TestClient(create_app(manager, port=8766), base_url='http://127.0.0.1:8766')
    h = {'X-AgentHarness': 'local', 'Content-Type': 'application/json'}
    client.get('/')
    assert client.get('/api/project-memory', params={'workspace_id': s['workspace_id']}).status_code == 200
    detail = client.get('/api/project-memory/'+row['id']).json()
    assert detail['source']['turn_id'] == t['id']
    result = client.post('/api/project-memory/'+row['id'], headers=h, json={'revision': 1, 'status': 'revoked', 'note': '过期'})
    assert result.status_code == 200
    assert client.post('/api/turns/'+legacy['id']+'/project-memory/capture', headers=h, json={}).status_code == 400
    assert not freeze(manager, s)['entries']
    client.close()


async def run_turn(m, s, text, **options):
    t = m.submit(s['id'], text, uuid.uuid4().hex, options={'project_memory': True, 'memory': False, **options})
    async with asyncio.timeout(25):
        while m.turn(t['id'])['state'] in {'QUEUED', 'RUNNING'}:
            await asyncio.sleep(.01)
    return m.turn(t['id'])


def test_actual_runtime_cross_session_reads_frozen_source(manager, tmp_path):
    s = session(manager, tmp_path)
    async def scenario():
        await manager.start()
        try:
            first = await run_turn(manager, s, 'SQLite WAL 恢复')
            assert first['state'] == 'COMPLETED'
            rows = manager.project_memory.list(s['workspace_id']);assert len(rows) == 1
            path = PREFIX+rows[0]['id']+'.json'
            provider = ScriptedProvider([tool_reply(call('read-memory', 'read_file', path=path, start_line=1, max_lines=80)), final('已读取历史来源，当前状态仍需核对')])
            manager.factory = lambda *a: provider
            b = manager.create_session(s['workspace_id'])
            second = await run_turn(manager, b, 'SQLite WAL 再检查')
            assert second['state'] == 'COMPLETED'
            assert '项目任务经验索引' in provider.requests[0][0]['content']
            assert first['id'] in str(provider.requests[1])
            second_row = next(r for r in manager.project_memory.list(s['workspace_id']) if r['source_turn'] == second['id'])
            assert manager.project_memory.get(second_row['id'])['source']['receipts'] == [] # no recursive copy
            assert manager.detail(b['id'])['turns'][-1]['project_memory_used'][0]['id'] == rows[0]['id']
        finally:await manager.close()
    asyncio.run(scenario())


def test_capture_failure_keeps_task_result_and_is_visible_retryable(manager, tmp_path, monkeypatch):
    s = session(manager, tmp_path);real = manager.project_memory.capture
    def broken(*a):raise OSError('injected storage error')
    monkeypatch.setattr(manager.project_memory, 'capture', broken)
    async def scenario():
        await manager.start()
        try:
            turn = await run_turn(manager, s, 'SQLite WAL')
            assert turn['state'] == 'COMPLETED'
            assert read_atomic_json(manager.path(turn['id'])/'project-memory-error.json')['code'] == 'project_memory_capture_failed'
            assert manager.detail(s['id'])['turns'][-1]['project_memory_error']
            monkeypatch.setattr(manager.project_memory, 'capture', real)
            assert real(turn['id'])
        finally:await manager.close()
    asyncio.run(scenario())


def test_checkpoint_resume_uses_original_memory_after_revocation(manager, tmp_path):
    from agentharness.control import RunPaused
    from agentharness.runtime import Runtime
    from agentharness.delivery import chat_task
    s = session(manager, tmp_path);_, row = seed(manager, s)
    submitted = manager.submit(s['id'], 'SQLite WAL', 'resume-frozen-note', options={'project_memory': True})
    frozen = json.loads(submitted['preferences'])
    behavior = frozen['behavior']
    path = behavior['project_memory']['entries'][0]['path']
    def pause(e):
        if e['type'] == 'tool_result':raise RunPaused()
    first = Runtime(ScriptedProvider([tool_reply(call('before-pause', 'read_file', path=path, start_line=1, max_lines=80))]),
                    manager.storage/'inputs', tmp_path/'resume-run', live=False, task=chat_task(None),
                    instruction='SQLite WAL', workspace=s['workspace_path'], behavior=behavior, on_event=pause,
                    limits=Limits(**frozen['limits']))
    assert asyncio.run(first.run())['state'] == 'PAUSED'
    manager.project_memory.update(row['id'], {'revision': 1, 'status': 'revoked', 'note': '撤回，未来不再取用'})
    assert not freeze(manager, s)['entries']
    provider = ScriptedProvider([tool_reply(call('after-pause', 'read_file', path=path, start_line=1, max_lines=80)), final('fixture')])
    resumed = Runtime.from_checkpoint(provider, tmp_path/'resume-run')
    assert resumed.behavior['project_memory'] == behavior['project_memory']
    assert asyncio.run(resumed.run())['state'] == 'COMPLETED'
    assert 'SQLITE_BUSY' in str(provider.requests[-1])


def test_malformed_capture_is_explicit_and_no_record(manager, tmp_path):
    s = session(manager, tmp_path)
    t = manager.submit(s['id'], 'SQLite WAL', 'malformed-source-1', options={'project_memory': True})
    folder = manager.path(t['id']);folder.mkdir(parents=True)
    manager.store.write("UPDATE turns SET state='FAILED' WHERE id=?", (t['id'],))
    atomic_json(folder/'checkpoint.json', {'format': 1, 'state': 'FAILED', 'messages': None})
    with pytest.raises(ValueError):manager.project_memory.capture(t['id'])
    assert manager.project_memory.list(s['workspace_id']) == []


@pytest.mark.parametrize('task,query,marker', [
    ('SQLite WAL lock retry', 'WAL lock', 'fixture_busy_timeout_42'),
    ('Word export empty title', 'Word title', 'fixture_empty_title_43'),
    ('localhost port timeout', 'localhost timeout', 'fixture_port_probe_44'),
    ('web_search search_unavailable', 'web_search', 'fixture_search_config_45'),
    ('archive SHA256 file changes', 'archive SHA256', 'fixture_archive_changed_46'),
    ('container initialization duplicate execution', 'container initialization', 'fixture_init_receipt_47'),
])
def test_synthetic_memory_related_source_not_placebo(manager, tmp_path, task, query, marker):
    """Source recoverability only; no model response or agent score is inferred."""
    s = session(manager, tmp_path)
    _, related = seed(manager, s, text=task, observations=[(False, marker)])
    _, unrelated = seed(manager, s, text='botanical orchid photosynthesis',
                        observations=[(False, 'unrelated_fixture_99')])
    relevant = freeze(manager, s, query)
    placebo = freeze(manager, s, 'botanical orchid photosynthesis')
    assert [e['id'] for e in relevant['entries']] == [related['id']]
    assert [e['id'] for e in placebo['entries']] == [unrelated['id']]
    assert marker in read_snapshot(relevant, relevant['entries'][0]['path']).decode('utf-8')
    assert marker not in read_snapshot(placebo, placebo['entries'][0]['path']).decode('utf-8')
    other = session(manager, tmp_path, 'other-project')
    assert not freeze(manager, other, query)['entries']
    assert related['source']['runtime_state_is_not_acceptance'] is True

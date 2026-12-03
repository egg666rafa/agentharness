import os
import sqlite3
import subprocess

import pytest

from agentharness.wiki_index import Chunk, WikiError, WikiIndex, _chunks


@pytest.fixture
def vault(tmp_path):
    root = tmp_path / 'vault'
    root.mkdir()
    return root, WikiIndex(root, tmp_path / 'indexes')


def note(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='')
    return path


def test_incremental_add_change_delete_and_skip(tmp_path, vault, monkeypatch):
    root, wiki = vault
    note(root, 'A.md', '# WAL\nwrite-ahead log')
    touched = note(root, 'sub/B.MD', '# Architecture\nREST')
    note(root, 'remove.md', 'obsolete')
    first = wiki.sync()
    assert (first.files, first.chunks, first.reindexed, first.removed) == (3, 3, 3, 0)
    original_chunk = wiki.search('WAL')[0].chunk_id
    loaded = []
    load = wiki._load

    def record(path):
        loaded.append(path)
        return load(path)

    monkeypatch.setattr(wiki, '_load', record)
    assert wiki.sync().reindexed == 0
    assert loaded == []
    stamp = touched.stat().st_mtime_ns + 2_000_000_000
    os.utime(touched, ns=(stamp, stamp))
    assert wiki.sync().reindexed == 0  # stat changed but SHA-256 did not; no re-chunking
    assert loaded == ['sub/B.MD']
    loaded.clear()
    note(root, 'sub/B.MD', '# Network\nSSE streams')
    note(root, 'new.md', 'new material')
    (root / 'remove.md').unlink()
    assert wiki.search('obsolete') == []  # stale/deleted postings are not returned pre-sync
    stats = wiki.sync()
    assert (stats.files, stats.chunks, stats.reindexed, stats.removed) == (3, 3, 2, 1)
    assert loaded == ['new.md', 'sub/B.MD']
    assert wiki.search('REST') == []
    assert wiki.search('SSE')[0].file_path == 'sub/B.MD'
    assert wiki.search('WAL')[0].chunk_id == original_chunk
    with sqlite3.connect(wiki.database) as db:
        assert db.execute('SELECT count(*) FROM full_fts').fetchone() == (3,)
        assert db.execute('SELECT count(*) FROM short_fts').fetchone() == (3,)
        assert len(db.execute('SELECT sha256 FROM files LIMIT 1').fetchone()[0]) == 64
    assert wiki.sync(force=True).reindexed == 3
    assert wiki.search('WAL')[0].chunk_id == original_chunk
    other = tmp_path / 'other'
    other.mkdir()
    unrelated = WikiIndex(other, wiki.database.parent)
    assert unrelated.database != wiki.database
    assert unrelated.sync().files == 0 and not unrelated.search('WAL')


def test_force_recovers_stat_preserving_change(vault):
    root, wiki = vault
    path = note(root, 'case.md', 'alpha')
    wiki.sync()
    info = path.stat()
    note(root, 'case.md', 'bravo')
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    assert wiki.sync().reindexed == 0
    assert not wiki.search('bravo')
    assert wiki.sync(force=True).reindexed == 1
    assert wiki.search('bravo') and not wiki.search('alpha')


def test_failed_sync_rolls_back_both_posting_tables(vault, monkeypatch):
    root, wiki = vault
    original = note(root, 'A.md', '旧版 WAL')
    wiki.sync()
    original.unlink()
    note(root, 'Z.md', '新版 REST')
    def fail(_):
        raise WikiError('fixture read failure')
    monkeypatch.setattr(wiki, '_load', fail)
    with pytest.raises(WikiError):
        wiki.sync()
    with sqlite3.connect(wiki.database) as db:
        assert db.execute('SELECT file_path FROM files').fetchall() == [('A.md',)]
        assert db.execute('SELECT count(*) FROM full_fts').fetchone() == (1,)
        assert db.execute('SELECT count(*) FROM short_fts').fetchone() == (1,)
    assert wiki.search('旧版') == []  # failed sync cannot disclose removed source


def test_multiterm_exact_recall_and_ranking(vault):
    root, wiki = vault
    note(root, 'runtime/recovery.md', '# WAL\n## 崩溃恢复流程\n重新启动时读回写入意图。\n')
    note(root, 'second.md', 'WAL 在本页，另有恢复提示。')
    note(root, 'only_wal.md', 'WAL has no other word.')
    note(root, 'only_cn.md', '恢复手册。')
    note(root, 'limits.md', '# 预算\n每次请求之前先做扣留；不会先发送请求。')
    note(root, 'unrelated.md', '离线使用。')
    wiki.sync()
    hits = wiki.search('WAL 恢复')
    assert [h.file_path for h in hits] == ['runtime/recovery.md', 'second.md']
    assert hits == wiki.search('wal\t恢复 WAL')
    assert hits[0].score > hits[1].score and isinstance(hits[0], Chunk)
    assert hits[0].heading_path == 'recovery > WAL > 崩溃恢复流程'
    assert hits[0].line_range == (2, 3)
    assert '【恢复】' in hits[0].snippet
    assert wiki.search('预算 扣留', 1)[0].file_path == 'limits.md'
    assert wiki.search('恢')[0].file_path in {'runtime/recovery.md', 'only_cn.md', 'second.md'}
    assert wiki.search('崩溃恢')[0].file_path == 'runtime/recovery.md'
    assert wiki.search('WAL nonexistent')[0].file_path == 'runtime/recovery.md'
    assert wiki.search('WAL OR "*"') == wiki.search('WAL')  # operators do not reach MATCH syntax
    assert wiki.search('"WAL') == wiki.search('WAL')
    assert not wiki.search('"unseenidentifier" OR "*"')
    with pytest.raises(WikiError):
        wiki.search('WAL', 11)


def test_relaxed_natural_chinese_query_prefers_matching_independent_phrases(vault):
    root, wiki = vault
    note(root, 'glossary.md', '# 交接记录\n摆放标识。')
    note(root, 'guide.md', '# 实验室样品交接\n请贴上样品标签，再填写转移记录。')
    note(root, 'unrelated.md', '# 仓库\n登记采购信息。')
    wiki.sync()

    hits = wiki.search('实验室样品交接时应该如何贴标签')
    assert [hit.file_path for hit in hits] == ['guide.md']
    assert '【样品' in hits[0].snippet or '【标签】' in hits[0].snippet
    assert wiki.read(hits[0].file_path, *hits[0].line_range)['content'].startswith('# 实验室')
    assert not wiki.search('完全无关的量子显微照片')


def test_relaxed_keeps_technical_identifier_and_exact_hits_first(vault):
    root, wiki = vault
    note(root, 'A.md', '# 接口\ncache.reset 支持 变更通知。')
    note(root, 'B.md', '# cache.reset\n变更发生时发出推送。')
    note(root, 'C.md', '# 手册\n可以变更通知。')
    note(root, 'D.md', '# cache.reset\n相关操作概览。')
    wiki.sync()

    hits = wiki.search('cache.reset 变更通知')
    assert [hit.file_path for hit in hits] == ['A.md', 'B.md']
    assert hits[0].score > hits[1].score
    assert wiki.search('cache.reset 如何订阅推送', 1)[0].file_path == 'B.md'
    assert all(hit.file_path != 'C.md' for hit in wiki.search('cache.reset 怎样订阅'))
    (root / 'B.md').unlink()
    assert all(hit.file_path != 'B.md' for hit in wiki.search('cache.reset 如何订阅推送'))


def test_relaxed_does_not_duplicate_sections_or_interpret_fts_operators(vault):
    root, wiki = vault
    body = '北欧地质考察路线。' + '岩'*600
    note(root, 'plans.md', '# 出行\n' + '\n\n'.join([body]*4))
    note(root, 'other.md', '另一个地点。')
    wiki.sync()

    hits = wiki.search('"北欧地质考察路线有哪些" OR "*"')
    assert len(hits) == 1 and hits[0].file_path == 'plans.md'
    assert not wiki.search('"海底环流" OR "*"')


def test_english_question_normalizes_punctuation_preserving_identifiers(vault):
    root, wiki = vault
    note(root, 'guide.md', '# rotorMap::refreshIndex\nA worker-stop is recorded here.')
    note(root, 'near.md', '# Rotor map\nThis other refresh handles a worker stop.')
    wiki.sync()

    hits = wiki.search('Where is `rotorMap::refreshIndex`, and what is the `worker-stop`?')
    assert hits == wiki.search('rotorMap::refreshIndex worker-stop')
    assert [hit.file_path for hit in hits] == ['guide.md']
    assert '【rotorMap::refreshIndex】' in hits[0].snippet
    assert not wiki.search('How, is the?')


def test_mixed_query_splits_adjacent_han_latin_and_digit_boundaries(vault):
    root, wiki = vault
    note(root, 'valve.md', '# quartzPump5 超限回滚\n状态码 503 表示回滚等待。')
    note(root, 'other.md', '# 超限回滚\n状态码 503，但这是另一个组件。')
    wiki.sync()

    query = '如何在quartzPump5，超限回滚、状态码503？'
    hits = wiki.search(query)
    assert hits == wiki.search('如何在 quartzPump5 超限回滚 状态码 503')
    assert [h.file_path for h in hits] == ['valve.md']
    assert '【quartzPump5】' in hits[0].snippet
    assert wiki.search('超限回滚quartzPump5') == wiki.search('超限回滚 quartzPump5')


def test_english_soft_match_keeps_exact_first_then_recovers_independent_evidence(vault):
    root, wiki = vault
    note(root, 'runbook.md', '# Overview\nVortexLedger jitter rollback details.')
    body = 'VortexLedger jitter.' + ' x' * 290
    note(root, 'index.md', '# VortexLedger jitter\n' + '\n\n'.join([body] * 8))
    note(root, 'recovery.md', '# Rollback procedures\nRestore the most recent checkpoint.')
    wiki.sync()

    hits = wiki.search('What covers VortexLedger jitter rollback?', limit=5)
    assert hits[0].file_path == 'runbook.md'
    assert sorted(h.file_path for h in hits[1:]) == ['index.md', 'recovery.md']
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)
    assert wiki.search('What covers VortexLedger jitter rollback?', limit=1) == hits[:1]
    direct_and_soft = wiki.search('VortexLedger jitter rollback')
    assert direct_and_soft[0].file_path == 'runbook.md'  # exact three-term hit
    assert direct_and_soft[0].score > direct_and_soft[1].score


def test_title_and_rare_identifier_outrank_repeated_generic_body(vault):
    root, wiki = vault
    note(root, 'a.md', '# Glossary\n' + 'recovery ' * 60 + 'NovaLease')
    note(root, 'b.md', '# NovaLease recovery\nCheck the current owner.')
    for i in range(12):
        note(root, f'common-{i}.md', '# Recovery\nTypical recovery steps.')
    wiki.sync()

    exact = wiki.search('NovaLease recovery', limit=2)
    assert [h.file_path for h in exact] == ['b.md', 'a.md']
    partial = wiki.search('Where is NovaLease recovery documented?', limit=2)
    assert [h.file_path for h in partial] == ['b.md', 'a.md']


def test_non_han_unicode_question_can_fall_back(vault):
    root, wiki = vault
    note(root, 'routing.md', '# Rückstau\nPrüfung beendet.')
    wiki.sync()
    assert wiki.search('Warum Rückstau?')[0].file_path == 'routing.md'
    with pytest.raises(WikiError, match='at most'):
        wiki.search(' '.join(f'term{i}' for i in range(20)))


def test_heading_fences_paragraph_split_and_exact_source_lines(vault):
    root, wiki = vault
    text = '# Architecture\n```md\n## Not a heading\n```\n## Recovery ##\n' + 'a'*550 + '\n\n' + 'b'*550 + '\n'
    note(root, '设计.md', text.replace('\n', '\r\n'))
    assert [x[:3] for x in _chunks('设计.md', text)] == [
        (1, 4, '设计 > Architecture'), (5, 7, '设计 > Architecture > Recovery'),
        (8, 8, '设计 > Architecture > Recovery'),
    ]
    assert wiki.sync().chunks == 3
    tail = next(hit for hit in wiki.search('recovery') if hit.line_range == (8, 8))
    assert '【Recovery】' in tail.snippet and 'bbb' not in tail.snippet  # heading-only match
    assert wiki.read(tail.file_path, *tail.line_range) == {
        'file_path': '设计.md', 'line_range': [8, 8], 'content': 'b'*550}
    assert wiki.read('设计.md', 2, 4)['content'] == '```md\n## Not a heading\n```'
    with pytest.raises(WikiError, match='current note'):
        wiki.read('设计.md', 8, 9)


@pytest.mark.parametrize('requested', ['../outside.md', 'docs/../../outside.md', '..\\outside.md',
    'C:outside.md', 'C:\\outside.md', '/etc/note.md', '//host/share/outside.md', 'docs/file.md:alt.md',
    '.obsidian/hidden.md', 'foo.txt', 'con.md', 'docs//item.md', 'docs/a. /item.md'])
def test_reject_vault_escape_and_unsupported_path(vault, requested):
    _, wiki = vault
    with pytest.raises(WikiError):
        wiki.read(requested, 1, 1)
    with pytest.raises(WikiError):
        wiki.note_reference(requested)


def test_ignore_non_text_hidden_and_hardlinks(tmp_path, vault):
    root, wiki = vault
    note(root, '.obsidian/hidden.md', 'hidden material')
    note(root, 'normal.txt', 'not a note')
    (root / 'binary.md').write_bytes(b'bad\x00bytes')
    outside = note(tmp_path, 'outside.md', 'private outside material')
    os.link(outside, root / 'hardlink.md')
    note(root, 'valid.md', 'normal Markdown')
    stats = wiki.sync()
    assert stats.files == stats.chunks == 1
    assert not wiki.search('outside') and not wiki.search('hidden')
    with pytest.raises(WikiError):
        wiki.read('hardlink.md', 1, 1)
    with pytest.raises(WikiError, match='UTF-8'):
        wiki.read('binary.md', 1, 1)


def test_links_and_parent_links_are_not_read(tmp_path, vault):
    root, wiki = vault
    outside = note(tmp_path, 'outside/note.md', 'external material')
    referent = root / 'linked'
    try:
        referent.symlink_to(outside.parent, target_is_directory=True)
        (root / 'single.md').symlink_to(outside)
    except OSError as exc:
        if os.name != 'nt':
            pytest.skip(f'Filesystem cannot create symbolic links: {exc.errno}')
        if not referent.is_symlink():
            # Standard Windows accounts can create NTFS junctions without symlink privilege.
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                "$ErrorActionPreference='Stop'; New-Item -ItemType Junction -Path $env:WIKI_LINK -Target $env:WIKI_TARGET | Out-Null"],
                env={**os.environ, 'WIKI_LINK': str(referent), 'WIKI_TARGET': str(outside.parent)},
                capture_output=True, timeout=10)
            if result.returncode or not referent.is_junction():
                pytest.skip('Filesystem cannot create symlinks or junctions')
    try:
        assert wiki.sync().files == 0
        with pytest.raises(WikiError):
            wiki.read('linked/note.md', 1, 1)
        if (root / 'single.md').is_symlink():
            with pytest.raises(WikiError):
                wiki.read('single.md', 1, 1)
        with pytest.raises(WikiError):
            WikiIndex(referent, tmp_path / 'indexes')
    finally:
        if referent.is_junction():
            referent.rmdir()


def test_line_and_output_caps(vault):
    root, wiki = vault
    note(root, 'long.md', ('a'*50 + '\n')*201)
    assert len(wiki.read('long.md', 25, 25)['content']) == 50
    with pytest.raises(WikiError, match='at most 200'):
        wiki.read('long.md', 1, 201)
    with pytest.raises(WikiError, match='fewer lines'):
        wiki.read('long.md', 1, 200)
    with pytest.raises(WikiError):
        wiki.read('long.md', True, 2)


def test_batched_index_and_oversized_note(vault, monkeypatch):
    import agentharness.wiki_index as module
    root, wiki = vault
    note(root, 'sections.md', '\n'.join(f'# Section {i}\nunique{i:03}' for i in range(130)))
    note(root, 'huge.md', 'x' * (module.MAX_FILE_BYTES + 1))
    stats = wiki.sync()
    assert (stats.files, stats.chunks, stats.skipped_oversized) == (1, 130, 1)
    assert wiki.search('unique129')[0].line_range == (259, 260)
    with pytest.raises(WikiError):
        wiki.read('huge.md', 1, 1)
    note(root, 'sections.md', '# replacement\nnew material')
    assert wiki.sync().chunks == 1
    assert not wiki.search('unique129')
    with sqlite3.connect(wiki.database) as db:
        for table in ('chunks', 'full_fts', 'short_fts'):
            assert db.execute(f'SELECT count(*) FROM {table}').fetchone() == (1,)


def test_search_deadline_leaves_index_usable(vault, monkeypatch):
    import agentharness.wiki_index as module
    root, wiki = vault
    note(root, 'A.md', '# WAL\ncrash recovery')
    wiki.sync()
    with monkeypatch.context() as patch:
        patch.setattr(module, '_SEARCH_SECONDS', 0)
        with pytest.raises(WikiError, match='timed out'):
            wiki.search('WAL')
    assert wiki.search('WAL')[0].file_path == 'A.md'

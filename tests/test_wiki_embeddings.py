"""Offline tests for the opt-in Wiki vector lane and its HTTP protocol boundary."""
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
from struct import unpack

import httpx
import pytest

from agentharness import wiki_embeddings as embeddings
from agentharness.wiki_embeddings import EmbeddingError, OpenAICompatibleEmbedder, VectorMatrix, normalized_blob
from agentharness.wiki_index import Chunk, WikiError, WikiIndex, _rrf


class MockEmbedder:
    def __init__(self, model='fixture-vectors'):
        self.model = model
        self.calls = []

    def embed(self, texts):
        self.calls.append(texts)
        return [(3.0, 4.0, 0.0) if '泄漏' in text or 'hydraulic spill' in text
                else (0.0, 0.0, 2.0) for text in texts]


@pytest.fixture
def paths(tmp_path):
    vault = tmp_path/'vault'
    vault.mkdir()
    return vault, tmp_path/'indexes'


def put(vault, name, text):
    (vault/name).write_text(text, encoding='utf-8')


def persisted(index):
    with closing(sqlite3.connect(index.database)) as db:
        return dict(((chunk, model), unpack(f'<{dims}f', blob)) for chunk, model, dims, blob in
                    db.execute('SELECT chunk_id, model, dimensions, embedding FROM wiki_chunk_vectors'))


def test_vector_backfill_incremental_pruning_and_models(paths):
    vault, root = paths
    put(vault, 'first.md', '# Pump\nhydraulic spill valve seal')
    put(vault, 'keep.md', '# Keep\nreference checksum')
    put(vault, 'remove.md', '# Delete\nremove old content')
    v1 = WikiIndex(vault, root)
    assert v1.sync().chunks == 3
    with closing(sqlite3.connect(v1.database)) as db:
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='wiki_chunk_vectors'").fetchone()
    provider = MockEmbedder()
    wiki = WikiIndex(vault, root, embedder=provider, use_numpy=False)
    assert wiki.sync().reindexed == 0
    first_id, = [h.chunk_id for h in v1.search('hydraulic')]
    keep_id, = [h.chunk_id for h in v1.search('checksum')]
    remove_id, = [h.chunk_id for h in v1.search('old')]
    assert wiki.vector_count() == 3 and len(provider.calls) == 1
    assert persisted(wiki)[(first_id, provider.model)] == pytest.approx((.6, .8, 0))
    assert 'Pump' in provider.calls[0][0]
    assert WikiIndex(vault, root, embedder=MockEmbedder('other')).sync().reindexed == 0
    assert len(persisted(wiki)) == 6
    wiki.sync()
    assert len(provider.calls) == 1

    put(vault, 'first.md', '# Pump\npneumatic pressure reset')
    (vault/'remove.md').unlink()
    put(vault, 'added.md', '# Added\noriginal fixture')
    stats = wiki.sync()
    assert (stats.reindexed, stats.removed, stats.chunks) == (2, 1, 3)
    assert len(provider.calls[-1]) == 2
    assert all('checksum' not in text for text in provider.calls[-1])
    rows = persisted(wiki)
    assert all(key[0] not in {first_id, remove_id} for key in rows)
    assert (keep_id, provider.model) in rows and (keep_id, 'other') in rows
    assert wiki.vector_count() == 3 and len(rows) == 4
    # An ordinary (non-embedding) writer still removes all orphan vectors via the trigger.
    (vault/'keep.md').unlink()
    v1.sync()
    assert not any(key[0] == keep_id for key in persisted(wiki))


def test_empty_vector_lane_is_exact_v1_fallback_without_provider_call(paths):
    vault, root = paths
    put(vault, 'guide.md', '# Pump\nhydraulic spill valve seal')
    v1 = WikiIndex(vault, root)
    v1.sync()
    expected = v1.search('Where is hydraulic spill?')
    provider = MockEmbedder('unindexed')
    wiki = WikiIndex(vault, root, embedder=provider)
    assert wiki.search('Where is hydraulic spill?') == expected
    assert not provider.calls
    WikiIndex(vault, root, embedder=MockEmbedder()).sync()
    assert wiki.search('Where is hydraulic spill?') == expected and wiki.vector_count() == 0
    assert not provider.calls


def test_hybrid_recovers_cross_language_document_and_never_serves_stale_rows(paths):
    vault, root = paths
    put(vault, 'spill.md', '# Hydraulic maintenance\nA hydraulic spill requires a new valve seal.')
    put(vault, 'lexical.md', '# 泄漏报警\n本页只说明仪表灯测试。')
    provider = MockEmbedder()
    # In the mock semantic space, only the English source describes hydraulic fluid.
    class CrossLanguage(MockEmbedder):
        def embed(self, texts):
            self.calls.append(texts)
            return [(1, 0) if text == '液压泄漏怎么办' or 'hydraulic spill' in text else (0, 1) for text in texts]
    provider = CrossLanguage(provider.model)
    wiki = WikiIndex(vault, root, embedder=provider, use_numpy=False)
    wiki.sync()
    query = '液压泄漏怎么办'
    lexical = wiki.search(query, hybrid=False)
    assert all(c.file_path != 'spill.md' for c in lexical)
    assert len(provider.calls) == 1
    hits = wiki.search(query)
    assert any(c.file_path == 'spill.md' and wiki.read(c.file_path, *c.line_range)['content'] for c in hits)
    assert provider.calls[-1] == (query,)
    put(vault, 'spill.md', 'different')
    assert all(c.file_path != 'spill.md' for c in wiki.search(query))


def test_vector_cache_loads_once_per_model_revision(paths, monkeypatch):
    vault, root = paths
    put(vault, 'alpha.md', '# Pump\nhydraulic spill document')
    put(vault, 'beta.md', '# Blue\nfirmware reference')
    embedder = MockEmbedder()
    wiki = WikiIndex(vault, root, embedder=embedder, use_numpy=False)
    wiki.sync()

    # Observe actual SQLite BLOB scans, not calls to the cache accessor.
    connect = wiki._connect
    statements = []

    def traced():
        db = connect()
        db.set_trace_callback(statements.append)
        return db

    monkeypatch.setattr(wiki, '_connect', traced)

    def scans():
        return sum('SELECT c.id, v.embedding' in statement for statement in statements)

    query = '泄漏'
    assert wiki.search(query)[0].file_path == 'alpha.md'
    assert wiki.search(query)[0].file_path == 'alpha.md'
    assert scans() == 1
    wiki.sync()  # A no-op sync must not flush a warm cache.
    other = WikiIndex(vault, root, embedder=MockEmbedder('other-model'))
    other.sync()  # A different model must not flush this model's matrix.
    assert wiki.search(query)[0].file_path == 'alpha.md'
    assert scans() == 1

    # A write from another connection changes the ranking without changing the row count.
    with closing(sqlite3.connect(wiki.database)) as db:
        sql = ('UPDATE wiki_chunk_vectors SET embedding=? WHERE model=? AND chunk_id IN '
               '(SELECT chunk_id FROM chunks WHERE file_path=?)')
        db.execute(sql, (normalized_blob([0, 0, 1]), embedder.model, 'alpha.md'))
        db.execute(sql, (normalized_blob([3, 4, 0]), embedder.model, 'beta.md'))
        db.rollback()
        assert wiki.search(query)[0].file_path == 'alpha.md'
        assert scans() == 1
        with db:
            db.execute(sql, (normalized_blob([0, 0, 1]), embedder.model, 'alpha.md'))
            db.execute(sql, (normalized_blob([3, 4, 0]), embedder.model, 'beta.md'))
    assert wiki.vector_count() == 2
    assert wiki.search(query)[0].file_path == 'beta.md'
    assert scans() == 2

    # Sync updates and adds vectors; a lexical-only writer can also invalidate them.
    put(vault, 'alpha.md', '# Pump revised\nhydraulic spill valve instructions')
    put(vault, 'gamma.md', '# Third\nhydraulic spill filter')
    assert wiki.sync().reindexed == 2
    assert {hit.file_path for hit in wiki.search(query)} == {'alpha.md', 'beta.md', 'gamma.md'}
    assert scans() == 3
    (vault/'beta.md').unlink()
    lexical = WikiIndex(vault, root)
    lexical.sync()
    assert {hit.file_path for hit in wiki.search(query)} == {'alpha.md', 'gamma.md'}
    assert scans() == 4
    (vault/'alpha.md').unlink()
    (vault/'gamma.md').unlink()
    lexical.sync()
    calls = len(embedder.calls)
    assert wiki.search(query) == [] and len(embedder.calls) == calls
    assert wiki._vector_cache is None and scans() == 4


def test_old_vector_schema_is_searchable_and_migrated_without_embedding(paths):
    vault, root = paths
    put(vault, 'guide.md', '# Pump\nhydraulic spill valve seal')
    embedder = MockEmbedder()
    wiki = WikiIndex(vault, root, embedder=embedder)
    wiki.sync()
    # Strip only the cache metadata to simulate the pre-cache vector schema.
    with closing(sqlite3.connect(wiki.database)) as db, db:
        for event in ('insert', 'delete', 'update'):
            db.execute(f'DROP TRIGGER wiki_vectors_{event}')
        db.execute('DROP TABLE wiki_vector_versions')
    expected = wiki.search('泄漏')
    assert len(expected) == 1 and wiki._vector_cache is None
    calls = len(embedder.calls)
    assert wiki.sync().reindexed == 0 and len(embedder.calls) == calls
    assert wiki.search('泄漏') == expected and wiki._vector_cache is not None


def test_numpy_matrix_is_contiguous_readonly_and_matches_python():
    numpy = pytest.importorskip('numpy')
    rows = [(1, normalized_blob([3, 4])), (2, normalized_blob([-4, 3]))]
    matrix = VectorMatrix(rows, use_numpy=True)
    assert isinstance(matrix._matrix, numpy.ndarray)
    assert matrix._matrix.flags.c_contiguous and not matrix._matrix.flags.writeable
    query = normalized_blob([3, 4])
    expected = [v for _, v in VectorMatrix(rows, use_numpy=False).scores(query)]
    assert [v for _, v in matrix.scores(query)] == pytest.approx(expected, abs=1e-7)


def test_rrf_uses_rank_not_raw_scores_and_does_not_duplicate_chunks():
    a, b, c = (Chunk(k, k+'.md', k, (1, 1), score, k) for k, score in [('a', 1000), ('b', 7), ('c', -2)])
    hits = _rrf([a, b], [replace(b, snippet='vector version'), c], 3)
    assert [x.chunk_id for x in hits] == ['b', 'a', 'c']
    assert [x.score for x in hits] == pytest.approx([1/62+1/61, 1/61, 1/62])
    assert hits[0].snippet == 'b'
    assert [x.chunk_id for x in _rrf([a], [c], 2)] == ['a', 'c']


def test_both_hybrid_lanes_ask_for_fifty_candidates(paths, monkeypatch):
    vault, root = paths
    for i in range(53):
        put(vault, f'{i:02}.md', f'# Winch\nmanual serial {i}')
    wiki = WikiIndex(vault, root, embedder=MockEmbedder(), use_numpy=False)
    wiki.sync()
    import agentharness.wiki_index as module

    real_rrf = module._rrf

    def verify(lexical, vector, limit):
        assert len(lexical) == len(vector) == 50 and limit == 4
        return real_rrf(lexical, vector, limit)

    monkeypatch.setattr(module, '_rrf', verify)
    assert len(wiki.search('Winch', 4)) == 4


def test_partial_provider_failure_keeps_lexical_and_resumes_missing_batches(paths):
    vault, root = paths
    for i in range(65):
        put(vault, f'{i:02}.md', '# Shared\n' + str(i))

    class Flaky(MockEmbedder):
        def embed(self, texts):
            if len(self.calls) == 1:
                self.calls.append(texts)
                raise EmbeddingError('offline fixture failure')
            return super().embed(texts)

    mock = Flaky()
    wiki = WikiIndex(vault, root, embedder=mock, use_numpy=False)
    with pytest.raises(WikiError, match='offline fixture failure'):
        wiki.sync()
    assert wiki.vector_count() == 64
    assert len(wiki.search('Shared', hybrid=False)) == 5
    wiki.sync()
    assert wiki.vector_count() == 65
    assert [len(batch) for batch in mock.calls] == [64, 1, 1]


def test_concurrent_lexical_mutation_does_not_insert_an_orphan(paths):
    vault, root = paths
    put(vault, 'doc.md', '# old\nreference')
    lexical = WikiIndex(vault, root)

    class Concurrent(MockEmbedder):
        def embed(self, texts):
            (vault/'doc.md').unlink()
            # Succeeds only if the other sync is not holding the SQLite write lock.
            lexical.sync()
            return super().embed(texts)

    wiki = WikiIndex(vault, root, embedder=Concurrent())
    wiki.sync()
    assert not persisted(wiki)
    assert not wiki.search('reference')


@pytest.mark.parametrize('vector', [[0, 0], [True, 1], [float('nan'), 1], [float('inf'), 1], [], 'opaque'])
def test_invalid_embeddings_are_rejected(vector):
    with pytest.raises(EmbeddingError):
        normalized_blob(vector)


def test_dimension_change_is_explicit(paths):
    vault, root = paths
    put(vault, 'doc.md', 'fixture data')
    provider = MockEmbedder()
    wiki = WikiIndex(vault, root, embedder=provider)
    wiki.sync()
    provider.embed = lambda texts: [(1, 1) for _ in texts]
    with pytest.raises(WikiError, match='dimensions'):
        wiki.search('fixture')
    put(vault, 'other.md', 'additional fixture')
    with pytest.raises(WikiError, match='dimensions'):
        wiki.sync()
    assert wiki.vector_count() == 1


def test_cosine_uses_normalized_float32_and_optional_fallback(monkeypatch):
    import sys

    query = normalized_blob([3e307, 4e307])
    rows = [(1, normalized_blob([3, 4])), (2, normalized_blob([-4, 3])), (3, normalized_blob([-3, -4]))]
    python = list(VectorMatrix(rows, use_numpy=False).scores(query))
    assert [v for _, v in python] == pytest.approx([1, 0, -1], abs=1e-7)
    monkeypatch.setitem(sys.modules, 'numpy', None)
    assert list(VectorMatrix(rows, use_numpy=True).scores(query)) == python


def test_http_batches_restore_order_and_retry_timeout_without_network(monkeypatch):
    attempts = []
    pauses = []
    monkeypatch.setattr(embeddings, 'sleep', pauses.append)

    def deliver(request):
        assert request.url.path == '/proxy/v1/embeddings'
        assert request.headers['authorization'] == 'Bearer fixture-secret'
        payload = json.loads(request.content)
        assert payload['model'] == 'fixture' and payload['encoding_format'] == 'float'
        assert request.extensions['timeout']['read'] == 1.5
        attempts.append(payload['input'])
        if len(attempts) == 1:
            raise httpx.ReadTimeout('sensitive body', request=request)
        if len(attempts) == 2:
            return httpx.Response(429, json={'error': 'sensitive body'})
        rows = [{'index': i, 'embedding': [len(text), 1]} for i, text in enumerate(payload['input'])]
        return httpx.Response(200, json={'data': list(reversed(rows))})

    c = OpenAICompatibleEmbedder('https://fixture.invalid/proxy/v1/', 'fixture', 'fixture-secret',
                                 batch_size=2, retries=2, timeout=1.5, max_requests=4,
                                 transport=httpx.MockTransport(deliver))
    try:
        assert c.embed(['aa', 'bbb', 'cccc']) == [[2, 1], [3, 1], [4, 1]]
        assert c.attempts == 4
        with pytest.raises(EmbeddingError, match='budget exhausted'):
            c.embed(['cannot send'])
    finally:
        c.close()
    assert attempts == [['aa', 'bbb'], ['aa', 'bbb'], ['aa', 'bbb'], ['cccc']]
    assert pauses == [.25, .5]


@pytest.mark.parametrize('status,payload,reason', [
    (400, {'error': 'fixture-secret'}, 'HTTP 400'),
    (302, {'error': 'fixture-secret'}, 'HTTP 302'),
    (200, {'data': [{'index': 0, 'embedding': [1]}, {'index': 0, 'embedding': [2]}]}, 'duplicate'),
    (200, {'data': []}, 'count'),
])
def test_http_permanent_or_malformed_failures_are_not_retried(status, payload, reason):
    c = OpenAICompatibleEmbedder('https://fixture.invalid', 'fixture', 'fixture-secret',
                                 transport=httpx.MockTransport(lambda req: httpx.Response(status, json=payload)))
    try:
        with pytest.raises(EmbeddingError, match=reason) as error:
            c.embed(['a', 'b'])
        assert 'fixture-secret' not in str(error.value) and c.attempts == 1
    finally:
        c.close()

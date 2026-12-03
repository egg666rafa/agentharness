"""Local, disposable Markdown search index for terminal chat (stdlib only)."""
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from heapq import heapify, heappop
from itertools import islice
from math import log1p
import os
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import stat
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .wiki_embeddings import EmbeddingProvider

MAX_QUERY_CHARS = 256
MAX_RESULTS = 10
MAX_READ_LINES = 200
MAX_READ_CHARS = 8000
MAX_FILE_BYTES = 512 * 1024
MAX_VAULT_BYTES = 32 * 1024 * 1024
MAX_FILES = 5000
MAX_ENTRIES = 20000
MAX_CHUNKS = 25000
CHUNK_CHARS = 800
SNIPPET_CHARS = 220
_MAX_QUERY_TERMS = 16
_MAX_HAN_GRAMS = 24
_FALLBACK_POSTINGS = 128
_INDEX_BATCH_CHUNKS = 64
_SEARCH_SECONDS = 2.0
_VECTOR_SEARCH_SECONDS = 30.0
_VECTOR_SCAN_BATCH = 256
_HYBRID_FANOUT = 50
_RRF_K = 60

_HEADING = re.compile(r'^ {0,3}(#{1,6})(?:[ \t]+|$)(.*)$')
_FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
_HAN = r'\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af'
_SHORT_PARTS = re.compile(rf'[{_HAN}]+|[a-zA-Z0-9]+')
_HAN_RUN = re.compile(rf'[{_HAN}]+')
_WORD_CHAR = rf'(?:(?![{_HAN}])\w)'
_QUERY_TOKEN = re.compile(rf'[{_HAN}]+|/?{_WORD_CHAR}+(?:(?:::|://|->|[./:@=-]){_WORD_CHAR}+)*(?:\+\+|#)?')
_CAMEL_BOUNDARY = re.compile(r'[a-z][A-Z]')
_ENGLISH_STOP = frozenset('''
    a an and are as at be been being but by can could did do does for from had has have
    how i if in into is it its may me might my of on or our out should than that the their
    them then there these they this those to up us was we were what when where which who
    why will with would you your
'''.split())
_BAD_SEGMENT = re.compile(r'[<>:"|?*\x00-\x1f\x7f]')
_SCHEMA = (
    'CREATE TABLE IF NOT EXISTS files (file_path TEXT PRIMARY KEY, mtime_ns INTEGER, size INTEGER, sha256 TEXT)',
    'CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY, chunk_id TEXT UNIQUE, file_path TEXT, '
    'heading_path TEXT, start_line INTEGER, end_line INTEGER)',
    'CREATE INDEX IF NOT EXISTS chunks_path ON chunks(file_path)',
    "CREATE VIRTUAL TABLE IF NOT EXISTS full_fts USING fts5(heading, body, tokenize='trigram')",
    'CREATE VIRTUAL TABLE IF NOT EXISTS short_fts USING fts5(heading, body)',
)

_VECTOR_SCHEMA = (
    'CREATE TABLE IF NOT EXISTS wiki_chunk_vectors (chunk_id TEXT NOT NULL, model TEXT NOT NULL, '
    'dimensions INTEGER NOT NULL CHECK (dimensions > 0), embedding BLOB NOT NULL '
    'CHECK (length(embedding) = dimensions * 4), PRIMARY KEY (chunk_id, model)) WITHOUT ROWID',
    'CREATE INDEX IF NOT EXISTS wiki_vectors_model ON wiki_chunk_vectors(model)',
    'CREATE TRIGGER IF NOT EXISTS wiki_delete_vectors AFTER DELETE ON chunks '
    'BEGIN DELETE FROM wiki_chunk_vectors WHERE chunk_id = OLD.chunk_id; END',
)


def _bump_vector_version(model):
    return (f'INSERT INTO wiki_vector_versions VALUES ({model}, randomblob(16)) '
            'ON CONFLICT(model) DO UPDATE SET version=excluded.version; ')


_VECTOR_VERSION_SCHEMA = (
    'CREATE TABLE IF NOT EXISTS wiki_vector_versions (model TEXT PRIMARY KEY, version BLOB NOT NULL) WITHOUT ROWID',
    'INSERT OR IGNORE INTO wiki_vector_versions SELECT model, randomblob(16) FROM wiki_chunk_vectors GROUP BY model',
    'CREATE TRIGGER IF NOT EXISTS wiki_vectors_insert AFTER INSERT ON wiki_chunk_vectors BEGIN '
    + _bump_vector_version('NEW.model') + 'END',
    'CREATE TRIGGER IF NOT EXISTS wiki_vectors_delete AFTER DELETE ON wiki_chunk_vectors BEGIN '
    + _bump_vector_version('OLD.model') + 'END',
    'CREATE TRIGGER IF NOT EXISTS wiki_vectors_update AFTER UPDATE ON wiki_chunk_vectors BEGIN '
    + _bump_vector_version('OLD.model') + _bump_vector_version('NEW.model') + 'END',
)


class WikiError(ValueError):
    """A bounded diagnostic, safe to surface without host paths or note contents."""


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    file_path: str
    heading_path: str
    line_range: tuple[int, int]
    score: float
    snippet: str


@dataclass(frozen=True)
class SyncStats:
    files: int
    chunks: int
    reindexed: int
    removed: int
    elapsed_ms: float
    skipped_oversized: int = 0


def _short_key(term):
    return 'x' + ''.join(f'{ord(char):06x}' for char in term.lower())


def _short_text(text):
    for part in _SHORT_PARTS.findall(text):
        if part.isascii():
            if len(part) <= 2:
                yield _short_key(part)
        else:
            for i, char in enumerate(part):
                yield _short_key(char)
                if i + 1 < len(part):
                    yield _short_key(part[i:i + 2])


def _lines(text):
    return text.removesuffix('\n').split('\n') if text else []


def _ranges(lines, start, end):
    """Greedy bounded ranges; use the last blank line when one is available."""
    while start < end:
        size, last_blank, stop = 0, None, start
        while stop < end:
            added = len(lines[stop]) + (stop > start)
            if stop > start and size + added > CHUNK_CHARS:
                break
            size += added
            stop += 1
            if lines[stop - 1].strip() == '':
                last_blank = stop
        if stop < end and last_blank is not None:
            stop = last_blank
        if any(line.strip() for line in lines[start:stop]):
            yield start + 1, stop, '\n'.join(lines[start:stop])
        start = stop


def _chunks(file_path, text):
    lines = _lines(text)
    document = Path(file_path).stem
    parents = []
    start, fence = 0, None
    for i, line in enumerate(lines):
        match = _FENCE.fullmatch(line)
        if fence:
            if (match and match[1][0] == fence[0] and len(match[1]) >= len(fence)
                    and not match[2].strip()):
                fence = None
            continue
        if match:
            fence = match[1]
            continue
        heading = _HEADING.fullmatch(line)
        if not heading:
            continue
        crumb = ' > '.join([document, *(title for _, title in parents)])
        for first, last, body in _ranges(lines, start, i):
            yield first, last, crumb, body
        level = len(heading[1])
        title = re.sub(r'[ \t]+#+[ \t]*$', '', heading[2]).strip()
        while parents and parents[-1][0] >= level:
            parents.pop()
        if title:
            parents.append((level, title[:160]))
        start = i
    crumb = ' > '.join([document, *(title for _, title in parents)])
    for first, last, body in _ranges(lines, start, len(lines)):
        yield first, last, crumb, body


def _link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def _directory(path, *, parents=False):
    for part in [*reversed(path.parents), path] if parents else [path]:
        info = part.lstat()
        if _link(info) or not stat.S_ISDIR(info.st_mode):
            raise WikiError('Wiki path is not a regular directory')


def _segments(path):
    if not isinstance(path, str) or not path or len(path) > 1024:
        raise WikiError('Expected a vault-relative Markdown path')
    parts = path.replace('\\', '/').split('/')
    if any(not p or p.startswith('.') or p.endswith((' ', '.')) or _BAD_SEGMENT.search(p)
           or PureWindowsPath(p).is_reserved() for p in parts):
        raise WikiError('Expected a vault-relative Markdown path')
    if Path(parts[-1]).suffix.lower() != '.md':
        raise WikiError('Only Markdown files can be read')
    return parts


def _version(info):
    # Windows path and handle stat can disagree on NTFS metadata change time.
    stamp = info.st_birthtime_ns if os.name == 'nt' else info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, stamp)


def _snippet(heading, body, terms):
    # Highlight original text, never the synthetic tokens in the short-word table.
    pattern = re.compile('|'.join(re.escape(t) for t in sorted(terms, key=len, reverse=True)), re.I)
    body = re.sub(r'\s+', ' ', body).strip()
    heading = '[' + re.sub(r'\s+', ' ', heading).strip() + ']'
    match = pattern.search(body)
    source = body if match else heading
    match = match or pattern.search(source)
    start = max(0, match.start() - SNIPPET_CHARS // 3) if match else 0
    end = min(len(source), start + SNIPPET_CHARS)
    return ('…' if start else '') + pattern.sub(lambda m: '【' + m[0] + '】', source[start:end], count=8) + (
        '…' if end < len(source) else '')


def _query_terms(query):
    terms = {}
    for match in _QUERY_TOKEN.finditer(query):
        raw = match[0]
        term = raw.lower()
        if term in _ENGLISH_STOP or not any(char.isalnum() for char in raw):
            continue
        # Keep the full spelling (including internal separators). Shape is a prior,
        # not a vocabulary: mixed case, delimiters and letter/digit joins often name APIs.
        technical = not _HAN_RUN.fullmatch(raw) and (
            not raw.isalnum() or (len(raw) >= 2 and raw.isupper()) or _CAMEL_BOUNDARY.search(raw) is not None
            or (any(c.isalpha() for c in raw) and any(c.isdigit() for c in raw)))
        terms[term] = terms.get(term, False) or technical
    return dict(sorted(terms.items()))


def _postings(db, terms, cap=-1):
    full, short = [], []
    for term in terms:
        if len(term) >= 3:
            full.append(term)
        elif _SHORT_PARTS.fullmatch(term):
            short.append(_short_key(term))
        else:
            return ()  # This spelling cannot use the existing short-token index.

    def conjunct(tokens):
        # Terms are always quoted and bound, never supplied as FTS syntax by a user.
        return ' AND '.join('"' + token.replace('"', '""') + '"' for token in tokens)

    weighted_rank = "rank MATCH 'bm25(6.0, 1.0)'"
    if full and short:
        # Evaluate the trigram intersection once. Applying a rowid IN constraint to
        # FTS directly can restart that intersection for every common short-token hit.
        return db.execute(f'WITH ranked AS MATERIALIZED ('
                          f'SELECT rowid, rank FROM full_fts WHERE full_fts MATCH ? AND {weighted_rank}) '
                          f'SELECT rowid, -rank FROM ranked WHERE rowid IN ('
                          f'SELECT rowid FROM short_fts WHERE short_fts MATCH ?) ORDER BY rank,rowid LIMIT ?',
                          (conjunct(full), conjunct(short), cap))
    table = 'full_fts' if full else 'short_fts'
    return db.execute(f'SELECT rowid, -rank FROM {table} WHERE {table} MATCH ? '
                      f'AND {weighted_rank} ORDER BY rank,rowid LIMIT ?', (conjunct(full or short), cap))


def _relaxed_scores(db, terms, *, have_exact, check):
    han_runs = tuple(term for term in terms if _HAN_RUN.fullmatch(term))
    grams = list(dict.fromkeys(run[i:i + width] for run in han_runs for i in range(len(run))
                              for width in (3, 2) if i + width <= len(run) and run[i:i + width] not in terms))
    if len(grams) > _MAX_HAN_GRAMS:
        last = len(grams) - 1
        grams = [grams[i * last // (_MAX_HAN_GRAMS - 1)] for i in range(_MAX_HAN_GRAMS)]
    weights = {term: (1.25 if term in han_runs else 1.65 if technical else 1.0)
               for term, technical in terms.items()}
    weights.update((gram, 0.55 if len(gram) == 3 else 0.35) for gram in grams)
    evidence = {}
    has_technical = False
    for term, prior in weights.items():
        check()
        rows = list(_postings(db, (term,), cap=_FALLBACK_POSTINGS))
        if not rows:
            continue
        best = rows[0][1]
        # Presence contributes weighted coverage; bounded per-term BM25 fit breaks ties.
        # BM25 magnitude carries corpus rarity and heading evidence, without letting a
        # repeated word overwhelm independent matches.
        weight = prior * (0.5 + log1p(best))
        is_han = term in han_runs or term not in terms
        has_technical |= terms.get(term, False)
        word = not is_han and any(char.isalpha() for char in term)
        for rowid, rank in rows:
            state = evidence.setdefault(rowid, [0.0, 0, 0, False])
            state[0] += weight * (0.65 + 0.35 * rank / best) if best else weight
            state[1] += is_han
            state[2] += word
            state[3] |= term in han_runs

    def relevant(han, other, whole_han):
        if han_runs and has_technical and not other:
            return False  # Don't exchange an available identifier for incidental Han overlap.
        if han_runs and not other and not whole_han and han < 2:
            return False
        return not (han_runs and have_exact and not han and other < 2)

    return [(rowid, score) for rowid, (score, han, other, whole_han) in evidence.items()
            if relevant(han, other, whole_han)], tuple(weights)


def _rrf(lexical, vector, limit):
    ranks, chunks = {}, {}
    for side, lane in enumerate((lexical, vector)):
        for rank, chunk in enumerate(lane, 1):
            slots = ranks.setdefault(chunk.chunk_id, [None, None])
            if slots[side] is None:
                slots[side] = rank
                chunks.setdefault(chunk.chunk_id, chunk)

    missing = _HYBRID_FANOUT + 1
    ordered = []
    for chunk_id, (bm25, vec) in ranks.items():
        score = sum(1 / (_RRF_K + rank) for rank in (bm25, vec) if rank is not None)
        ordered.append((-score, bm25 or missing, vec or missing, chunk_id))
    return [replace(chunks[chunk_id], score=-score) for score, _, _, chunk_id in sorted(ordered)[:limit]]


def _vector_table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _has_vector_schema(db):
    return _vector_table_exists(db, 'wiki_chunk_vectors')


class WikiIndex:
    def __init__(self, vault, index_dir, *, embedder: 'EmbeddingProvider | None' = None, use_numpy=True):
        self._embedder = embedder
        self._model = None
        self._use_numpy = use_numpy
        if embedder is not None:
            from .wiki_embeddings import valid_model

            self._model = embedder.model
            self._vector_cache_lock = Lock()
            self._vector_cache = None
            if not valid_model(self._model):
                raise WikiError('Invalid Wiki embedding model')
        # Check components before resolving, rather than resolving away a link.
        root = Path(os.path.abspath(vault))
        _directory(root, parents=True)
        self.root = root.resolve(strict=True)
        index_dir = Path(os.path.abspath(index_dir))
        _directory(index_dir.parent, parents=True)
        index_dir.mkdir(exist_ok=True)
        _directory(index_dir, parents=True)
        key = sha256(os.path.normcase(str(self.root)).encode('utf-8')).hexdigest()
        self.database = index_dir / f'wiki-v1-{key}.sqlite3'

    def _connect(self):
        _directory(self.database.parent, parents=True)
        for suffix in ('', '-journal', '-wal', '-shm'):
            try:
                info = self.database.with_name(self.database.name + suffix).lstat()
            except FileNotFoundError:
                continue
            if _link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                raise WikiError('Invalid Wiki index file')
        db = sqlite3.connect(self.database, timeout=2)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA cache_size=-8192")  # bounded SQLite page cache
        db.execute("PRAGMA temp_store=FILE")
        return db

    def _file(self, relative):
        parts = _segments(relative)
        _directory(self.root, parents=True)
        path = self.root
        for part in parts[:-1]:
            path = path / part
            _directory(path)
        path = path / parts[-1]
        info = path.lstat()
        if (_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1
                or not path.resolve(strict=True).is_relative_to(self.root)):
            raise WikiError('Wiki path is not a regular in-vault Markdown file')
        if info.st_size > MAX_FILE_BYTES:
            raise WikiError('Markdown exceeds the 512 KiB file limit; split the note by headings and reindex')
        return path, info

    def _load(self, relative):
        path, expected = self._file(relative)
        flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        with os.fdopen(os.open(path, flags), 'rb') as source:
            if _version(os.fstat(source.fileno())) != _version(expected):
                raise WikiError('Markdown file changed during read')
            raw = source.read(MAX_FILE_BYTES + 1)
            _, current = self._file(relative)
            if len(raw) > MAX_FILE_BYTES or _version(current) != _version(expected):
                raise WikiError('Markdown file changed during read')
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeError:
            return raw, None, current
        return raw, None if '\x00' in text else text.replace('\r\n', '\n').replace('\r', '\n'), current

    def _scan(self, skipped):
        _directory(self.root, parents=True)
        stack, count, files, total = [self.root], 0, 0, 0
        while stack:
            directory = stack.pop()
            _directory(directory)
            with os.scandir(directory) as entries:
                for entry in entries:
                    count += 1
                    if count > MAX_ENTRIES:
                        raise WikiError('Wiki traversal limit exceeded')
                    if entry.name.startswith('.'):
                        continue
                    path = Path(entry.path)
                    info = path.lstat()
                    if _link(info):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        stack.append(path)
                    elif (path.suffix.lower() == '.md' and stat.S_ISREG(info.st_mode)
                          and info.st_nlink <= 1):
                        relative = path.relative_to(self.root).as_posix()
                        try:
                            _segments(relative)
                        except WikiError:
                            continue
                        if info.st_size > MAX_FILE_BYTES:
                            skipped[0] += 1
                            continue
                        files, total = files + 1, total + info.st_size
                        if files > MAX_FILES or total > MAX_VAULT_BYTES:
                            raise WikiError('Wiki file-count or total-size limit exceeded')
                        yield relative, info

    @staticmethod
    def _delete(db, relative):
        for fts in ('full_fts', 'short_fts'):
            db.execute(f'DELETE FROM {fts} WHERE rowid IN (SELECT id FROM chunks WHERE file_path=?)', (relative,))
        db.execute('DELETE FROM chunks WHERE file_path=?', (relative,))
        db.execute('DELETE FROM files WHERE file_path=?', (relative,))

    def sync(self, *, force=False):
        started = monotonic()
        reindexed, skipped = 0, [0]
        with closing(self._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for ddl in _SCHEMA:
                db.execute(ddl)
            if self._embedder is not None:
                for ddl in _VECTOR_SCHEMA:
                    db.execute(ddl)
                if not _vector_table_exists(db, 'wiki_vector_versions'):
                    # One-time migration of existing vector indexes; no FTS reindex.
                    for ddl in _VECTOR_VERSION_SCHEMA:
                        db.execute(ddl)
            old = {row['file_path']: row for row in db.execute('SELECT * FROM files')}
            present = dict(self._scan(skipped))
            removed = old.keys() - present.keys()
            for relative in sorted(removed):
                self._delete(db, relative)
            chunk_count = db.execute('SELECT count(*) FROM chunks').fetchone()[0]
            for relative, info in sorted(present.items()):
                previous = old.get(relative)
                if (not force and previous and previous['mtime_ns'] == info.st_mtime_ns
                        and previous['size'] == info.st_size):
                    continue
                raw, text, info = self._load(relative)
                digest = sha256(raw).hexdigest()
                if not force and previous and previous['sha256'] == digest:
                    db.execute('UPDATE files SET mtime_ns=?,size=? WHERE file_path=?',
                               (info.st_mtime_ns, info.st_size, relative))
                    continue
                if previous:
                    chunk_count -= db.execute('SELECT count(*) FROM chunks WHERE file_path=?', (relative,)).fetchone()[0]
                    self._delete(db, relative)
                if text is None:
                    continue
                db.execute('INSERT INTO files VALUES (?,?,?,?)', (relative, info.st_mtime_ns, info.st_size, digest))
                reindexed += 1
                # Bounded insert batches, but preserve the existing all-or-nothing sync transaction.
                next_id = db.execute('SELECT coalesce(max(id),0)+1 FROM chunks').fetchone()[0]
                chunks = iter(_chunks(relative, text))
                while batch := list(islice(chunks, _INDEX_BATCH_CHUNKS)):
                    chunk_count += len(batch)
                    if chunk_count > MAX_CHUNKS:
                        raise WikiError('Wiki chunk-count limit exceeded; reduce the vault scope')
                    indexed = [(next_id+i, first, last, crumb, body)
                               for i, (first, last, crumb, body) in enumerate(batch)]
                    db.executemany('INSERT INTO chunks VALUES (?,?,?,?,?,?)',
                        ((rowid, sha256(f'{relative}\0{first}\0{last}\0{digest}'.encode()).hexdigest(),
                          relative, crumb, first, last) for rowid, first, last, crumb, _ in indexed))
                    db.executemany('INSERT INTO full_fts(rowid,heading,body) VALUES (?,?,?)',
                        ((rowid, crumb, body) for rowid, _, _, crumb, body in indexed))
                    db.executemany('INSERT INTO short_fts(rowid,heading,body) VALUES (?,?,?)',
                        ((rowid, ' '.join(_short_text(crumb)), ' '.join(_short_text(body)))
                         for rowid, _, _, crumb, body in indexed))
                    next_id += len(batch)
            files = db.execute('SELECT count(*) FROM files').fetchone()[0]
        # External work never holds the lexical transaction or a SQLite write lock.
        # A failed provider leaves searchable lexical data and resumable vector batches.
        if self._embedder is not None:
            self._sync_vectors()
        return SyncStats(files, chunk_count, reindexed, len(removed), (monotonic() - started) * 1000, skipped[0])

    def _embed(self, texts):
        from collections.abc import Sequence
        from .wiki_embeddings import EmbeddingError, normalized_blob

        try:
            values = self._embedder.embed(texts)
            if (not isinstance(values, Sequence) or isinstance(values, (str, bytes))
                    or len(values) != len(texts)):
                raise EmbeddingError('Wiki embedding response count does not match the input')
            return [normalized_blob(value) for value in values]
        except EmbeddingError as exc:
            raise WikiError(str(exc)) from None

    def vector_count(self):
        """Number of indexed chunks for the configured embedding model, or zero."""
        if self._embedder is None:
            return 0
        with closing(self._connect()) as db:
            if not _has_vector_schema(db):
                return 0
            return db.execute('SELECT count(*) FROM wiki_chunk_vectors WHERE model=?', (self._model,)).fetchone()[0]

    def _sync_vectors(self):
        from .wiki_embeddings import EMBEDDING_BATCH_SIZE

        with closing(self._connect()) as db:
            after = 0
            while True:
                rows = db.execute(
                    'SELECT c.id, c.chunk_id, c.heading_path, full_fts.body FROM chunks c '
                    'JOIN full_fts ON full_fts.rowid=c.id WHERE c.id>? AND NOT EXISTS ('
                    'SELECT 1 FROM wiki_chunk_vectors v WHERE v.chunk_id=c.chunk_id AND v.model=?) '
                    'ORDER BY c.id LIMIT ?', (after, self._model, EMBEDDING_BATCH_SIZE)).fetchall()
                if not rows:
                    return
                after = rows[-1]['id']
                vectors = self._embed(tuple(f'{row["heading_path"]}\n\n{row["body"]}'[:MAX_READ_CHARS] for row in rows))
                dims = len(vectors[0]) // 4
                if any(len(vector) != dims * 4 for vector in vectors):
                    raise WikiError('Wiki embedding dimensions vary within a batch')
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    old_dims = db.execute('SELECT dimensions FROM wiki_chunk_vectors WHERE model=? LIMIT 1',
                                          (self._model,)).fetchone()
                    if old_dims and old_dims[0] != dims:
                        raise WikiError('Wiki embedding dimensions do not match the stored model')
                    # A concurrent lexical sync may have replaced the source while the
                    # embedder was running. Bind the content-derived ID, never the rowid.
                    db.executemany('INSERT INTO wiki_chunk_vectors(chunk_id, model, dimensions, embedding) '
                                   'SELECT ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM chunks WHERE chunk_id=?) '
                                   'ON CONFLICT(chunk_id, model) DO NOTHING',
                                   ((row['chunk_id'], self._model, dims, vector, row['chunk_id'])
                                    for row, vector in zip(rows, vectors, strict=True)))

    @contextmanager
    def _search_connection(self, seconds=None):
        deadline = monotonic() + (_SEARCH_SECONDS if seconds is None else seconds)

        def check():
            if monotonic() >= deadline:
                raise WikiError('Wiki search timed out; narrow the query')

        with closing(self._connect()) as db:
            db.execute('PRAGMA busy_timeout=250')
            db.set_progress_handler(lambda: int(monotonic() >= deadline), 1000)
            try:
                with db:
                    db.execute('BEGIN')
                    yield db, check
                    check()
            except sqlite3.OperationalError as exc:
                if getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_INTERRUPT or monotonic() >= deadline:
                    raise WikiError('Wiki search timed out; narrow the query') from None
                raise
            finally:
                db.set_progress_handler(None, 0)

    def search(self, query, limit=5, *, hybrid=True):
        if (not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS
                or any(ord(c) < 32 and not c.isspace() or c == '\0' for c in query)
                or type(limit) is not int or not 1 <= limit <= MAX_RESULTS):
            raise WikiError('Invalid Wiki query or result limit')
        if hybrid and self._embedder is not None:
            return self._hybrid_search(query, limit)
        return self._lexical_search(query, limit)

    def _lexical_search(self, query, limit):
        terms = _query_terms(query)
        if len(terms) > _MAX_QUERY_TERMS:
            raise WikiError(f'Use at most {_MAX_QUERY_TERMS} Wiki search terms')
        if not terms:
            return []
        with self._search_connection() as (db, check):
            result, current, sections = [], {}, set()

            def collect(ranked, highlights, *, distinct_sections):
                for rowid, score in ranked:
                    check()
                    row = db.execute('SELECT c.*, f.mtime_ns, f.size, full_fts.body FROM chunks c '
                                     'JOIN files f USING(file_path) JOIN full_fts ON full_fts.rowid=c.id WHERE c.id=?',
                                     (rowid,)).fetchone()
                    relative = row['file_path']
                    section = relative, row['heading_path']
                    if distinct_sections and section in sections:
                        continue
                    if relative not in current:
                        try:
                            _, info = self._file(relative)
                            current[relative] = (info.st_mtime_ns, info.st_size) == (row['mtime_ns'], row['size'])
                        except (OSError, WikiError):
                            current[relative] = False
                    if not current[relative]:
                        continue
                    sections.add(section)
                    result.append(Chunk(row['chunk_id'], relative, row['heading_path'],
                                        (row['start_line'], row['end_line']), score,
                                        _snippet(row['heading_path'], row['body'], highlights)))
                    if len(result) == limit:
                        break

            # Single-term lookups still expose multiple matching slices of a section.
            collect(_postings(db, terms), terms, distinct_sections=len(terms) > 1)
            expandable = len(terms) > 1 or any(len(term) > 2 and _HAN_RUN.fullmatch(term) for term in terms)
            if len(result) < limit and expandable:
                relaxed, highlights = _relaxed_scores(db, terms, have_exact=bool(result), check=check)
                if relaxed:
                    ranked = sorted(relaxed, key=lambda item: (-item[1], item[0]))
                    if result:
                        # Preserve the public order: exact results precede all partial evidence.
                        scale = 0.5 * result[-1].score / ranked[0][1]
                        ranked = ((rowid, score * scale) for rowid, score in ranked)
                    collect(ranked, highlights, distinct_sections=True)
        return result

    def _hybrid_search(self, query, limit):
        with closing(self._connect()) as db:
            available = _has_vector_schema(db) and db.execute(
                'SELECT 1 FROM wiki_chunk_vectors WHERE model=? LIMIT 1', (self._model,)).fetchone()
        if not available:
            with self._vector_cache_lock:
                self._vector_cache = None
            # Keep the exact Opt v1 scoring and output, not a one-sided RRF score.
            return self._lexical_search(query, limit)
        lexical = self._lexical_search(query, _HYBRID_FANOUT)
        vector, = self._embed((query,))
        ranked = self._vector_search(vector, query)
        if not ranked:
            return lexical[:limit]
        return _rrf(lexical, ranked, limit)

    def _cached_vector_matrix(self, db, check):
        from .wiki_embeddings import VectorMatrix

        def load():
            cursor = db.execute('SELECT c.id, v.embedding FROM wiki_chunk_vectors v '
                                'JOIN chunks c USING(chunk_id) WHERE v.model=?', (self._model,))

            def rows():
                while batch := cursor.fetchmany(_VECTOR_SCAN_BATCH):
                    check()
                    yield from batch

            return VectorMatrix(rows(), use_numpy=self._use_numpy)

        # The version, matrix and resulting row lookups all use one SQLite read
        # snapshot. Triggers change the version in the same transaction as writes.
        if not _vector_table_exists(db, 'wiki_vector_versions'):
            # Step 1 databases remain searchable before their first sync migration.
            return load() if _has_vector_schema(db) else None
        state = db.execute('SELECT version FROM wiki_vector_versions WHERE model=?', (self._model,)).fetchone()
        if state is None:
            return None
        key = (self._model, state['version'])
        with self._vector_cache_lock:
            if self._vector_cache is None or self._vector_cache[0] != key:
                self._vector_cache = None
                self._vector_cache = key, load()
            return self._vector_cache[1]

    def _vector_search(self, vector, query):
        from .wiki_embeddings import EmbeddingError
        from math import isfinite

        with self._search_connection(_VECTOR_SEARCH_SECONDS) as (db, check):
            scores = []
            try:
                matrix = self._cached_vector_matrix(db, check)
                if matrix is None:
                    return []
                for i, (rowid, score) in enumerate(matrix.scores(vector)):
                    if i % _VECTOR_SCAN_BATCH == 0:
                        check()
                    if not isfinite(score):
                        raise EmbeddingError('Wiki embedding score is not finite')
                    # Stable float32 ties across the optional acceleration paths.
                    scores.append((-round(score, 6), rowid))
            except EmbeddingError as exc:
                raise WikiError(str(exc)) from None
            found, current = [], {}
            terms = _query_terms(query) or (query,)
            heapify(scores)
            while scores:
                score, rowid = heappop(scores)
                check()
                row = db.execute('SELECT c.*, f.mtime_ns, f.size FROM chunks c '
                                 'JOIN files f USING(file_path) WHERE c.id=?', (rowid,)).fetchone()
                relative = row['file_path']
                if relative not in current:
                    try:
                        _, info = self._file(relative)
                        current[relative] = (info.st_mtime_ns, info.st_size) == (row['mtime_ns'], row['size'])
                    except (OSError, WikiError):
                        current[relative] = False
                if not current[relative]:
                    continue
                body = db.execute('SELECT body FROM full_fts WHERE rowid=?', (rowid,)).fetchone()[0]
                found.append(Chunk(row['chunk_id'], relative, row['heading_path'], (row['start_line'], row['end_line']),
                                   -score, _snippet(row['heading_path'], body, terms)))
                if len(found) == _HYBRID_FANOUT:
                    break
            return found

    def note_reference(self, file_path):
        try:
            path, _ = self._file(file_path)
        except OSError:
            raise WikiError('Markdown note is unavailable') from None
        return path.relative_to(self.root).as_posix()

    def read(self, file_path, start_line, end_line):
        if (type(start_line) is not int or type(end_line) is not int or start_line < 1 or end_line < start_line
                or end_line - start_line + 1 > MAX_READ_LINES):
            raise WikiError(f'Use a 1-based inclusive range of at most {MAX_READ_LINES} lines')
        try:
            _, text, _ = self._load(file_path)
        except OSError:
            raise WikiError('Markdown note is unavailable') from None
        if text is None:
            raise WikiError('Markdown note must be UTF-8 text')
        lines = _lines(text)
        if end_line > len(lines):
            raise WikiError(f'Line range exceeds the current note ({len(lines)} lines)')
        content = '\n'.join(lines[start_line - 1:end_line])
        if len(content) > MAX_READ_CHARS:
            raise WikiError(f'Request fewer lines (or split an oversized line); read output exceeds {MAX_READ_CHARS} characters')
        return {'file_path': '/'.join(_segments(file_path)), 'line_range': [start_line, end_line], 'content': content}

"""Optional Wiki embedding boundary; no client or NumPy loaded by lexical search."""
from collections.abc import Sequence
from io import BytesIO
import json
from math import hypot, isfinite
from struct import iter_unpack, pack, unpack
from time import sleep
from typing import Protocol
from urllib.parse import urlsplit

MAX_EMBEDDING_DIMENSIONS = 4096
EMBEDDING_BATCH_SIZE = 64
_MAX_RESPONSE_BYTES = 16 * 1024 * 1024


class EmbeddingError(ValueError):
    """A diagnostic that never includes request or response contents."""


class EmbeddingProvider(Protocol):
    """Synchronous batch boundary; one numeric vector per input, in input order."""

    @property
    def model(self) -> str: ...

    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


def normalized_blob(values):
    if (not isinstance(values, Sequence) or isinstance(values, (str, bytes, bytearray))
            or not 1 <= len(values) <= MAX_EMBEDDING_DIMENSIONS):
        raise EmbeddingError('Invalid Wiki embedding dimensions')
    try:
        if any(type(v) not in (float, int) or not isfinite(v) for v in values):
            raise EmbeddingError('Wiki embedding contains non-finite or non-numeric values')
        scale = max(map(abs, values))
        if not scale:
            raise EmbeddingError('Wiki embedding has zero norm')
        scaled = [v / scale for v in values]
        norm = hypot(*scaled)
        return pack(f'<{len(scaled)}f', *(v / norm for v in scaled))
    except OverflowError:
        raise EmbeddingError('Wiki embedding values out of range') from None


class VectorMatrix:
    """Read-only packed float32 matrix and matching row IDs from one DB snapshot."""

    def __init__(self, rows, *, use_numpy):
        ids, width = [], 0
        data = BytesIO()
        for rowid, blob in rows:
            if not ids:
                width = len(blob)
            if not 4 <= width <= MAX_EMBEDDING_DIMENSIONS * 4 or width % 4 or len(blob) != width:
                raise EmbeddingError('Wiki embedding dimensions do not match the stored model')
            ids.append(rowid)
            data.write(blob)
        self.rowids, self._width = tuple(ids), width
        self._matrix = data.getvalue()
        self._numpy = None
        if ids and use_numpy:
            try:
                import numpy
            except ImportError:
                pass
            else:
                self._numpy = numpy
                self._matrix = numpy.frombuffer(self._matrix, dtype='<f4').reshape(len(ids), -1)

    def scores(self, query):
        if not self.rowids:
            return iter(())
        if self._width != len(query):
            raise EmbeddingError('Wiki embedding dimensions do not match the stored model')
        if self._numpy is not None:
            target = self._numpy.frombuffer(query, dtype='<f4')
            scores = self._numpy.einsum('ij,j->i', self._matrix, target)
            return zip(self.rowids, map(float, scores), strict=True)
        fmt = f'<{self._width // 4}f'
        target = unpack(fmt, query)
        return ((rowid, sum(map(float.__mul__, row, target)))
                for rowid, row in zip(self.rowids, iter_unpack(fmt, self._matrix), strict=True))


class OpenAICompatibleEmbedder:
    """Explicitly configured /v1/embeddings client, with a bounded HTTP attempt budget."""

    def __init__(self, base_url, model, api_key=None, *, batch_size=EMBEDDING_BATCH_SIZE,
                 timeout=15.0, retries=2, max_requests=None, transport=None):
        if not isinstance(base_url, str):
            raise EmbeddingError('Invalid Wiki embedding base URL')
        try:
            url = urlsplit(base_url.rstrip('/'))
            host, _ = url.hostname, url.port
        except ValueError:
            raise EmbeddingError('Invalid Wiki embedding base URL') from None
        if (not host or url.username is not None or url.password is not None or url.query or url.fragment
                or not (url.scheme == 'https' or (url.scheme == 'http' and host in {'localhost', '127.0.0.1', '::1'}))):
            raise EmbeddingError('Wiki embedding endpoint requires HTTPS or loopback HTTP')
        if not valid_model(model):
            raise EmbeddingError('Invalid Wiki embedding model')
        if (type(batch_size) is not int or not 1 <= batch_size <= EMBEDDING_BATCH_SIZE
                or type(retries) is not int or not 0 <= retries <= 5
                or type(timeout) not in (int, float) or not 0 < timeout <= 120
                or (max_requests is not None and (type(max_requests) is not int or max_requests < 1))):
            raise EmbeddingError('Invalid Wiki embedding batch, retry, timeout or request limit')
        if api_key is not None and (not isinstance(api_key, str) or not api_key.isascii()
                                    or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in api_key)):
            raise EmbeddingError('Invalid Wiki embedding API key')
        import httpx

        path = url.path.rstrip('/')
        if not path.endswith('/v1'):
            path += '/v1'
        self._endpoint = url._replace(path=path + '/embeddings').geturl()
        self._model, self._batch_size, self._retries = model, batch_size, retries
        self._max_requests, self._attempts = max_requests, 0
        self._http = httpx.Client(transport=transport, timeout=timeout, trust_env=False,
                                  follow_redirects=False, headers={'Authorization': f'Bearer {api_key}'} if api_key else {})

    @property
    def model(self):
        return self._model

    @property
    def attempts(self):
        return self._attempts

    def close(self):
        self._http.close()

    def embed(self, texts):
        if isinstance(texts, (str, bytes)) or not all(isinstance(text, str) and text.strip() for text in texts):
            raise EmbeddingError('Wiki embedding inputs must be nonempty texts')
        results = []
        for start in range(0, len(texts), self._batch_size):
            results.extend(self._batch(list(texts[start:start + self._batch_size])))
        return results

    def _batch(self, texts):
        import httpx

        for retry in range(self._retries + 1):
            if self._max_requests is not None and self._attempts >= self._max_requests:
                raise EmbeddingError('Wiki embedding HTTP request budget exhausted')
            self._attempts += 1
            try:
                with self._http.stream('POST', self._endpoint,
                                       json={'model': self.model, 'input': texts, 'encoding_format': 'float'}) as res:
                    status = res.status_code
                    if status == 200:
                        payload = bytearray()
                        for chunk in res.iter_bytes():
                            if len(payload) + len(chunk) > _MAX_RESPONSE_BYTES:
                                raise EmbeddingError('Wiki embedding response exceeds its byte limit')
                            payload.extend(chunk)
                        return _ordered_response(payload, len(texts))
                    if status not in (408, 429) and not 500 <= status <= 599:
                        raise EmbeddingError(f'Wiki embedding endpoint returned HTTP {status}')
                    failure = f'HTTP {status}'
            except httpx.RequestError as exc:
                failure = 'timeout' if isinstance(exc, httpx.TimeoutException) else 'transport error'
            except httpx.HTTPError:
                raise EmbeddingError('Invalid Wiki embedding HTTP response') from None
            if retry == self._retries:
                raise EmbeddingError(f'Wiki embedding request failed: {failure}')
            sleep(min(0.25 * 2 ** retry, 2.0))


def valid_model(model):
    return (isinstance(model, str) and 0 < len(model) <= 256 and bool(model.strip())
            and not any(ord(c) < 32 or ord(c) == 127 for c in model))


def _ordered_response(raw, expected):
    try:
        payload = json.loads(raw)
    except (UnicodeError, ValueError, RecursionError):
        raise EmbeddingError('Wiki embedding response is not valid JSON') from None
    rows = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) != expected:
        raise EmbeddingError('Wiki embedding response count does not match the input')
    result = [None] * expected
    for row in rows:
        at = row.get('index') if isinstance(row, dict) else None
        if type(at) is not int or not 0 <= at < expected or result[at] is not None:
            raise EmbeddingError('Wiki embedding response has invalid or duplicate indices')
        vector = row.get('embedding')
        if not isinstance(vector, list) or not vector:
            raise EmbeddingError('Wiki embedding response contains an invalid vector')
        result[at] = vector
    return result

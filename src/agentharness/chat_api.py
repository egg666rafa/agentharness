"""Loopback-only, read-only-tool HTTP transport for the terminal chat engine."""
import asyncio
from contextlib import aclosing, asynccontextmanager
import json
import os
from pathlib import Path
import secrets

from .config import load_wiki_dir
from .events import ApprovalGate
from .terminal_ledger import terminal_ledger
from .chat_cli import sync_wiki

MAX_BODY_BYTES = 64_000
_BODY_SECONDS = 10


def create_app(storage, *, token, profile='daily', port=8781, wiki_dir=None, client_factory=None):
    """The operator fixes all capabilities; request bodies cannot grant any.

    client_factory is an in-process test seam, not an HTTP option.
    """
    # Lazy imports: this module is not needed by run or the terminal CLI.
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, StreamingResponse
    from starlette.requests import ClientDisconnect
    from anyio import CancelScope, create_task_group
    from .pai_chat import PROFILES

    if not isinstance(token, str) or len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError('Set a local chat API access token of at least 32 ASCII characters')
    if profile not in PROFILES:
        raise ValueError('Unsupported chat API profile')
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Port must be 1024–65535')
    hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}

    @asynccontextmanager
    async def lifespan(app):
        async with terminal_ledger(Path(storage), None, read_only=True) as ledger:
            sync_wiki(ledger, wiki_dir)
            app.state.ledger = ledger
            app.state.turn_lock = asyncio.Lock()
            try:
                yield
            finally:
                app.state.ledger = None

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ledger = None

    def failure(status, code):
        return JSONResponse({'error': code}, status_code=status,
                            headers={'Cache-Control': 'no-store'})

    def local_request(request):
        host = request.headers.get('host', '')
        origin = request.headers.get('origin')
        return (host in hosts and request.headers.get('sec-fetch-site') != 'cross-site'
                and (origin is None or origin == f'http://{host}'))

    def authorized(request):
        supplied = request.headers.get('authorization', '')
        return supplied.isascii() and secrets.compare_digest(supplied, 'Bearer ' + token)

    class TurnResponse(StreamingResponse):
        """Own the generator and lock even if disconnected before the first frame.

        Always listen for disconnect, including while waiting for the next SDK
        event. The ASGI send-only disconnect path alone cannot detect that case.
        """
        def __init__(self, content, lock):
            super().__init__(content, media_type='text/event-stream', headers={
                'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no',
                'X-Content-Type-Options': 'nosniff',
            })
            self.lock = lock

        async def __call__(self, scope, receive, send):
            try:
                async with create_task_group() as group:
                    async def produce():
                        try:
                            await self.stream_response(send)
                        except OSError:
                            # The transport disappeared; never replay the turn.
                            pass
                        finally:
                            group.cancel_scope.cancel()

                    group.start_soon(produce)
                    await self.listen_for_disconnect(receive)
                    group.cancel_scope.cancel()
            finally:
                with CancelScope(shield=True):
                    try:
                        await self.body_iterator.aclose()
                    finally:
                        self.lock.release()

    def frame(event):
        kind = event['type']
        return f'event: {kind}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n'

    @app.get('/health')
    async def health(request: Request):
        if not local_request(request):
            return failure(403, 'loopback_only')
        ledger = app.state.ledger
        if ledger is None:
            return failure(503, 'not_ready')
        return JSONResponse({'status': 'ready', 'wiki_available': ledger.wiki is not None,
                             'execution_enabled': False}, headers={'Cache-Control': 'no-store'})

    @app.post('/api/chat/stream')
    async def chat_stream(request: Request):
        if not local_request(request):
            return failure(403, 'loopback_only')
        if not authorized(request):
            return failure(401, 'unauthorized')
        ledger = app.state.ledger
        if ledger is None:
            return failure(503, 'not_ready')
        if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
            return failure(415, 'expected_json')
        try:
            size = int(request.headers.get('content-length', '-1'))
        except ValueError:
            return failure(400, 'invalid_length')
        if not 0 <= size <= MAX_BODY_BYTES:
            return failure(413, 'request_too_large')
        raw = bytearray()
        try:
            async with asyncio.timeout(_BODY_SECONDS):
                async for part in request.stream():
                    if len(raw) + len(part) > MAX_BODY_BYTES:
                        return failure(413, 'request_too_large')
                    raw.extend(part)
        except TimeoutError:
            return failure(408, 'request_body_timeout')
        except ClientDisconnect:
            return failure(400, 'request_disconnected')
        if len(raw) != size:
            return failure(400, 'invalid_length')
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeError, RecursionError):
            return failure(400, 'invalid_json')
        if (not isinstance(data, dict) or set(data) - {'message', 'session_id'}
                or not isinstance(data.get('message'), str) or not 1 <= len(data['message'].strip()) <= 4000
                or len(data['message']) > 4000
                or (data.get('session_id') is not None and
                    (not isinstance(data['session_id'], str) or len(data['session_id']) != 32))):
            return failure(422, 'invalid_chat_request')
        # Reject invalid Unicode before the ledger stores it.
        try:
            data['message'].encode('utf-8')
        except UnicodeError:
            return failure(422, 'invalid_chat_request')
        lock = app.state.turn_lock
        if lock.locked():
            return failure(409, 'turn_in_progress')
        await lock.acquire()
        try:
            session = ledger.select(data.get('session_id'), profile, None)
        except (ValueError, KeyError):
            lock.release()
            return failure(404, 'session_unavailable')
        except BaseException:
            lock.release()
            raise

        async def events():
            approvals = ApprovalGate()
            transport = {} if client_factory is None else {'client_factory': client_factory}
            try:
                yield frame({'type': 'session', 'session_id': session['id']})
                async with aclosing(ledger.stream(session, data['message'], approvals, **transport)) as source:
                    async for event in source:
                        if event['type'] == 'approval_requested':
                            # Defense in depth: the backend is absent; never approve.
                            approvals.answer(event['request_id'], False)
                            continue
                        yield frame(event)
            except ValueError:
                yield frame({'type': 'error', 'code': 'turn_rejected'})
            except Exception:
                # Do not expose credentials, stack traces, or host locations.
                yield frame({'type': 'error', 'code': 'turn_failed'})

        return TurnResponse(events(), lock)

    return app


def serve(storage, *, profile='daily', port=8781):
    try:
        import uvicorn
        import fastapi  # noqa: F401
        import pydantic_ai  # noqa: F401
    except ModuleNotFoundError:
        raise ValueError('chat-api requires the optional chat engine and FastAPI/Uvicorn') from None
    try:
        wiki_dir = load_wiki_dir()
    except ValueError:
        wiki_dir = None
    app = create_app(storage, token=os.environ.get('AGENTHARNESS_CHAT_API_TOKEN'),
                     profile=profile, port=port, wiki_dir=wiki_dir)
    uvicorn.run(app, host='127.0.0.1', port=port, workers=1, access_log=False)
    return 0

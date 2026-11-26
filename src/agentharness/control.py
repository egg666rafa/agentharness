"""Cooperative cancellation for bounded local tools and in-flight model requests.

This is NOT recovery: cancellation files are requests, not restart checkpoints.
"""
import asyncio
import json
from pathlib import Path
from datetime import datetime, timezone
from .tools import check_root, check_no_links


class RunPaused(Exception):
    """Operator-only pause at a durable boundary, not a model tool."""


class RunCancelled(Exception):
    pass


class RunControl:
    def __init__(self):
        self._event = asyncio.Event()
        self._marker = None

    def bind(self, run_dir, resume=False):
        folder = Path(run_dir)/'control'
        folder.mkdir(exist_ok=resume)
        self._marker = folder/'cancel.request'

    def cancel(self):
        self._event.set()

    def requested(self):
        # Exists is sufficient; untrusted request contents are never injected into prompts.
        return self._event.is_set() or (self._marker is not None and self._marker.exists())

    def raise_if_requested(self):
        if self.requested():
            raise RunCancelled('user_cancelled')

    async def _watch(self):
        while not self.requested():
            await asyncio.sleep(0.03)

    async def wait(self, factory, timeout):
        """Create provider work only AFTER pre-cancel check; cancel and await its teardown."""
        self.raise_if_requested()
        operation = asyncio.create_task(factory())
        watcher = asyncio.create_task(self._watch())
        try:
            done, _ = await asyncio.wait({operation, watcher}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
            if watcher in done or self.requested():
                raise RunCancelled('user_cancelled')
            if operation not in done:
                raise asyncio.TimeoutError()
            return await operation
        finally:
            for task in (operation, watcher):
                if not task.done():
                    task.cancel()
            await asyncio.gather(operation, watcher, return_exceptions=True)


def request_cancel(run_dir):
    """CLI local-user control plane. Model tools cannot address this directory."""
    root = check_root(Path(run_dir))
    summary = root/'summary.json'
    if summary.exists():
        return {'accepted': False, 'reason': 'already_finished'}
    check_no_links(root/'config.json')
    if not (root/'config.json').is_file():
        raise ValueError('Run has not initialized; cancel was not accepted')
    control = check_root(root/'control')
    marker = control/'cancel.request'
    check_no_links(marker)
    try:
        with marker.open('x', encoding='utf-8') as stream:
            json.dump({'requested_at': datetime.now(timezone.utc).isoformat()}, stream)
    except FileExistsError:
        pass
    return {'accepted': True, 'reason': 'cancellation_requested_not_yet_acknowledged'}


def instruction_records(run_dir):
    """Bounded host records. Legacy supplements and stable HTTP retries share one queue."""
    from .persistence import read_atomic_json
    folder = Path(run_dir)/'control'
    check_no_links(folder)
    records = []
    for path in sorted(folder.glob('user-*.json')):
        check_no_links(path)
        if len(records) >= 20 or path.stat().st_size > 25000:
            raise ValueError('Invalid bounded supplement queue')
        data = read_atomic_json(path)
        if (not isinstance(data, dict) or data.get('id') != path.stem or
                not isinstance(data.get('text'), str) or not data['text'].strip() or len(data['text']) > 4000):
            raise ValueError('Invalid user supplement')
        records.append(data)
    return records


def queue_instruction(run_dir, text, request_id=None):
    """Explicit local-user control plane; model file tools cannot reach this folder."""
    import time
    import uuid
    from .persistence import atomic_json
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError('Supplement must be 1–4000 characters')
    folder = check_root(Path(run_dir)/'control')
    records = instruction_records(run_dir)
    if request_id is not None:
        import re
        if not isinstance(request_id,str) or not re.fullmatch(r'[\w-]{8,80}',request_id):
            raise ValueError('Invalid supplement request ID')
        for record in records:
            if record.get('request_id') == request_id:
                if record['text'] != text.strip():raise ValueError('Supplement request ID used for different content')
                return record['id']
    if len(records) >= 20:
        raise ValueError('At most 20 supplements per run')
    identifier = f'user-{time.time_ns()}-{uuid.uuid4().hex}'
    path = folder/(identifier+'.json')
    from datetime import datetime, timezone
    atomic_json(path, {'id': identifier, 'text': text.strip(), 'request_id': request_id,
                       'queued_at': datetime.now(timezone.utc).isoformat()})
    return identifier

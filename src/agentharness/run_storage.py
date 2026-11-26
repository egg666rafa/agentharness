"""Durable run-state port and its existing local-files implementation.

The root outlives Runtime instances and disposable command environments. This is
not an event-sourcing engine or a remote/object-store adapter: context archives,
artifacts and control markers still require this local durable namespace.
"""
from contextlib import AbstractContextManager
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Protocol
from .persistence import atomic_json, load_checkpoint, RunLease, JSON_LOCK
from .tools import check_no_links, check_root


class RunStateStore(Protocol):
    root: Path

    def prepare(self, inputs: Path, *, resume: bool, work_root: Path | None = None) -> None: ...
    def lease(self) -> AbstractContextManager: ...
    def load_checkpoint(self) -> dict: ...
    def save_json(self, relative: str, data) -> None: ...
    def load_json(self, relative: str): ...
    def append_event(self, event: dict) -> None: ...
    def recover_event_sequence(self, checkpoint_sequence: int) -> int: ...


class LocalRunStateStore:
    """Preserve the on-disk layout and format; no migration or fallback storage."""
    def __init__(self, root: Path):
        self.root = Path(root).absolute()
        check_no_links(self.root)

    def prepare(self, inputs: Path, *, resume: bool, work_root: Path | None = None):
        inputs = check_root(Path(inputs))
        check_no_links(self.root)
        state = self.root.resolve()
        if state.is_relative_to(inputs) or inputs.is_relative_to(state):
            raise ValueError('Run directory must be disjoint from read-only inputs')
        if work_root is not None:
            work = check_no_links(Path(work_root)).resolve()
            if state.is_relative_to(work) or work.is_relative_to(state):
                raise ValueError('Execution work directory must be disjoint from durable run state')
            if inputs.is_relative_to(work) or work.is_relative_to(inputs):
                raise ValueError('Execution work directory must be disjoint from read-only inputs')
        if resume:
            check_root(self.root)
        else:
            self.root.mkdir(parents=True, exist_ok=False)

    def lease(self):
        return RunLease(self.root)

    def load_checkpoint(self):
        return load_checkpoint(self.root)

    def _record(self, relative: str):
        if (not isinstance(relative, str) or not relative or len(relative) > 240
                or '\\' in relative or ':' in relative or '\x00' in relative):
            raise ValueError('Invalid run-state record path')
        parts = relative.split('/')
        if (PurePosixPath(relative).is_absolute() or any(p in {'', '.', '..'} or
                PureWindowsPath(p).is_reserved() for p in parts)):
            raise ValueError('Invalid run-state record path')
        return self.root.joinpath(*parts)

    def load_json(self, relative: str):
        from .persistence import read_atomic_json
        return read_atomic_json(self._record(relative))

    def save_json(self, relative: str, data):
        path = self._record(relative)
        if path.suffix != '.json':
            raise ValueError('Run-state JSON record requires .json')
        if not path.parent.is_dir():
            check_no_links(path.parent)
            path.parent.mkdir(parents=True, exist_ok=True)
        # atomic_json checks the destination and pending paths itself.
        atomic_json(path, data)

    def append_event(self, event: dict):
        path = check_no_links(self._record('events.jsonl'))
        # RunLease owns the writer lifetime; JSON_LOCK only guards short local IO.
        with JSON_LOCK, path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + '\n')

    def recover_event_sequence(self, checkpoint_sequence: int):
        """Repair only a torn tail; checkpoint remains authoritative, no replay."""
        events = check_no_links(self._record('events.jsonl'))
        with JSON_LOCK:
            raw = events.read_bytes() if events.exists() else b''
            valid = []
            lines = raw.splitlines()
            torn = False
            for i, line in enumerate(lines):
                try:
                    event = json.loads(line)
                except ValueError:
                    if i != len(lines) - 1:
                        raise ValueError('Corrupt non-trailing audit record') from None
                    torn = True
                    break
                if not isinstance(event, dict) or type(event.get('seq')) is not int or event['seq'] < 1:
                    raise ValueError('Invalid audit event sequence')
                valid.append(event)
            sequence = max([checkpoint_sequence, *[e['seq'] for e in valid]])
            if raw and (torn or not raw.endswith(b'\n')):
                events.write_text(''.join(json.dumps(e, ensure_ascii=False)+'\n' for e in valid), encoding='utf-8')
            return sequence

"""Local atomic checkpoints and an OS-released single-writer lease (not a DB service)."""
import json
import os
import threading
from functools import wraps
from pathlib import Path
from .tools import check_no_links, check_root


# Windows cannot replace a file while another in-process reader has it open.
# This is a short IO mutex, not a job lock; RunLease remains the process writer lock.
JSON_LOCK = threading.RLock()


def synchronized(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with JSON_LOCK:
            return function(*args, **kwargs)
    return wrapped


class RecordTooLarge(ValueError):
    pass


@synchronized
def read_atomic_json(path, *, max_bytes=32 * 1024 * 1024):
    path = Path(path)
    check_no_links(path)
    if path.stat().st_size > max_bytes:
        raise RecordTooLarge('Record is too large')
    return json.loads(path.read_text(encoding='utf-8'))


@synchronized
def atomic_json(path, data, *, max_bytes=None):
    path = Path(path)
    temporary = path.with_name(path.name + '.pending')
    check_no_links(path)
    check_no_links(temporary)
    try:
        with temporary.open('w', encoding='utf-8', newline='\n') as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
            stream.flush()
            if max_bytes is not None and os.fstat(stream.fileno()).st_size > max_bytes:
                raise RecordTooLarge('Record is too large')
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def load_checkpoint(run_dir):
    root = check_root(Path(run_dir))
    path = root/'checkpoint.json'
    check_no_links(path)
    if not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError('No bounded S3 checkpoint; old S1/S2 logs are not resumable')
    try:
        data = read_atomic_json(path)
        if not isinstance(data, dict) or type(data.get('format')) is not int or data['format'] != 1:
            raise ValueError()
        return data
    except (ValueError, TypeError, RecursionError):
        raise ValueError('Invalid checkpoint; no recovery action started') from None


class RunLease:
    """OS locking, released even on process death; no stale PID heuristics."""
    def __init__(self, root):
        self.root, self.stream = Path(root), None

    def __enter__(self):
        path = self.root/'run.lock'
        check_no_links(path)
        self.stream = path.open('a+b')
        if path.stat().st_size == 0:
            self.stream.write(b'0')
            self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.stream.close()
            raise ValueError('Run is active in another process; no concurrent resume') from None
        return self

    def __exit__(self, *args):
        if self.stream:
            self.stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream, fcntl.LOCK_UN)
            self.stream.close()

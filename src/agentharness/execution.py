"""Isolated execution for the chat work copy: disposable Linux containers only.

A command container mounts ONLY the session work copy (read-write, cwd) and
sees no other host path, no network and no credentials. There is no host-shell
fallback: when the engine or image is unavailable the tools stay disabled.
Long-running processes keep running across turns until explicitly stopped;
the harness never kills them implicitly on turn cancellation.
"""
import asyncio
import codecs
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from .persistence import atomic_json, read_atomic_json, RecordTooLarge
from .execution_contract import CommandResult
from .sandbox import docker_environment, remove_container
from .tools import ToolFailure, check_no_links, spec, STR

CONTAINER_NAME = re.compile(r'agentharness-work-[0-9a-f]{32}')
MAX_OUTPUT_BYTES = 65536
MAX_PROCESS_OUTPUT_BYTES = 1024 * 1024
MAX_PROCESS_LEDGER_BYTES = 10 * 1024 * 1024
# A start adds one row; later updates only grow bounded lifecycle fields (state,
# cleanup confirmation, duration, output byte count, and exit code) in that row.
PROCESS_RECEIPT_HEADROOM = 128
PROCESS_PENDING_STATES = {'running', 'stopping', 'unknown_after_restart', 'cleanup_failed'}
PAGE = {'type': 'integer', 'minimum': 0, 'maximum': MAX_PROCESS_OUTPUT_BYTES}

EXECUTION_SPECS = [
    spec('run_command', 'Run one /bin/sh command in a disposable isolated Linux container. Only the session work copy is mounted, read-write at /workspace/work (cwd). No network, no other host files, no credentials, read-only root filesystem. Returns the real exit code, bounded combined output and duration.',
         {'command': {'type': 'string', 'minLength': 1, 'maxLength': 8000},
          'timeout_seconds': {'type': 'integer', 'minimum': 1, 'maximum': 120}}, ['command', 'timeout_seconds']),
    spec('start_process', 'Start a long-running isolated command (tests, builds) that keeps running across turns until stop_process or its optional timeout. Poll with process_status / read_process_output. The container has no network and is not reachable from the host.',
         {'command': {'type': 'string', 'minLength': 1, 'maxLength': 8000},
          'timeout_seconds': {'type': 'integer', 'minimum': 1, 'maximum': 3600}}, ['command']),
    spec('process_status', 'Report state, exit code, duration and output size of a started process by its process_id from start_process or list_processes.',
         {'process_id': STR}, ['process_id']),
    spec('read_process_output', 'Read a started process combined output by character offset; returns next_offset when more remains.',
         {'process_id': STR, 'offset': PAGE, 'max_chars': {'type': 'integer', 'minimum': 1, 'maximum': 4000}},
         ['process_id', 'offset', 'max_chars']),
    spec('stop_process', 'Stop a started isolated process and confirm container cleanup. Already captured output stays readable.',
         {'process_id': STR}, ['process_id']),
    spec('list_processes', 'List isolated processes started in this session with their states.', {}, []),
]

PROBE_COMMAND = ("python -c 'import os,pathlib,socket; assert os.getuid()!=0; "
                 "assert not any(\"KEY\" in k or \"TOKEN\" in k for k in os.environ); "
                 "assert not pathlib.Path(\"/var/run/docker.sock\").exists(); "
                 "assert set(os.listdir(\"/sys/class/net\"))=={\"lo\"}; "
                 "p=pathlib.Path(\"/workspace/work/.probe-boundary\"); p.write_text(\"isolated\"); "
                 "assert p.read_text()==\"isolated\"; p.unlink(); "
                 "raise SystemExit(0 if pathlib.Path(\"/probe-host-marker\").exists()==False else 1)'")


class DockerWorkBackend:
    """Engine-validated work-copy container runner. No host fallback, ever."""

    def __init__(self, image='python:3.12-slim'):
        if not isinstance(image, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/@:-]{0,240}', image):
            raise ValueError('Invalid execution image name')
        self.image = image
        self.docker = shutil.which('docker')
        self.image_id = None
        self.ready = False
        self.last_cleanup_confirmed = None
        self.blocked_reason = 'not prepared'

    def fork(self):
        """Reuse validated immutable image, isolate each turn's cleanup receipt.

        Parent revocation remains authoritative. No new probe or host fallback.
        """
        import copy
        result=copy.copy(self)
        result.last_cleanup_confirmed=None
        result._parent=self
        return result

    def public(self):
        return {'backend': 'docker-work', 'image': self.image, 'image_id': self.image_id, 'validated': self.ready,
                'host_mounts': 'session work copy only (read-write)', 'network': 'none',
                'memory_mb': 512, 'cpus': 1, 'pids_limit': 128, 'max_command_seconds': 120,
                'blocked_reason': None if self.ready else self.blocked_reason}

    def _metadata(self, args):
        try:
            result = subprocess.run([self.docker, *args], capture_output=True, timeout=8,
                                    env=docker_environment(), shell=False)
            if result.returncode != 0:
                from .isolation import docker_failure_message
                raise ToolFailure('isolation_unavailable', docker_failure_message(result.stderr))
            return result.stdout.decode('utf-8').strip()
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            raise ToolFailure('isolation_unavailable', 'Docker metadata probe failed; no host fallback') from None

    def _preflight(self):
        if not self.docker:
            raise ToolFailure('isolation_unavailable', 'Docker client missing; no host fallback')
        endpoint = self._metadata(['context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'])
        if not (endpoint.startswith('npipe:////./pipe/') or endpoint.startswith('unix:///')):
            raise ToolFailure('isolation_unavailable', 'Only a local Docker context is supported')
        if self._metadata(['info', '--format', '{{.OSType}}']) != 'linux':
            raise ToolFailure('isolation_unavailable', 'A reachable Linux Docker engine is required')
        image_id = self._metadata(['image', 'inspect', self.image, '--format', '{{.Id}}'])
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id):
            raise ToolFailure('isolation_unavailable', 'A local image with a valid immutable ID is required')
        self.image_id = image_id

    async def prepare(self, work_hint: Path):
        """Validate engine, image and the container boundary once. work_hint is a host
        directory the operator owns (used only for the probe mount)."""
        self.ready = False
        self.last_cleanup_confirmed = None
        try:
            await asyncio.to_thread(self._preflight)
            probe_dir = Path(work_hint)
            check_no_links(probe_dir)
            probe_dir.mkdir(parents=True, exist_ok=True)
            result = await self._run(PROBE_COMMAND, probe_dir, 30, _probe=True)
            if not self.last_cleanup_confirmed or result.get('exit_code') != 0:
                raise ToolFailure('isolation_unavailable', 'Container boundary probe failed; commands remain disabled')
        except ToolFailure as exc:
            self.blocked_reason = exc.message
            raise
        self.ready = True
        self.blocked_reason = None
        return self.public()

    def argv(self, name, work_root: Path, command, *, _probe=False):
        # Only the fixed boundary probe may bypass ready; never an arbitrary command.
        if not self.image_id or (not self.ready and not (_probe and command == PROBE_COMMAND)):
            raise ToolFailure('isolation_unavailable', 'Execution backend not validated; no command started')
        check_no_links(Path(work_root))
        return [self.docker, 'run', '--rm', '--name', name, '--pull=never', '--network=none',
                '--read-only', '--user=65532:65532', '--cap-drop=ALL',
                '--security-opt=no-new-privileges', '--memory=512m', '--memory-swap=512m',
                '--cpus=1', '--pids-limit=128', '--ulimit', 'nofile=256:256',
                '--ulimit', 'fsize=67108864:67108864',
                '--tmpfs', '/tmp:rw,nosuid,nodev,noexec,size=64m,uid=65532,gid=65532,mode=0700',
                '--volume', f'{work_root}:/workspace/work:rw',
                '--workdir=/workspace/work', '--log-driver=none',
                # Do not inherit image-baked environment (e.g. Python's public
                # GPG_KEY) or host credentials. Match the text-copy backend's
                # explicit minimal command environment without weakening probes.
                '--entrypoint=/usr/bin/env', self.image_id, '-i',
                'PATH=/usr/local/bin:/usr/bin:/bin', 'HOME=/tmp', 'TMPDIR=/tmp',
                'PYTHONDONTWRITEBYTECODE=1', 'PYTHONIOENCODING=utf-8',
                '/bin/sh', '-c', command]

    def _remove(self, name):
        return remove_container(self.docker, name)

    async def _spawn(self, name, work_root, command, *, _probe=False):
        creation = asyncio.create_task(asyncio.create_subprocess_exec(
            *self.argv(name, work_root, command, _probe=_probe), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=docker_environment()))
        try:
            return await asyncio.shield(creation)
        except BaseException:
            process = await creation
            if process.returncode is None:
                process.kill()
            await process.communicate()
            raise

    async def _drain(self, stream, cap):
        chunks, size, truncated = [], 0, False
        while chunk := await stream.read(8192):
            previous = size
            size += len(chunk)
            if previous < cap:
                chunks.append(chunk[:cap - previous])
            truncated = size > cap
        return b''.join(chunks), truncated, size

    async def _run(self, command, work_root, timeout, *, _probe=False, name=None):
        self.last_cleanup_confirmed = None
        name = name or 'agentharness-work-' + uuid.uuid4().hex
        process = None
        started = time.monotonic()
        try:
            async with asyncio.timeout(timeout):
                process = await self._spawn(name, work_root, command, _probe=True) if _probe else await self._spawn(name, work_root, command)
                output, truncated, size = await self._drain(process.stdout, MAX_OUTPUT_BYTES)
                await process.wait()
            return {'exit_code': process.returncode if process.returncode is not None else -1,
                    'output': output.decode('utf-8', 'replace'), 'truncated': truncated,
                    'output_bytes': size, 'seconds': round(time.monotonic() - started, 3)}
        except asyncio.TimeoutError:
            raise ToolFailure('tool_timeout', 'Isolated command timed out; output discarded, no host fallback') from None
        finally:
            if process is not None and process.returncode is None:
                process.kill()
                await process.communicate()
            self.last_cleanup_confirmed = await asyncio.to_thread(self._remove, name)
            if not self.last_cleanup_confirmed:
                self.ready = False  # Never start another command with uncertain container cleanup.
                if hasattr(self,'_parent'):self._parent.ready=False

    async def run_named(self, command, work_root, timeout, name):
        """Journal-owned identity is persisted before Docker sees this name."""
        if not isinstance(name,str) or not re.fullmatch(r'agentharness-work-[0-9a-f]{32}',name):
            raise ValueError('Invalid owned container name')
        if getattr(self,'_parent',self).ready is not True:
            raise ToolFailure('isolation_unavailable','Validated backend was revoked; no command started')
        result = await self._run(command,work_root,timeout,name=name)
        if self.last_cleanup_confirmed is not True:
            raise ToolFailure('sandbox_cleanup_failed','Container termination not confirmed; commands disabled')
        return {**result,'container_cleanup_confirmed':True}

    async def run(self, command: str, work_root: Path, timeout: float) -> CommandResult:
        if getattr(self,'_parent',self).ready is not True:raise ToolFailure('isolation_unavailable','Validated backend was revoked; no command started')
        result = await self._run(command, work_root, timeout)
        if not self.last_cleanup_confirmed:
            raise ToolFailure('sandbox_cleanup_failed', 'Container termination not confirmed; commands disabled')
        result['container_cleanup_confirmed'] = True
        return result


class ProcessRegistry:
    """Session-owned subprocess lifecycles; only the bound isolation backend can spawn."""

    def __init__(self, storage: Path):
        self.ledger = Path(storage) / 'processes.json'
        check_no_links(self.ledger)
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.items, self.tasks, self.handles = {}, {}, {}
        self.backend = None
        if self.ledger.exists():
            try:
                records = read_atomic_json(self.ledger, max_bytes=MAX_PROCESS_LEDGER_BYTES)
                if not isinstance(records, list):
                    raise ValueError()
                for item in records:
                    if (not isinstance(item, dict) or not re.fullmatch(r'proc-[0-9a-f]{16}', item.get('process_id', ''))
                            or not isinstance(item.get('session_id'), str)
                            or not re.fullmatch(r'agentharness-work-[0-9a-f]{32}', item.get('container', ''))):
                        raise ValueError()
                    if item.get('state') in {'running', 'stopping'}:
                        item['state'] = 'unknown_after_restart'
                        item['container_cleanup_confirmed'] = None
                    self.items[item['process_id']] = item
            except RecordTooLarge:
                raise ToolFailure('file_error', 'Process ledger exceeds its size limit; inspect it before continuing') from None
            except (OSError, ValueError, TypeError, KeyError):
                raise ToolFailure('file_error', 'Process ledger is damaged; inspect it before continuing') from None

    def bind(self, backend):
        self.backend = backend

    def _save(self, *, admitting_process=False):
        limit = MAX_PROCESS_LEDGER_BYTES
        if admitting_process:
            limit -= PROCESS_RECEIPT_HEADROOM * sum(item.get('state') in PROCESS_PENDING_STATES
                                                   for item in self.items.values())
        try:
            atomic_json(self.ledger, list(self.items.values()), max_bytes=limit)
        except RecordTooLarge:
            if admitting_process:
                raise ToolFailure('output_limit', 'Process ledger size limit reached; no process started and history was preserved') from None
            raise ToolFailure('file_error', 'Process ledger size limit reached; prior record preserved') from None
        except OSError:
            raise ToolFailure('file_error', 'Process ledger could not be persisted; no automatic retry') from None

    def _find(self, session_id, process_id):
        item = self.items.get(process_id) if isinstance(process_id, str) else None
        if not item or item.get('session_id') != session_id:
            raise ToolFailure('not_found', 'No such process in this session; use list_processes')
        return item

    def start(self, session_id, command, work_root, timeout_seconds=None, *, ownership=None):
        if not self.backend or not self.backend.ready:
            raise ToolFailure('isolation_unavailable', 'No validated execution backend; process not started')
        if any(i.get('session_id') == session_id and i.get('state') in {'unknown_after_restart', 'cleanup_failed'} for i in self.items.values()):
            raise ToolFailure('sandbox_cleanup_failed', 'Resolve previous uncertain processes before starting another')
        if len([i for i in self.items.values() if i.get('session_id') == session_id and i.get('state') == 'running']) >= 4:
            raise ToolFailure('output_limit', 'At most 4 running processes per session; stop one first')
        process_id = 'proc-' + uuid.uuid4().hex[:16]
        item = {'process_id': process_id, 'session_id': session_id, 'command': command[:200],
                'container': 'agentharness-work-' + uuid.uuid4().hex, 'state': 'running',
                'started': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                'timeout_seconds': timeout_seconds, 'output_bytes': 0, 'exit_code': None,
                'truncated': False, 'container_cleanup_confirmed': None}
        if ownership:
            if not CONTAINER_NAME.fullmatch(ownership.get('container','')):
                raise ValueError('Invalid owned container name')
            item.update({k:ownership[k] for k in ('container','turn_id','call_id','generation','command_sha256')})
        self.items[process_id] = item
        try:
            self._save(admitting_process=True)  # Persist intent BEFORE any subprocess can start.
        except (OSError, ToolFailure):
            self.items.pop(process_id)
            raise
        output_path = self.ledger.parent / f'process-{process_id}.log'
        self.tasks[process_id] = asyncio.create_task(self._supervise(item, work_root, output_path, timeout_seconds, command))
        return {'process_id': process_id, 'state': 'running',
                'note': 'Running in isolation; poll process_status / read_process_output; turn cancellation does not stop it'}

    async def _supervise(self, item, work_root, output_path, timeout_seconds, command):
        started = time.monotonic()
        terminal = 'exited'
        try:
            if timeout_seconds:
                async with asyncio.timeout(timeout_seconds):
                    await self._supervise_inner(item, work_root, output_path, command)
            else:
                await self._supervise_inner(item, work_root, output_path, command)
        except TimeoutError:
            terminal = 'timeout'
        except asyncio.CancelledError:
            terminal = 'stopped'
            raise
        except (OSError, ToolFailure):
            terminal = 'failed'
        finally:
            # Cancellation of a stop request must not interrupt transport/container teardown.
            cleanup = asyncio.create_task(self._finish(item, started, terminal))
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                await cleanup
                raise

    async def _finish(self, item, started, terminal):
        # A handle belongs to ONE process ID, never a registry-global "last process".
        process = self.handles.pop(item['process_id'], None)
        try:
            if process is not None:
                if process.returncode is None:
                    process.kill()
                await process.communicate()  # Drain pipes before wait, including cancellation.
                item['exit_code'] = process.returncode
        finally:
            confirmed = await asyncio.to_thread(self.backend._remove, item['container'])
            item['container_cleanup_confirmed'] = confirmed
            if not confirmed:
                self.backend.ready = False
                terminal = 'cleanup_failed'
            item['seconds'] = round(time.monotonic() - started, 3)
            item['state'] = terminal
            try:
                self._save()  # Terminal state is observable only after cleanup and persistence.
            except ToolFailure:
                self.backend.ready = False
                item['state'] = 'persistence_failed'
                raise

    async def _supervise_inner(self, item, work_root, output_path, command):
        process = await self.backend._spawn(item['container'], work_root, command)
        self.handles[item['process_id']] = process
        size = 0
        check_no_links(output_path)
        with output_path.open('xb') as sink:
            while chunk := await process.stdout.read(8192):
                previous = size
                size += len(chunk)
                sink.write(chunk[:max(0, MAX_PROCESS_OUTPUT_BYTES - previous)])
                sink.flush()  # Readers in later turns must see live output, not just after close.
                item['truncated'] = size > MAX_PROCESS_OUTPUT_BYTES
                item['output_bytes'] = size
        await process.wait()
        item['exit_code'] = process.returncode

    def status(self, session_id, process_id):
        item = self._find(session_id, process_id)
        task = self.tasks.get(process_id)
        if task and task.done() and not task.cancelled() and task.exception() is not None:
            raise ToolFailure('file_error', 'Process supervision failed; inspect ledger before continuing')
        return {key: item.get(key) for key in ('process_id', 'state', 'exit_code', 'seconds', 'output_bytes', 'truncated', 'started', 'timeout_seconds', 'command', 'container_cleanup_confirmed')}

    def list(self, session_id):
        return [self.status(session_id, item['process_id']) for item in self.items.values()
                if item.get('session_id') == session_id]

    def read_output(self, session_id, process_id, offset, max_chars):
        item = self._find(session_id, process_id)
        if type(offset) is not int or offset < 0 or type(max_chars) is not int or not 1 <= max_chars <= 4000:
            raise ToolFailure('invalid_arguments', 'Use nonnegative character offset and max_chars from 1 to 4000')
        path = self.ledger.parent / f"process-{item['process_id']}.log"
        check_no_links(path)
        raw = path.read_bytes() if path.is_file() else b''
        # Hold an unfinished UTF-8 character until its remaining bytes arrive.
        text = codecs.getincrementaldecoder('utf-8')('replace').decode(raw, final=item['state'] not in {'running', 'stopping'})
        if offset > len(text):
            raise ToolFailure('invalid_arguments', 'Offset is past the captured output')
        chunk = text[offset:offset + max_chars]
        end = offset + len(chunk)
        return {'text': chunk, 'offset': offset, 'end_offset': end,
                'next_offset': end if end < len(text) else None,
                'output_bytes': len(raw), 'truncated': item.get('truncated', False),
                'note': 'Character offsets into captured container output, not a host shell transcript. Poll end_offset for later output'}

    async def stop(self, session_id, process_id):
        item = self._find(session_id, process_id)
        task = self.tasks.get(process_id)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        elif task and not task.cancelled() and task.exception() is not None:
            raise ToolFailure('file_error', 'Process supervision failed; inspect ledger before continuing')
        # Restored/uncertain records have no local task: explicitly reconcile their container.
        if item.get('container_cleanup_confirmed') is not True:
            confirmed = await asyncio.to_thread(self.backend._remove, item['container']) if self.backend else False
            item['container_cleanup_confirmed'] = confirmed
            if not confirmed:
                if self.backend:
                    self.backend.ready = False
                item['state'] = 'cleanup_failed'
                self._save()
                raise ToolFailure('sandbox_cleanup_failed', 'Container termination not confirmed; commands disabled')
            item['state'] = 'stopped'
            self._save()
        return {'process_id': process_id, 'state': item['state'], 'container_cleanup_confirmed': True}

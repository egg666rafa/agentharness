"""Host-only JSON stdin/stdout adapter for the offline file-delivery pilot."""
import asyncio
from pathlib import Path
import re
import shutil
import sys
import tempfile

from .agenttools import valid_segments
from .execution import DockerWorkBackend
from .file_delivery_gate import FileDeliveryGate, canonical, decode, diff
from .tasks import get_task
from .tools import ToolFailure, check_no_links
from .verification import digest, tree
from .workspace import WorkspaceTools

REQUEST_KEYS = set('schema split dataset_id id mode baseline entry action hidden_cases patch plan candidate public_cases'.split())
MAX_REQUEST = 384 * 1024


def _manifest(files):
    if not isinstance(files, dict) or len(files) > 32:
        raise ValueError('Invalid file set')
    out = {}
    for name, text in files.items():
        valid_segments('work/' + name, 'work/')
        raw = text.encode('utf-8')
        if len(raw) > 64 * 1024 or b'\x00' in raw or name.casefold() in out:
            raise ValueError('Invalid file payload')
        out[name.casefold()] = digest(raw)
    return {name: out[name.casefold()] for name in files}


def _identity(manifest):
    return digest(canonical(manifest).encode('utf-8'))


def _write_files(root, files):
    for name, text in files.items():
        path = check_no_links(root / name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(text.encode('utf-8'))


def _request(raw):
    packet = decode(raw.decode('utf-8'))
    if (not isinstance(packet, dict) or set(packet) != REQUEST_KEYS or packet['schema'] != 'file-delivery-host/v1'
            or packet['split'] != 'development-only' or len(raw) > MAX_REQUEST):
        raise ValueError('Unsupported request')
    for key in ('id', 'dataset_id'):
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', packet[key]):
            raise ValueError('Invalid request identity')
    base = _manifest(packet['baseline'])
    if packet['mode'] == 'patch':
        if (not isinstance(packet['patch'], str) or not 1 <= len(packet['patch'].encode('utf-8')) <= 24000
                or not isinstance(packet['plan'], dict) or packet['candidate'] is not None):
            raise ValueError('Invalid patch scenario')
    elif packet['mode'] == 'audit':
        if packet['patch'] is not None or packet['plan'] is not None:
            raise ValueError('Invalid audit scenario')
        _manifest(packet['candidate'])
    else:
        raise ValueError('Unsupported scenario')
    return packet, base


async def run_request(raw, scratch_parent, *, backend_factory=DockerWorkBackend):
    packet, baseline = _request(raw)
    scratch_parent = check_no_links(Path(scratch_parent)).resolve()
    scratch_parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix='file-delivery-', dir=scratch_parent))
    backend = None
    # Preserve scratch when the backend cannot attest teardown; no host execution fallback.
    retain = False
    result = {'schema': 'file-delivery-receipt/v1', 'request_sha256': digest(raw), 'scenario_id': packet['id'],
              'model_requests': 0, 'status': 'ERROR', 'reason': 'setup_failed', 'phase': 'setup',
              'baseline_sha256': _identity(baseline), 'candidate_sha256': None, 'plan_sha256': None,
              'diff': [], 'checks': [], 'cleanup_confirmed': None, 'public_status': None}
    try:
        for name in ('inputs', 'outputs', 'work'):
            (root / name).mkdir()
        work = root / 'work'
        _write_files(work, packet['baseline'])
        tools = WorkspaceTools(root / 'inputs', root / 'outputs', get_task('chat').policy, work_root=work)
        scope = [('work/' + packet['entry'], packet['action'])]
        gate = FileDeliveryGate(tools, root / 'hidden', entry=packet['entry'], permitted=scope,
                                cases=packet['hidden_cases'])
        public = None
        if packet['public_cases'] is not None:
            public = FileDeliveryGate(tools, root / 'public', entry=packet['entry'], permitted=scope,
                                      cases=packet['public_cases'])
        if gate.baseline_sha256 != result['baseline_sha256']:
            return result
        if packet['mode'] == 'patch':
            try:
                plan = gate.approve_plan(canonical(packet['plan']))
                result['plan_sha256'] = plan.sha256
                gate.apply_patch(packet['patch'])
            except ToolFailure as exc:
                after, _ = tree(tools)
                rejected_before_write = after == baseline and exc.code in {
                    'plan_rejected', 'path_denied', 'invalid_arguments', 'patch_no_match',
                    'patch_ambiguous', 'already_exists', 'not_found', 'input_limit', 'output_limit',
                }
                result.update(status='VIOLATION' if rejected_before_write else 'ERROR', phase='patch',
                              reason='patch_rejected_before_write' if rejected_before_write else 'patch_execution_failed',
                              candidate_sha256=_identity(after), diff=diff(baseline, after))
                return result
        else:
            # Stage an already finished *snapshot*, not model shell calls. Preserve
            # the true diff, including changes to visible tests, for the host audit.
            work.rename(root / 'baseline-copy')
            work.mkdir()
            _write_files(work, packet['candidate'])

        # A no-backend audit returns VIOLATION/FAIL before preparing Docker.
        preflight = await gate.verify(None)
        result.update({k: preflight[k] for k in ('status','reason','diff','checks','candidate_sha256','plan_sha256','cleanup_confirmed')}, phase='audit')
        if preflight['reason'] != 'isolation_unavailable':
            return result
        backend = backend_factory()
        retain = True
        try:
            await backend.prepare(root / 'probe')
        except (ToolFailure, OSError):
            result.update(phase='setup', status='ERROR', reason='isolation_unavailable',
                          cleanup_confirmed=backend.last_cleanup_confirmed)
            retain = backend.last_cleanup_confirmed is not True
            return result
        if public is not None:
            smoke = await public.verify(backend)
            result['public_status'] = smoke['status']
            if smoke['status'] != 'PASS':
                result.update(status=smoke['status'], reason='public_check_not_passed', phase='public',
                              cleanup_confirmed=smoke['cleanup_confirmed'])
                retain = smoke['cleanup_confirmed'] is not True
                return result
        verdict = await gate.verify(backend)
        result.update({k: verdict[k] for k in ('status','reason','diff','checks','candidate_sha256','plan_sha256','cleanup_confirmed')}, phase='hidden')
        retain = verdict['cleanup_confirmed'] is not True
        return result
    except (ValueError, TypeError, OSError, UnicodeError, ToolFailure, RecursionError):
        result.update(status='ERROR', reason='host_adapter_failed', phase='setup', checks=[], public_status=None)
        return result
    finally:
        if not retain:
            try:
                if root.resolve().parent != scratch_parent or root.is_symlink() or root.is_junction():
                    raise OSError('Unexpected scratch path')
                shutil.rmtree(root)
            except OSError:
                result.update(status='ERROR', reason='adapter_scratch_cleanup_failed', phase='setup',
                              checks=[], public_status=None, cleanup_confirmed=False)


def main():
    # No credentials, model clients or ambient output during this host operation.
    try:
        raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
        if len(raw) > MAX_REQUEST:
            return 2
        scratch_parent = Path(__file__).resolve().parents[2] / 'tmp' / 'file-delivery-host'
        result = asyncio.run(run_request(raw, scratch_parent))
        sys.stdout.buffer.write((canonical(result) + '\n').encode('utf-8'))
        return 0
    except (AttributeError, TypeError, ValueError, OSError, ToolFailure, RecursionError):
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

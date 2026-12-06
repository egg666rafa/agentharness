"""Read-only execution diagnostics. Never elevates, pulls images or enables tools."""
import os
import shutil
import subprocess


def integrity_level(rid):
    if rid is None:
        return 'unknown'
    if rid < 4096:
        return 'untrusted'
    if rid < 8192:
        return 'low'
    if rid < 12288:
        return 'medium'
    if rid < 16384:
        return 'high'
    return 'system'


def process_integrity():
    """Read THIS process token; no identity/privilege changes or account enumeration."""
    result = {'platform': os.name, 'level': 'not_applicable', 'rid': None}
    if os.name != 'nt':
        return result
    result['level'] = 'unknown'
    import ctypes
    from ctypes import wintypes
    token = wintypes.HANDLE()
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    advapi.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    class Label(ctypes.Structure):
        _fields_ = [('sid', ctypes.c_void_p), ('attributes', wintypes.DWORD)]
    try:
        if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
            return result
        size = wintypes.DWORD()
        # TokenIntegrityLevel = 25. First call asks for the required buffer size.
        advapi.GetTokenInformation(token, 25, None, 0, ctypes.byref(size))
        if not ctypes.sizeof(Label) <= size.value <= 4096:
            return result
        buffer = ctypes.create_string_buffer(size.value)
        if not advapi.GetTokenInformation(token, 25, buffer, size, ctypes.byref(size)):
            return result
        label = ctypes.cast(buffer, ctypes.POINTER(Label)).contents
        count_ptr = advapi.GetSidSubAuthorityCount(label.sid)
        if not count_ptr or not 1 <= count_ptr[0] <= 15:
            return result
        rid_ptr = advapi.GetSidSubAuthority(label.sid, count_ptr[0] - 1)
        if rid_ptr:
            result['rid'] = int(rid_ptr[0])
            result['level'] = integrity_level(result['rid'])
        return result
    except (OSError, ValueError):
        return result  # Unknown is diagnostic, never evidence of a validated boundary.
    finally:
        if token:
            kernel.CloseHandle(token)


def docker_failure_reason(stderr, host_process):
    """Categorize without returning raw Docker errors, environment or configuration."""
    if isinstance(stderr, bytes):
        stderr = stderr[:4096].decode('utf-8', 'replace')
    text = str(stderr or '')[:4096].casefold()
    if 'permission denied' in text or 'access is denied' in text or '拒绝访问' in text:
        return ('docker_access_denied_low_integrity' if host_process['level'] in {'low', 'untrusted'}
                else 'docker_access_denied')
    return 'docker_engine_unavailable'


def docker_failure_message(stderr):
    reason = docker_failure_reason(stderr, process_integrity())
    if reason == 'docker_access_denied_low_integrity':
        return ('Docker access denied from the current low-integrity process; '
                'run work-check in your normal terminal. No elevation, ACL change or host fallback attempted')
    if reason == 'docker_access_denied':
        return 'Docker access denied in this process; inspect normal user access. No host fallback'
    return 'Docker engine/image unavailable; no host fallback'


def isolation_status():
    docker = shutil.which('docker')
    host = process_integrity()
    result = {'command_tool_enabled': False, 'advertised_to_model': False, 'backend': 'docker',
              'client_found': bool(docker), 'engine_reachable': False, 'status': 'BLOCKED',
              'reason': 'docker_client_missing', 'sandbox_execution_validated': False,
              'host_process': host}
    if not docker:
        return result
    # No provider keys, Docker overrides or arbitrary parent environment in the probe.
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        'PATH', 'SYSTEMROOT', 'WINDIR', 'USERPROFILE', 'HOME', 'TEMP', 'TMP', 'APPDATA', 'LOCALAPPDATA'}}
    try:
        response = subprocess.run([docker, 'version', '--format', '{{.Server.Version}}'], capture_output=True,
                                  timeout=8, env=env, shell=False)
        result['engine_reachable'] = response.returncode == 0 and bool(response.stdout.strip())
        result['reason'] = ('sandbox_boundary_not_validated' if result['engine_reachable'] else
                            docker_failure_reason(getattr(response, 'stderr', b''), host))
    except (OSError, subprocess.TimeoutExpired):
        result['reason'] = 'docker_probe_failed_or_timed_out'
    return result


async def check_work_execution(project_root, image):
    """Explicit real work-copy boundary probe; never enables an existing server."""
    from datetime import datetime, timezone
    import uuid
    from pathlib import Path
    from .execution import DockerWorkBackend
    from .persistence import atomic_json
    from .tools import ToolFailure, check_no_links
    root = Path(project_root) / 'tmp' / ('execution-check-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
                                        + '-' + uuid.uuid4().hex[:8])
    check_no_links(root)
    root.mkdir(parents=True, exist_ok=False)
    metadata = isolation_status()
    result = {'status': 'BLOCKED', 'reason': metadata['reason'], 'metadata': metadata,
              'model_api': 'NOT_RUN', 'execution_enabled': False,
              'scope': 'Validates only this current process and local work-copy boundary; does not enable any running service',
              'report_path': str(root / 'report.json')}
    if metadata['engine_reachable']:
        try:
            result['boundary'] = await DockerWorkBackend(image).prepare(root / 'probe')
            result.update(status='PASS', reason='work_copy_boundary_validated')
        except ToolFailure as exc:
            result.update(reason=exc.code, message=exc.message)
    atomic_json(root / 'report.json', result)
    return result

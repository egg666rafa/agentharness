"""Minimal Docker command boundary: no host mounts, no provider credentials.

Each command receives bounded text copies and returns validated text outputs.
This is neither a persistent dev container nor S3 process recovery.
"""
import asyncio
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import uuid
from .tools import ToolFailure, StrictValidator, spec, safe_tree, MAX_WRITE_BYTES

DEFAULT_IMAGE = 'python:3.12-slim'
MAX_TRANSFER_BYTES = 262144
MAX_PROTOCOL_BYTES = 1048576
COMMAND_SPEC = spec('run_command',
    'Run /bin/sh only in a disposable isolated Linux container, with no host mounts or network. '
    'cwd=/workspace/outputs; /workspace/inputs contains authorized text copies. '
    'Only bounded text outputs are synchronized; no installed packages/processes persist between calls. '
    'May edit/delete outputs; originals and host files are never mounted.',
    {'command': {'type': 'string', 'minLength': 1, 'maxLength': 8000},
     'timeout_seconds': {'type': 'integer', 'minimum': 1, 'maximum': 30}},
    ['command', 'timeout_seconds'])
COMMAND_VALIDATOR = StrictValidator(COMMAND_SPEC['function']['parameters'])

# This trusted transport program executes ONLY inside the container. It never runs on the host.
BOOTSTRAP = r'''
import json, os, pathlib, subprocess, sys, tempfile
p = json.load(sys.stdin)
root = pathlib.Path('/workspace')
for namespace in ('inputs', 'outputs'):
    (root/namespace).mkdir()
    for name, content in p[namespace].items():
        dest = root/namespace/name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding='utf-8')
with tempfile.TemporaryFile() as log:
    result = subprocess.run(['/bin/sh','-c',p['command']], cwd=root/'outputs',
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':'/tmp','TMPDIR':'/tmp',
             'PYTHONDONTWRITEBYTECODE':'1','PYTHONIOENCODING':'utf-8'})
    log.seek(0)
    raw = log.read(12001)
files, total, entries = {}, 0, 0
try:
    for folder, dirs, names in os.walk(root/'outputs', followlinks=False):
        entries += len(dirs) + len(names)
        if entries > 100:
            raise ValueError()
        for name in dirs:
            if (pathlib.Path(folder)/name).is_symlink():
                raise ValueError()
        for name in names:
            file = pathlib.Path(folder)/name
            if file.is_symlink() or not file.is_file() or file.stat().st_size > 65536:
                raise ValueError()
            data = file.read_bytes()
            total += len(data)
            if total > 262144 or len(files) >= 50:
                raise ValueError()
            files[file.relative_to(root/'outputs').as_posix()] = data.decode('utf-8')
    print(json.dumps({'exit_code':result.returncode,'stdout':raw[:12000].decode('utf-8','replace'),
        'truncated':len(raw)>12000,'files':files}, ensure_ascii=True))
except (ValueError, OSError, UnicodeError):
    print(json.dumps({'export_error':True}))
'''

PROBE_COMMAND = """python -I -c 'import os,pathlib,socket; assert os.getuid()!=0; assert not any("KEY" in k or "TOKEN" in k for k in os.environ); assert not pathlib.Path("/var/run/docker.sock").exists(); assert set(os.listdir("/sys/class/net"))=={"lo"}; p=pathlib.Path("/root-boundary-test"); ok=False
try:
 p.write_text("denied")
except OSError:
 ok=True
assert ok; pathlib.Path("boundary.txt").write_text("isolated")'"""


def docker_environment():
    return {k: v for k, v in os.environ.items() if k.upper() in {
        'PATH','SYSTEMROOT','WINDIR','USERPROFILE','HOME','TEMP','TMP','APPDATA','LOCALAPPDATA'}}


def remove_container(docker, name):
    # --rm may already have removed it; confirm absence on a reachable engine.
    try:
        args = dict(capture_output=True, timeout=5, env=docker_environment(), shell=False)
        subprocess.run([docker, 'rm', '-f', name], **args)
        inspect = subprocess.run([docker, 'inspect', name], **args)
        engine = subprocess.run([docker, 'info', '--format', '{{.OSType}}'], **args)
        return inspect.returncode != 0 and engine.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


class DockerSandbox:
    def __init__(self, image=DEFAULT_IMAGE):
        # Operator setting only; never accept image/flags/env/mounts from model tool arguments.
        if not isinstance(image, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/@:-]{0,240}', image):
            raise ValueError('Invalid sandbox image name')
        self.image = image
        self.docker = shutil.which('docker')
        self.image_id = None
        self.ready = False
        self.last_cleanup_confirmed = None

    def public(self):
        return {'backend':'docker','image':self.image,'image_id':self.image_id,
                'validated':self.ready,'host_mounts':False,'network':'none',
                'workspace':'disposable bounded text copies','memory_mb':256,
                'cpus':1,'pids_limit':64,'max_command_seconds':30}

    def _metadata(self, args):
        try:
            result = subprocess.run([self.docker, *args], capture_output=True, timeout=8,
                                    env=docker_environment(), shell=False)
            if result.returncode != 0:
                raise ToolFailure('isolation_unavailable', 'Docker engine/image unavailable; no host fallback')
            return result.stdout.decode('utf-8').strip()
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            raise ToolFailure('isolation_unavailable', 'Docker metadata probe failed; no host fallback') from None

    def _preflight(self):
        if not self.docker:
            raise ToolFailure('isolation_unavailable', 'Docker client missing; no host fallback')
        endpoint = self._metadata(['context','inspect','--format','{{.Endpoints.docker.Host}}'])
        if not (endpoint.startswith('npipe:////./pipe/') or endpoint.startswith('unix:///')):
            raise ToolFailure('isolation_unavailable', 'Only a local Docker context is supported')
        if self._metadata(['info','--format','{{.OSType}}']) != 'linux':
            raise ToolFailure('isolation_unavailable', 'A reachable Linux Docker engine is required')
        image_id = self._metadata(['image','inspect',self.image,'--format','{{.Id}}'])
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', image_id):
            raise ToolFailure('isolation_unavailable', 'A local image with a valid immutable ID is required')
        self.image_id = image_id

    async def prepare(self):
        self.ready = False
        await asyncio.to_thread(self._preflight)
        result = await self._invoke({'inputs':{},'outputs':{},'command':PROBE_COMMAND}, 15)
        if (not self.last_cleanup_confirmed or not isinstance(result, dict)
                or result.get('exit_code') != 0 or result.get('files') != {'boundary.txt':'isolated'}):
            raise ToolFailure('isolation_unavailable', 'Container boundary probe failed; commands remain disabled')
        self.ready = True
        return self.public()

    def argv(self, name):
        if not self.docker or not self.image_id:
            raise ToolFailure('isolation_unavailable', 'Sandbox not prepared')
        return [self.docker,'run','--rm','--name',name,'--pull=never','--network=none',
                '--read-only','--user=65532:65532','--cap-drop=ALL',
                '--security-opt=no-new-privileges','--memory=256m','--memory-swap=256m',
                '--cpus=1','--pids-limit=64','--ulimit','nofile=256:256',
                '--ulimit','fsize=65536:65536',
                '--tmpfs','/workspace:rw,nosuid,nodev,noexec,size=64m,uid=65532,gid=65532,mode=0700',
                '--tmpfs','/tmp:rw,nosuid,nodev,noexec,size=16m,uid=65532,gid=65532,mode=0700',
                '--workdir=/workspace','--log-driver=none','--entrypoint=python','--interactive',self.image_id,
                '-I','-c',BOOTSTRAP]

    def _remove(self, name):
        return remove_container(self.docker, name)

    async def _invoke(self, payload, timeout):
        name = 'agentharness-' + uuid.uuid4().hex
        process, readers = None, []
        try:
            async with asyncio.timeout(timeout):
                creation = asyncio.create_task(asyncio.create_subprocess_exec(*self.argv(name),
                    stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,
                    env=docker_environment()))
                try:
                    process = await asyncio.shield(creation)
                except BaseException:
                    # Do not lose the client handle if cancellation arrives during process creation.
                    process = await creation
                    raise
                async def bounded(stream):
                    chunks, size = [], 0
                    while chunk := await stream.read(8192):
                        size += len(chunk)
                        if size > MAX_PROTOCOL_BYTES:
                            raise ToolFailure('output_limit', 'Container response exceeded bounded transport')
                        chunks.append(chunk)
                    return b''.join(chunks)
                readers = [asyncio.create_task(bounded(process.stdout)),asyncio.create_task(bounded(process.stderr))]
                process.stdin.write(json.dumps(payload, ensure_ascii=True).encode('utf-8'))
                await process.stdin.drain()
                process.stdin.close()
                stdout, _ = await asyncio.gather(*readers)
                await process.wait()
                if process.returncode != 0:
                    raise ToolFailure('sandbox_execution_error', 'Docker execution failed; no host fallback')
                try:
                    data = json.loads(stdout)
                except (ValueError, UnicodeError, RecursionError):
                    raise ToolFailure('sandbox_protocol_error','Invalid container result; no outputs imported') from None
                return data
        except asyncio.TimeoutError:
            raise ToolFailure('tool_timeout','Isolated command timed out; no outputs imported') from None
        except (OSError, BrokenPipeError, ConnectionError):
            raise ToolFailure('sandbox_execution_error','Container transport failed; no host fallback') from None
        finally:
            # Always remove by operator-generated name; killing only the Docker client is insufficient.
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
            self.last_cleanup_confirmed = await asyncio.to_thread(self._remove, name)
            for reader in readers:
                if not reader.done():
                    reader.cancel()
            if readers:
                await asyncio.gather(*readers, return_exceptions=True)
            if not self.last_cleanup_confirmed:
                self.ready = False  # Never start another command with uncertain container cleanup.

    def _snapshot(self, tools):
        payload = {'inputs':{},'outputs':{}}
        size = 0
        for namespace, root in [('inputs',tools.inputs),('outputs',tools.outputs)]:
            for file in safe_tree(root):
                relative = file.relative_to(root).as_posix()
                virtual = namespace + '/' + relative
                if not tools.policy.allows_path(virtual):
                    continue
                tools.resolve(virtual)
                raw = file.read_bytes()
                size += len(raw)
                if size > MAX_TRANSFER_BYTES:
                    raise ToolFailure('input_limit','Sandbox supports at most 256 KiB of text per command')
                payload[namespace][relative] = raw.decode('utf-8-sig')
        return payload

    def _import(self, data, tools):
        if not isinstance(data,dict) or set(data) != {'exit_code','stdout','truncated','files'}:
            raise ToolFailure('sandbox_protocol_error','Invalid result fields; outputs not imported')
        if (type(data['exit_code']) is not int or not isinstance(data['stdout'],str)
                or len(data['stdout']) > 12000 or type(data['truncated']) is not bool
                or not isinstance(data['files'],dict) or len(data['files']) > 50):
            raise ToolFailure('sandbox_protocol_error','Invalid result values; outputs not imported')
        validated, folded, total = {}, set(), 0
        for name, content in data['files'].items():
            if not isinstance(name,str) or not isinstance(content,str):
                raise ToolFailure('sandbox_protocol_error','Invalid output record')
            if name.casefold() in folded:
                raise ToolFailure('sandbox_protocol_error','Case-aliased output paths; no outputs imported')
            folded.add(name.casefold())
            target = tools.resolve('outputs/' + name, write=True)
            raw = content.encode('utf-8')
            total += len(raw)
            if (target.suffix.lower() not in {'.md','.txt','.csv','.json','.py','.toml','.yaml','.yml','.js','.ts','.html','.css'}
                    or len(raw) > MAX_WRITE_BYTES or total > MAX_TRANSFER_BYTES or len(PurePosixPath(name).parts)>8):
                raise ToolFailure('output_limit','Only bounded text workspace outputs may be imported')
            validated[name] = (target,raw)
        for name, (target, _) in validated.items():
            if target.is_dir() or any(parent.as_posix().casefold() in folded for parent in PurePosixPath(name).parents):
                raise ToolFailure('sandbox_protocol_error','Conflicting output paths; no outputs imported')
        # Validate the entire export and current tree before any import; never follow task-created links.
        existing = {p.relative_to(tools.outputs).as_posix():p for p in safe_tree(tools.outputs)}
        for name, (target,raw) in validated.items():
            tools.resolve('outputs/'+name,write=True)
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(raw)
        for name in existing:
            if name.casefold() not in folded:
                tools.resolve('outputs/'+name,write=True).unlink()
        return {'exit_code':data['exit_code'],'stdout':data['stdout'],'truncated':data['truncated'],
                'output_files':sorted(validated),'container_cleanup_confirmed':self.last_cleanup_confirmed}

    async def execute(self, args, tools, timeout):
        if not self.ready:
            raise ToolFailure('isolation_unavailable','Boundary not validated or cleanup uncertain; no command started')
        try:
            payload = self._snapshot(tools)
        except (UnicodeError, OSError):
            raise ToolFailure('input_limit','Only bounded UTF-8 text workspace copies are supported') from None
        payload['command'] = args['command']
        data = await self._invoke(payload, min(args['timeout_seconds'],timeout))
        if not self.last_cleanup_confirmed:
            raise ToolFailure('sandbox_cleanup_failed','Container termination not confirmed; commands disabled')
        result = self._import(data,tools)
        if result['exit_code'] != 0:
            return {'ok':False,'error':{'code':'command_failed','message':'Isolated command exited nonzero'},'data':result}
        return {'ok':True,'data':result}

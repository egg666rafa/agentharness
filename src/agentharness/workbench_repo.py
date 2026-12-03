"""Read-only, user-pinned GitHub repository snapshots. No Git/Shell execution."""
from io import BytesIO
import asyncio
import gzip
import re
import tarfile

import httpx2
from .public_web import public_url,resolve_public
from .tools import ToolFailure
from .workbench_git import safe_path
from .workbench_research import APPROVED_PROXY,relay_proxy_for

ZIP_LIMIT=2*1024*1024
TEXT_LIMIT=100_000
UNPACK_LIMIT=2*1024*1024


def parse_repo(message):
    first=message.split('\n',1)[0].strip()
    if not re.match(r'^/repo-fetch(?:\s|$)',first):return None
    match=re.fullmatch(r'/repo-fetch +([A-Za-z0-9][A-Za-z0-9_.-]{0,39})/([A-Za-z0-9][A-Za-z0-9_.-]{0,79})@([0-9a-f]{40})',first)
    if not match:raise ValueError('格式：/repo-fetch owner/repo@40位提交SHA，下一行 @ 指定只读节点')
    return match.groups()


def snapshot(raw,repo,commit):
    files={};total=0;seen=set()
    with gzip.GzipFile(fileobj=BytesIO(raw)) as packed:
        raw=packed.read(UNPACK_LIMIT+1)
    if len(raw)>UNPACK_LIMIT:raise ValueError('repo_unpacked_limit')
    with tarfile.open(fileobj=BytesIO(raw),mode='r:') as archive:
        for i,entry in enumerate(archive):
            parts=entry.name.split('/')
            if (i>=500 or len(parts)<1 or parts[0].lower()!=f'{repo}-{commit}'.lower()
                    or any(part in ('..','.') for part in parts) or '\\' in entry.name):raise ValueError('repo_archive_scope')
            if entry.isdir():continue
            if not entry.isfile() or entry.size<0 or entry.size>256_000:raise ValueError('repo_archive_entry')
            total+=entry.size
            if total>TEXT_LIMIT:raise ValueError('repo_unpacked_limit')
            try:path=safe_path('/'.join(parts[1:]))
            except (ValueError,ToolFailure):continue
            if path.casefold() in seen:raise ValueError('repo_duplicate_path')
            seen.add(path.casefold())
            handle=archive.extractfile(entry)
            try:files[path]=handle.read().decode('utf-8')
            except UnicodeError:continue
    return files


async def fetch_repo(owner,repo,commit):
    url=public_url(f'https://codeload.github.com/{owner}/{repo}/tar.gz/{commit}')
    proxy=relay_proxy_for(str(url))
    if str(proxy)!=APPROVED_PROXY:return {'status':'proxy_unavailable'}
    try:
        async with asyncio.timeout(12):
            target=httpx2.URL(str(url)).copy_with(host=await resolve_public(url))
            async with httpx2.AsyncClient(proxy=proxy,trust_env=False,follow_redirects=False,timeout=6) as client:
                request=client.build_request('GET',target,headers={'Host':'codeload.github.com','User-Agent':'AgentHarnessResearch/1.0',
                    'Accept-Encoding':'identity'},extensions={'sni_hostname':'codeload.github.com'})
                response=await client.send(request,stream=True)
                try:
                    if response.status_code!=200 or response.headers.get('content-encoding','identity').lower()!='identity':
                        return {'status':'repository_unavailable'}
                    raw=bytearray()
                    async for part in response.aiter_raw():
                        if len(raw)+len(part)>ZIP_LIMIT:return {'status':'repository_body_limit'}
                        raw.extend(part)
                    return {'status':'ok','commit':commit,'files':snapshot(raw,repo,commit)}
                finally:await response.aclose()
    except (TimeoutError,ToolFailure,httpx2.HTTPError,tarfile.TarError,ValueError,OSError,EOFError):
        return {'status':'repository_unavailable'}

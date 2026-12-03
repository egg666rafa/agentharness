"""One operator-requested public GET shared across all models in an isolated turn."""
import asyncio
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlencode

import httpx2

from .chat_models import relay_proxy_for
from .public_web import public_url, resolve_public
from .tools import ToolFailure

MAX_BYTES = 256 * 1024
APPROVED_PROXY = 'http://127.0.0.1:7897'
_CREDENTIAL = re.compile(r'(?i)(api[_-]?key|sk-[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9_]{12,}|github_pat_)')


def parse_research(message):
    first = message.split('\n', 1)[0].strip()
    if not re.match(r'^/research(?:\s|$)', first):
        return None
    arg = first[len('/research'):].strip()
    if not 1 <= len(arg) <= 220 or any(ord(c) < 32 for c in arg):
        raise ValueError('请在 /research 后填写 GitHub 仓库查询词或公开 HTTPS 链接')
    if '://' in arg:
        try:
            url = public_url(arg)
        except ToolFailure:
            raise ValueError('只允许无凭据的公开 HTTPS 网页') from None
        if (url.scheme != 'https' or url.port not in (None, 443) or '?' in arg or '#' in arg
                or _CREDENTIAL.search(url.path)):
            raise ValueError('只允许无查询参数、无凭据的公开 HTTPS 网页')
        return 'page', str(url)
    if not re.fullmatch(r'[\w .+-]{1,160}', arg) or _CREDENTIAL.search(arg):
        raise ValueError('GitHub 检索只接受仓库关键词，不接受令牌或命令')
    return 'github', 'https://api.github.com/search/repositories?' + urlencode({'q':arg,'per_page':3})


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden=0
        self.parts=[]

    def handle_starttag(self, tag, attrs):
        if tag in {'script','style','template'}:self.hidden+=1

    def handle_endtag(self, tag):
        if self.hidden and tag in {'script','style','template'}:self.hidden-=1

    def handle_data(self, data):
        if not self.hidden and len(self.parts)<400 and data.strip():self.parts.append(data.strip())


def _excerpt(kind, source, body):
    if kind=='github':
        doc=json.loads(body)
        if not isinstance(doc,dict) or not isinstance(doc.get('items'),list):raise ValueError()
        rows=[]
        for item in doc['items'][:3]:
            name=item.get('full_name') if isinstance(item,dict) else None
            if isinstance(name,str) and re.fullmatch(r'[\w.-]+/[\w.-]+',name,re.ASCII):
                rows.append({'name':name[:160],'url':'https://github.com/'+name,'description':str(item.get('description') or '')[:240]})
        return {'status':'ok','source':'https://api.github.com/search/repositories','results':rows}
    parser=_Page();parser.feed(body.decode('utf-8',errors='replace'));parser.close()
    return {'status':'ok','source':str(source),'excerpt':' '.join(' '.join(parser.parts).split())[:1600]}


async def research_get(target):
    kind, value=target
    try:
        async with asyncio.timeout(10):
            url=public_url(value)
            proxy=relay_proxy_for(str(url))
            if str(proxy) != APPROVED_PROXY:
                return {'status':'proxy_unavailable'}
            address=await resolve_public(url)
            pinned=httpx2.URL(str(url)).copy_with(host=address)
            async with httpx2.AsyncClient(proxy=proxy,trust_env=False,follow_redirects=False,timeout=6) as client:
                req=client.build_request('GET',pinned,headers={'Host':url.netloc.decode('ascii'),
                    'User-Agent':'AgentHarnessResearch/1.0','Accept-Encoding':'identity',
                    'Accept':'application/vnd.github+json' if kind=='github' else 'text/html,text/plain'},
                    extensions={'sni_hostname':url.raw_host.decode('ascii')})
                response=await client.send(req,stream=True)
                try:
                    if response.status_code!=200:
                        return {'status':'http_error','http_status':response.status_code}
                    mime=response.headers.get('content-type','').split(';')[0].lower().strip()
                    allowed={'application/json','application/vnd.github+json'} if kind=='github' else {'text/html','text/plain'}
                    if response.headers.get('content-encoding','identity').lower()!='identity' or mime not in allowed:
                        return {'status':'unsupported_content'}
                    data=bytearray()
                    async for chunk in response.aiter_raw():
                        if len(data)+len(chunk)>MAX_BYTES:return {'status':'body_limit'}
                        data.extend(chunk)
                    return _excerpt(kind,url,data)
                finally:
                    await response.aclose()
    except (ValueError,ToolFailure,TimeoutError,httpx2.HTTPError,RecursionError):
        return {'status':'research_unavailable'}

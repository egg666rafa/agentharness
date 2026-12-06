"""Operator-configured HTTPS routes for the local Web workbench only."""
import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.parse import urlsplit
from urllib.request import proxy_bypass_environment

import httpx2

from .persistence import JSON_LOCK, atomic_json, read_atomic_json
from .public_web import public_url, resolve_public
from .tools import ToolFailure

MAX_SAVED = 64
MAX_CATALOG = 4000
MAX_BODY = 2 * 1024 * 1024
PROFILE_ID = re.compile(r'custom-[a-f0-9]{32}')
RELAY_GROUPS = {
    'guomo': ('https://ai.m-hao.com/v1', 'RELAY_PROBE_GUOMO_KEY'),
    'gpt': ('https://api.yunsuisui.top/v1', 'RELAY_PROBE_GPT_KEY'),
}
RELAY_USER_AGENT = 'AgentHarnessRuntime/1.0'
SIDECAR_URL = 'http://127.0.0.1:4008/v1'


def endpoint(value):
    try:
        if not isinstance(value, str) or len(value) > 512 or any(c in value for c in '?#!|'):
            raise ValueError()
        url = public_url(value.strip())
        if url.scheme != 'https' or not re.fullmatch(r'(?:/[a-zA-Z0-9._~-]+)*/?', url.path):
            raise ValueError()
        path = url.path.rstrip('/')
        for suffix in ('/chat/completions', '/models'):
            if path.endswith(suffix):
                path = path[:-len(suffix)]
                break
        return str(url.copy_with(path=path or '/v1'))
    except (ValueError, ToolFailure):
        raise ValueError('请输入公开 HTTPS API 地址，例如 https://provider.example/v1（不含凭据、查询参数或内网地址）') from None


def model_id(value):
    return (isinstance(value, str) and 0 < len(value) <= 120 and value.strip() == value
            and '|' not in value and all(c.isprintable() for c in value))


def api_key(value):
    key = value.strip() if isinstance(value, str) else ''
    if not 1 <= len(key) <= 1024 or not all(33 <= ord(c) <= 126 for c in key):
        raise ValueError('请输入此地址专用的 API Key（不能包含空格或换行）')
    return key


@dataclass(frozen=True)
class CustomChatConfig:
    model: str
    base_url: str
    reasoning_effort: str = 'off'
    reasoning_protocol: str = 'none'

    def __post_init__(self):
        if not model_id(self.model) or (self.base_url != SIDECAR_URL and self.base_url != endpoint(self.base_url)):
            raise ValueError('自定义模型路由无效')
        if (self.reasoning_effort, self.reasoning_protocol) != ('off', 'none'):
            raise ValueError('自定义模型只支持标准 Chat Completions')


def relay_proxy_for(base_url):
    """Use only operator-supplied process environment, not browser/OS proxy settings."""
    env = {name.lower(): value.strip() for name, value in os.environ.items()}
    explicit = env.get('relay_proxy_url')
    proxy = explicit or env.get('https_proxy') or env.get('http_proxy')
    if not proxy:
        return None
    # An explicit relay override takes precedence; standard env proxies honor NO_PROXY.
    if not explicit and proxy_bypass_environment(urlsplit(base_url).netloc, {'no': env.get('no_proxy', '')}):
        return None
    try:
        if any(ord(c) < 33 for c in proxy) or '\\' in proxy:
            raise ValueError()
        if '://' not in proxy:
            proxy = 'http://' + proxy
        parsed = urlsplit(proxy)
        if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or
                parsed.path not in {'', '/'} or '?' in proxy or '#' in proxy):
            raise ValueError()
        # Validate port syntax/range before passing the URL to the transport.
        if parsed.port == 0:
            raise ValueError()
        if parsed.scheme == 'https' and parsed.hostname in {'127.0.0.1', 'localhost', '::1'}:
            proxy = parsed._replace(scheme='http').geturl()
        return httpx2.URL(proxy)
    except (ValueError, httpx2.InvalidURL):
        raise ValueError('中转代理配置无效：请检查代理协议、地址与端口') from None


class BoundModelTransport(httpx2.AsyncHTTPTransport):
    """Pin each connection to a vetted public IP; keep hostname for TLS and Host."""

    def __init__(self, base_url, key, *, discovery=False):
        super().__init__(retries=0, trust_env=False, proxy=relay_proxy_for(base_url))
        self.target = base_url + ('/models' if discovery else '/chat/completions')
        self.method = 'GET' if discovery else 'POST'
        self._key = key

    async def handle_async_request(self, request):
        if request.method != self.method or str(request.url) != self.target:
            raise httpx2.ConnectError('Unapproved model request destination', request=request)
        url = public_url(self.target)
        try:
            address = await resolve_public(url)
        except ToolFailure:
            raise httpx2.ConnectError('Model host is not publicly reachable', request=request) from None
        # Do not forward unrelated headers injected by the SDK or environment.
        headers = {name: request.headers[name] for name in ('content-type', 'content-length', 'accept')
                   if name in request.headers}
        headers.update({'Host': url.netloc.decode('ascii'), 'Authorization': 'Bearer ' + self._key,
                        'Accept-Encoding': 'identity', 'User-Agent': RELAY_USER_AGENT})
        pinned = httpx2.Request(request.method, request.url.copy_with(host=address),
                               headers=headers, stream=request.stream,
                               extensions={**request.extensions, 'sni_hostname': url.raw_host.decode('ascii')})
        return await super().handle_async_request(pinned)


class LocalSidecarTransport(httpx2.AsyncHTTPTransport):
    def __init__(self):
        super().__init__(retries=0,trust_env=False)

    async def handle_async_request(self, request):
        if request.method!='POST' or str(request.url)!=SIDECAR_URL+'/chat/completions':
            raise httpx2.ConnectError('Unapproved sidecar request',request=request)
        for name in list(request.headers):
            if name not in {'host','authorization','content-type','content-length','accept','accept-encoding','user-agent'}:
                del request.headers[name]
        return await super().handle_async_request(request)


def chat_client(config, key):
    if config.base_url == SIDECAR_URL:
        return httpx2.AsyncClient(trust_env=False, follow_redirects=False,
            headers={'User-Agent':RELAY_USER_AGENT},transport=LocalSidecarTransport())
    return httpx2.AsyncClient(transport=BoundModelTransport(config.base_url, key),
                            follow_redirects=False, trust_env=False)


async def fetch_models(base_url, key, *, transport=None):
    headers = {'Authorization': 'Bearer ' + key, 'Accept': 'application/json', 'Accept-Encoding': 'identity'}
    try:
        async with asyncio.timeout(15), httpx2.AsyncClient(
                transport=transport or BoundModelTransport(base_url, key, discovery=True),
                follow_redirects=False, trust_env=False, timeout=10) as client:
            async with client.stream('GET', base_url + '/models', headers=headers) as response:
                if response.status_code in (401, 403):
                    raise ValueError('供应商拒绝访问模型列表，请检查 API Key 和权限')
                if response.status_code == 404:
                    raise ValueError('供应商没有返回模型列表，请核对 API 前缀及 /models 支持情况')
                if response.status_code != 200:
                    raise ValueError(f'模型列表请求未成功（HTTP {response.status_code}），未跟随重定向')
                if response.headers.get('content-encoding', 'identity').lower() != 'identity':
                    raise ValueError('模型列表返回了不支持的压缩格式')
                raw = bytearray()
                async for part in response.aiter_bytes():
                    if len(raw) + len(part) > MAX_BODY:
                        raise ValueError('供应商返回的模型列表超出大小上限')
                    raw.extend(part)
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            data = None
        rows = data.get('data') if isinstance(data, dict) else None
        if not isinstance(rows, list) or len(rows) > MAX_CATALOG:
            raise ValueError('供应商未返回受支持的模型列表格式，或模型数量超限')
        return sorted({row['id'] for row in rows if isinstance(row, dict) and model_id(row.get('id'))
                       and key not in row['id']}, key=lambda name: (name.casefold(), name))
    except (httpx2.HTTPError, TimeoutError):
        raise ValueError('连接模型列表失败：请检查地址、网络及 TLS，暂不支持内网地址') from None


class ModelCatalog:
    def __init__(self, storage):
        self.path = Path(storage) / 'config.local.chat-models.json'
        self.pending = {}
        self.discovering = False
        self.managed = {}
        self.sidecar = False

    def configure_managed(self, entries, *, sidecar=False):
        if not isinstance(entries,dict) or not 1 <= len(entries) <= 8 or set(entries) & set(self._read()):
            raise ValueError('无效的宿主中转模型配置')
        routes={}
        for name,row in entries.items():
            if (not PROFILE_ID.fullmatch(name) or not isinstance(row,dict) or set(row)!={'group','model','family'}
                    or not isinstance(row['group'],str) or row['group'] not in RELAY_GROUPS
                    or not isinstance(row['family'],str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,19}',row['family'])):
                raise ValueError('无效的宿主中转模型配置')
            base, env_name=(SIDECAR_URL, 'AH_WORKBENCH_SIDECAR_KEY') if sidecar else RELAY_GROUPS[row['group']]
            config=CustomChatConfig(row['model'],base)
            key=api_key(os.environ.get(env_name))
            if key in config.model:
                raise ValueError('模型标识不能包含凭据')
            routes[name]=(config,env_name,row['family'])
        self.managed=routes
        self.sidecar=sidecar

    def family(self,name):
        return self.managed[name][2] if name in self.managed else 'legacy'

    def _read(self):
        try:
            data = read_atomic_json(self.path, max_bytes=256 * 1024)
        except FileNotFoundError:
            return {}
        except (ValueError, UnicodeError, OSError, ToolFailure):
            raise ValueError('本地模型配置不可读') from None
        if not isinstance(data, dict) or len(data) > MAX_SAVED:
            raise ValueError('本地模型配置格式无效')
        for name, row in data.items():
            if not PROFILE_ID.fullmatch(name):
                raise ValueError('本地模型配置格式无效')
            self._route(row)
        return data

    def _route(self, row):
        try:
            config, key = CustomChatConfig(base_url=endpoint(row['base_url']), model=row['model']), api_key(row['api_key'])
            if config.base_url!=row['base_url']:
                raise ValueError()
            if key in config.base_url or key in config.model:
                raise ValueError()
            return config, key
        except (ValueError, TypeError, KeyError):
            raise ValueError('本地模型配置格式无效') from None

    def profiles(self):
        result = []
        for name in (*self._read(),*self.managed):
            config, _ = self.route(name)
            result.append({'name': name, 'model': config.model, 'base_url': config.base_url,
                           'provider_label': '本地网关' if config.base_url==SIDECAR_URL else public_url(config.base_url).host, 'configured': True,
                           'reasoning_effort': 'off', 'reasoning_protocol': 'none'})
        return result

    def route(self, name):
        if name in self.managed:
            config,env_name,_=self.managed[name]
            return config,api_key(os.environ.get(env_name))
        row = self._read().get(name)
        if row is None:
            raise ValueError('此自定义模型未加入本机聊天列表')
        return self._route(row)

    def _expire(self):
        self.pending = {token: item for token, item in self.pending.items() if item[0] > time.monotonic()}

    async def discover(self, base_url, key):
        base_url, key = endpoint(base_url), api_key(key)
        if key in base_url:
            raise ValueError('API 地址不能包含 API Key，请将凭据只填在 Key 字段')
        if self.discovering:
            raise ValueError('正在获取模型列表，请稍候')
        self.discovering = True
        try:
            models = await fetch_models(base_url, key)
        finally:
            self.discovering = False
        self._expire()
        saved = {row['model'] for row in self._read().values() if row['base_url'] == base_url}
        if len(self.pending) >= 4:
            self.pending.pop(next(iter(self.pending)))
        token = secrets.token_urlsafe(24)
        self.pending[token] = (time.monotonic() + 600, base_url, key, frozenset(models))
        return {'discovery_id': token, 'base_url': base_url,
                'models': [{'id': model, 'added': model in saved} for model in models]}

    def add(self, token, models):
        self._expire()
        if not isinstance(token, str) or token not in self.pending:
            raise ValueError('模型列表已过期，请重新获取')
        if (not isinstance(models, list) or not 1 <= len(models) <= MAX_SAVED or
                not all(model_id(model) for model in models) or len(set(models)) != len(models)):
            raise ValueError('请选择至少一个模型，且不要重复')
        _, base_url, key, discovered = self.pending[token]
        if not set(models) <= discovered:
            raise ValueError('只能加入本次获取到的模型')
        with JSON_LOCK:
            data = self._read()
            known = {row['model']: name for name, row in data.items() if row['base_url'] == base_url}
            added = []
            for model in models:
                if model not in known:
                    name = 'custom-' + secrets.token_hex(16)
                    data[name] = {'base_url': base_url, 'model': model, 'api_key': key}
                    added.append(name)
            if len(data) > MAX_SAVED:
                raise ValueError(f'最多可保存 {MAX_SAVED} 个自定义模型')
            if added:
                try:
                    atomic_json(self.path, data, max_bytes=256 * 1024)
                except (OSError, ValueError, ToolFailure):
                    raise ValueError('无法保存本地模型配置') from None
        self.pending.pop(token, None)
        return {'added': len(added), 'profiles': added}

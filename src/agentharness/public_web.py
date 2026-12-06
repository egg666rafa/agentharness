"""Public HTTP GET via HTTPX; DNS validation + IP pinning on EVERY redirect.
No proxies, cookies, authentication, custom headers, or operator-local destinations.
"""
import asyncio
import ipaddress
import socket
import httpx
from .tools import ToolFailure

MAX_DOWNLOAD = 262144


def public_url(value):
    if not isinstance(value,str) or len(value)>3000 or any(ord(c)<33 for c in value) or '\\' in value:
        raise ToolFailure('path_denied','Expected a bounded public HTTP(S) URL without controls')
    try:
        url=httpx.URL(value)
        if url.scheme not in {'http','https'} or not url.host or url.userinfo or url.port not in (None,80,443):
            raise ValueError()
        host=url.host.casefold().rstrip('.')
        if host in {'localhost','metadata.google.internal'} or host.endswith(('.localhost','.local','.internal')) or '%' in host:
            raise ValueError()
        # Reject known non-public literals before allocating a browser/transport.
        # Hostnames still undergo full DNS validation and pinning on every request.
        try:
            literal = ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            if not routable_public(literal):
                raise ValueError()
        return url.copy_with(fragment=None)
    except (ValueError,httpx.InvalidURL):
        raise ToolFailure('path_denied','Only public HTTP(S), ports 80/443, no credentials/local names') from None


def routable_public(address):
    value=ipaddress.ip_address(address)
    if not value.is_global or value.is_multicast:
        return False
    if isinstance(value,ipaddress.IPv6Address):
        # Transition/translation forms can hide a private IPv4 destination.
        if value.ipv4_mapped is not None or value.sixtofour is not None or value.teredo is not None:
            return False
        if value in ipaddress.ip_network('64:ff9b::/96') or value in ipaddress.ip_network('64:ff9b:1::/48'):
            return False
    return True


async def resolve_public(url):
    host=url.host
    try:
        addresses=[str(ipaddress.ip_address(host))]
    except ValueError:
        try:
            records=await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
                host,url.port or (443 if url.scheme=='https' else 80),type=socket.SOCK_STREAM),timeout=8)
        except (OSError,TimeoutError):
            raise ToolFailure('network_error','Public hostname could not be resolved') from None
        addresses=list({record[4][0] for record in records})
    if not addresses or any(not routable_public(value) for value in addresses):
        raise ToolFailure('path_denied','Private, loopback, reserved and mixed public/private DNS targets are forbidden')
    return sorted(addresses,key=lambda s:(':' in s,s))[0]


async def download(value):
    url=public_url(value)
    redirects=[]
    for attempt in range(6):
        address=await resolve_public(url)
        pinned=url.copy_with(host=address)
        try:
            # Supplying an IP avoids a second DNS resolution (rebinding). Host and
            # TLS SNI retain the original hostname; TLS verification is NOT disabled.
            async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=15,
                    transport=httpx.AsyncHTTPTransport(retries=0,trust_env=False),
                    headers={'User-Agent':'AgentHarness/0.1 (public research tool)',
                             'Accept-Encoding':'identity'}) as client:
                async with client.stream('GET',pinned,headers={'Host':url.netloc.decode('ascii')},
                        extensions={'sni_hostname':url.raw_host.decode('ascii')}) as response:
                    if response.status_code in {301,302,303,307,308}:
                        location=response.headers.get('location')
                        if not location or attempt==5:
                            raise ToolFailure('network_error','Redirect missing or redirect limit reached')
                        redirects.append(str(url))
                        url=public_url(str(url.join(location)))
                        continue
                    if response.status_code>=400:
                        code='not_found' if response.status_code==404 else 'network_error'
                        raise ToolFailure(code,f'Public server returned HTTP {response.status_code}; no bypass attempted')
                    media=response.headers.get('content-type','').split(';',1)[0].strip().lower()
                    if media not in {'text/html','application/xhtml+xml','text/plain','application/json','application/pdf'}:
                        raise ToolFailure('unsupported_format','Only HTML, plain text, JSON and bounded PDF responses are supported')
                    if response.headers.get('content-encoding','identity').lower() not in {'identity',''}:
                        raise ToolFailure('unsupported_format','Compressed response refused by bounded-download policy')
                    data=bytearray();truncated=False
                    async for part in response.aiter_raw(chunk_size=8192):
                        room=MAX_DOWNLOAD-len(data)
                        data.extend(part[:room])
                        if len(part)>room:
                            truncated=True;break
                    return {'raw':bytes(data),'final_url':str(url),'content_type':media,
                            'download_truncated':truncated,'redirects':redirects,'encoding':response.encoding}
        except httpx.TimeoutException:
            raise ToolFailure('tool_timeout','Public HTTP request timed out') from None
        except (httpx.HTTPError,ValueError,UnicodeError):
            raise ToolFailure('network_error','Public HTTP request failed; raw network details suppressed') from None
    raise ToolFailure('network_error','Redirect limit reached')

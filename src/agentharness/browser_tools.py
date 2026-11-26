"""Project-owned Chromium, no user profile or direct browser network.

HTTP traffic is fulfilled through pinned, bounded HTTPX requests. A project-owned rejecting
proxy is the fail-closed backstop for traffic outside Playwright interception.
This is browser network confinement, NOT an arbitrary-code execution sandbox.
"""
import asyncio
import os
import json
from importlib.resources import files
from pathlib import Path
import uuid
import httpx
from . import public_web
from .tools import ToolFailure, check_no_links

PROJECT_ROOT=Path(__file__).resolve().parents[2]
DRIVER_START_LOCK=asyncio.Lock()
INTERACTIVE='a,button,input,textarea,select,[role="button"],[role="link"]'

class BrowserAdapter:
    def __init__(self,state):
        self.state=Path(state);self.driver=None;self.browser=None;self.context=None;self.page=None
        self.refs={};self.epoch=None;self.requests=0;self.received=0;self.blocked=[];self.tasks=set();self.deny_proxy=None
        self.total_requests=0;self.total_received=0
        self.last_status=None
        self.local_origins=frozenset(self._local_origin(v.strip()) for v in os.environ.get('AGENTHARNESS_BROWSER_LOCAL_ORIGINS','').split(',') if v.strip())

    @staticmethod
    def _local_origin(value):
        try:
            u=httpx.URL(value)
            if (u.scheme!='http' or u.host!='127.0.0.1' or not u.port or u.userinfo or u.query or u.fragment
                    or u.path not in {'','/'}):raise ValueError()
            return f'http://127.0.0.1:{u.port}'
        except (ValueError,httpx.InvalidURL):
            raise ToolFailure('invalid_configuration','Local browser origins must be exact http://127.0.0.1:PORT origins') from None

    def target(self,value):
        if len(value)>3000:raise ToolFailure('path_denied','URL exceeds limit')
        try:u=httpx.URL(value)
        except httpx.InvalidURL:raise ToolFailure('path_denied','Invalid browser URL') from None
        origin=f'{u.scheme}://{u.host}:{u.port or (443 if u.scheme=="https" else 80)}'
        if origin in self.local_origins and not u.userinfo:return u,True
        return public_web.public_url(value),False

    def note_block(self,code):
        if len(self.blocked)<20:self.blocked.append(code)

    async def route(self,route):
        try:
            request=route.request
            if request.frame.page!=self.page:raise ToolFailure('path_denied','Additional pages are disabled')
            url,local=self.target(request.url)
            self.requests+=1;self.total_requests+=1
            if self.requests>100 or self.total_requests>400:raise ToolFailure('input_limit','Page request budget exceeded')
            if request.method not in ({'GET','HEAD','POST'} if local else {'GET','HEAD'}):
                raise ToolFailure('permission_denied','Public mutations and unsupported local methods are disabled')
            body=request.post_data_buffer or b''
            if len(body)>65536:raise ToolFailure('input_limit','Browser form body exceeds limit')
            address='127.0.0.1' if local else await public_web.resolve_public(url)
            pinned=url.copy_with(host=address)
            headers={'Host':url.netloc.decode('ascii'),'Accept-Encoding':'identity','User-Agent':'AgentHarness browser/0.1'}
            for key in ('accept','accept-language','content-type'):
                if key in request.headers:headers[key]=request.headers[key]
            async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=12,
                    transport=httpx.AsyncHTTPTransport(trust_env=False,retries=0)) as client:
                async with client.stream(request.method,pinned,content=body,headers=headers,
                        extensions={'sni_hostname':url.raw_host.decode('ascii')}) as response:
                    if response.headers.get('content-encoding','identity').lower() not in {'','identity'}:
                        raise ToolFailure('unsupported_format','Compressed browser resource refused')
                    data=bytearray()
                    async for part in response.aiter_raw(chunk_size=8192):
                        data.extend(part);self.received+=len(part);self.total_received+=len(part)
                        if len(data)>2*1024*1024 or self.received>8*1024*1024 or self.total_received>32*1024*1024:
                            raise ToolFailure('input_limit','Browser resource/page byte budget exceeded')
                    # No server cookies, auth negotiation, redirects to unchecked URLs or downloads.
                    # Redirect Location is fulfilled as-is; the next request is validated afresh.
                    safe={k:v for k,v in response.headers.items() if k in {
                        'content-type','location','content-security-policy','x-content-type-options',
                        'access-control-allow-origin','access-control-allow-methods','access-control-allow-headers'}}
                    safe['cache-control']='no-store'
                    await route.fulfill(status=response.status_code,headers=safe,body=bytes(data))
        except asyncio.CancelledError:
            raise
        except ToolFailure as exc:
            self.note_block(exc.code);await route.abort('blockedbyclient')
        except Exception:
            self.note_block('network_error');await route.abort('failed')

    async def _route(self,route):
        task=asyncio.current_task();self.tasks.add(task)
        try:await self.route(route)
        finally:self.tasks.discard(task)

    async def start(self):
        if self.page and not self.page.is_closed():return
        from playwright.async_api import async_playwright, Error as PlaywrightError
        try:
            self.state.mkdir(parents=True,exist_ok=True)
            temp=check_no_links(self.state/'browser-temp');temp.mkdir(exist_ok=True)
            # No user browser path, extension, storage_state or profile is accepted.
            cache=check_no_links(PROJECT_ROOT/'tmp/playwright-browsers')
            manifest=json.loads((files('playwright')/'driver/package/browsers.json').read_text(encoding='utf-8'))
            revision=next(v['revision'] for v in manifest['browsers'] if v['name']=='chromium-headless-shell')
            directory=cache/('chromium_headless_shell-'+revision)
            executables=list(directory.glob('chrome-headless-shell-win64/chrome-headless-shell.exe')) if os.name=='nt' else list(directory.glob('chrome-linux/headless_shell'))
            if not executables:raise ToolFailure('browser_unavailable','Install project Chromium with PLAYWRIGHT_BROWSERS_PATH on D; no system browser fallback')
            executable=check_no_links(executables[-1])
            env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC'}}
            env.update({'TEMP':str(temp),'TMP':str(temp),'HOME':str(temp),'USERPROFILE':str(temp)})
            # Playwright's own driver creates profiles/artifacts using its startup TEMP,
            # separately from Chromium's env. Route those project-owned caches to D too.
            async with DRIVER_START_LOCK:
                variables={'TEMP':str(temp),'TMP':str(temp),'TMPDIR':str(temp),'PLAYWRIGHT_BROWSERS_PATH':str(cache)}
                previous={k:os.environ.get(k) for k in variables}
                try:
                    os.environ.update(variables)
                    starting=asyncio.create_task(async_playwright().start())
                    try:self.driver=await asyncio.shield(starting)
                    except asyncio.CancelledError:
                        self.driver=await starting
                        raise
                finally:
                    for k,value in previous.items():
                        if value is None:os.environ.pop(k,None)
                        else:os.environ[k]=value
            self.deny_proxy=await asyncio.start_server(lambda reader,writer:writer.close(),'127.0.0.1',0)
            proxy_port=self.deny_proxy.sockets[0].getsockname()[1]
            self.browser=await self.driver.chromium.launch(executable_path=str(executable),headless=True,chromium_sandbox=True,timeout=10000,
                env=env,downloads_path=str(temp),proxy={'server':f'http://127.0.0.1:{proxy_port}','bypass':'<-loopback>'},
                args=['--enable-automation','--disable-background-networking','--disable-component-update','--disable-quic','--no-pings','--dns-prefetch-disable',
                      '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
                      '--force-webrtc-ip-handling-policy=disable_non_proxied_udp'])
            self.context=await self.browser.new_context(viewport={'width':900,'height':650},service_workers='block',
                accept_downloads=False,permissions=[],ignore_https_errors=False)
            await self.context.route('**/*',self._route)
            async def close_socket(socket):
                self.note_block('websocket_disabled')
                await socket.close()
            await self.context.route_web_socket('**/*',close_socket)
            self.page=await self.context.new_page()
            self.context.on('page',lambda page:page.close())
            self.page.set_default_timeout(5000)
            def response_seen(response):
                if response.request.is_navigation_request() and response.frame==self.page.main_frame:
                    self.last_status=response.status
            self.page.on('response',response_seen)
            self.page.on('dialog',lambda dialog:dialog.dismiss())
            self.page.on('download',lambda download:download.cancel())
        except PlaywrightError:
            await self.close()
            raise ToolFailure('browser_sandbox_unavailable','Chromium failed to start with required native sandbox. No unsandboxed fallback was used; verify the Windows/platform environment before browser interaction') from None
        except BaseException:
            await self.close();raise

    async def clear_refs(self):
        previous,self.refs=self.refs,{}
        for element in previous.values():
            try:await element.dispose()
            except Exception:pass # page may have navigated/closed; refs are already invalidated

    async def close(self):
        await self.clear_refs();self.epoch=None
        pending=list(self.tasks)
        for task in pending:task.cancel()
        if pending:await asyncio.gather(*pending,return_exceptions=True)
        try:
            if self.browser:await self.browser.close()
        finally:
            self.browser=self.context=self.page=None
            if self.driver:
                driver,self.driver=self.driver,None
                try:await driver.stop()
                finally:
                    if self.deny_proxy:
                        self.deny_proxy.close();await self.deny_proxy.wait_closed();self.deny_proxy=None

    async def require_page(self):
        if not self.page or self.page.is_closed():
            raise ToolFailure('browser_session_lost','Browser is not running in this run. Navigate explicitly; prior clicks are never replayed')
        self.target(self.page.url)

    async def snapshot(self):
        await self.require_page()
        await self.clear_refs();self.epoch=uuid.uuid4().hex[:12]
        text=await self.page.evaluate('() => (document.body?.innerText || "").slice(0,12001)')
        array=await self.page.evaluate_handle('selector => Array.from(document.querySelectorAll(selector)).filter(e=>e.getClientRects().length).slice(0,61)',INTERACTIVE)
        try:
            descriptors=await array.evaluate('els => els.map(e=>({tag:e.tagName.toLowerCase(),type:e.type||"",text:(e.innerText||e.getAttribute("aria-label")||e.getAttribute("placeholder")||e.name||"").slice(0,180),disabled:!!e.disabled}))')
            properties=await array.get_properties()
            for index,descriptor in enumerate(descriptors[:60]):
                ref=self.epoch+'-'+str(index);descriptor['ref']=ref
                self.refs[ref]=properties[str(index)].as_element()
        finally:await array.dispose()
        return {'url':self.page.url,'http_status':self.last_status,'title':(await self.page.title())[:300],'text':text[:12000],
                'elements':descriptors[:60],'snapshot_id':self.epoch,'truncated':len(text)>12000 or len(descriptors)>60,
                'blocked_requests':list(self.blocked),'resource_usage':{'requests':self.requests,'received_bytes':self.received},'source_untrusted':True,'cookies_supported':False,
                'session_scope':'current run only; no automatic browser reconstruction after resume'}

    async def execute(self,name,args):
        try:
            if name=='browser_close':
                await self.close();return {'closed':True}
            if name=='browser_navigate':
                url,_=self.target(args['url'])
                await self.start();await self.clear_refs();self.requests=self.received=0;self.blocked=[];self.last_status=None
                await self.page.goto(str(url),wait_until='domcontentloaded',timeout=15000)
                return await self.snapshot()
            await self.require_page()
            if name=='browser_snapshot':return await self.snapshot()
            if name=='browser_screenshot':
                raw=await self.page.screenshot(type='jpeg',quality=65,full_page=False,timeout=8000)
                return {'raw':raw,'width':900,'height':650,'full_page':False}
            element=self.refs.get(args['ref'])
            if element is None:raise ToolFailure('stale_snapshot','Use an element ref from the latest snapshot')
            descriptor=await element.evaluate('(e)=>({type:e.type||"",tag:e.tagName.toLowerCase(),href:e.getAttribute("href")||""})')
            if descriptor['type'] in {'password','file','hidden'}:
                raise ToolFailure('permission_denied','Password/file/hidden inputs are not supported')
            if descriptor['href']:
                href=await element.get_attribute('href')
                self.target(str(httpx.URL(self.page.url).join(href)))
            if name=='browser_fill':
                if descriptor['tag'] not in {'input','textarea'}:raise ToolFailure('invalid_arguments','Fill requires an ordinary text input or textarea')
                await element.fill(args['value'])
            elif name=='browser_click':await element.click(no_wait_after=True)
            else:raise ToolFailure('unknown_tool','Unknown browser action')
            return await self.snapshot()
        except (asyncio.CancelledError,ToolFailure):raise
        except Exception as exc:
            from playwright.async_api import TimeoutError as BrowserTimeout
            if name=='browser_navigate' and isinstance(exc,BrowserTimeout):
                await self.close()
                raise ToolFailure('web_source_unavailable','浏览器导航超时，已关闭当前浏览器；没有重放。可更换已授权工具或来源，不得把未读页面当作证据。') from None
            # Do not retry a click or serialize raw URLs/browser diagnostics.
            raise ToolFailure('browser_error','Browser action failed; outcome may be uncertain. Inspect with a fresh snapshot, do not automatically repeat') from None

"""Real Pillow/SDK integration; native browser tests require an independent sandbox preflight.
Protocol doubles and environment-blocked interactions are explicitly distinguished.
"""
import asyncio
import base64
from dataclasses import replace
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
from types import SimpleNamespace
import threading
import pytest
from PIL import Image
from agentharness.browser_tools import BrowserAdapter
from agentharness.capabilities import fixed_worker
from agentharness.config import ModelConfig, Limits
from agentharness.control import RunControl
from agentharness.dispatcher import ToolDispatcher
from agentharness.image_inputs import ImageStore
from agentharness.provider import ChatCompletionsProvider, ProviderFailure
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure, snapshot
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, call, tool_reply, final


def png(size=(100,80),color='red'):
    b=io.BytesIO();Image.new('RGB',size,color).save(b,format='PNG');return b.getvalue()

@pytest.fixture(scope='session')
def browser_probe(tmp_path_factory):
    """Independent OFFICIAL Playwright blank launch, not the adapter under test.
    A known missing native-sandbox precondition is BLOCKED, never an interaction pass.
    Unexpected preflight failures still fail tests instead of being hidden as skips.
    """
    import subprocess,sys,os
    from importlib.resources import files
    from agentharness.browser_tools import PROJECT_ROOT
    root=tmp_path_factory.mktemp('native-browser-probe')
    manifest=json.loads((files('playwright')/'driver/package/browsers.json').read_text(encoding='utf-8'))
    revision=next(v['revision'] for v in manifest['browsers'] if v['name']=='chromium-headless-shell')
    binary=PROJECT_ROOT/'tmp/playwright-browsers'/('chromium_headless_shell-'+revision)/('chrome-headless-shell-win64/chrome-headless-shell.exe' if os.name=='nt' else 'chrome-linux/headless_shell')
    assert binary.is_file(),'Install project-owned Chromium before running browser integration tests'
    script=r"""
import asyncio,json,sys
from playwright.async_api import async_playwright
async def main():
 result={'native_sandbox':True,'blank_only':True,'public_navigation':'NOT_RUN'}
 try:
  async with async_playwright() as p:
   b=await p.chromium.launch(executable_path=sys.argv[1],chromium_sandbox=True,headless=True,timeout=10000,
                            proxy={'server':'http://127.0.0.1:9','bypass':'<-loopback>'})
   await b.close();result['status']='READY'
 except Exception as exc:result.update(status='BLOCKED',error_type=type(exc).__name__)
 print(json.dumps(result))
asyncio.run(main())
"""
    allowed={'SYSTEMROOT','WINDIR','COMSPEC','PATH','SYSTEMDRIVE','USERPROFILE','APPDATA','LOCALAPPDATA','HOMEDRIVE','HOMEPATH','OS'}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed};env.update(TEMP=str(root),TMP=str(root),TMPDIR=str(root),PYTHONUTF8='1')
    process=subprocess.run([sys.executable,'-I','-c',script,str(binary)],env=env,cwd=PROJECT_ROOT,capture_output=True,timeout=30)
    assert process.returncode==0,'Independent native-browser probe did not complete'
    report=json.loads(process.stdout);(root/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    assert report['status']=='READY' or report.get('error_type')=='TargetClosedError',report
    return report

@pytest.fixture
def browser_environment(browser_probe):
    if browser_probe['status']!='READY':
        pytest.skip('BLOCKED: independent native-sandbox blank launch TargetClosedError; browser interactions NOT_RUN, no --no-sandbox fallback')


@pytest.fixture
def setup(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'run/artifacts';outputs.mkdir(parents=True)
    workspace=tmp_path/'workspace';workspace.mkdir();(workspace/'picture.png').write_bytes(png())
    control=RunControl();tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,workspace,control=control)
    dispatcher=ToolDispatcher(tools,tools.policy,control);dispatcher.capabilities.vision_available=True
    return dispatcher,workspace,inputs

async def invoke(d,name,**args):
    return (await d.execute_async(name,json.dumps(args,ensure_ascii=False),30)).result

@pytest.mark.parametrize('fmt,suffix',[('PNG','.png'),('JPEG','.jpg'),('WEBP','.webp')])
def test_real_image_decode_normalize(setup,fmt,suffix):
    d,w,_=setup;b=io.BytesIO();Image.new('RGB',(900,700),'red').save(b,format=fmt);(w/('source'+suffix)).write_bytes(b.getvalue())
    r=asyncio.run(invoke(d,'read_image',path='workspace/source'+suffix));assert r['ok'],r
    data=r['data'];assert data['width']==512 and data['height']<=512 and data['metadata_removed'] and data['resized']
    p=d.capabilities.images.root/(data['image_ref']+'.png');assert p.is_file()
    with Image.open(p) as image:assert image.format=='PNG' and image.getpixel((20,20))[0]>200
    assert 'base64' not in json.dumps(r)

@pytest.mark.parametrize('raw',[b'bad',b'\x89PNG\r\n\x1a\n',png()[:45]])
def test_damaged_image_explicit_failure(setup,raw):
    d,w,_=setup;(w/'bad.png').write_bytes(raw)
    r=asyncio.run(invoke(d,'read_image',path='workspace/bad.png'));assert not r['ok'] and r['error']['code']=='unsupported_format'

@pytest.mark.parametrize('path',['workspace/.env','workspace/../secret.png','C:/user.png','workspace/missing.png'])
def test_image_path_boundary(setup,path):
    d,_,_=setup;r=asyncio.run(invoke(d,'read_image',path=path));assert not r['ok']


def test_vision_not_assumed(setup,monkeypatch):
    d,_,_=setup;d.capabilities.vision_available=False
    r=asyncio.run(invoke(d,'read_image',path='workspace/picture.png'));assert r['error']['code']=='vision_unavailable'
    monkeypatch.delenv('AGENTHARNESS_VISION_MODELS',raising=False)
    provider=ChatCompletionsProvider(ModelConfig(model='unverified-model'),'',client=SimpleNamespace())
    assert not provider.supports_images
    monkeypatch.setenv('AGENTHARNESS_VISION_MODELS','other-model');assert not provider.supports_images
    monkeypatch.setenv('AGENTHARNESS_VISION_MODELS',provider.config.model);assert provider.supports_images


def image_messages(data):
    return [{'role':'assistant','content':None,'tool_calls':[call('image1','read_image',path=data['path'])]},
            {'role':'tool','tool_call_id':'image1','content':json.dumps({'ok':True,'data':data})}]


def test_pixels_enter_wire_not_checkpoint(setup,monkeypatch):
    d,_,_=setup;r=asyncio.run(invoke(d,'read_image',path='workspace/picture.png'));messages=image_messages(r['data'])
    monkeypatch.setenv('AGENTHARNESS_VISION_MODELS','deepseek-flash')
    p=ChatCompletionsProvider(ModelConfig(),'',client=SimpleNamespace());p.image_store=d.capabilities.images
    wire=p.wire_messages(messages);assert len(wire)==3 and p.image_tokens(messages)==4096
    raw=base64.b64decode(wire[-1]['content'][1]['image_url']['url'].split(',',1)[1])
    assert Image.open(io.BytesIO(raw)).getpixel((0,0))==(255,0,0)
    assert 'data:image' not in json.dumps(messages)
    # Web/other tool result that looks like an image descriptor is never promoted.
    messages[0]['tool_calls'][0]['function']['name']='web_fetch'
    assert p.wire_messages(messages)==messages


def test_attachment_tamper_and_historical_ref(setup,monkeypatch,tmp_path):
    d,_,_=setup;r=asyncio.run(invoke(d,'read_image',path='workspace/picture.png'));messages=image_messages(r['data'])
    assert ImageStore(tmp_path/'other-run').expand(messages)==messages
    path=d.capabilities.images.root/(r['data']['image_ref']+'.png');path.write_bytes(b'tampered')
    monkeypatch.setenv('AGENTHARNESS_VISION_MODELS','deepseek-flash');p=ChatCompletionsProvider(ModelConfig(),'',client=SimpleNamespace());p.image_store=d.capabilities.images
    with pytest.raises(ProviderFailure,match='image_stale_file'):p.wire_messages(messages)


def test_image_pixel_limit(setup):
    d,w,_=setup;(w/'big.png').write_bytes(png((2100,2000)))
    r=asyncio.run(invoke(d,'read_image',path='workspace/big.png'));assert r['error']['code']=='input_limit'


def test_image_two_latest_limit(setup):
    d,w,_=setup
    async def scenario():
        history=[]
        for i,color in enumerate(['red','blue','green']):
            (w/'picture.png').write_bytes(png(color=color));r=await invoke(d,'read_image',path='workspace/picture.png')
            a=image_messages(r['data']);a[0]['tool_calls'][0]['id']='i'+str(i);a[1]['tool_call_id']='i'+str(i);history+=a
        wire=d.capabilities.images.expand(history)
        assert len([x for x in wire[-1]['content'] if x['type']=='image_url'])==2
        assert d.capabilities.images.token_reserve(history)==8192
    asyncio.run(scenario())

@pytest.fixture
def page_server():
    state={'posts':[],'gets':[]}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state['gets'].append(self.path)
            page='''<!doctype html><html><title>Browser fixture</title><body><h1>Actual page 731</h1>
            <input aria-label="Name" id="name"><button id="go" onclick="document.querySelector('#result').textContent='Hello '+document.querySelector('#name').value">Show</button>
            <p id="result">Before click</p><input type="password" aria-label="Forbidden">
            <button onclick="fetch('/post',{method:'POST',body:'verified'})">Post</button>
            <a href="file:///C:/Windows/win.ini">Forbidden file</a>
            <script>fetch('http://127.0.0.1:1/forbidden').catch(()=>{});new WebSocket('ws://127.0.0.1:1/forbidden');</script>
            </body></html>'''
            raw=page.encode();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Set-Cookie','credential=never-forward');self.end_headers();self.wfile.write(raw)
        def do_POST(self):
            state['posts'].append(self.rfile.read(int(self.headers.get('Content-Length',0))))
            self.send_response(200);self.end_headers();self.wfile.write(b'actual-post')
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    yield f'http://127.0.0.1:{server.server_port}',state
    server.shutdown();server.server_close();thread.join()

@pytest.mark.parametrize('url',['http://127.0.0.1:1','http://localhost:80','http://10.0.0.1','http://169.254.169.254','file:///C:/x','https://user:pass@example.com','http://[::1]','https://example.com:999'])
def test_browser_url_boundary(tmp_path,url):
    b=BrowserAdapter(tmp_path)
    async def scenario():
        with pytest.raises(ToolFailure):await b.execute('browser_navigate',{'url':url})
        assert b.browser is None
    asyncio.run(scenario())

@pytest.mark.parametrize('value',['http://localhost:1234','http://127.0.0.1:1234/path','http://0.0.0.0:1234','http://127.0.0.1:1234?key=x','http://127.0.0.1:1234#x'])
def test_invalid_local_origin(tmp_path,monkeypatch,value):
    monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',value)
    with pytest.raises(ToolFailure,match='exact http'):BrowserAdapter(tmp_path)


def test_real_browser_actions_screenshot_and_boundaries(setup,page_server,monkeypatch,browser_environment):
    d,_,_=setup;origin,state=page_server;monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',origin)
    async def scenario():
        try:
            r=await invoke(d,'browser_navigate',url=origin);assert r['ok'],r
            data=r['data'];assert 'Actual page 731' in data['text'] and data['title']=='Browser fixture'
            refs={e['text']:e['ref'] for e in data['elements']}
            r=await invoke(d,'browser_fill',ref=refs['Name'],value='真实填写');assert r['ok'],r
            old=await invoke(d,'browser_click',ref=refs['Show']);assert old['error']['code']=='stale_snapshot'
            refs={e['text']:e['ref'] for e in r['data']['elements']}
            r=await invoke(d,'browser_click',ref=refs['Show']);assert r['ok'] and 'Hello 真实填写' in r['data']['text'],r
            refs={e['text']:e['ref'] for e in r['data']['elements']}
            denied=await invoke(d,'browser_fill',ref=refs['Forbidden'],value='no');assert denied['error']['code']=='permission_denied'
            denied=await invoke(d,'browser_click',ref=refs['Forbidden file']);assert denied['error']['code']=='path_denied'
            r=await invoke(d,'browser_screenshot',path='outputs/screen.jpg');assert r['ok'],r
            artifact=d.tools.outputs/'screen.jpg';assert Image.open(artifact).size==(900,650)
            assert snapshot(d.tools.outputs,allow_binary=True)['screen.jpg']==hashlib.sha256(artifact.read_bytes()).hexdigest()
            exists=await invoke(d,'browser_screenshot',path='outputs/screen.jpg');assert exists['error']['code']=='already_exists'
            for path in ['work/s.jpg','outputs/s.png','outputs/../a.jpg']:
                denied=await invoke(d,'browser_screenshot',path=path);assert not denied['ok']
            await asyncio.sleep(.1)
            assert 'path_denied' in d.capabilities.browser.blocked
            assert await d.capabilities.browser.context.cookies()==[]
            assert not any('forbidden' in x for x in state['gets'])
            await invoke(d,'browser_close')
            r=await invoke(d,'browser_snapshot');assert r['error']['code']=='browser_session_lost'
        finally:await d.capabilities.close()
    asyncio.run(scenario())


def test_local_post_real_only_exact_origin(setup,page_server,monkeypatch,browser_environment):
    d,_,_=setup;origin,state=page_server;monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',origin)
    async def scenario():
        try:
            r=await invoke(d,'browser_navigate',url=origin);ref=next(e['ref'] for e in r['data']['elements'] if e['text']=='Post')
            r=await invoke(d,'browser_click',ref=ref);assert r['ok'],r
            for _ in range(30):
                if state['posts']:break
                await asyncio.sleep(.03)
            assert state['posts']==[b'verified']
        finally:await d.capabilities.close()
    asyncio.run(scenario())


def test_browser_cancellation_and_deadline_cleanup(setup,monkeypatch):
    d,_,_=setup
    class FakeBrowser:
        closed=False
        async def execute(self,*a):await asyncio.sleep(60)
        async def close(self):self.closed=True
    b=FakeBrowser();d.capabilities.browser=b
    async def deadline(factory,timeout):
        try:return await asyncio.wait_for(factory(),.01)
        except asyncio.TimeoutError:raise TimeoutError()
    monkeypatch.setattr(d.control,'wait',deadline)
    r=asyncio.run(invoke(d,'browser_snapshot'));assert r['error']['code']=='tool_timeout' and b.closed


def test_runtime_true_attachment_and_no_persisted_base64(setup,tmp_path,monkeypatch):
    d,w,inputs=setup
    class PixelProvider(ScriptedProvider):
        supports_images=True
        def image_tokens(self,messages):return self.image_store.token_reserve(messages)
        async def complete(self,messages,tools,max_tokens,timeout):
            if self.requests:
                wire=self.image_store.expand(messages);assert wire[-1]['content'][1]['type']=='image_url'
            return await super().complete(messages,tools,max_tokens,timeout)
    p=PixelProvider([tool_reply(call('r','read_image',path='workspace/picture.png')),final('pixels received')])
    result=asyncio.run(Runtime(p,inputs,tmp_path/'runtime',task=get_task('chat'),workspace=w,live=False).run())
    assert result['state']=='COMPLETED',result
    for file in ['messages.json','checkpoint.json','events.jsonl']:
        assert 'data:image' not in (tmp_path/'runtime'/file).read_text(encoding='utf-8')
    events=[json.loads(line) for line in (tmp_path/'runtime/events.jsonl').read_text(encoding='utf-8').splitlines()]
    assert any(e.get('image_token_reserve')==4096 for e in events)


def test_runtime_image_reservation_enforces_budget(setup,tmp_path):
    _,w,inputs=setup
    class P(ScriptedProvider):
        supports_images=True
        def image_tokens(self,messages):return 100000 if self.image_store.selected(messages) else 0
        async def complete(self,messages,tools,max_tokens,timeout):
            self.sent_image_reserves=getattr(self,'sent_image_reserves',[])+[self.image_tokens(messages)]
            return await super().complete(messages,tools,max_tokens,timeout)
    p=P([tool_reply(call('r','read_image',path='workspace/picture.png'))])
    run=tmp_path/'budget'
    r=asyncio.run(Runtime(p,inputs,run,task=get_task('chat'),workspace=w,live=False).run())
    # The original read_image request ran. Context overflow stops locally;
    # neither a second worker nor a diagnosis request should go out.
    assert r['reason']=='context_budget' and r['model_calls']==len(p.requests)==1,r
    assert r['failure_report']['source']=='host'
    assert p.sent_image_reserves==[0]
    assert sorted(f.name for f in (run/'request_contexts').glob('*.json'))==['0001.json']

@pytest.mark.parametrize('method',['GET','HEAD'])
def test_public_browser_transport_pins_ip_strips_auth(setup,monkeypatch,method):
    import httpx
    import agentharness.browser_tools as module
    d,_,_=setup;b=BrowserAdapter(d.capabilities.state);b.page=object();seen={}
    async def resolve(url):seen['hostname']=url.host;return '93.184.216.34'
    monkeypatch.setattr(module.public_web,'resolve_public',resolve)
    class Response:
        status_code=200
        headers={'content-type':'text/html','set-cookie':'secret=not-forwarded','www-authenticate':'Basic'}
        async def aiter_raw(self,chunk_size):yield b'actual bytes'
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
    class Client:
        def __init__(self,**kwargs):seen['client']=kwargs
        async def __aenter__(self):return self
        async def __aexit__(self,*args):await seen['client']['transport'].aclose()
        def stream(self,method,url,**kwargs):seen.update(method=method,url=str(url),wire=kwargs);return Response()
    monkeypatch.setattr(module.httpx,'AsyncClient',Client)
    request=SimpleNamespace(frame=SimpleNamespace(page=b.page),url='https://example.com/data',method=method,
                            post_data_buffer=None,headers={'authorization':'secret','cookie':'secret','accept':'text/html'})
    class Route:
        async def fulfill(self,**kwargs):seen['response']=kwargs
        async def abort(self,*args):seen['aborted']=True
    route=Route();route.request=request;asyncio.run(b.route(route))
    assert seen['hostname']=='example.com' and seen['url']=='https://93.184.216.34/data'
    assert seen['wire']['headers']['Host']=='example.com'
    assert seen['wire']['extensions']['sni_hostname']=='example.com'
    assert not {'cookie','authorization'}&set(seen['wire']['headers'])
    assert seen['client']['trust_env'] is False and seen['client']['follow_redirects'] is False
    assert 'set-cookie' not in seen['response']['headers'] and seen['response']['body']==b'actual bytes'

@pytest.mark.parametrize('method',['POST','PUT','DELETE','CONNECT'])
def test_public_browser_mutation_not_dispatched(tmp_path,method):
    b=BrowserAdapter(tmp_path);b.page=object();seen=[]
    class Route:
        request=SimpleNamespace(frame=SimpleNamespace(page=b.page),url='https://example.com/',method=method)
        async def abort(self,code):seen.append(code)
    asyncio.run(b.route(Route()));assert seen==['blockedbyclient'] and 'permission_denied' in b.blocked


def test_fail_closed_proxy_blocks_unintercepted_local_network(setup,page_server,monkeypatch,browser_environment):
    d,_,_=setup;origin,state=page_server;monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',origin)
    async def scenario():
        try:
            r=await invoke(d,'browser_navigate',url=origin);assert r['ok'],r
            b=d.capabilities.browser;before=len(state['gets'])
            await b.context.unroute('**/*')
            # Even with all routes removed, Chromium must NOT connect directly.
            with pytest.raises(Exception):await b.page.goto(origin+'/must-not-reach',timeout=3000)
            assert len(state['gets'])==before
        finally:await d.capabilities.close()
    asyncio.run(scenario())


def test_missing_current_image_attachment_fails_not_silent(setup):
    d,_,_=setup;r=asyncio.run(invoke(d,'read_image',path='workspace/picture.png'));messages=image_messages(r['data'])
    (d.capabilities.images.root/(r['data']['image_ref']+'.png')).unlink()
    with pytest.raises(ToolFailure,match='missing'):d.capabilities.images.expand(messages)


def test_image_exif_removed_and_orientation_actual(setup):
    d,w,_=setup;im=Image.new('RGB',(80,120),'blue');exif=Image.Exif();exif[274]=6;exif[315]='DO-NOT-RETAIN'
    im.save(w/'orientation.jpg',exif=exif)
    r=asyncio.run(invoke(d,'read_image',path='workspace/orientation.jpg'));assert r['ok'],r
    raw=(d.capabilities.images.root/(r['data']['image_ref']+'.png')).read_bytes();assert b'DO-NOT-RETAIN' not in raw
    with Image.open(io.BytesIO(raw)) as image:assert image.size==(120,80) and not image.getexif()

@pytest.mark.parametrize('stream',[False,True])
def test_actual_sdk_multimodal_custom_function_wire(setup,monkeypatch,stream):
    import httpx
    from openai import AsyncOpenAI
    d,_,_=setup;result=asyncio.run(invoke(d,'read_image',path='workspace/picture.png'));messages=image_messages(result['data'])
    monkeypatch.delenv('AGENTHARNESS_VISION_MODELS',raising=False)
    captured=[]
    def handler(request):
        captured.append(json.loads(request.content))
        if not stream:
            return httpx.Response(200,json={'id':'test','object':'chat.completion','created':0,'model':'gpt-6.1-sol',
                'choices':[{'index':0,'message':{'role':'assistant','content':'received pixels'},'finish_reason':'stop'}]})
        data={'id':'test','object':'chat.completion.chunk','created':0,'model':'gpt-6.1-sol',
              'choices':[{'index':0,'delta':{'content':'received pixels'},'finish_reason':'stop'}]}
        return httpx.Response(200,headers={'content-type':'text/event-stream'},content=('data: '+json.dumps(data)+'\n\ndata: [DONE]\n\n').encode())
    async def scenario():
        client=AsyncOpenAI(api_key='offline-test-only',base_url='https://api.yunsuisui.top/v1',http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        p=ChatCompletionsProvider(ModelConfig(model='gpt-6.1-sol',base_url='https://api.yunsuisui.top/v1'),'',client=client)
        p.image_store=d.capabilities.images
        try:
            if stream:r=await p.complete_stream(messages,d.specs,100,10,lambda text:None)
            else:r=await p.complete(messages,d.specs,100,10)
            assert r.message['content']=='received pixels'
        finally:await p.close()
    asyncio.run(scenario());wire=captured[0]
    assert all(t['type']=='function' for t in wire['tools'])
    assert wire['messages'][-1]['content'][1]['type']=='image_url' and wire['messages'][-1]['content'][1]['image_url']['url'].startswith('data:image/png;base64,')
    assert 'data:image' not in json.dumps(messages)


def test_offloaded_image_manifest_still_attaches(setup,tmp_path):
    from agentharness.context import ContextSettings
    _,w,inputs=setup
    class P(ScriptedProvider):
        supports_images=True
        def image_tokens(self,messages):return self.image_store.token_reserve(messages)
        async def complete(self,messages,tools,max_tokens,timeout):
            if self.requests:
                assert self.image_store.expand(messages)[-1]['content'][1]['type']=='image_url'
            return await super().complete(messages,tools,max_tokens,timeout)
    p=P([tool_reply(call('r','read_image',path='workspace/picture.png')),final('actual attachment after offload')])
    r=asyncio.run(Runtime(p,inputs,tmp_path/'offloaded',task=get_task('chat'),workspace=w,live=False,
                        context_settings=ContextSettings(spill_chars=100)).run())
    assert r['state']=='COMPLETED',r


def test_real_browser_runtime_cleanup_and_cross_turn_image(setup,page_server,monkeypatch,tmp_path,browser_environment):
    _,w,inputs=setup;origin,_=page_server;monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',origin)
    class P(ScriptedProvider):
        supports_images=True
        def image_tokens(self,messages):return self.image_store.token_reserve(messages)
        async def complete(self,messages,tools,max_tokens,timeout):
            index=len(self.requests)
            if index==0:reply=tool_reply(call('nav','browser_navigate',url=origin))
            elif index in {1,2}:
                data=json.loads(messages[-1]['content'])['data'];text='Name' if index==1 else 'Show'
                ref=next(e['ref'] for e in data['elements'] if e['text']==text)
                reply=tool_reply(call('fill','browser_fill',ref=ref,value='Runtime') if index==1 else call('click','browser_click',ref=ref))
            elif index==3:
                assert 'Hello Runtime' in json.loads(messages[-1]['content'])['data']['text']
                reply=tool_reply(call('screen','browser_screenshot',path='outputs/runtime.jpg'))
            elif index==4:reply=tool_reply(call('pixels','read_image',path='outputs/runtime.jpg'))
            else:
                assert self.image_store.expand(messages)[-1]['content'][1]['type']=='image_url';reply=final('runtime chain complete')
            self.replies.append(reply)
            return await super().complete(messages,tools,max_tokens,timeout)
    p=P([]);run1=tmp_path/'browser-runtime';runtime=Runtime(p,inputs,run1,task=get_task('chat'),workspace=w,live=False)
    result=asyncio.run(runtime.run());assert result['state']=='COMPLETED',result
    assert runtime.dispatcher.capabilities.browser is None
    cp=json.loads((run1/'checkpoint.json').read_text(encoding='utf-8'));assert 'runtime.jpg' in cp['output_hashes']
    turn='a'*32;sources={turn:{'root':str(run1/'artifacts'),'files':cp['output_hashes']}}
    class Reader(ScriptedProvider):supports_images=True
    p2=Reader([tool_reply(call('historical','read_image',path=f'artifacts/{turn}/runtime.jpg')),final('read history actual pixels')])
    result=asyncio.run(Runtime(p2,inputs,tmp_path/'image-turn2',task=get_task('chat'),workspace=w,artifact_sources=sources,live=False).run())
    assert result['state']=='COMPLETED',result


def test_uncertain_browser_click_never_replayed(setup,tmp_path):
    from agentharness.control import RunPaused
    from agentharness.persistence import load_checkpoint
    _,w,inputs=setup;run=tmp_path/'uncertain-click'
    def pause(event):
        if event['type']=='tool_started':raise RunPaused()
    p=ScriptedProvider([tool_reply(call('click','browser_click',ref='a'*12+'-0'))])
    r=asyncio.run(Runtime(p,inputs,run,task=get_task('chat'),workspace=w,live=False,on_event=pause).run())
    assert r['state']=='PAUSED' and load_checkpoint(run)['phase']=='tool_inflight'
    resumed=ScriptedProvider([]);result=asyncio.run(Runtime.from_checkpoint(resumed,run).run())
    assert result['state']=='WAITING_USER' and result['reason']=='uncertain_tool_outcome' and not resumed.requests


def test_screenshot_existing_web_download_route(tmp_path,page_server,monkeypatch,browser_environment):
    from agentharness.sessions import ChatManager
    from agentharness.chat_web import create_app
    from fastapi.testclient import TestClient
    origin,_=page_server;monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',origin)
    def factory(*_):return ScriptedProvider([tool_reply(call('nav','browser_navigate',url=origin)),
        tool_reply(call('screen','browser_screenshot',path='outputs/screenshot.jpg')),final('actual screenshot')])
    async def scenario():
        manager=ChatManager(tmp_path/'chat',factory);await manager.start()
        session=manager.create_session();turn=manager.submit(session['id'],'测试截图','screen-download')
        try:
            for _ in range(1600):
                current=manager.turn(turn['id'])
                if current['state'] not in {'RUNNING','QUEUED'}:break
                await asyncio.sleep(.01)
            assert current['state']=='COMPLETED',current
            return session['id'],turn['id']
        finally:await manager.close()
    _,tid=asyncio.run(scenario())
    manager=ChatManager(tmp_path/'chat',lambda *_:pytest.fail('GET must not call model'))
    with TestClient(create_app(manager),base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        preview=client.get(f'/api/turns/{tid}/artifact',params={'path':'screenshot.jpg'})
        assert preview.status_code==200 and preview.json()['preview_kind']=='binary_metadata'
        response=client.get(f'/api/turns/{tid}/download',params={'path':'screenshot.jpg'})
        assert response.status_code==200 and Image.open(io.BytesIO(response.content)).size==(900,650)
        assert client.get(f'/api/turns/{tid}/download',params={'path':'../checkpoint.json'}).status_code==400


def test_real_browser_cancel_closes_driver_proxy_and_routes(setup,page_server,monkeypatch,browser_environment):
    d,_,_=setup;origin,_=page_server;monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',origin)
    b=BrowserAdapter(d.capabilities.state);d.capabilities.browser=b
    async def scenario():
        entered=asyncio.Event()
        async def slow(route):entered.set();await asyncio.sleep(60)
        monkeypatch.setattr(b,'route',slow)
        task=asyncio.create_task(invoke(d,'browser_navigate',url=origin))
        await asyncio.wait_for(entered.wait(),20);d.control.cancel()
        result=await asyncio.wait_for(task,12)
        assert result['error']['code']=='cancelled'
        assert b.browser is None and b.driver is None and b.deny_proxy is None and not b.tasks
    asyncio.run(scenario())


def test_real_browser_sandbox_profile_and_proxy(setup,page_server,monkeypatch,browser_environment):
    d,_,_=setup;origin,_=page_server;monkeypatch.setenv('AGENTHARNESS_BROWSER_LOCAL_ORIGINS',origin)
    async def scenario():
        try:
            result=await invoke(d,'browser_navigate',url=origin);assert result['ok'],result
            b=d.capabilities.browser;cdp=await b.browser.new_browser_cdp_session()
            args=(await cdp.send('Browser.getBrowserCommandLine'))['arguments']
            assert '--no-sandbox' not in args
            profile=next(x.split('=',1)[1] for x in args if x.startswith('--user-data-dir='))
            assert Path(profile).resolve().is_relative_to(b.state.resolve())
            assert any(x.startswith('--proxy-server=') for x in args)
            assert any('host-resolver-rules=MAP * ~NOTFOUND' in x for x in args)
            await cdp.detach()
        finally:await d.capabilities.close()
    asyncio.run(scenario())


def test_vision_exact_verified_pair_and_explicit_opt_out(monkeypatch):
    from agentharness.image_inputs import vision_enabled
    monkeypatch.delenv('AGENTHARNESS_VISION_MODELS',raising=False)
    relay=ModelConfig(model='gpt-6.1-sol',base_url='https://api.yunsuisui.top/v1')
    assert vision_enabled(relay)
    assert not vision_enabled(ModelConfig(model='gpt-6.1-sol'))
    assert not vision_enabled(ModelConfig(model='gpt-other',base_url=relay.base_url))
    monkeypatch.setenv('AGENTHARNESS_VISION_MODELS','');assert not vision_enabled(relay)


def test_transparent_image_composited_on_white(setup):
    d,w,_=setup;image=Image.new('RGBA',(20,20),(0,0,0,0));image.save(w/'transparent.png')
    r=asyncio.run(invoke(d,'read_image',path='workspace/transparent.png'));assert r['ok'],r
    p=d.capabilities.images.root/(r['data']['image_ref']+'.png')
    with Image.open(p) as actual:assert actual.getpixel((0,0))==(255,255,255)


def test_image_sidecar_budget_and_dedup(tmp_path):
    store=ImageStore(tmp_path)
    for i in range(8):store.save(png(color=(i,0,0)))
    store.save(png(color=(0,0,0))) # dedup is not a ninth attachment
    with pytest.raises(ToolFailure,match='storage budget'):store.save(png(color=(50,0,0)))


def test_native_sandbox_failure_is_explicit_and_no_network_started(setup,browser_probe):
    if browser_probe['status']=='READY':return # success path is covered by the seven actual browser tests
    d,_,_=setup
    async def scenario():
        result=await invoke(d,'browser_navigate',url='https://example.com/')
        assert result['error']['code']=='browser_sandbox_unavailable',result
        b=d.capabilities.browser;assert b.page is None and b.browser is None and b.driver is None and b.deny_proxy is None
        assert b.requests==0
    asyncio.run(scenario())


def test_browser_element_ref_contract_offline(setup):
    """Protocol double only, NOT real browser validation."""
    d,_,_=setup;b=BrowserAdapter(d.capabilities.state);d.capabilities.browser=b;seen=[]
    class Element:
        async def evaluate(self,_):return {'tag':'input','type':'text','href':''}
        async def fill(self,value):seen.append(('fill',value))
        async def click(self,**kwargs):seen.append(('click',None))
        async def dispose(self):pass
    class Page:
        url='https://example.com/'
        def is_closed(self):return False
    b.page=Page();ref='a'*12+'-0';b.refs[ref]=Element()
    async def fresh():
        await b.clear_refs();return {'snapshot_id':'fresh','text':'protocol double only'}
    b.snapshot=fresh
    async def scenario():
        r=await invoke(d,'browser_fill',ref=ref,value='actual argument');assert r['ok'] and seen==[('fill','actual argument')]
        r=await invoke(d,'browser_click',ref=ref);assert r['error']['code']=='stale_snapshot'
        await d.capabilities.close()
    asyncio.run(scenario())


def test_browser_snapshot_algorithm_offline(setup):
    """Fixed protocol double, not proof of rendered Chromium DOM."""
    d,_,_=setup;b=BrowserAdapter(d.capabilities.state);disposed=[]
    class Element:
        def as_element(self):return self
        async def dispose(self):disposed.append('element')
    class Array:
        async def evaluate(self,_):return [{'tag':'button','type':'button','text':'Submit','disabled':False}]
        async def get_properties(self):return {'0':Element()}
        async def dispose(self):disposed.append('array')
    class Page:
        url='https://example.com/'
        def is_closed(self):return False
        async def evaluate(self,_):return 'Actual protocol text'
        async def evaluate_handle(self,*_):return Array()
        async def title(self):return 'Protocol title'
    b.page=Page()
    async def scenario():
        first=await b.snapshot();ref=first['elements'][0]['ref'];assert ref in b.refs and first['source_untrusted']
        second=await b.snapshot();assert ref not in b.refs and second['snapshot_id']!=first['snapshot_id']
        assert second['text']=='Actual protocol text' and disposed.count('element')==1
        await b.close()
    asyncio.run(scenario())

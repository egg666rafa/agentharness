"""Actual library/worker + Dispatcher tests; no real model, container or browser."""
import asyncio
import base64
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import zipfile
import pytest

from agentharness.capabilities import CAPABILITY_SPECS, NAMES, fixed_worker
from agentharness.control import RunControl
from agentharness.dispatcher import ToolDispatcher
from agentharness.policy import PermissionPolicy
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure, snapshot
from agentharness.workspace import WorkspaceTools
from agentharness import public_web


@pytest.fixture
def setup(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir()
    outputs=tmp_path/'outputs';outputs.mkdir()
    root=tmp_path/'project';root.mkdir()
    control=RunControl()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,root,control=control,work_root=tmp_path/'work')
    return tools,control


def dispatch(setup,name,remaining=20,**args):
    tools,control=setup
    dispatcher=ToolDispatcher(tools,tools.policy,control)
    return asyncio.run(dispatcher.execute_async(name,json.dumps(args,ensure_ascii=False),remaining))


@pytest.mark.parametrize('vision_available',[False,True])
def test_specs_contract_advertised_and_unique(setup,vision_available):
    from agentharness.tools import StrictValidator
    for s in CAPABILITY_SPECS:
        StrictValidator.check_schema(s['function']['parameters'])
    tools,control=setup
    dispatcher=ToolDispatcher(tools,tools.policy,control)
    dispatcher.capabilities.vision_available=vision_available
    names=[s['function']['name'] for s in dispatcher.specs]
    expected=NAMES-{'web_search'} if vision_available else NAMES-{'read_image','web_search'}
    assert expected<=set(names)
    assert ('read_image' in names) is vision_available
    assert len(names)==len(set(names))


@pytest.mark.parametrize('name',sorted(NAMES))
def test_permission_precedes_arguments(setup,name):
    tools,control=setup
    dispatcher=ToolDispatcher(tools,PermissionPolicy(),control)
    result=asyncio.run(dispatcher.execute_async(name,'not-json',20))
    assert result.result['error']['code']=='permission_denied'
    assert not result.dispatched


@pytest.mark.parametrize('arguments',['{}','[]','null','{','{"path":"outputs/a.xlsx","rows":[],"extra":1}',
                                    '{"path":"outputs/a.xlsx","rows":[[NaN]]}'])
def test_invalid_arguments_not_dispatched(setup,arguments):
    tools,control=setup;d=ToolDispatcher(tools,tools.policy,control)
    result=asyncio.run(d.execute_async('write_table',arguments,20))
    assert result.result['error']['code']=='invalid_arguments'
    assert not result.dispatched


def test_pre_cancel_and_zero_budget(setup):
    tools,control=setup
    result=dispatch(setup,'export_document',remaining=0,path='outputs/a.docx',paragraphs=['x'])
    assert result.result['error']['code']=='tool_timeout' and not result.dispatched
    control.cancel()
    result=dispatch(setup,'write_table',path='outputs/a.csv',rows=[[1]])
    assert result.result['error']['code']=='cancelled' and not result.dispatched
    assert not list(tools.outputs.iterdir())


def test_docx_export_actual_readback_and_binary_snapshot(setup):
    tools,_=setup
    result=dispatch(setup,'export_document',path='outputs/正式.docx',title='验收标题',paragraphs=['青竹七号','第二段'])
    assert result.result['ok'],result.result
    path=tools.outputs/'正式.docx'
    from docx import Document
    assert [p.text for p in Document(path).paragraphs]==['验收标题','青竹七号','第二段']
    assert snapshot(tools.outputs,allow_binary=True)['正式.docx']==hashlib.sha256(path.read_bytes()).hexdigest()
    again=dispatch(setup,'export_document',path='outputs/正式.docx',paragraphs=['覆盖'])
    assert again.result['error']['code']=='already_exists'
    read=dispatch(setup,'read_document',path='outputs/正式.docx')
    assert read.result['ok'] and '青竹七号' in read.result['data']['text']


def test_docx_body_tables_and_pagination_hash(setup):
    from docx import Document
    tools,_=setup;path=tools.root/'中文.docx'
    doc=Document();doc.add_paragraph('开始'+'正文'*200);t=doc.add_table(rows=1,cols=2)
    t.cell(0,0).text='单元格';t.cell(0,1).text='42';doc.save(path)
    one=dispatch(setup,'read_document',path='workspace/中文.docx',max_chars=100)
    data=one.result['data'];assert data['next_offset']==100 and data['truncated']
    two=dispatch(setup,'read_document',path='workspace/中文.docx',offset=100,expected_sha256=data['sha256'])
    assert '单元格' in two.result['data']['text']
    assert 'workspace/中文.docx' in tools.read_hashes
    assert dispatch(setup,'read_document',path='workspace/中文.docx',expected_sha256='0'*64).result['error']['code']=='stale_file'


def pdf_file(path,text=True):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    writer=PdfWriter();page=writer.add_blank_page(width=300,height=200)
    if text:
        font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
        stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 20 80 Td (Actual PDF evidence 42) Tj ET')
        page[NameObject('/Contents')]=writer._add_object(stream)
    with path.open('wb') as f:writer.write(f)


def test_pdf_actual_extraction_and_no_ocr_claim(setup):
    tools,_=setup;pdf_file(tools.root/'known.pdf')
    result=dispatch(setup,'read_document',path='workspace/known.pdf')
    assert result.result['ok'] and 'Actual PDF evidence 42' in result.result['data']['text']
    assert result.result['data']['page_numbers']==[1]
    pdf_file(tools.root/'scan.pdf',False)
    scan=dispatch(setup,'read_document',path='workspace/scan.pdf')
    assert scan.result['error']['code']=='document_no_text'


@pytest.mark.parametrize('suffix',['csv','xlsx'])
def test_table_actual_export_aggregate_and_page(setup,suffix):
    tools,_=setup
    result=dispatch(setup,'write_table',path='outputs/data.'+suffix,headers=['名称','金额'],rows=[['甲','0.1'],['乙','0.2'],['丙','1.7']])
    assert result.result['ok'],result.result
    data=dispatch(setup,'read_table',path='outputs/data.'+suffix,limit=1,aggregate={'column':1,'operation':'sum'}).result['data']
    assert data['headers']==['名称','金额'] and len(data['rows'])==1 and data['next_offset']==1
    assert data['calculation']['value']=='2.0' and data['calculation']['numeric_rows']==3
    assert data['formulas_evaluated'] is False


def test_csv_export_does_not_spawn_worker_and_preserves_wire_bytes(setup, monkeypatch):
    tools, _ = setup

    async def unexpected_worker(*args, **kwargs):
        pytest.fail('CSV export spawned a worker')

    monkeypatch.setattr('agentharness.capabilities.fixed_worker', unexpected_worker)
    args = {'path': 'outputs/结果.CSV', 'headers': ['名称', '值'],
            'rows': [['甲,乙', 2], ['引号"和\n换行', False], [None, -1.5]]}
    result = dispatch(setup, 'write_table', **args).result
    raw = '名称,值\r\n"甲,乙",2\r\n"引号""和\n换行",False\r\n,-1.5\r\n'.encode('utf-8-sig')
    target = tools.outputs / '结果.CSV'
    assert result['ok'] and target.read_bytes() == raw
    assert result['data']['row_count'] == 3 and result['data']['bytes'] == len(raw)
    assert result['data']['sha256'] == hashlib.sha256(raw).hexdigest()
    result = dispatch(setup, 'write_table', **args).result
    assert result['error']['code'] == 'already_exists' and target.read_bytes() == raw


@pytest.mark.parametrize('value', ['=1+2', '  +1', '\t-1', '  @abc'])
def test_csv_formula_like_headers_rejected_without_artifact(setup, value):
    result = dispatch(setup, 'write_table', path='outputs/unsafe.csv', headers=[value], rows=[]).result
    assert result['error']['code'] == 'invalid_arguments'
    assert not (setup[0].outputs / 'unsafe.csv').exists()


def test_csv_export_keeps_encoded_byte_limit(setup):
    result = dispatch(setup, 'write_table', path='outputs/large.csv', rows=[['🙂' * 3900]] * 17).result
    assert result['error']['code'] == 'output_limit'
    assert not (setup[0].outputs / 'large.csv').exists()


def test_xlsx_formulas_never_cached_calculation_and_safe_export(setup):
    from openpyxl import Workbook,load_workbook
    tools,_=setup
    book=Workbook();s=book.active;s.append(['value']);s.append(['=2+3']);book.save(tools.root/'formula.xlsx');book.close()
    result=dispatch(setup,'read_table',path='workspace/formula.xlsx')
    assert result.result['data']['rows']==[['=2+3']] and result.result['data']['formula_count']==1
    result=dispatch(setup,'read_table',path='workspace/formula.xlsx',aggregate={'column':0,'operation':'sum'})
    assert result.result['error']['code']=='invalid_arguments'
    exported=dispatch(setup,'write_table',path='outputs/literal.xlsx',rows=[['=HYPERLINK("https://example.com")']])
    assert exported.result['ok']
    b=load_workbook(tools.outputs/'literal.xlsx');assert b.active['A1'].data_type=='s';b.close()
    csv=dispatch(setup,'write_table',path='outputs/unsafe.csv',rows=[['=1+2']])
    assert csv.result['error']['code']=='invalid_arguments'
    assert not (tools.outputs/'unsafe.csv').exists()


@pytest.mark.parametrize('path',['workspace/out.docx','outputs/../escape.docx','outputs/.env.docx','work/out.docx'])
def test_export_path_denied(setup,path):
    result=dispatch(setup,'export_document',path=path,paragraphs=['no'])
    assert result.result['error']['code']=='path_denied'


def test_malformed_bomb_and_oversize_refused(setup):
    tools,_=setup
    (tools.root/'bad.pdf').write_bytes(b'not a PDF')
    assert not dispatch(setup,'read_document',path='workspace/bad.pdf').result['ok']
    (tools.root/'big.pdf').write_bytes(b'x'*262145)
    assert dispatch(setup,'read_document',path='workspace/big.pdf').result['error']['code']=='input_limit'
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:z.writestr('a.xml','A'*1000000)
    (tools.root/'bomb.xlsx').write_bytes(out.getvalue())
    assert dispatch(setup,'read_table',path='workspace/bomb.xlsx').result['error']['code']=='input_limit'


def test_dtd_archive_refused(setup):
    tools,_=setup;out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:z.writestr('doc.xml','<!DOCTYPE data [<!ENTITY x SYSTEM "file:///no">]><data/>')
    (tools.root/'dtd.docx').write_bytes(out.getvalue())
    assert dispatch(setup,'read_document',path='workspace/dtd.docx').result['error']['code']=='invalid_document'


def make_repo(root):
    from dulwich import porcelain
    repo=porcelain.init(str(root))
    (root/'tracked.txt').write_text('committed\n',encoding='utf-8')
    porcelain.add(repo,paths=['tracked.txt'])
    porcelain.commit(repo,message=b'initial evidence',author=b'Test <test@example.invalid>',committer=b'Test <test@example.invalid>')
    repo.close()


def test_git_real_status_diff_log_baseline_no_writes(setup):
    tools,control=setup;make_repo(tools.root)
    (tools.root/'tracked.txt').write_text('user original change\n',encoding='utf-8')
    (tools.root/'untracked.txt').write_text('new file',encoding='utf-8')
    d=ToolDispatcher(tools,tools.policy,control)
    before={str(p):p.read_bytes() for p in (tools.root/'.git').rglob('*') if p.is_file()}
    def run(name,**args):return asyncio.run(d.execute_async(name,json.dumps(args),20)).result
    status=run('git_status');assert status['ok'],status
    item=next(c for c in status['data']['changes'] if c['path']=='tracked.txt')
    assert item['unstaged']=='modified' and item['origin']=='present_at_turn_start'
    (tools.root/'tracked.txt').write_text('new current turn change\n',encoding='utf-8')
    status=run('git_status')
    item=next(c for c in status['data']['changes'] if c['path']=='tracked.txt')
    assert item['origin']=='changed_since_turn_start'
    diff=run('git_diff',file_path='tracked.txt');assert '+new current turn change' in diff['data']['diff']['unified']
    log=run('git_log');assert log['data']['commits'][0]['message']=='initial evidence'
    after={str(p):p.read_bytes() for p in (tools.root/'.git').rglob('*') if p.is_file()}
    assert before==after


def test_git_config_hooks_not_loaded_and_staged_diff(setup):
    from dulwich import porcelain
    tools,_=setup;make_repo(tools.root)
    (tools.root/'tracked.txt').write_text('staged actual\n',encoding='utf-8')
    repo=porcelain.open_repo(str(tools.root));porcelain.add(repo,paths=['tracked.txt']);repo.close()
    with (tools.root/'.git/config').open('ab') as f:f.write(b'\n[include]\npath = /outside/credentials\n[filter "evil"]\nclean = should-never-run\n')
    result=dispatch(setup,'git_diff',file_path='tracked.txt',staged=True)
    assert result.result['ok'],result.result
    assert '+staged actual' in result.result['data']['diff']['unified']


def test_git_external_object_store_denied(setup):
    tools,_=setup;make_repo(tools.root)
    info=tools.root/'.git/objects/info';info.mkdir(exist_ok=True)
    (info/'alternates').write_text('/outside',encoding='utf-8')
    result=dispatch(setup,'git_status')
    assert result.result['error']['code']=='path_denied'


@pytest.mark.parametrize('url',['file:///x','http://localhost/x','http://a.local/x','http://user:password@example.com',
                               'https://example.com:8443','http://a\\b','http://a/\nX'])
def test_non_public_url_shapes_denied(url):
    with pytest.raises(ToolFailure):public_web.public_url(url)


@pytest.mark.parametrize('url',['http://127.0.0.1','http://10.0.0.1','http://169.254.169.254','http://[::1]','http://192.168.1.1',
                               'http://224.0.0.1','http://[ff02::1]','http://[64:ff9b::a9fe:a9fe]','http://[2002:7f00:1::]'])
def test_private_literals_denied_before_connect(url):
    with pytest.raises(ToolFailure) as exc:
        asyncio.run(public_web.resolve_public(public_web.public_url(url)))
    assert exc.value.code=='path_denied'


def test_mixed_dns_denied(monkeypatch):
    async def run():
        loop=asyncio.get_running_loop()
        async def addresses(*a,**kw):return [(0,0,0,'',('93.184.216.34',80)),(0,0,0,'',('127.0.0.1',80))]
        monkeypatch.setattr(loop,'getaddrinfo',addresses)
        with pytest.raises(ToolFailure):await public_web.resolve_public(public_web.public_url('https://example.com'))
    asyncio.run(run())


def test_search_missing_endpoint_is_real_blocker(setup,monkeypatch):
    monkeypatch.delenv('AGENTHARNESS_SEARCH_URL',raising=False)
    result=dispatch(setup,'web_search',query='Python documentation')
    assert result.result['error']['code']=='search_unavailable'
    assert result.error_action=='repair'
    assert 'results' not in result.result


def test_web_fetch_extracts_real_html_via_fixed_parser(setup,monkeypatch):
    async def download(url):
        raw=('<html><head><title>测试页面</title></head><body><article><h1>实际正文</h1>'+''.join('<p>可核验的网页段落青竹七号，读取不是根据文件名猜测。</p>' for _ in range(20))+'</article></body></html>').encode()
        return {'raw':raw,'final_url':'https://example.com/final','content_type':'text/html','download_truncated':False,'redirects':['https://example.com/start']}
    monkeypatch.setattr(public_web,'download',download)
    result=dispatch(setup,'web_fetch',url='https://example.com/start',max_chars=100)
    assert result.result['ok'],result.result
    data=result.result['data'];assert data['title']=='测试页面' and '青竹七号' in data['text']
    assert data['final_url'].endswith('/final') and data['next_offset']==100 and data['source_untrusted']



def mock_public_transport(monkeypatch,handler):
    import httpx
    original=httpx.AsyncClient
    def client(**kw):
        assert kw['trust_env'] is False and kw['follow_redirects'] is False
        kw['transport']=httpx.MockTransport(handler)
        return original(**kw)
    monkeypatch.setattr(public_web.httpx,'AsyncClient',client)
    original_resolve=public_web.resolve_public
    async def resolve(url):
        if url.host in {'example.com','other.example.com'}:return '93.184.216.34'
        return await original_resolve(url)
    monkeypatch.setattr(public_web,'resolve_public',resolve)


def test_network_pins_ip_preserves_host_and_tls_sni(monkeypatch):
    import httpx
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(200,headers={'content-type':'text/plain'},stream=httpx.ByteStream(b'actual bytes'))
    mock_public_transport(monkeypatch,handler)
    result=asyncio.run(public_web.download('https://example.com/path'))
    request=calls[0]
    assert request.url.host=='93.184.216.34' and request.headers['Host']=='example.com'
    assert request.extensions['sni_hostname']=='example.com'
    assert result['final_url']=='https://example.com/path' and result['raw']==b'actual bytes'


def test_redirect_private_target_never_connected(monkeypatch):
    import httpx
    calls=[]
    def handler(request):
        calls.append(request)
        return httpx.Response(302,headers={'location':'http://169.254.169.254/latest/meta-data/'})
    mock_public_transport(monkeypatch,handler)
    with pytest.raises(ToolFailure) as exc:asyncio.run(public_web.download('https://example.com/redirect'))
    assert exc.value.code=='path_denied' and len(calls)==1


def test_redirect_cookies_not_forwarded(monkeypatch):
    import httpx
    calls=[]
    def handler(request):
        calls.append(request)
        assert 'Cookie' not in request.headers and 'Authorization' not in request.headers
        if len(calls)==1:
            return httpx.Response(302,headers={'location':'https://other.example.com/page','set-cookie':'private=value; Domain=.example.com'})
        return httpx.Response(200,headers={'content-type':'text/plain'},stream=httpx.ByteStream(b'final'))
    mock_public_transport(monkeypatch,handler)
    result=asyncio.run(public_web.download('https://example.com/redirect'))
    assert result['final_url']=='https://other.example.com/page' and len(calls)==2


def test_stream_size_and_encoding_limits(monkeypatch):
    import httpx
    def handler(request):
        return httpx.Response(200,headers={'content-type':'text/plain'},stream=httpx.ByteStream(b'a'*(262144+20)))
    mock_public_transport(monkeypatch,handler)
    result=asyncio.run(public_web.download('https://example.com/large'))
    assert len(result['raw'])==262144 and result['download_truncated']


def test_compressed_response_refused_before_body(monkeypatch):
    import httpx
    def handler(request):return httpx.Response(200,headers={'content-type':'text/html','content-encoding':'gzip'},stream=httpx.ByteStream(b'compressed'))
    mock_public_transport(monkeypatch,handler)
    with pytest.raises(ToolFailure) as exc:asyncio.run(public_web.download('https://example.com/zip'))
    assert exc.value.code=='unsupported_format'


def test_network_cancel_closes_stream(setup,monkeypatch):
    import httpx
    closed=[]
    class Slow(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'prefix'
            await asyncio.sleep(60)
        async def aclose(self):closed.append(True)
    def handler(request):return httpx.Response(200,headers={'content-type':'text/plain'},stream=Slow())
    mock_public_transport(monkeypatch,handler)
    async def run():
        tools,control=setup;d=ToolDispatcher(tools,tools.policy,control)
        task=asyncio.create_task(d.execute_async('web_fetch',json.dumps({'url':'https://example.com/slow'}),20))
        await asyncio.sleep(.1);control.cancel();result=await task
        assert result.result['error']['code']=='cancelled'
    asyncio.run(run());assert closed


def test_parser_timeout_kills_target_and_never_publishes(setup,monkeypatch):
    import agentharness.capabilities as capabilities
    process_ids=[];original=asyncio.create_subprocess_exec
    async def spy(*args,**kwargs):
        # The production worker executable/arguments stay fixed. Hold communicate,
        # not arbitrary shell code, to exercise cancellation of the real child.
        process=await original(*args,**kwargs);process_ids.append(process)
        communicate=process.communicate
        async def blocked(*a,**kw):
            await asyncio.sleep(60)
            return await communicate(*a,**kw)
        process.communicate=blocked
        assert 'AGENTHARNESS_API_KEY' not in kwargs['env']
        return process
    monkeypatch.setattr(capabilities.asyncio,'create_subprocess_exec',spy)
    result=dispatch(setup,'export_document',remaining=.15,path='outputs/never.docx',paragraphs=['never'])
    assert result.result['error']['code']=='tool_timeout'
    assert process_ids and all(p.returncode is not None for p in process_ids)
    assert not (setup[0].outputs/'never.docx').exists()


def test_searx_real_adapter_shape_and_query_only(setup,monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_SEARCH_URL','https://example.com/search')
    requests=[]
    async def download(url):
        requests.append(url)
        return {'raw':json.dumps({'results':[{'title':'Python 官方','url':'https://www.python.org/','content':'真实格式测试'}]}).encode(),
                'download_truncated':False}
    monkeypatch.setattr(public_web,'download',download)
    result=dispatch(setup,'web_search',query='Python 官方文档')
    assert result.result['ok'] and result.result['data']['results'][0]['url']=='https://www.python.org/'
    assert 'q=' in requests[0] and 'format=json' in requests[0]
    # Protocol double only: NOT a live-search pass.


def test_runtime_binary_export_checkpoint_and_cross_turn_read(tmp_path):
    from conftest import ScriptedProvider,call,tool_reply,final
    from agentharness.runtime import Runtime
    inputs=tmp_path/'inputs';inputs.mkdir();root=tmp_path/'project';root.mkdir()
    run1=tmp_path/'turn1'
    provider=ScriptedProvider([tool_reply(call('export','export_document',path='outputs/note.docx',paragraphs=['跨轮正文'])) , final('已导出')])
    result=asyncio.run(Runtime(provider,inputs,run1,live=False,task=get_task('chat'),workspace=str(root)).run())
    assert result['state']=='COMPLETED',result
    checkpoint=json.loads((run1/'checkpoint.json').read_text(encoding='utf-8'))
    assert 'note.docx' in checkpoint['output_hashes']
    turn='a'*32
    sources={turn:{'root':str(run1/'artifacts'),'files':checkpoint['output_hashes']}}
    provider2=ScriptedProvider([tool_reply(call('read','read_document',path=f'artifacts/{turn}/note.docx')),final('读取完成')])
    run2=tmp_path/'turn2'
    result=asyncio.run(Runtime(provider2,inputs,run2,live=False,task=get_task('chat'),workspace=str(root),artifact_sources=sources).run())
    assert result['state']=='COMPLETED',result
    checkpoint2=json.loads((run2/'checkpoint.json').read_text(encoding='utf-8'))
    replies=[json.loads(m['content']) for m in checkpoint2['messages'] if m.get('role')=='tool']
    assert '跨轮正文' in replies[0]['data']['text']


def test_new_binary_download_existing_http_route(tmp_path):
    from conftest import ScriptedProvider,call,tool_reply,final
    from agentharness.sessions import ChatManager
    from agentharness.chat_web import create_app
    from fastapi.testclient import TestClient
    def factory(*_):return ScriptedProvider([tool_reply(call('export','export_document',path='outputs/note.docx',paragraphs=['可下载'])) ,final('完成')])
    async def scenario():
        manager=ChatManager(tmp_path/'chat',factory);await manager.start()
        session=manager.create_session();turn=manager.submit(session['id'],'导出文档','binary-download')
        for _ in range(800):
            current=manager.turn(turn['id'])
            if current['state'] not in {'RUNNING','QUEUED'}:break
            await asyncio.sleep(.01)
        assert current['state']=='COMPLETED',current
        await manager.close();return session['id'],turn['id']
    sid,tid=asyncio.run(scenario())
    manager=ChatManager(tmp_path/'chat',lambda *_:pytest.fail('GET cannot call model'))
    with TestClient(create_app(manager),base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        preview=client.get(f'/api/turns/{tid}/artifact',params={'path':'note.docx'})
        assert preview.status_code==200 and preview.json()['preview_kind']=='binary_metadata'
        assert '不是正文' in preview.json()['lines'][0]['text']
        response=client.get(f'/api/turns/{tid}/download',params={'path':'note.docx'})
        assert response.status_code==200 and response.content.startswith(b'PK')
        from docx import Document
        assert '可下载' in Document(io.BytesIO(response.content)).paragraphs[0].text
        for bad in ['../checkpoint.json','note.docx:stream','C:/out.docx']:
            assert client.get(f'/api/turns/{tid}/download',params={'path':bad}).status_code==400



@pytest.mark.parametrize('operation',['export_document','read_document'])
def test_real_process_death_recovery_never_replays_unknown_export(tmp_path,operation):
    import subprocess,sys
    from conftest import ScriptedProvider,final
    from agentharness.runtime import Runtime
    root=Path(__file__).resolve().parents[1]
    inputs=tmp_path/'inputs';inputs.mkdir();project=tmp_path/'project';project.mkdir();run=tmp_path/'run'
    from docx import Document
    doc=Document();doc.add_paragraph('recovery source');doc.save(project/'source.docx')
    script=r"""
import asyncio,os,sys
from pathlib import Path
sys.path.insert(0,str(Path.cwd()/'tests'))
from conftest import ScriptedProvider,call,tool_reply
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
operation,inputs,project,run=sys.argv[1:]
original=Runtime.checkpoint
def checkpoint(self,phase,**extra):
    if operation=='export_document' and phase=='model_received' and (Path(run)/'artifacts/note.docx').exists():
        os._exit(71)
    return original(self,phase,**extra)
Runtime.checkpoint=checkpoint
def event(value):
    if operation=='read_document' and value['type']=='tool_started':os._exit(71)
args={'path':'outputs/note.docx','paragraphs':['once only']} if operation=='export_document' else {'path':'workspace/source.docx'}
p=ScriptedProvider([tool_reply(call('pending',operation,**args))])
asyncio.run(Runtime(p,Path(inputs),Path(run),live=False,task=get_task('chat'),workspace=project,on_event=event).run())
"""
    process=subprocess.run([sys.executable,'-c',script,operation,str(inputs),str(project),str(run)],cwd=root,capture_output=True,timeout=30)
    assert process.returncode==71,process.stderr.decode(errors='replace')
    output=run/'artifacts/note.docx'
    before=output.read_bytes() if output.exists() else None
    provider=ScriptedProvider([final('recovered')])
    result=asyncio.run(Runtime.from_checkpoint(provider,run).run())
    if operation=='export_document':
        assert result['state']=='WAITING_USER' and result['reason']=='uncertain_tool_outcome'
        assert not provider.requests and output.read_bytes()==before
    else:
        assert result['state']=='COMPLETED' and len(provider.requests)==1


def test_historical_binary_hash_mismatch_refused(setup,tmp_path):
    tools,control=setup
    from docx import Document
    old=tmp_path/'prior';old.mkdir();doc=Document();doc.add_paragraph('original');doc.save(old/'file.docx')
    raw=(old/'file.docx').read_bytes();turn='f'*32
    tools.artifacts.sources[turn]={'root':str(old),'files':{'file.docx':hashlib.sha256(raw).hexdigest()}}
    (old/'file.docx').write_bytes(raw+b'changed')
    result=dispatch(setup,'read_document',path=f'artifacts/{turn}/file.docx')
    assert result.result['error']['code']=='stale_artifact'



@pytest.mark.parametrize('suffix',['pdf','docx','xlsx'])
def test_binary_files_discoverable_but_not_searched_as_text(setup,suffix):
    tools,_=setup;(tools.root/('known.'+suffix)).write_bytes(b'not text parser input')
    listing=tools.list_directory('workspace')
    assert 'known.'+suffix in {e['name'] for e in listing['entries']}
    found=tools.glob_files('*.'+suffix)
    assert found['paths']==['workspace/known.'+suffix]
    assert tools.search_text('parser')['matches']==[]
    assert not tools.execute('read_file',json.dumps({'path':'workspace/known.'+suffix,'start_line':1,'max_lines':80}))['ok']


def test_git_reftable_explicitly_unsupported_not_empty_success(setup):
    tools,_=setup;make_repo(tools.root);(tools.root/'.git/reftable').mkdir()
    result=dispatch(setup,'git_status')
    assert result.result['error']['code']=='feature_unavailable'



def test_git_local_ignore_rules_not_global_config(setup):
    tools,_=setup;make_repo(tools.root)
    (tools.root/'.gitignore').write_text('ignored.txt\ntracked.txt\n',encoding='utf-8')
    (tools.root/'ignored.txt').write_text('do not report',encoding='utf-8')
    (tools.root/'shown.txt').write_text('report',encoding='utf-8')
    (tools.root/'tracked.txt').write_text('still tracked despite ignore',encoding='utf-8')
    result=dispatch(setup,'git_status');assert result.result['ok'],result.result
    changes={c['path'] for c in result.result['data']['changes']}
    assert 'ignored.txt' not in changes and {'shown.txt','tracked.txt'}<=changes


def test_huge_local_gitignore_is_explicitly_bounded(setup):
    tools,_=setup;make_repo(tools.root)
    (tools.root/'.gitignore').write_bytes(b'x'*8193)
    result=dispatch(setup,'git_status')
    assert result.result['error']['code']=='input_limit'



def test_oversized_worker_payload_never_spawns_process(tmp_path, monkeypatch):
    async def unexpected_spawn(*args, **kwargs):
        raise AssertionError('Oversized parser payload must be rejected before spawning')

    monkeypatch.setattr(asyncio, 'create_subprocess_exec', unexpected_spawn)
    with pytest.raises(ToolFailure) as exc:
        asyncio.run(fixed_worker({'operation': 'fixture', 'raw': 'a' * (2 * 1024 * 1024)}, tmp_path))
    assert exc.value.code == 'input_limit'

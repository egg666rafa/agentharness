"""Research-chain regressions. Scripted providers are not real model evaluations."""
import asyncio
import json
import pytest
from agentharness import public_web, search
from agentharness.capabilities import CapabilityAdapters
from agentharness.control import RunControl
from agentharness.dispatcher import ToolDispatcher
from agentharness.errors import classify_error
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, call, tool_reply, final


def workspace(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir();root=tmp_path/'project';root.mkdir()
    outputs=tmp_path/'outputs';outputs.mkdir()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,root,control=RunControl())
    return inputs,root,tools


def html(raw=b'<html><head><title>Empty</title></head><body><script>var x=1;</script></body></html>'):
    return {'raw':raw,'final_url':'https://example.com/source','content_type':'text/html',
            'encoding':'utf-8','download_truncated':False,'redirects':[]}


def test_source_without_body_is_recoverable_and_not_retried(tmp_path,monkeypatch):
    _,_,tools=workspace(tmp_path);requests=[]
    async def download(url):requests.append(url);return html()
    monkeypatch.setattr(public_web,'download',download)
    d=ToolDispatcher(tools,tools.policy,tools.control)
    for _ in range(2):
        outcome=asyncio.run(d.execute_async('web_fetch',json.dumps({'url':'https://example.com/empty'}),20))
        assert not outcome.result['ok']
        assert outcome.result['error']['code']=='web_source_unavailable'
        assert outcome.result['error']['category']=='availability' and outcome.error_action=='repair'
    assert len(requests)==1


@pytest.mark.parametrize('code',['network_error','tool_timeout','unsupported_format','document_no_text','invalid_document','not_found','input_limit'])
def test_known_external_read_failures_not_global_fatal_errors(tmp_path,monkeypatch,code):
    _,_,tools=workspace(tmp_path)
    async def download(url):raise ToolFailure(code,'PRIVATE_RAW_DETAILS')
    monkeypatch.setattr(public_web,'download',download)
    d=ToolDispatcher(tools,tools.policy,tools.control)
    r=asyncio.run(d.execute_async('web_fetch',json.dumps({'url':'https://example.com/source'}),20))
    assert r.result['error']['code']=='web_source_unavailable'
    assert r.result['error']['category']=='availability' and 'PRIVATE_RAW_DETAILS' not in r.result['error']['message']


@pytest.mark.parametrize('code',['path_denied','permission_denied','parser_failed','unknown_backend_error'])
def test_security_and_unknown_internal_failures_still_stop(tmp_path,monkeypatch,code):
    _,_,tools=workspace(tmp_path)
    async def download(url):raise ToolFailure(code,'safe failure')
    monkeypatch.setattr(public_web,'download',download)
    d=ToolDispatcher(tools,tools.policy,tools.control)
    r=asyncio.run(d.execute_async('web_fetch',json.dumps({'url':'https://example.com/source'}),20))
    assert r.result['error']['code']==code and r.error_action=='stop'


def test_search_and_three_empty_sources_reach_model_for_limitation_reply(tmp_path,monkeypatch):
    inputs,root,_=workspace(tmp_path);monkeypatch.setenv('AGENTHARNESS_SEARCH_PROVIDER','exa')
    async def fail(self,query,limit):raise ValueError('do not expose upstream body')
    monkeypatch.setattr(search.SearchService,'_exa',fail)
    requested=[]
    async def download(url):requested.append(url);return html()
    monkeypatch.setattr(public_web,'download',download)
    provider=ScriptedProvider([
        tool_reply(call('s','web_search',query='public report')),
        tool_reply(call('a','web_fetch',url='https://example.com/a'),call('b','web_fetch',url='https://example.com/b'),call('c','web_fetch',url='https://example.com/c')),
        final('搜索和三个来源未取得可读证据，本轮不能给出已核实排名。')])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='联网调研').run())
    assert r['state']=='COMPLETED' and r['model_calls']==3 and len(requested)==3
    assert all(m['role']!='tool' or json.loads(m['content']).get('error',{}).get('code')!='not_started' for m in provider.requests[-1])
    assert '不可作为已核实来源' in provider.requests[-1][0]['content']
    assert all(json.loads(m['content'])['error']['category']=='availability' for m in provider.requests[-1] if m['role']=='tool')


def test_literal_private_fetch_stops_before_download(tmp_path,monkeypatch):
    _,_,tools=workspace(tmp_path);requests=[]
    async def download(url):requests.append(url);return html()
    monkeypatch.setattr(public_web,'download',download)
    d=ToolDispatcher(tools,tools.policy,tools.control)
    r=asyncio.run(d.execute_async('web_fetch',json.dumps({'url':'http://127.0.0.1/admin'}),20))
    assert not requests and r.result['error']['code']=='path_denied' and r.error_action=='stop'


@pytest.mark.parametrize('text,expected_date',[
    ('Title: Official\nURL: https://example.com/doc\nPublished: 2026-10-01\nHighlights:\nbody','2026-10-01'),
    ('Title: Official\nAuthor: Publisher\nPublished Date: 2026-10-01\nURL: https://example.com/doc\nText:\nbody','2026-10-01'),
    ('Title: Official\r\nURL: https://example.com/doc\r\nAuthor: N/A\r\nPublished: N/A\r\nHighlights:\r\nbody',None),
])
def test_explicit_exa_metadata_order_and_crlf(text,expected_date):
    r=search.extract_exa_results({'content':[{'type':'text','text':text}]},5)
    assert r['results'][0]['url']=='https://example.com/doc'
    assert r['results'][0]['published_at']==expected_date


@pytest.mark.parametrize('text',[
    'Title: Missing metadata URL\nHighlights:\nURL: https://example.com/injected',
    'Title: Plain prose\nHighlights:\nRead this https://example.com/not-a-source',
    'Title: Unstructured\n'+('x\n'*15)+'URL: https://example.com/injected',
])
def test_exa_excerpt_not_promoted_to_metadata(text):
    with pytest.raises(ValueError):search.extract_exa_results({'content':[{'type':'text','text':text}]},5)


def test_protocol_failure_reports_safe_stage_not_raw_payload(monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_SEARCH_PROVIDER','exa')
    async def fail(self,query,limit):self.stage='parse_results';raise ValueError('SECRET_BODY')
    monkeypatch.setattr(search.SearchService,'_exa',fail)
    with pytest.raises(ToolFailure) as e:asyncio.run(search.SearchService().search('public terms'))
    assert 'parse_results' in e.value.message and 'SECRET_BODY' not in e.value.message


def test_availability_distinct_from_bad_arguments_and_unknown_failures():
    assert classify_error('search_unavailable').category=='availability'
    assert classify_error('web_source_unavailable').category=='availability'
    assert classify_error('invalid_arguments').category=='correctable'
    assert classify_error('parser_failed').action=='stop'


def test_dispatch_deadline_caches_canonical_failed_url(tmp_path,monkeypatch):
    _,_,tools=workspace(tmp_path);requests=[]
    async def slow(url):requests.append(url);await asyncio.sleep(10)
    monkeypatch.setattr(public_web,'download',slow)
    d=ToolDispatcher(tools,tools.policy,tools.control)
    for _ in range(2):
        r=asyncio.run(d.execute_async('web_fetch',json.dumps({'url':'https://example.com/slow#section'}),0.03))
        assert r.result['error']['code']=='web_source_unavailable' and r.result['error']['category']=='availability'
    assert len(requests)==1


def test_three_bad_argument_errors_still_stop(tmp_path):
    inputs,root,_=workspace(tmp_path)
    provider=ScriptedProvider([tool_reply(*[call(str(i),'read_file',path='workspace/no-file') for i in range(3)]),final('三个工具参数错误，已停止后续操作；应先检查工具参数要求。')])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='read').run())
    assert r['state']=='FAILED' and r['reason']=='repeated_tool_errors' and r['model_calls']==2
    assert r['tool_calls']==3 and r['failure_report']['source']=='model'


def test_failed_source_does_not_skip_remaining_batch_source(tmp_path,monkeypatch):
    inputs,root,_=workspace(tmp_path)
    async def download(url):
        if url.endswith('/good'):
            return {**html(), 'raw':b'Verified public source text','content_type':'text/plain'}
        return html()
    monkeypatch.setattr(public_web,'download',download)
    provider=ScriptedProvider([tool_reply(call('bad','web_fetch',url='https://example.com/empty'),call('good','web_fetch',url='https://example.com/good')),
                               final('一个来源无正文；另一个已读取，但不足以形成精确排名。')])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='read').run())
    assert r['state']=='COMPLETED'
    values=[json.loads(m['content']) for m in provider.requests[-1] if m['role']=='tool']
    assert values[0]['error']['code']=='web_source_unavailable' and values[1]['ok']
    assert values[1]['data']['text']=='Verified public source text'

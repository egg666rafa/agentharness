"""User-reported stale search and source-shell regressions. No network/model calls."""
import asyncio,json
import pytest
from agentharness import public_web
from agentharness.search import SearchService
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.dispatcher import ToolDispatcher
from agentharness.workspace import WorkspaceTools
from agentharness.control import RunControl
from conftest import ScriptedProvider,call,tool_reply,final


def test_old_search_error_gets_current_request_only_status_and_new_receipt(tmp_path,monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_SEARCH_PROVIDER','exa')
    inputs=tmp_path/'inputs';inputs.mkdir()
    old=[{'role':'user','content':'Research public report'},
         {'role':'assistant','content':None,'tool_calls':[call('old','web_search',query='report')]},
         {'role':'tool','tool_call_id':'old','content':json.dumps({'ok':False,'error':{'code':'search_unavailable','message':'old configuration error'}})},
         {'role':'assistant','content':'Search used to fail.'}]
    async def search(self,query,limit=5):return {'query':query,'results':[{'url':'https://example.com/report','title':'report'}]}
    monkeypatch.setattr(SearchService,'search',search)
    class Provider(ScriptedProvider):
        async def complete(self,messages,tools,*args,**kwargs):
            assert '本轮 web_search 实际调用次数：'+str(len(self.requests)) in messages[0]['content']
            if not self.requests:
                assert '[宿主本轮工具状态' in messages[-1]['content']
                assert messages[-1]['content'].startswith('继续')
                assert sum(m.get('role')=='user' for m in messages)==2
                assert any(t['function']['name']=='web_search' for t in tools)
            else:assert not any('[宿主本轮工具状态' in (m.get('content') or '') for m in messages)
            return await super().complete(messages,tools,*args,**kwargs)
    provider=Provider([tool_reply(call('new','web_search',query='report')),final('fresh evidence')])
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),history=old,instruction='继续',live=False).run())
    assert result['state']=='COMPLETED' and result['tool_calls']==1
    checkpoint=json.loads((tmp_path/'run/checkpoint.json').read_text(encoding='utf-8'))
    assert all('[宿主本轮工具状态' not in (m.get('content') or '') for m in checkpoint['messages'])
    assert any(m.get('tool_call_id')=='old' for m in checkpoint['messages'])


@pytest.mark.parametrize('text,code',[
    ('火山引擎 正在进行安全检测... 为保障您的访问安全，系统正在检测当前网络环境，该过程通常需要几秒钟，请耐心等待','web_access_challenge'),
    ('加载中，请稍候','web_dynamic_shell'),
    ('Please enable JavaScript to continue.','web_dynamic_shell'),
    ('Checking your browser','web_access_challenge'),
])
def test_html_challenge_and_loading_shell_are_not_successful_source_reads(tmp_path,monkeypatch,text,code):
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,control=RunControl())
    dispatcher=ToolDispatcher(tools,tools.policy,tools.control);requested=[]
    async def download(url):
        requested.append(url)
        return {'raw':b'<html>shell</html>','final_url':url,'content_type':'text/html','encoding':'utf8','download_truncated':False,'redirects':[]}
    async def worker(*args):return {'text':text,'title':'title','extraction_truncated':False}
    monkeypatch.setattr(public_web,'download',download);monkeypatch.setattr(dispatcher.capabilities,'worker',worker)
    async def run():
        for _ in range(2):
            result=await dispatcher.execute_async('web_fetch',json.dumps({'url':'https://example.com/report'}),10)
            assert not result.result['ok'] and result.result['error']['code']=='web_source_unavailable'
            assert result.error_action=='repair'
        assert dispatcher.capabilities.web_failures['https://example.com/report']==code
    asyncio.run(run());assert len(requested)==1


def test_article_discussing_security_checks_is_still_readable(tmp_path,monkeypatch):
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,control=RunControl());dispatcher=ToolDispatcher(tools,tools.policy,tools.control)
    text='正在进行安全检测 是本文讨论的提示语。'+('这是完整的研究文章与解释。'*100)
    async def download(url):return {'raw':b'<html>article</html>','final_url':url,'content_type':'text/html','encoding':'utf8','download_truncated':False,'redirects':[]}
    async def worker(*args):return {'text':text,'title':'Research','extraction_truncated':False}
    monkeypatch.setattr(public_web,'download',download);monkeypatch.setattr(dispatcher.capabilities,'worker',worker)
    result=asyncio.run(dispatcher.execute_async('web_fetch',json.dumps({'url':'https://example.com/article'}),10))
    assert result.result['ok'] and result.result['data']['text']==text


def test_public_pdf_reuses_bounded_parser_and_hash_checked_pagination(tmp_path,monkeypatch):
    from test_capabilities import pdf_file
    from agentharness.tools import ToolFailure
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir()
    file=tmp_path/'report.pdf';pdf_file(file);raw=file.read_bytes()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,control=RunControl());dispatcher=ToolDispatcher(tools,tools.policy,tools.control)
    async def download(url):return {'raw':raw,'final_url':url,'content_type':'application/pdf','encoding':None,'download_truncated':False,'redirects':[]}
    monkeypatch.setattr(public_web,'download',download)
    async def run():
        first=await dispatcher.execute_async('web_fetch',json.dumps({'url':'https://example.com/report.pdf','max_chars':100}),20)
        assert first.result['ok'],first.result
        data=first.result['data'];assert 'Actual PDF evidence 42' in data['text'] and data['page_numbers']==[1]
        assert data['scope']=='PDF text layer; OCR not performed' and data['source_untrusted']
        changed=await dispatcher.execute_async('web_fetch',json.dumps({'url':'https://example.com/report.pdf','expected_sha256':'a'*64}),20)
        assert changed.result['error']['code']=='stale_file'
    asyncio.run(run())


def test_truncated_public_pdf_never_parsed(tmp_path,monkeypatch):
    inputs=tmp_path/'inputs';inputs.mkdir();outputs=tmp_path/'outputs';outputs.mkdir()
    tools=WorkspaceTools(inputs,outputs,get_task('chat').policy,control=RunControl());dispatcher=ToolDispatcher(tools,tools.policy,tools.control)
    async def download(url):return {'raw':b'%PDF-partial','final_url':url,'content_type':'application/pdf','encoding':None,'download_truncated':True,'redirects':[]}
    async def worker(*args):raise AssertionError('Incomplete PDF must not reach parser')
    monkeypatch.setattr(public_web,'download',download);monkeypatch.setattr(dispatcher.capabilities,'worker',worker)
    result=asyncio.run(dispatcher.execute_async('web_fetch',json.dumps({'url':'https://example.com/big.pdf'}),20))
    assert result.result['error']['code']=='web_source_unavailable' and result.error_action=='repair'


def test_serialized_calls_during_research_synthesis_are_not_completed_answers(tmp_path,monkeypatch):
    from agentharness.config import Limits
    inputs=tmp_path/'inputs';inputs.mkdir()
    async def download(url):return {'raw':b'actual source','final_url':url,'content_type':'text/plain','encoding':'utf8','download_truncated':False,'redirects':[]}
    monkeypatch.setattr(public_web,'download',download)
    raw='<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="web_fetch">source</｜｜DSML｜｜ invoke>\n</｜｜DSML｜｜ calls>'
    provider=ScriptedProvider([tool_reply(call('read','web_fetch',url='https://example.com/report')),final(raw)])
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),instruction='research',live=False,limits=Limits(max_steps=2,max_model_calls=2)).run())
    assert result['state']=='FAILED' and result['reason']=='unexpected_tools_during_synthesis'
    assert result['tool_calls']==1 and not result['model_final'].lstrip().startswith('<｜｜DSML')
    assert result['failure_report']['source']=='host' and 'unexpected_tools_during_synthesis' in result['model_final']
    assert any('[宿主调研收尾]' in (m.get('content') or '') for m in provider.requests[-1] if m['role']=='user')


def test_bare_export_filename_is_correctable_and_valid_path_can_complete(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir()
    provider=ScriptedProvider([
        tool_reply(call('bare','write_table',path='report.csv',rows=[['actual value']])),
        tool_reply(call('fixed','write_table',path='outputs/report.csv',rows=[['actual value']])),
        final('Written outputs/report.csv')])
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),instruction='export table',live=False).run())
    assert result['state']=='COMPLETED' and result['tool_calls']==2
    error=json.loads(next(m['content'] for m in provider.requests[1] if m.get('tool_call_id')=='bare'))
    assert error['error']['code']=='invalid_arguments' and error['error']['action']=='repair'
    assert (tmp_path/'run/artifacts/report.csv').is_file()
    assert not (tmp_path/'report.csv').exists()

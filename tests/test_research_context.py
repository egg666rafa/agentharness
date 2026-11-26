import asyncio,json
from dataclasses import replace
from pathlib import Path
import pytest
from agentharness.context import ContextManager,ContextSettings,CONTEXT_SPEC,web_excerpt
from agentharness.config import Limits
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness import public_web
from conftest import ScriptedProvider,call,tool_reply,final


def conversation():
    search={'ok':True,'data':{'query':'public query','results':[{'title':'Primary','url':'https://example.com/report','snippet':'Exact discovery text '*70}],
                            'retrieved_at':'2026-10-28T00:00:00Z','never_copy':'private extension'}}
    fetched={'ok':True,'data':{'url':'https://example.com/report','final_url':'https://example.com/report','title':'Report',
                             'text':'Exact fetched source text '*1000,'sha256':'a'*64,'offset':0,'next_offset':25000,'truncated':True}}
    history=[{'role':'system','content':'original system'},{'role':'user','content':'original public task'}]
    for i,(name,value) in enumerate([('web_search',search),('web_fetch',fetched)]):
        history.append({'role':'assistant','content':None,'tool_calls':[call(str(i),name,**({'query':'public query'} if name=='web_search' else {'url':'https://example.com/report'}))]})
        history.append({'role':'tool','tool_call_id':str(i),'content':json.dumps(value)})
    return history,search,fetched


def test_spilled_web_result_preserves_bounded_exact_source_excerpt(tmp_path):
    history,_,fetched=conversation();context=ContextManager(tmp_path,ContextSettings(spill_chars=2000,trigger_tokens=100000))
    messages,stats=context.assemble(history,[CONTEXT_SPEC],100000)
    tool=next(m for m in messages if m.get('tool_call_id')=='1')
    note=json.loads(tool['content']);excerpt=note['source_excerpt']
    assert note['offloaded'] and excerpt['text']==fetched['data']['text'][:1500]
    assert excerpt['url']=='https://example.com/report' and excerpt['excerpt_only'] and excerpt['source_untrusted']
    assert excerpt['excerpt_truncated'] and excerpt['page_truncated']
    assert (context.root/(note['ref']+'.txt')).read_text(encoding='utf8')==history[-1]['content']


def test_compaction_preserves_discovery_vs_fetched_cache_without_invented_summary(tmp_path):
    history,_,fetched=conversation();context=ContextManager(tmp_path,ContextSettings(spill_chars=2000,trigger_tokens=100,keep_turns=0))
    messages,stats=context.assemble(history,[CONTEXT_SPEC],100000)
    note=next(json.loads(m['content']) for m in messages if m['role']=='user' and 'harness_progress_checkpoint' in m['content'])
    assert stats['compacted'] and note['web_source_cache']
    discovery=next(x for x in note['web_source_cache'] if x['kind']=='search_discovery_excerpt')
    page=next(x for x in note['web_source_cache'] if x['kind']=='fetched_page_excerpt')
    assert discovery['results'][0]['url']=='https://example.com/report'
    assert page['text']==fetched['data']['text'][:1500]
    assert 'never_copy' not in json.dumps(note) and len(json.dumps(note['web_source_cache'],ensure_ascii=False))<=8000
    assert messages[0]['content']=='original system' and any(m['content']=='original public task' for m in messages)


def test_failed_result_not_cached_as_read_evidence():
    assert web_excerpt('web_fetch',{'ok':False,'data':{'url':'https://example.com','text':'not read'}}) is None
    assert web_excerpt('write_file',{'ok':True,'data':{'text':'not a source'}}) is None


@pytest.mark.parametrize('stream',[False,True])
def test_last_research_request_reserves_tool_free_answer_with_durable_evidence(tmp_path,monkeypatch,stream):
    inputs=tmp_path/'inputs';inputs.mkdir();root=tmp_path/'project';root.mkdir()
    async def download(url):return {'raw':b'Actual bounded source','final_url':url,'content_type':'text/plain','encoding':'utf8','download_truncated':False,'redirects':[]}
    monkeypatch.setattr(public_web,'download',download)
    class Provider(ScriptedProvider):
        def __init__(self,replies):super().__init__(replies);self.specs=[]
        async def complete(self,messages,tools,*a,**kw):
            self.specs.append(tools)
            return await super().complete(messages,tools,*a,**kw)
        async def complete_stream(self,messages,tools,max_tokens,timeout,on_delta):
            return await self.complete(messages,tools,max_tokens,timeout)
    provider=Provider([tool_reply(call('source','web_fetch',url='https://example.com/report')),final('已读取来源；证据不足以支持精确排名。来源：https://example.com/report')])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='research',stream=stream,
                         limits=Limits(max_steps=2,max_model_calls=2)).run())
    assert r['state']=='COMPLETED' and r['model_calls']==2
    assert provider.specs[0] and provider.specs[1]==[]
    assert '调研收尾' in provider.requests[-1][0]['content']
    evidence=json.loads((tmp_path/'run/request_contexts/0002.json').read_text(encoding='utf8'))
    assert evidence['tools']==[]
    cp=json.loads((tmp_path/'run/checkpoint.json').read_text(encoding='utf8'))
    assert all('调研收尾' not in m.get('content','') for m in cp['messages'] if m['role']=='system')


def test_synthesis_rejects_unadvertised_tool_calls_without_dispatch(tmp_path,monkeypatch):
    inputs=tmp_path/'inputs';inputs.mkdir();root=tmp_path/'project';root.mkdir()
    async def download(url):return {'raw':b'actual','final_url':url,'content_type':'text/plain','encoding':'utf8','download_truncated':False,'redirects':[]}
    monkeypatch.setattr(public_web,'download',download)
    provider=ScriptedProvider([tool_reply(call('source','web_fetch',url='https://example.com/report')),
                               tool_reply(call('write','write_file',path='outputs/never.md',content='never'))])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='research',limits=Limits(max_steps=2,max_model_calls=2)).run())
    assert r['state']=='FAILED' and r['reason']=='unexpected_tools_during_synthesis'
    assert not (tmp_path/'run/artifacts/never.md').exists()


def test_non_research_tool_work_not_forced_into_research_synthesis(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir();root=tmp_path/'project';root.mkdir()
    class Provider(ScriptedProvider):
        async def complete(self,messages,tools,*a,**kw):
            assert tools and '调研收尾' not in messages[0]['content']
            return await super().complete(messages,tools,*a,**kw)
    provider=Provider([tool_reply(call('ls','list_directory',path='workspace')),final('empty')])
    r=asyncio.run(Runtime(provider,inputs,tmp_path/'run',task=get_task('chat'),live=False,workspace=str(root),instruction='list',limits=Limits(max_steps=2,max_model_calls=2)).run())
    assert r['state']=='COMPLETED'

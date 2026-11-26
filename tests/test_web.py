"""S4 first-slice tests. ALL providers here are protocol doubles, not real models."""
import asyncio
from contextlib import contextmanager
import http.client
import json
from pathlib import Path
import threading
import time
import uuid
import pytest

from agentharness.control import queue_instruction, RunPaused
from agentharness.document import check_document
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.tools import snapshot
from agentharness.web import RunManager, WorkbenchServer
from conftest import ScriptedProvider, script, GOLDEN_A, tool_reply, call, final


def wait_for(predicate):
    end=time.monotonic()+10
    while time.monotonic()<end:
        value=predicate()
        if value:
            return value
        time.sleep(.02)
    raise AssertionError('Timed out waiting for controlled offline worker')


def payload(**extra):
    return {'request_id':uuid.uuid4().hex,'mode':'a','profile':'deepseek','instruction':'中文报告',**extra}


def test_manager_pause_resume_preserves_budget_and_written_file(tmp_path):
    providers=iter([ScriptedProvider(script(GOLDEN_A)),ScriptedProvider([final()])])
    manager=RunManager(tmp_path/'web',lambda profile:next(providers))
    identifier=manager.create(payload(pause_after_tools=6))
    wait_for(lambda:not manager.view(identifier)['active'])
    first=manager.view(identifier)
    assert first['state']=='PAUSED' and first['model_calls']==3
    report=manager.path(identifier)/'artifacts/report.json'
    stamp=report.stat().st_mtime_ns
    assert first['can_resume']
    manager.resume(identifier)
    wait_for(lambda:not manager.view(identifier)['active'])
    second=manager.view(identifier)
    assert second['state']=='COMPLETED' and second['model_calls']==4
    assert second['resume_count']==1 and second['summary']['verification']['passed']
    assert report.stat().st_mtime_ns==stamp
    with pytest.raises(ValueError,match='Terminal'):
        manager.resume(identifier)


def test_create_idempotent_same_request_different_request_refused(tmp_path):
    manager=RunManager(tmp_path/'web',lambda p:ScriptedProvider(script(GOLDEN_A)))
    data=payload()
    identifier=manager.create(data)
    assert manager.create(data)==identifier
    with pytest.raises(ValueError,match='different content'):
        manager.create({**data,'instruction':'changed'})
    wait_for(lambda:not manager.view(identifier)['active'])
    assert len(manager.list_runs())==1
    assert manager.view(identifier)['model_calls']==4


@pytest.mark.parametrize('name',['../x.md','C:\\x.md','.env','config.local.md','secret.md','CON.md','a/b.md'])
def test_upload_path_and_secret_name_rejected(tmp_path,name):
    manager=RunManager(tmp_path/'web',lambda p:None)
    with pytest.raises(ValueError):
        manager.create(payload(mode='document',files=[{'name':name,'text':'hello'}]))
    assert not list((manager.storage/'registry').iterdir())


def test_upload_size_duplicate_and_schema_rejected(tmp_path):
    manager=RunManager(tmp_path/'web',lambda p:None)
    cases=[{'files':[{'name':'a.md','text':'x'*131073}]},
           {'files':[{'name':'a.md','text':'x'},{'name':'A.md','text':'y'}]},
           {'files':[]}, {'files':'host path'}, {'pause_after_tools':True}]
    for extra in cases:
        with pytest.raises(ValueError):
            manager.create(payload(mode='document',**extra))


def test_document_uploaded_copy_and_honest_checker(tmp_path):
    text='# 测试项目\n项目目标：检查网页任务链路。\n'
    replies=[tool_reply(call('read','read_file',path='inputs/测试项目.md',start_line=1,max_lines=80)),
             tool_reply(call('write','write_file',path='outputs/report.md',content='# 阅读报告\n本项目目标是检查网页任务链路。来源：inputs/测试项目.md:2\n')),
             final('报告已生成。')]
    manager=RunManager(tmp_path/'web',lambda p:ScriptedProvider(replies))
    identifier=manager.create(payload(mode='document',files=[{'name':'测试项目.md','text':text}]))
    wait_for(lambda:not manager.view(identifier)['active'])
    result=manager.view(identifier)
    assert result['state']=='COMPLETED'
    assert '不验证' in result['summary']['verification']['scope']
    inputs=manager.storage/'inputs'/identifier
    assert (inputs/'测试项目.md').read_text(encoding='utf-8')==text
    assert 'inputs/测试项目.md:2' in manager.artifact(identifier,'report.md')
    with pytest.raises(ValueError):
        manager.artifact(identifier,'../../config.local.json')
    report=manager.path(identifier)/'artifacts/report.md'
    report.write_text('# bad\nmade up inputs/测试项目.md:99\n',encoding='utf-8')
    assert not check_document(inputs,report.parent,snapshot(inputs))['passed']


def test_queued_instruction_only_at_next_complete_tool_boundary(inputs,tmp_path):
    queued=[]
    def event(e):
        if e['type']=='tool_started' and not queued:
            queued.append(queue_instruction(tmp_path/'run','下一轮请优先解释重点。'))
    provider=ScriptedProvider(script(GOLDEN_A))
    result=asyncio.run(Runtime(provider,inputs,tmp_path/'run',live=False,on_event=event).run())
    assert result['state']=='COMPLETED'
    assert not any(m.get('content')=='下一轮请优先解释重点。' for m in provider.requests[0])
    assert any(m.get('content')=='下一轮请优先解释重点。' for m in provider.requests[1])
    cp=json.loads((tmp_path/'run/checkpoint.json').read_text(encoding='utf-8'))
    assert cp['applied_instructions']==queued
    assert sum(m.get('content')=='下一轮请优先解释重点。' for m in cp['messages'])==1


def test_queued_instruction_survives_pause_and_applies_once(inputs,tmp_path):
    def event(e):
        if e['type']=='tool_result':
            raise RunPaused()
    run=tmp_path/'run'
    first=asyncio.run(Runtime(ScriptedProvider(script(GOLDEN_A)),inputs,run,live=False,on_event=event).run())
    assert first['state']=='PAUSED'
    identifier=queue_instruction(run,'恢复后遵守新要求。')
    replies=script(GOLDEN_A)[1:]
    provider=ScriptedProvider(replies)
    result=asyncio.run(Runtime.from_checkpoint(provider,run).run())
    assert result['state']=='COMPLETED'
    messages=json.loads((run/'messages.json').read_text(encoding='utf-8'))
    assert sum(m.get('content')=='恢复后遵守新要求。' for m in messages)==1
    assert identifier in json.loads((run/'checkpoint.json').read_text(encoding='utf-8'))['applied_instructions']


class SlowProvider:
    async def complete(self,*args):
        await asyncio.sleep(60)


@contextmanager
def local_server(manager):
    server=WorkbenchServer(0,manager)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        yield server
    finally:
        manager.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def request(server,path='/',method='GET',data=None,headers=None,cookie=None):
    h={'Host':f'127.0.0.1:{server.server_port}',**(headers or {})}
    if cookie:
        h['Cookie']=cookie
    body=None
    if data is not None:
        body=json.dumps(data,ensure_ascii=False).encode('utf-8')
        h.setdefault('Content-Type','application/json')
    conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
    conn.request(method,path,body=body,headers=h)
    response=conn.getresponse()
    raw=response.read()
    result=(response.status,dict(response.getheaders()),raw)
    conn.close()
    return result


def session(server):
    status,headers,_=request(server)
    assert status==200
    return headers['Set-Cookie'].split(';')[0]


def test_http_session_host_origin_limits_and_no_secret_surface(tmp_path):
    manager=RunManager(tmp_path/'web',lambda p:ScriptedProvider(script(GOLDEN_A)))
    with local_server(manager) as server:
        assert server.server_address[0]=='127.0.0.1'
        assert request(server,'/api/config')[0]==403
        assert request(server,headers={'Host':'evil.example'})[0]==403
        assert request(server,headers={'Sec-Fetch-Site':'cross-site'})[0]==403
        cookie=session(server)
        auth={'X-Harness-UI':'1'}
        assert request(server,'/api/config',cookie=cookie,headers=auth)[0]==200
        assert request(server,'/api/runs','POST',payload(),cookie=cookie,headers=auth)[0]==403
        assert request(server,'/api/runs','POST',payload(),cookie=cookie,headers={**auth,'Origin':'http://evil.example'})[0]==403
        good={**auth,'Origin':server.origin}
        assert request(server,'/api/runs','POST',[],cookie=cookie,headers=good)[0]==400
        status,headers,raw=request(server)
        assert 'frame-ancestors' in headers['Content-Security-Policy']
        assert b'innerHTML' not in (Path(__file__).parents[1]/'src/agentharness/web_assets/app.js').read_bytes()
        assert 'HttpOnly' in headers['Set-Cookie'] and 'SameSite=Strict' in headers['Set-Cookie']
        assert request(server,'/config.local.json',cookie=cookie,headers=auth)[0]==404
        assert request(server,'/api/runs/../../config.local.json',cookie=cookie,headers=auth)[0] in {400,404}


def test_http_disconnect_refresh_cursor_and_cancel(tmp_path):
    manager=RunManager(tmp_path/'web',lambda p:SlowProvider())
    with local_server(manager) as server:
        cookie=session(server)
        h={'X-Harness-UI':'1','Origin':server.origin}
        data=payload()
        status,_,raw=request(server,'/api/runs','POST',data,cookie=cookie,headers=h)
        assert status==202
        identifier=json.loads(raw)['id']
        wait_for(lambda:manager.view(identifier)['model_calls']==1)
        # Original HTTP connection has already closed; worker must remain alive.
        session(server)  # refresh, same server-side browser session
        assert manager.view(identifier)['active']
        status,_,raw=request(server,f'/api/runs/{identifier}/events?after=0',cookie=cookie,headers=h)
        events=json.loads(raw)
        assert status==200 and events['cursor']>0
        status,_,raw=request(server,f'/api/runs/{identifier}/events?after={events["cursor"]}',cookie=cookie,headers=h)
        assert not json.loads(raw)['events']
        assert request(server,'/api/runs','POST',payload(),cookie=cookie,headers=h)[0]==400
        assert request(server,f'/api/runs/{identifier}/instruction','POST',{'text':'下一轮才生效'},cookie=cookie,headers=h)[0]==202
        assert request(server,f'/api/runs/{identifier}/cancel','POST',{},cookie=cookie,headers=h)[0]==202
        wait_for(lambda:not manager.view(identifier)['active'])
        view=manager.view(identifier)
        assert view['state']=='CANCELLED' and view['model_calls']==1
        assert not view['supplements'][0]['applied']


def test_manager_restart_lists_and_resumes_without_browser_state(tmp_path):
    providers=iter([ScriptedProvider(script(GOLDEN_A)),ScriptedProvider([final()])])
    factory=lambda profile:next(providers)
    manager=RunManager(tmp_path/'web',factory)
    identifier=manager.create(payload(pause_after_tools=6))
    wait_for(lambda:not manager.view(identifier)['active'])
    manager2=RunManager(tmp_path/'web',factory)
    assert manager2.list_runs()[0]['state']=='PAUSED'
    manager2.supplement(identifier,'恢复后使用中文。')
    manager2.resume(identifier)
    wait_for(lambda:not manager2.view(identifier)['active'])
    view=manager2.view(identifier)
    assert view['state']=='COMPLETED' and view['model_calls']==4
    assert view['supplements'][0]['applied']


def test_event_poll_ignores_torn_utf8_tail_without_losing_complete_records(tmp_path):
    manager=RunManager(tmp_path/'web',lambda p:ScriptedProvider(script(GOLDEN_A)))
    identifier=manager.create(payload())
    wait_for(lambda:not manager.view(identifier)['active'])
    events=manager.events(identifier,0)
    last=events[-1]['seq']
    path=manager.path(identifier)/'events.jsonl'
    partial=json.dumps({'seq':last+1,'type':'test','text':'中文'},ensure_ascii=False).encode('utf-8')
    with path.open('ab') as out:
        out.write(partial[:-3])
    assert manager.events(identifier,last)==[]
    with path.open('ab') as out:
        out.write(partial[-3:]+b'\n')
    assert manager.events(identifier,last)[0]['text']=='中文'


def test_restart_budget_and_version_change_are_not_silently_migrated(tmp_path,monkeypatch):
    manager=RunManager(tmp_path/'web',lambda p:ScriptedProvider(script(GOLDEN_A)))
    identifier=manager.create(payload(pause_after_tools=1))
    wait_for(lambda:not manager.view(identifier)['active'])
    import agentharness.web as module
    monkeypatch.setattr(module,'source_version',lambda:{'changed':'yes'})
    assert not manager.view(identifier)['can_resume']
    with pytest.raises(ValueError,match='Source changed'):
        manager.resume(identifier)


def test_completed_run_rejects_late_instruction_and_keeps_report(tmp_path):
    manager=RunManager(tmp_path/'web',lambda p:ScriptedProvider(script(GOLDEN_A)))
    identifier=manager.create(payload())
    wait_for(lambda:not manager.view(identifier)['active'])
    before=manager.artifact(identifier,'report.md')
    with pytest.raises(ValueError,match='cannot accept'):
        manager.supplement(identifier,'重写所有结果')
    assert manager.artifact(identifier,'report.md')==before

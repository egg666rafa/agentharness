"""Fixed cross-chain tests; no real model, network or production listener."""
import asyncio
from hashlib import sha256
import json

import pytest

from agentharness import public_web
from agentharness.config import Limits
from agentharness.control import RunPaused
from agentharness.delivery import chat_task
from agentharness.dispatcher import ToolDispatcher
from agentharness.persistence import load_checkpoint
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, call, final, tool_reply


SOURCE_URL = 'https://example.com/public-receipt'
SOURCE = 'Public fixture receipt 314 with exact text.'
REPORT = f'# Report\n{SOURCE}\n'
SPEC = {'path':'outputs/report.md','headings':['# Report']}


def downloaded(url, body, media='text/plain'):
    return {'raw':body,'final_url':url,'content_type':media,'encoding':'utf-8',
            'download_truncated':False,'redirects':[]}


@pytest.mark.parametrize('pause_after_read', [False, True], ids=['continuous','resume_after_fetch'])
def test_research_can_use_remaining_tools_for_explicit_delivery(tmp_path, monkeypatch, pause_after_read):
    inputs=tmp_path/'inputs';inputs.mkdir()
    workspace=tmp_path/'project';workspace.mkdir()
    run=tmp_path/'run'
    fetches=[]
    async def download(url):
        fetches.append(url)
        return downloaded(url,SOURCE.encode())
    monkeypatch.setattr(public_web,'download',download)
    replies=[tool_reply(call('fetch','web_fetch',url=SOURCE_URL)),
             tool_reply(call('write','write_file',path='outputs/report.md',content=REPORT)),
             tool_reply(call('readback','read_file',path='outputs/report.md',start_line=1,max_lines=4)),
             final('Submitted the report with the source receipt.')]
    def pause(e):
        if e['type']=='tool_result' and e['tool']=='web_fetch':
            raise RunPaused()
    first=Runtime(ScriptedProvider(replies[:1] if pause_after_read else replies),inputs,run,
                  live=False,task=chat_task(SPEC),workspace=str(workspace),
                  limits=Limits(max_tool_calls=3,max_model_calls=4,max_steps=4),
                  instruction='Read the receipt, write the requested Markdown, and read it back.',
                  on_event=pause if pause_after_read else None)
    result=asyncio.run(first.run())
    if pause_after_read:
        assert (result['state'],result['model_calls'],result['tool_calls'])==('PAUSED',1,1)
        assert not (run/'artifacts/report.md').exists()
        result=asyncio.run(Runtime.from_checkpoint(ScriptedProvider(replies[1:]),run).run())
        assert result['resume_count']==1
    assert (result['state'],result['reason'])==('COMPLETED','model_finished_and_verified')
    assert (result['model_calls'],result['tool_calls'])==(4,3)
    assert fetches==[SOURCE_URL]
    actual=(run/'artifacts/report.md').read_bytes()
    assert actual==REPORT.encode() and result['verification']['sha256']==sha256(actual).hexdigest()
    assert result['delivery_state']['stage']=='committed'
    ctx=lambda n:json.loads((run/f'request_contexts/{n:04d}.json').read_text(encoding='utf-8'))
    second,third,last=ctx(2),ctx(3),ctx(4)
    assert SOURCE in second['messages'][-1]['content']
    assert 'write_file' in {t['function']['name'] for t in second['tools']}
    assert 'read_file' in {t['function']['name'] for t in third['tools']}
    assert last['tools']==[] and SOURCE in last['messages'][-1]['content']


@pytest.mark.parametrize('change_after_gate', [False, True], ids=['unchanged','heading_removed'])
def test_final_delivery_receipt_agrees_with_recheck(tmp_path, change_after_gate):
    inputs=tmp_path/'inputs';inputs.mkdir()
    run=tmp_path/'run'
    def change(e):
        if change_after_gate and e['type']=='delivery_transition' and e['stage']=='committed':
            (run/'artifacts/report.md').write_text('Missing required heading.',encoding='utf-8')
    p=ScriptedProvider([tool_reply(call('write','write_file',path='outputs/report.md',content=REPORT)),final()])
    result=asyncio.run(Runtime(p,inputs,run,task=chat_task(SPEC),live=False,instruction='Deliver report.',
                               limits=Limits(max_model_calls=2,max_steps=2),on_event=change).run())
    verification=result['verification']
    assert result['state']==('FAILED' if change_after_gate else 'COMPLETED')
    assert verification['status']==('FAIL' if change_after_gate else 'PASS')
    if change_after_gate:
        assert result['reason']=='post_run_verification_failed'
    gate=load_checkpoint(run)['delivery_state']
    assert gate==result['delivery_state']
    assert gate['stage']==('failed' if change_after_gate else 'committed')
    assert gate['last_result']==verification
    assert verification['sha256']==sha256((run/'artifacts/report.md').read_bytes()).hexdigest()


@pytest.mark.parametrize(('payload','media'), [(b'','text/plain'), (b' \r\n\t','application/json')])
def test_blank_web_response_is_not_evidence_and_other_source_remains_usable(tmp_path,monkeypatch,payload,media):
    inputs=tmp_path/'inputs';inputs.mkdir()
    workspace=tmp_path/'project';workspace.mkdir()
    outputs=tmp_path/'outputs';outputs.mkdir()
    policy=get_task('chat').policy
    fetches=[]
    async def download(url):
        fetches.append(url)
        return downloaded(url,SOURCE.encode()) if url==SOURCE_URL else downloaded(url,payload,media)
    monkeypatch.setattr(public_web,'download',download)
    tools=WorkspaceTools(inputs,outputs,policy,workspace)
    from agentharness.control import RunControl
    dispatcher=ToolDispatcher(tools,policy,RunControl())
    async def run():
        miss='https://example.com/blank'
        for url in (miss,miss+'#fragment'):
            outcome=await dispatcher.execute_async('web_fetch',json.dumps({'url':url}),20)
            assert not outcome.result['ok']
            assert outcome.result['error']['code']=='web_source_unavailable' and outcome.error_action=='repair'
            assert 'document_no_text' in outcome.result['error']['message']
        good=await dispatcher.execute_async('web_fetch',json.dumps({'url':SOURCE_URL}),20)
        assert good.result['ok'] and good.result['data']['text']==SOURCE
        assert fetches==[miss,SOURCE_URL]
    asyncio.run(run())
"""PydanticAI + real provider SDK over counted MockTransport, never live."""
import asyncio
from contextlib import aclosing
from dataclasses import replace
import json
import os
import shutil
import sqlite3
import subprocess

import httpx
from openai import AsyncOpenAI
import pytest

pytest.importorskip('pydantic_ai')

from agentharness.cli import main
from agentharness.events import ApprovalGate
from agentharness.terminal_ledger import terminal_ledger
from test_execution import FakeBackend
from test_sol_stream import event, sse


USAGE = {'prompt_tokens':40,'completion_tokens':8,'total_tokens':48}


def stream(mode='text', usage=USAGE, model='gpt-6.1-sol', text='hello', finish=True, tool_name='read_context'):
    delta = {'content':text}
    if mode=='tool':
        delta = {'tool_calls':[{'index':0,'type':'function','function':{'name':'bash',
                          'arguments':'{"command":"fixture-only","timeout_seconds":1}'}}]}
    elif mode=='read':
        delta = {'tool_calls':[{'index':0,'id':f'call_{tool_name}','type':'function','function':{'name':tool_name,
                          'arguments':text}}]}
    if model=='deepseek-flash':delta['reasoning_content']='fixture reasoning is not a user delta'
    envelope={'id':'fixture','model':model,'object':'chat.completion.chunk','created':1}
    packets=[dict(envelope,choices=[{'delta':delta,'index':0,'finish_reason':None}])]
    if finish:packets.append(dict(envelope,choices=[{'delta':{},'index':0,'finish_reason':'stop' if mode=='text' else 'tool_calls'}]))
    if usage is not None:packets.append(dict(envelope,choices=[],usage=usage))
    payload=''.join(f'data: {json.dumps(p)}\n\n' for p in packets) + ('data: [DONE]\n\n' if finish else '')
    return httpx.Response(200,headers={'content-type':'text/event-stream'},content=payload.encode())


class IsolatedPort(FakeBackend):
    def fork(self):
        return self

    async def run_named(self, command, work_root, timeout, name):
        self.last_cleanup_confirmed=True
        return await self.run(command,work_root,timeout)


def fixture_client(handler):
    def factory(config, key):
        assert key in ('fixture-relay','fixture-official')
        return AsyncOpenAI(base_url=config.base_url,api_key=key,max_retries=0,
                           http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return factory


@pytest.fixture(autouse=True)
def fake_keys(monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_RELAY_API_KEY','fixture-relay')
    monkeypatch.setenv('DEEPSEEK_API_KEY','fixture-official')


async def consume(ledger, session, handler, *, answer=True, close_at_approval=False):
    gate=ApprovalGate()
    seen=[]
    async with aclosing(ledger.stream(session,'test offline',gate,client_factory=fixture_client(handler))) as events:
        async for e in events:
            seen.append(e)
            if e['type']=='approval_requested':
                assert not ledger.backend.commands
                assert not list((ledger.manager.storage/'turns').glob('*/execution-state.json'))
                if close_at_approval:break
                assert not gate.answer('wrong-id',True)
                assert gate.answer(e['request_id'], answer)
                assert not gate.answer(e['request_id'],True)
    assert gate.pending is None
    return seen


@pytest.mark.parametrize('rejected',['initial','retry'])
def test_budget_reservation_rejection_does_not_send_http(tmp_path,rejected):
    requests=[]
    storage=tmp_path/'terminal'

    def handler(req):
        rows=json.loads(next((storage/'turns').glob('*/model-attempts.json')).read_text(encoding='utf-8'))
        requests.append(req)
        assert len(rows)==len(requests)==1
        assert rows[-1]['status']=='reserved_unknown_usage'
        return httpx.Response(429,headers={'retry-after':'0'},json={'error':{'message':'fixture'}})

    async def run():
        async with terminal_ledger(storage,None) as ledger:
            ledger.limits=replace(ledger.limits,max_model_calls=1,
                max_context_estimated_tokens=1 if rejected=='initial' else 64000)
            return await consume(ledger,ledger.select(None,None,None),handler)
    seen=asyncio.run(asyncio.wait_for(run(),10))
    assert len(requests)==(rejected=='retry')
    assert seen[-1]['summary']['state']=='LIMITED'
    assert seen[-1]['summary']['reason']==('model_call_budget' if rejected=='retry' else 'context_budget')


@pytest.mark.parametrize('mode',['approved','denied','missing_usage','partial_usage','disconnect','cancel'])
def test_tools_cannot_run_before_usage_gate_and_approval(tmp_path,mode):
    storage=tmp_path/'terminal'; requests=[]; backend=IsolatedPort()
    profile='eval' if mode in {'missing_usage','partial_usage'} else 'daily'
    model='deepseek-flash' if profile=='eval' else 'gpt-6.1-sol'

    def handler(req):
        payload=json.loads(req.content)
        requests.append(payload)
        assert payload['stream_options']=={'include_usage':True}
        assert payload['model']==model
        if profile=='eval':
            assert payload['thinking']=={'type':'enabled'} and payload['reasoning_effort']=='high'
            assert 'max_tokens' in payload
        if len(requests)==1:
            actual=None if mode=='missing_usage' else {'prompt_tokens':30} if mode=='partial_usage' else USAGE
            return stream('tool',model=model,usage=actual,finish=mode!='disconnect')
        if mode=='disconnect':return stream('tool',model=model,finish=False)
        return stream(model=model)

    async def run():
        async with terminal_ledger(storage,None) as ledger:
            ledger.backend=backend
            ledger.limits=replace(ledger.limits,max_model_calls=2)
            return await consume(ledger,ledger.select(None,profile,None),handler,answer=mode!='denied',close_at_approval=mode=='cancel')
    seen=asyncio.run(asyncio.wait_for(run(),12))
    assert backend.commands==(['fixture-only'] if mode=='approved' else [])
    if mode=='disconnect':assert len(requests)==1  # A visible framework tool delta forbids replay.
    types=[e['type'] for e in seen]
    assert ('approval_requested' in types)==(mode in {'approved','denied','cancel'})
    receipt = list((storage/'turns').glob('*/execution-state.json'))
    assert bool(receipt)==(mode=='approved')
    if mode=='approved':
        assert types==['tool_started','approval_requested','tool_result','text_delta','turn_summary']
        assert seen[-1]['summary']['final']=='hello'
    if profile=='eval':assert seen[-1]['summary']['reason']=='missing_reported_usage'
    if mode=='denied':assert seen[-1]['summary']['reason']=='approval_denied'
    if mode=='cancel':assert types[-1]=='approval_requested'


@pytest.mark.parametrize('status',[None,400,502])
def test_daily_estimate_never_reduces_reserved_budget(tmp_path,status):
    storage=tmp_path/'terminal'; requests=[]
    def handler(req):
        requests.append(json.loads(req.content))
        if len(requests)==1 and status:
            return httpx.Response(status,headers={'retry-after':'0'},json={'error':
                {'param':'stream_options','code':'unsupported_parameter','message':'stream_options not supported'}})
        return stream(usage=None)
    async def run():
        async with terminal_ledger(storage,None) as ledger:
            return await consume(ledger,ledger.select(None,'daily',None),handler)
    seen=asyncio.run(asyncio.wait_for(run(),10))
    assert seen[-1]['summary']['state']=='COMPLETED'
    assert [r.get('stream_options') for r in requests]==([{'include_usage':True}] if status is None else
             [{'include_usage':True},None if status==400 else {'include_usage':True}])
    rows=json.loads(next((storage/'turns').glob('*/model-attempts.json')).read_text(encoding='utf-8'))
    assert len(rows)==len(requests)
    for row in rows:assert row['output_charged']==row['max_output_tokens'] and 'usage' not in row
    assert rows[-1]['estimated_usage']['source']=='estimated'


def test_recent_resume_uses_existing_wal_and_history(tmp_path):
    storage=tmp_path/'terminal'; requests=[]
    def handler(req):
        requests.append(json.loads(req.content))
        return stream(text='recorded answer')
    async def run():
        async with terminal_ledger(storage,None) as ledger:
            first=ledger.select(None,None,None)
            second=ledger.select(None,None,None)
            await consume(ledger,second,handler)
        async with terminal_ledger(storage,None) as ledger:
            assert ledger.manager.store.db.execute('PRAGMA journal_mode').fetchone()[0]=='wal'
            assert ledger.select('',None,None)['id']==second['id']
            assert ledger.select(first['id'],None,None)['id']==first['id']
            seen=await consume(ledger,ledger.select('',None,None),handler)
            assert seen[-1]['summary']['state']=='COMPLETED'
    asyncio.run(asyncio.wait_for(run(),10))
    assert len(requests)==2 and 'recorded answer' in json.dumps(requests[1]['messages'])


def test_cli_chat_help_accepts_implicit_resume(capsys):
    with pytest.raises(SystemExit) as e:main(['chat','--help'])
    assert e.value.code==0 and '--resume [SESSION_ID]' in capsys.readouterr().out


def test_bash_archives_large_output_and_read_context_pages(tmp_path):
    storage=tmp_path/'terminal'; requests=[]
    full_output='x'*7500 + 'end-marker'
    backend=IsolatedPort(results=[{'exit_code':0,'output':full_output,'truncated':False,'seconds':.1}])
    def handler(req):
        payload=json.loads(req.content);requests.append(payload)
        if len(requests)==1:return stream('tool')
        results=[m for m in payload['messages'] if m['role']=='tool']
        if len(requests)==2:
            data=json.loads(results[-1]['content'])['data']
            assert 'end-marker' not in data['output'] and data['archived_chars']==len(full_output)
            return stream('read', text=json.dumps({'ref':data['context_ref'],'offset':7499,'max_chars':3}))
        data=json.loads(results[-1]['content'])['data']
        assert data['text']==full_output[7499:7502] and data['next_offset']==7502
        return stream(text='done')
    async def run():
        async with terminal_ledger(storage,None) as ledger:
            ledger.backend=backend
            return await consume(ledger,ledger.select(None,None,None),handler)
    seen=asyncio.run(asyncio.wait_for(run(),10))
    assert backend.commands==['fixture-only'] and seen[-1]['summary']['tool_calls']==2
    assert seen[-1]['summary']['final']=='done'


def test_daily_responses_uses_builtin_sse_adapter_and_keeps_usage_unknown(tmp_path):
    import agentharness.config as config
    config.LOCAL_CONFIG_PATH.write_text(json.dumps({'base_url':'https://api.yunsuisui.top/v1',
        'model':'gpt-6.2-sol','reasoning_effort':'high','reasoning_protocol':'responses',
        'api_key':'fixture-relay'}),encoding='utf-8')
    storage=tmp_path/'terminal'; requests=[]
    body={'id':'response-fixture','model':'gpt-6.2-sol','status':'completed','output':[{
        'type':'message','id':'msg_1','role':'assistant','status':'completed',
        'content':[{'type':'output_text','text':'Hello','annotations':[]}]}]}

    def handler(request):
        assert request.url.path.endswith('/responses')
        payload=json.loads(request.content);requests.append(payload)
        assert payload['store'] is False and payload['reasoning']['effort']=='high'
        assert 'stream_options' not in payload
        return httpx.Response(200,headers={'content-type':'text/event-stream'},content=sse(
            event('output_text.delta',output_index=0,content_index=0,item_id='msg_1',delta='Hello'),
            event('completed',response=body)))

    async def run():
        async with terminal_ledger(storage,None) as ledger:
            return await consume(ledger,ledger.select(None,'daily',None),handler)
    seen=asyncio.run(asyncio.wait_for(run(),10))
    assert seen[-1]['summary']['final']=='Hello' and len(requests)==1
    row=json.loads(next((storage/'turns').glob('*/model-attempts.json')).read_text(encoding='utf-8'))[0]
    assert row['estimated_usage']['source']=='estimated' and row['output_charged']==row['max_output_tokens']


def test_published_text_is_not_replayed_on_disconnect(tmp_path):
    storage=tmp_path/'terminal'; requests=[]
    def handler(req):
        requests.append(req)
        return stream(text='visible partial',usage=None,finish=False)
    async def run():
        async with terminal_ledger(storage,None) as ledger:
            return await consume(ledger,ledger.select(None,None,None),handler)
    seen=asyncio.run(asyncio.wait_for(run(),10))
    assert len(requests)==1
    assert [e['text'] for e in seen if e['type']=='text_delta']==['visible partial']
    assert seen[-1]['summary']['state']=='FAILED'


def test_pre_output_transport_disconnect_is_retried_with_separate_receipt(tmp_path):
    storage=tmp_path/'terminal'; requests=[]

    class BrokenBody(httpx.AsyncByteStream):
        closed = False
        async def __aiter__(self):
            yield b': keepalive\n\n'
            raise httpx.RemoteProtocolError('fixture connection reset')
        async def aclose(self):
            self.closed = True

    body=BrokenBody()
    def handler(req):
        requests.append(req)
        if len(requests)==1:
            return httpx.Response(200,headers={'content-type':'text/event-stream'},stream=body)
        return stream()
    async def run():
        async with terminal_ledger(storage,None) as ledger:
            return await consume(ledger,ledger.select(None,None,None),handler)
    seen=asyncio.run(asyncio.wait_for(run(),10))
    assert body.closed and len(requests)==seen[-1]['summary']['model_calls']==2
    rows=json.loads(next((storage/'turns').glob('*/model-attempts.json')).read_text(encoding='utf-8'))
    assert [r['status'] for r in rows]==['reserved_unknown_usage','reported']


def test_reservation_write_failure_prevents_http(tmp_path,monkeypatch):
    from agentharness.run_storage import LocalRunStateStore
    storage=tmp_path/'terminal'; requests=[]
    original=LocalRunStateStore.save_json
    def save(store,relative,data):
        if relative=='model-attempts.json':raise OSError('fixture disk budget ledger failure')
        return original(store,relative,data)
    monkeypatch.setattr(LocalRunStateStore,'save_json',save)

    def handler(req):
        requests.append(req)
        raise AssertionError('HTTP must not fire without a durable hold')

    async def run():
        async with terminal_ledger(storage,None) as ledger:
            session=ledger.select(None,None,None)
            with pytest.raises(OSError,match='fixture disk'):
                await consume(ledger,session,handler)
            with pytest.raises(ValueError,match='no automatic replay'):
                await consume(ledger,session,handler)
            assert ledger.manager.store.rows('SELECT state FROM turns')==[{'state':'INTERRUPTED'}]
    asyncio.run(asyncio.wait_for(run(),10))
    assert requests==[]


def test_noninteractive_terminal_denies_approval(monkeypatch):
    from types import SimpleNamespace
    from agentharness import chat_cli
    monkeypatch.setattr(chat_cli.sys,'stdin',SimpleNamespace(isatty=lambda:False))
    assert asyncio.run(chat_cli.terminal_approval({})) is False


def test_wiki_search_then_read_via_two_sse_tool_calls(tmp_path):
    from agentharness.wiki_index import WikiIndex

    vault = tmp_path / 'vault'
    vault.mkdir()
    storage = tmp_path / 'storage'
    storage.mkdir()
    (vault / 'journal.md').write_text('# WAL\n## 崩溃恢复\nLoad journal.\n' + 'x'*340 + '\nPrivate tail marker.', encoding='utf-8')
    wiki = WikiIndex(vault, storage / 'wiki-index')
    assert wiki.sync().chunks == 2
    requests = []

    def handler(req):
        body = json.loads(req.content)
        requests.append(body)
        offered = [tool['function']['name'] for tool in body['tools']]
        assert {'wiki_search', 'wiki_read', 'read_context'} <= set(offered) and 'bash' not in offered
        tool_results = [m for m in body['messages'] if m['role'] == 'tool']
        if len(requests) == 1:
            assert not tool_results
            return stream('read', tool_name='wiki_search', text=json.dumps({'query': 'WAL 恢复', 'limit': 1}))
        if len(requests) == 2:
            hit = json.loads(tool_results[-1]['content'])['chunks'][0]
            assert set(hit) == {'chunk_id', 'file_path', 'heading_path', 'line_range', 'score', 'snippet'}
            assert hit['heading_path'] == 'journal > WAL > 崩溃恢复' and 'Private tail marker.' not in hit['snippet']
            start, end = hit['line_range']
            return stream('read', tool_name='wiki_read', text=json.dumps({
                'file_path': hit['file_path'], 'start_line': start, 'end_line': end}))
        assert json.loads(tool_results[-1]['content'])['note']['content'].endswith('Private tail marker.')
        return stream(text='retrieved')

    async def run():
        async with terminal_ledger(storage, None, wiki=wiki) as ledger:
            return await consume(ledger, ledger.select(None, 'daily', None), handler)

    events = asyncio.run(asyncio.wait_for(run(), 12))
    assert len(requests) == 3
    assert [e['tool'] for e in events if e['type'] == 'tool_started'] == ['wiki_search', 'wiki_read']
    assert not any(e['type'] == 'approval_requested' for e in events)
    assert events[-1]['summary']['final'] == 'retrieved'


@pytest.mark.parametrize('mode', ['missing_usage', 'tool_budget', 'no_wiki'])
def test_wiki_respects_existing_admission(tmp_path, monkeypatch, mode):
    from agentharness.wiki_index import WikiIndex

    vault = tmp_path / 'vault'
    vault.mkdir()
    wiki = WikiIndex(vault, tmp_path / 'index')
    wiki.sync()

    def blocked_read(*args):
        pytest.fail('Wiki search ran before admission')

    monkeypatch.setattr(wiki, 'search', blocked_read)

    def handler(req):
        payload = json.loads(req.content)
        tools = [x['function']['name'] for x in payload['tools']]
        if mode == 'no_wiki':
            assert 'wiki_search' not in tools and 'wiki_read' not in tools
            return stream(model='deepseek-flash')
        assert 'wiki_search' in tools and 'wiki_read' in tools
        return stream('read', model='deepseek-flash', usage=None if mode == 'missing_usage' else USAGE,
                      tool_name='wiki_search', text='{"query":"demo"}')

    async def run():
        async with terminal_ledger(tmp_path / 'storage', None, wiki=wiki if mode != 'no_wiki' else None) as ledger:
            if mode == 'tool_budget':
                ledger.limits = replace(ledger.limits, max_tool_calls=1)
                deps = ledger._deps

                def exhausted(*args):
                    d = deps(*args)
                    d.tools = d.limits.max_tool_calls
                    return d

                monkeypatch.setattr(ledger, '_deps', exhausted)
            return await consume(ledger, ledger.select(None, 'eval', None), handler)

    events = asyncio.run(asyncio.wait_for(run(), 12))
    assert events[-1]['summary']['reason'] == {
        'missing_usage': 'missing_reported_usage', 'tool_budget': 'tool_call_budget', 'no_wiki': 'model_finished',
    }[mode]


def test_repl_config_and_reindex_do_not_submit_turns(tmp_path, monkeypatch, capsys):
    from agentharness import config
    from agentharness.terminal_ledger import TerminalLedger

    vault = tmp_path / 'vault'
    vault.mkdir()
    (vault / 'one.md').write_text('reindex fixture', encoding='utf-8')
    setting = tmp_path / 'config.local.chat.json'
    setting.write_text('{"wiki_dir":"vault"}', encoding='utf-8')
    monkeypatch.setattr(config, 'CHAT_CONFIG_PATH', setting)
    monkeypatch.delenv('AGENTHARNESS_WIKI_DIR', raising=False)
    assert config.load_wiki_dir() == vault

    async def not_called(*args, **kwargs):
        pytest.fail('Local-only command went through model loop')
        yield

    monkeypatch.setattr(TerminalLedger, 'stream', not_called)
    inputs = iter(['/reindex', '/exit'])
    monkeypatch.setattr('builtins.input', lambda _: next(inputs))
    storage = tmp_path / 'ledger'
    assert main(['chat', '--storage', str(storage)]) == 0
    err = capsys.readouterr().err
    assert err.count('Ready: 1 files, 1 chunks (1 reindexed') == 2
    assert list((storage / 'wiki-index').glob('wiki-v1-*.sqlite3'))
    with sqlite3.connect(storage / 'sessions.sqlite3') as db:
        assert db.execute('SELECT count(*) FROM turns').fetchone() == (0,)
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='full_fts'").fetchone()
    monkeypatch.setenv('AGENTHARNESS_WIKI_DIR', str(tmp_path / 'missing'))
    assert config.load_wiki_dir() == tmp_path / 'missing'
    inputs = iter(['/exit'])
    assert main(['chat', '--storage', str(tmp_path / 'second')]) == 0
    assert 'continuing without Wiki tools' in capsys.readouterr().err
    monkeypatch.setenv('AGENTHARNESS_WIKI_DIR', '')
    assert config.load_wiki_dir() is None


def test_shortcuts_prompt_and_scope(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    from agentharness import chat_cli
    from agentharness.wiki_index import WikiIndex

    (tmp_path / 'notes.md').write_text('do not pre-inject note body', encoding='utf-8')
    index = WikiIndex(tmp_path, tmp_path / 'index')
    ledger = SimpleNamespace(wiki=index)
    session = {'workspace_path': str(tmp_path / 'bound')}
    targets = []
    monkeypatch.setattr(chat_cli, 'recent_commits', lambda bound: targets.append(bound) or ['123a demo'])
    prompt = chat_cli.shortcut('/repo', session, ledger, None)
    assert 'approval' in prompt and '123a demo' in prompt and targets == [session['workspace_path']]
    with pytest.raises(ValueError, match='Usage'):
        chat_cli.shortcut('/repo ../different', session, ledger, None)
    assert len(targets) == 1
    monkeypatch.setattr(chat_cli, 'recent_commits', lambda _: [])
    assert 'unavailable' in chat_cli.shortcut('/repo', {}, ledger, None)
    assert 'unavailable' in capsys.readouterr().err
    assert chat_cli.shortcut('/digest notes.md', session, ledger, None).endswith('Literal material:\nnotes.md')
    result = chat_cli.shortcut('/digest @notes.md', session, ledger, None)
    assert 'via wiki_read' in result and 'notes.md' in result and 'do not pre-inject' not in result
    with pytest.raises(ValueError):
        chat_cli.shortcut('/digest @../outside.md', session, ledger, None)
    with pytest.raises(ValueError):
        chat_cli.shortcut('/digest', session, ledger, None)
    assert chat_cli.shortcut('plain input', session, ledger, None) == 'plain input'


def test_repo_git_log_fixed_to_bound_source(tmp_path, monkeypatch):
    from agentharness.chat_cli import recent_commits

    git = shutil.which('git.exe' if os.name == 'nt' else 'git')
    if not git:
        pytest.skip('Git executable is not installed')
    repo = tmp_path / 'repo'
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')

    def setup(*args):
        subprocess.run([git, '-C', str(repo), '-c', 'user.name=Fixture', '-c', 'user.email=fixture@local',
                        *args], env=env, capture_output=True, timeout=5, check=True)

    setup('init', '--template=')
    for i in range(6):
        setup('commit', '--allow-empty', '-m', f'fixture entry {i}')
    monkeypatch.setenv('GIT_DIR', str(tmp_path / 'does_not_exist'))
    log = recent_commits(repo)
    assert len(log) == 5 and [line.split()[-1] for line in log] == ['5', '4', '3', '2', '1']
    child = repo / 'not-a-repo'
    child.mkdir()
    assert not recent_commits(child)  # Git must not discover its parent.
    (child / '.git').write_text('gitdir: ../.git\n', encoding='utf-8')
    assert not recent_commits(child) and not recent_commits(None)


def test_repl_sync_error_keeps_plain_chat_available(tmp_path, monkeypatch, capsys):
    from agentharness.terminal_ledger import TerminalLedger
    from agentharness.wiki_index import WikiIndex

    vault = tmp_path / 'vault'
    vault.mkdir()
    monkeypatch.setenv('AGENTHARNESS_WIKI_DIR', str(vault))

    def unavailable(self, **kwargs):
        raise sqlite3.OperationalError('private fixture error; do not print')

    monkeypatch.setattr(WikiIndex, 'sync', unavailable)
    calls = []

    async def plain_chat(self, session, text, approvals):
        assert self.wiki is None
        calls.append(text)
        yield {'type': 'text_delta', 'text': 'plain chat works'}

    monkeypatch.setattr(TerminalLedger, 'stream', plain_chat)
    inputs = iter(['normal chat', '/exit'])
    monkeypatch.setattr('builtins.input', lambda _: next(inputs))
    assert main(['chat', '--storage', str(tmp_path / 'ledger')]) == 0
    output = capsys.readouterr()
    assert calls == ['normal chat'] and 'plain chat works' in output.out
    assert 'Sync failed; continuing without Wiki tools.' in output.err and 'private fixture error' not in output.err


def test_late_stream_error_does_not_publish_completion(tmp_path, monkeypatch):
    from agentharness import pai_chat

    async def late_failure(*args, **kwargs):
        yield {'type': 'text_delta', 'text': 'partial'}
        yield {'type': 'turn_summary', 'summary': {'state': 'COMPLETED', 'final': 'not durable'}}
        raise OSError('fixture close failure')

    monkeypatch.setattr(pai_chat, 'stream_turn', late_failure)

    async def scenario():
        async with terminal_ledger(tmp_path / 'ledger', None) as ledger:
            session = ledger.select(None, 'eval', None)
            seen = []
            with pytest.raises(OSError, match='fixture close failure'):
                async for event in ledger.stream(session, 'offline', ApprovalGate()):
                    seen.append(event)
            assert [e['type'] for e in seen] == ['text_delta']
            assert ledger.manager.store.rows('SELECT state FROM turns') == [{'state': 'INTERRUPTED'}]
            with pytest.raises(ValueError, match='no automatic replay'):
                async for _ in ledger.stream(session, 'retry', ApprovalGate()):
                    pass

    asyncio.run(scenario())


def test_oversized_bash_is_corrected_before_approval(tmp_path):
    backend = IsolatedPort()
    requests = []
    long_command = 'printf %s ' + 'x' * 8001

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if len(requests) == 1:
            return stream('read', model='deepseek-flash', tool_name='bash',
                          text=json.dumps({'command': long_command}))
        if len(requests) == 2:
            assert not backend.commands
            feedback = [m['content'] for m in payload['messages'] if m['role'] == 'tool']
            assert feedback and 'at most 8000' in feedback[-1] and long_command not in feedback[-1]
            return stream('tool', model='deepseek-flash')
        assert len(requests) == 3
        return stream(model='deepseek-flash', text='verified')

    async def run():
        async with terminal_ledger(tmp_path / 'ledger', None) as ledger:
            ledger.backend = backend
            return await consume(ledger, ledger.select(None, 'eval', None), handler)

    seen = asyncio.run(asyncio.wait_for(run(), 12))
    assert seen[-1]['summary']['state'] == 'COMPLETED', seen[-1]['summary']
    assert backend.commands == ['fixture-only']
    assert sum(e['type'] == 'approval_requested' for e in seen) == 1
    assert [e['args_valid'] for e in seen if e['type'] == 'tool_started'] == [False, True]
    assert [e['ok'] for e in seen if e['type'] == 'tool_result'] == [False, True]


@pytest.mark.parametrize(('command','timeout','budget','reason','detail'), [
    ('oversized', 1, 2, 'provider_or_protocol_error', 'bash_command_too_long'),
    ('safe', 121, 2, 'provider_or_protocol_error', 'bash_argument_validation'),
    ('oversized', 1, 1, 'model_call_budget', None),
])
def test_bash_validation_retry_is_bounded_and_never_executes(tmp_path, command, timeout, budget, reason, detail):
    backend = IsolatedPort()
    requests = []
    text = ('x' * 8001 if command == 'oversized' else 'fixture-only')

    def handler(request):
        requests.append(request)
        return stream('read', model='deepseek-flash', tool_name='bash',
                      text=json.dumps({'command': text, 'timeout_seconds': timeout}))

    async def run():
        async with terminal_ledger(tmp_path / 'ledger', None) as ledger:
            ledger.backend = backend
            ledger.limits = replace(ledger.limits, max_model_calls=budget)
            return await consume(ledger, ledger.select(None, 'eval', None), handler)

    events = asyncio.run(asyncio.wait_for(run(), 12))
    summary = events[-1]['summary']
    assert summary['reason'] == reason and summary.get('error_detail_code') == detail
    assert len(requests) == budget and not backend.commands
    assert all(e['type'] != 'approval_requested' for e in events)
    assert [e['args_valid'] for e in events if e['type'] == 'tool_started'] == [False] * budget
    assert not list(tmp_path.glob('ledger/turns/*/execution-state.json'))
    stored = json.loads(next(tmp_path.glob('ledger/turns/*/terminal-summary.json')).read_text(encoding='utf-8'))
    assert stored == summary


@pytest.mark.parametrize(('boundary','state','reason','detail','charged'), [
    ('usage_only', 'FAILED', 'provider_or_protocol_error', 'empty_model_reply', True),
    ('empty_stream', 'FAILED', 'provider_or_protocol_error', 'stream_empty', False),
    ('unknown_finish', 'FAILED', 'invalid_model_completion', 'invalid_finish_reason', True),
    ('missing_finish', 'FAILED', 'provider_or_protocol_error', 'stream_missing_finish_reason', False),
    ('malformed_sse', 'FAILED', 'provider_or_protocol_error', 'response_decode_error', False),
    ('broken_connection', 'FAILED', 'provider_or_protocol_error', 'stream_connection_lost', False),
    ('provider_error', 'FAILED', 'provider_or_protocol_error', 'provider_http_error', False),
    ('null_delta', 'COMPLETED', 'model_finished', None, True),
])
def test_stream_terminal_boundaries_preserve_classification_without_secrets(tmp_path, boundary, state, reason, detail, charged):
    secret = 'sentinel-do-not-store-key'
    model = 'deepseek-flash'
    frame = {'id':'fixture', 'model':model, 'object':'chat.completion.chunk', 'created':1}

    def handler(request):
        if boundary == 'provider_error':
            return httpx.Response(401, json={'error':{'message':secret}}, headers={'X-Fake-Secret':secret})
        if boundary == 'broken_connection':
            import httpx2

            class Body(httpx.AsyncByteStream):
                async def __aiter__(self):
                    first = dict(frame, choices=[{'delta':{'content':'visible partial'}, 'index':0, 'finish_reason':None}])
                    yield ('data: '+json.dumps(first)+'\n\n').encode()
                    raise httpx2.ReadError(secret)

            return httpx.Response(200, headers={'content-type':'text/event-stream'}, stream=Body())
        if boundary == 'empty_stream':
            payload = b'data: [DONE]\n\n'
        elif boundary == 'malformed_sse':
            payload = b'data: {"message":' + secret.encode() + b'}\n\n'
        else:
            content = '' if boundary == 'usage_only' else 'visible text'
            packets = [dict(frame, choices=[{'delta':{'content':content}, 'index':0, 'finish_reason':None}])]
            if boundary != 'missing_finish':
                packets.append(dict(frame, choices=[{'delta':None if boundary == 'null_delta' else {}, 'index':0,
                                                     'finish_reason':secret if boundary == 'unknown_finish' else 'stop'}]))
            packets.append(dict(frame, choices=[], usage=USAGE))
            payload = ''.join('data: '+json.dumps(packet)+'\n\n' for packet in packets).encode()
            if boundary != 'missing_finish':
                payload += b'data: [DONE]\n\n'
        return httpx.Response(200, headers={'content-type':'text/event-stream'}, content=payload)

    async def run():
        async with terminal_ledger(tmp_path, None) as ledger:
            return await consume(ledger, ledger.select(None, 'eval', None), handler)

    events = asyncio.run(asyncio.wait_for(run(), 12))
    terminal = events[-1]['summary']
    assert (terminal['state'], terminal['reason'], terminal.get('error_detail_code')) == (state, reason, detail)
    assert terminal['final'] == ('visible text' if state == 'COMPLETED' else None)
    assert secret not in json.dumps(events) and 'X-Fake-Secret' not in json.dumps(events)
    row = json.loads(next(tmp_path.glob('turns/*/model-attempts.json')).read_text(encoding='utf-8'))[-1]
    assert ('usage' in row) == charged
    summary = next(tmp_path.glob('turns/*/terminal-summary.json')).read_text(encoding='utf-8')
    assert json.loads(summary) == terminal and secret not in summary and 'X-Fake-Secret' not in summary

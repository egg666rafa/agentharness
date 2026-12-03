"""Use the existing SQLite WAL/session schema without starting the Web scheduler."""
from contextlib import asynccontextmanager, aclosing
from dataclasses import asdict
import json
from time import monotonic
from uuid import uuid4

from .config import Limits
from .context import ConversationContext
from .control import RunControl
from .dispatcher import ToolDispatcher
from .execution import DockerWorkBackend
from .execution_journal import ExecutionJournal
from .harness_deps import HarnessDeps
from .persistence import RunLease
from .run_storage import LocalRunStateStore
from .sessions import ChatManager, now
from .tasks import get_task
from .tools import check_no_links
from .workspace import WorkspaceTools
from . import workcopy


@asynccontextmanager
async def terminal_ledger(storage, execution_image, *, wiki=None, read_only=False):
    if read_only and execution_image:
        raise ValueError('Read-only ledger cannot start an execution backend')
    storage = check_no_links(storage).absolute()
    storage.mkdir(parents=True,exist_ok=True)
    with RunLease(storage):
        marker = check_no_links(storage/'terminal-v2')
        if not marker.exists():
            if (storage/'sessions.sqlite3').exists():
                raise ValueError('Use a separate terminal ledger; this directory contains a non-terminal session database')
            marker.touch(exist_ok=False)
        else:
            if not marker.is_file():raise ValueError('Invalid terminal ledger marker')
        manager = ChatManager(storage)
        try:
            backend = None
            if execution_image:
                backend = DockerWorkBackend(execution_image)
                await backend.prepare(storage/'execution-probe')
                if not backend.ready:
                    raise ValueError('Isolated work-copy backend not validated')
            manager.store.write("UPDATE turns SET state='INTERRUPTED',reason='process_interrupted_no_replay' WHERE state='RUNNING'")
            yield TerminalLedger(manager, backend, wiki=wiki, read_only=read_only)
        finally:
            await manager.close()


class TerminalLedger:
    def __init__(self, manager, backend, *, limits=None, wiki=None, read_only=False):
        if read_only and backend is not None:
            raise ValueError('Read-only ledger cannot use an execution backend')
        self.manager = manager
        self.backend = backend
        self.wiki = wiki
        self.read_only = read_only
        self.limits = limits or Limits(max_steps=24,max_model_calls=24,max_tool_calls=40,max_seconds=600,
            request_timeout=180,max_output_tokens=16384,total_output_tokens=65536,max_context_estimated_tokens=64000)

    def select(self, resume, profile, workspace):
        from .pai_chat import PROFILES
        m = self.manager
        if self.read_only and workspace:
            raise ValueError('Read-only ledger cannot import an execution workspace')
        if resume is not None:
            if workspace:
                raise ValueError('Cannot change workspace while resuming a session')
            if not resume:
                recent = m.store.rows('''SELECT s.id FROM sessions s LEFT JOIN session_preferences p ON p.session_id=s.id
                    WHERE COALESCE(p.archived,0)=0 ORDER BY MAX(s.created,COALESCE((SELECT MAX(t.created)
                    FROM turns t WHERE t.session_id=s.id),'')) DESC,s.rowid DESC LIMIT 1''')
                if not recent:
                    raise ValueError('No recent terminal session to resume')
                resume = recent[0]['id']
            session = m.session(resume)
            if session['archived'] or session['profile'] not in PROFILES.values():
                raise ValueError('Session is archived or is not a supported terminal session')
            if profile and PROFILES[profile] != session['profile']:
                raise ValueError('Cannot change the profile of an existing session')
            return session
        workspace_id = m.bind_workspace(workspace)['id'] if workspace else None
        session = m.create_session(workspace_id=workspace_id,profile=PROFILES[profile or 'daily'])
        if workspace:
            preview = workcopy.preview(m,session['id'])
            workcopy.commit(m,session['id'],'.',preview['preview_sha256'])
        return session

    def _deps(self, key, session, profile, config, approvals, instructions=None):
        m = self.manager
        run_dir = m.path(key)
        store = LocalRunStateStore(run_dir)
        work = m.work_root(session['id'])
        store.prepare(m.storage/'inputs',resume=False,work_root=work)
        (run_dir/'artifacts').mkdir()
        control = RunControl()
        control.bind(run_dir)
        backend = self.backend.fork() if self.backend else None
        policy = get_task('chat').policy
        toolbox = WorkspaceTools(m.storage/'inputs',run_dir/'artifacts',policy,work_root=work)
        context = ConversationContext(run_dir)
        dispatcher = ToolDispatcher(toolbox,policy,control,context=context,execution=backend)
        if backend:
            dispatcher.session_id = session['id']
            dispatcher.execution_journal = ExecutionJournal(store,work,session['id'],backend)
        return HarnessDeps(m.store,store,context,dispatcher,control,approvals,
                           profile,config.model,self.limits,monotonic()+self.limits.max_seconds, wiki=self.wiki,read_only=self.read_only,instructions=instructions)

    async def stream(self, session, text, approvals, *, expected_config=None, instructions=None, wallet=None, wallet_role="executor", observer=None, **transport):
        from .pai_chat import PROFILES, stream_turn
        if not isinstance(text,str) or not text.strip() or len(text)>4000:
            raise ValueError('Message must be 1–4000 characters')
        m = self.manager
        route = session['profile']
        config = m.config(route)
        if expected_config is not None and asdict(config) != expected_config:
            raise ValueError('Frozen dual-model route changed')
        wire_config = json.dumps(asdict(config),sort_keys=True)
        key = uuid4().hex
        with m.store.transaction() as db:
            previous = m.store.rows('SELECT state,model_config,message,response FROM turns WHERE session_id=? ORDER BY rowid',(session['id'],))
            if any(t['state'] not in {'COMPLETED','FAILED','LIMITED','CANCELLED'} for t in previous):
                raise ValueError('Unfinished terminal turn: no automatic replay; inspect its receipt or start a new session')
            if previous and previous[-1]['model_config'] != wire_config:
                raise ValueError('Frozen model profile changed; start a new terminal session')
            db.execute('''INSERT INTO turns(id,session_id,request_id,message,profile,model_config,state,created)
                          VALUES (?,?,?,?,?,?,'RUNNING',?)''',
                       (key,session['id'],key,text,route,wire_config,now()))
        summary = None
        try:
            profile = next(p for p,value in PROFILES.items() if value == route)
            d = self._deps(key,session,profile,config,approvals,instructions)
            d.wallet, d.wallet_role, d.observer = wallet, wallet_role, observer
            history = [message for t in previous if t['state']=='COMPLETED' and t['response'] is not None
                       for message in ({'role':'user','content':t['message']},
                                       {'role':'assistant','content':t['response']})]
            with d.store.lease():
                async with aclosing(stream_turn(d,config,config.key(profile=route),text,history,**transport)) as events:
                    async for event in events:
                        if event['type']=='turn_summary':
                            if summary is not None:
                                raise ValueError('Duplicate terminal receipt')
                            summary = event['summary']
                        else:
                            if summary is not None:
                                raise ValueError('Event after terminal receipt')
                            d.store.append_event(event)
                            yield event
                if summary is None:
                    raise ValueError('Terminal turn did not return a receipt')
                # Publish completion only after the iterator and provider resources close.
                journal = d.dispatcher.execution_journal
                if journal and any(op['status']!='completed' for op in journal.data['operations'].values()):
                    summary = d.summary('WAITING_USER','execution_cleanup_unconfirmed')
                d.commit_turn(summary)
                yield {'type':'turn_summary','summary':summary}
        finally:
            m.store.write("UPDATE turns SET state='INTERRUPTED',reason='process_interrupted_no_replay' WHERE id=? AND state='RUNNING'",(key,))

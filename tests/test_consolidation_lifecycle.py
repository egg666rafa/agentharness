"""Cross-boundary result commits and auxiliary failures use protocol doubles only."""
import asyncio
import json
import sqlite3
import pytest
from agentharness import persistence
from agentharness.sessions import ChatManager
from conftest import ScriptedProvider, final


async def settled(manager,turn_id):
    for _ in range(400):
        row=manager.turn(turn_id)
        if row['state'] not in {'QUEUED','RUNNING'} and turn_id not in manager.running:return row
        await asyncio.sleep(.01)
    raise AssertionError('turn did not settle')


@pytest.mark.parametrize('component',['versions','project_memory','knowledge'])
@pytest.mark.parametrize('receipt_fails',[False,True])
def test_auxiliary_failure_and_failed_warning_file_keep_primary_result(tmp_path,monkeypatch,component,receipt_fails):
    async def scenario():
        storage=tmp_path/'chat'; providers=[]
        def factory(*_):
            p=ScriptedProvider([final('已交付回复')]);providers.append(p);return p
        m=ChatManager(storage,provider_factory=factory,learning_resources_enabled=True)
        project=tmp_path/'project';project.mkdir(); w=m.bind_workspace(str(project));s=m.create_session(w['id'])
        options={'memory':False, 'versions':component=='versions', 'project_memory':component=='project_memory','knowledge':component=='knowledge'}
        if component=='versions':
            original=m.git_history.capture
            def broken(session,turn,phase):
                if phase=='baseline':return original(session,turn,phase)
                raise OSError('injected capture error')
            monkeypatch.setattr(m.git_history,'capture',broken)
        elif component=='project_memory':
            monkeypatch.setattr(m.project_memory,'capture',lambda *_:(_ for _ in ()).throw(OSError('injected capture error')))
        else:
            monkeypatch.setattr(m.knowledge,'distill',lambda *_:(_ for _ in ()).throw(OSError('injected knowledge error')))
        receipt_name={'versions':'git-capture-error.json','project_memory':'project-memory-error.json','knowledge':'knowledge-error.json'}[component]
        original_json=persistence.atomic_json
        if receipt_fails:
            def fail_receipt(path,value):
                if path.name==receipt_name:raise OSError('injected warning receipt error')
                return original_json(path,value)
            monkeypatch.setattr(persistence,'atomic_json',fail_receipt)
        try:
            t=m.submit(s['id'],'给出一条简短回复','auxiliary-test',options=options)
            await m.start(); row=await settled(m,t['id'])
            assert row['state']=='COMPLETED' and row['response']=='已交付回复'
            assert row['reason']=='model_finished_and_verified'
            errors=json.loads(row['auxiliary_errors'])
            assert errors[component]['error_type']=='OSError'
            assert m.task(s['id'])['status']=='COMPLETED'
            detail=m.detail(s['id'])['turns'][-1]
            assert detail['auxiliary_errors'][component]['code']
            assert m.scheduler_error is None
            assert (m.path(t['id'])/receipt_name).exists() is not receipt_fails
            assert len(providers)==1 and len(providers[0].requests)==1
        finally:await m.close()
        # The warning survives a service restart even when its sidecar could not be written.
        reopened=ChatManager(storage,provider_factory=factory,learning_resources_enabled=True)
        try:
            detail=reopened.detail(s['id'])['turns'][-1]
            assert detail['state']=='COMPLETED' and component in detail['auxiliary_errors']
        finally:reopened.store.close()
    asyncio.run(scenario())


def test_turn_task_and_event_commit_rollback_together(tmp_path,monkeypatch):
    m=ChatManager(tmp_path/'chat',provider_factory=lambda *_:ScriptedProvider([final()]))
    try:
        s=m.create_session();t=m.submit(s['id'],'完成任务','transaction-test',options={'memory':False})
        m.path(t['id']).mkdir()
        m.store.write("UPDATE turns SET state='RUNNING' WHERE id=?",(t['id'],))
        m._set_task_status(s['id'],'RUNNING')
        real=m._publish
        def broken(key,kind,*args):
            if kind=='finished':raise sqlite3.OperationalError('injected event write failure')
            return real(key,kind,*args)
        monkeypatch.setattr(m,'_publish',broken)
        summary={'state':'COMPLETED','reason':'model_finished_and_verified','model_final':'done','model_calls':1,'tool_calls':0}
        with pytest.raises(sqlite3.OperationalError):m._finish(t['id'],summary)
        assert m.turn(t['id'])['state']=='RUNNING'
        assert m.task(s['id'])['status']=='RUNNING'
        assert not m.store.rows("SELECT * FROM task_events WHERE turn_id=? AND kind='finished'",(t['id'],))
    finally:m.store.close()


def test_post_commit_database_warning_failure_pauses_without_reversing_result(tmp_path,monkeypatch):
    async def scenario():
        m=ChatManager(tmp_path/'chat',provider_factory=lambda *_:ScriptedProvider([final('done')]),project_memory_enabled=True)
        project=tmp_path/'project';project.mkdir();w=m.bind_workspace(str(project));s=m.create_session(w['id'])
        monkeypatch.setattr(m.project_memory,'capture',lambda *_:(_ for _ in ()).throw(OSError('capture failed')))
        monkeypatch.setattr(m,'_auxiliary_error',lambda *_:(_ for _ in ()).throw(sqlite3.OperationalError('warning storage failed')))
        try:
            t=m.submit(s['id'],'完成任务','post-commit-db',options={'memory':False,'project_memory':True})
            await m.start();row=await settled(m,t['id'])
            assert row['state']=='COMPLETED' and row['response']=='done'
            assert m.task(s['id'])['status']=='COMPLETED'
            assert m.scheduler_error and m.closing
            with pytest.raises(ValueError,match='持久化失败'):
                m.submit(s['id'],'不应继续排队','after-failure')
        finally:await m.close()
    asyncio.run(scenario())


def test_legacy_queued_observer_keeps_original_off_role(tmp_path):
    async def scenario():
        seen=[]
        def observer_factory(turn,config):
            seen.append(config.reasoning_effort)
            return ScriptedProvider([])
        m=ChatManager(tmp_path/'chat',provider_factory=lambda *_:ScriptedProvider([final('done')]),observer_factory=observer_factory)
        try:
            s=m.create_session();t=m.submit(s['id'],'简短回复','legacy-observer',options={'observer':True,'memory':False})
            frozen=json.loads(t['preferences']);frozen.pop('role_configs')
            m.store.write('UPDATE turns SET preferences=? WHERE id=?',(json.dumps(frozen),t['id']))
            await m.start();row=await settled(m,t['id'])
            assert row['state']=='COMPLETED' and seen==['off']
        finally:await m.close()
    asyncio.run(scenario())


def test_legacy_run_only_interrupted_side_effect_is_not_replayed(tmp_path):
    from agentharness.runtime import Runtime
    from agentharness.tasks import get_task
    from conftest import call, tool_reply
    from pathlib import Path

    inputs = tmp_path / 'inputs'
    inputs.mkdir()
    work = tmp_path / 'work'
    work.mkdir()
    marker = work / 'counter.txt'

    class Backend:
        ready = True
        last_cleanup_confirmed = True
        calls = 0
        # Deliberately exercise the legacy run-only compatibility port.
        run_named = None

        async def run(self, command, root, timeout):
            assert command == 'fixture-increment'
            assert Path(root) == work
            self.calls += 1
            marker.write_text(str(int(marker.read_text()) + 1 if marker.exists() else 1))
            # Interruption AFTER a synthetic side effect, before a durable result.
            raise asyncio.CancelledError()

    backend = Backend()
    first_provider = ScriptedProvider([tool_reply(call('effect', 'run_command',
        command='fixture-increment', timeout_seconds=30))])
    first = Runtime(first_provider, inputs, tmp_path/'run', task=get_task('chat'),
                    live=False, work_root=work, execution=backend)
    assert asyncio.run(first.run())['state'] == 'INTERRUPTED'
    followup = ScriptedProvider([])
    resumed = asyncio.run(Runtime.from_checkpoint(followup, tmp_path/'run', execution=backend).run())
    assert (resumed['state'], resumed['reason']) == ('WAITING_USER', 'uncertain_tool_outcome')
    assert backend.calls == 1 and marker.read_text() == '1'
    assert not followup.requests

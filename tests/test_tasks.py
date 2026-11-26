"""Task-level workbench tests.

The task object is a thin product layer over an existing session. These tests
do not change the tool layer; the chat capability policy remains the source of
truth while the tool-surface refactor is deferred.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient

from agentharness.chat_web import create_app
from agentharness.delivery import chat_task
from agentharness.sessions import ChatManager
from agentharness.tasks import get_task
from conftest import ScriptedProvider, call, final, tool_reply


async def wait_turn(manager, turn_id):
    for _ in range(300):
        row = manager.turn(turn_id)
        if row["state"] not in {"QUEUED", "RUNNING"}:
            return row
        await asyncio.sleep(0.01)
    return manager.turn(turn_id)


def test_task_completion_and_status(tmp_path):
    async def scenario():
        storage = tmp_path / "chat"
        manager = ChatManager(storage, lambda *args: ScriptedProvider([final("任务完成")]))
        await manager.start()
        try:
            task = manager.create_task("评估 AI 客服方案", None, "deepseek", "solution-scout")
            assert task["template"] == "solution-scout"
            assert task["status"] == "DRAFT"
            assert manager.tasks()[0]["session_id"] == task["session_id"]
            turn = manager.submit(task["session_id"], "开始评估", "task-message-1", "deepseek", "general")
            row = await wait_turn(manager, turn["id"])
            assert row["state"] == "COMPLETED"
            assert manager.task(task["session_id"])["status"] == "COMPLETED"
            detail = manager.task_detail(task["session_id"])
            assert detail["task"]["goal"] == "评估 AI 客服方案"
            assert detail["task"]["status"] == "COMPLETED"
            assert detail["artifacts"] == []
        finally:
            await manager.close()

    asyncio.run(scenario())


def test_task_artifact_aggregation(tmp_path):
    async def scenario():
        storage = tmp_path / "chat"
        provider = ScriptedProvider([
            tool_reply(call("write-1", "write_file", path="outputs/report.md", content="# 报告\n\n完成。\n")),
            final("已生成报告"),
        ])
        manager = ChatManager(storage, lambda *args: provider)
        await manager.start()
        try:
            task = manager.create_task("生成报告", None, "deepseek", "solution-scout")
            turn = manager.submit(task["session_id"], "写报告", "task-artifact-1", "deepseek", "general")
            row = await wait_turn(manager, turn["id"])
            assert row["state"] == "COMPLETED"
            detail = manager.task_detail(task["session_id"])
            assert detail["artifacts"] == [{"turn_id": turn["id"], "path": "report.md", "message": "写报告"}]
        finally:
            await manager.close()

    asyncio.run(scenario())


def test_task_api_create_list_and_detail(tmp_path):
    manager = ChatManager(tmp_path / "chat", lambda *args: ScriptedProvider([final("ok")]))
    with TestClient(create_app(manager), base_url="http://127.0.0.1:8765") as client:
        client.get("/")
        headers = {"X-AgentHarness": "local"}
        created = client.post(
            "/api/tasks",
            json={"goal": "评估 AI 客服方案", "template": "solution-scout"},
            headers=headers,
        )
        assert created.status_code == 200
        task = created.json()["task"]
        assert task["goal"] == "评估 AI 客服方案"
        assert client.get("/api/tasks").json()["tasks"][0]["session_id"] == task["session_id"]
        detail = client.get("/api/tasks/" + task["session_id"]).json()
        assert detail["task"]["template"] == "solution-scout"
        assert "turns" in detail


@pytest.mark.parametrize('rejection', ['invalid_request_id', 'after_queue_event'])
def test_task_create_400_does_not_leave_draft_or_turn(tmp_path, monkeypatch, rejection):
    provider = ScriptedProvider([final('既有任务完成')])
    manager = ChatManager(tmp_path / 'chat', lambda *args: provider)
    with TestClient(create_app(manager), base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        headers = {'X-AgentHarness': 'local'}
        previous = client.post('/api/tasks', json={'goal': '保留的草稿'}, headers=headers)
        assert previous.status_code == 200
        previous_id = previous.json()['task']['session_id']
        request_id, error = 'bad!', 'Invalid request ID'
        if rejection == 'after_queue_event':
            request_id, error = 'task-message-1', 'Injected queue rejection'
            publish = manager._publish

            def reject(*args, **kwargs):
                publish(*args, **kwargs)
                raise ValueError(error)

            monkeypatch.setattr(manager, '_publish', reject)
        response = client.post('/api/tasks', json={
            'goal': '不应留下的任务', 'message': '开始评估', 'request_id': request_id,
        }, headers=headers)
        assert response.status_code == 400
        assert response.json() == {'error': error}
        assert [row['session_id'] for row in client.get('/api/tasks').json()['tasks']] == [previous_id]
        assert [row['id'] for row in client.get('/api/index').json()['sessions']] == [previous_id]
        assert manager.store.rows('SELECT session_id FROM session_preferences') == [{'session_id': previous_id}]
        assert manager.store.rows('SELECT id FROM turns') == []
        assert manager.store.rows('SELECT turn_id FROM task_events') == []
        assert provider.requests == []


def test_task_create_with_first_message_queues_one_turn(tmp_path):
    provider = ScriptedProvider([final('已完成')])
    manager = ChatManager(tmp_path / 'chat', lambda *args: provider)
    with TestClient(create_app(manager), base_url='http://127.0.0.1:8765') as client:
        client.get('/')
        response = client.post('/api/tasks', json={'goal': '保留任务标题', 'message': '开始评估'},
                               headers={'X-AgentHarness': 'local'})
        assert response.status_code == 200
        result = response.json()
        assert result['task']['status'] == 'QUEUED'
        assert result['task']['title'] == '保留任务标题'
        assert len(result['turns']) == 1 and result['turns'][0]['message'] == '开始评估'
        turn = manager.turn(result['turns'][0]['id'])
        assert len(turn['request_id']) == 32
        assert len(manager.store.rows("SELECT * FROM task_events WHERE turn_id=? AND kind='queued'", (turn['id'],))) == 1


def test_task_profile_does_not_reduce_tool_surface():
    # The user explicitly deferred tool-layer reduction; task templates must not
    # silently hide the existing capabilities.
    base = set(get_task("chat").policy.allowed_tools)
    task = set(chat_task().policy.allowed_tools)
    assert task == base
    assert {"web_search", "web_fetch", "browser_navigate", "run_command"} <= task


def test_task_rejects_unknown_template(tmp_path):
    manager = ChatManager(tmp_path / "chat", lambda *args: ScriptedProvider([final("ok")]))
    with TestClient(create_app(manager), base_url="http://127.0.0.1:8765") as client:
        client.get("/")
        response = client.post(
            "/api/tasks",
            json={"goal": "x", "template": "not-a-template"},
            headers={"X-AgentHarness": "local"},
        )
        assert response.status_code == 400

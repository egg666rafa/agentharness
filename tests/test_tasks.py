"""Task-level workbench tests.

The task object is a thin product layer over an existing session. These tests
do not change the tool layer; the chat capability policy remains the source of
truth while the tool-surface refactor is deferred.
"""
import asyncio

import pytest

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


def test_task_profile_does_not_reduce_tool_surface():
    # The user explicitly deferred tool-layer reduction; task templates must not
    # silently hide the existing capabilities.
    base = set(get_task("chat").policy.allowed_tools)
    task = set(chat_task().policy.allowed_tools)
    assert task == base
    assert {"web_search", "web_fetch", "browser_navigate", "run_command"} <= task

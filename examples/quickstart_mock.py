"""Pause a file task after its write and resume it from a real checkpoint."""

import asyncio
from collections.abc import Iterable
from hashlib import sha256
import json
from pathlib import Path
from tempfile import mkdtemp

from agentharness.control import RunPaused
from agentharness.provider import Reply
from agentharness.runtime import Runtime
from agentharness.tasks import get_task


class ScriptedProvider:
    """Supply deterministic responses without opening a network connection."""

    def __init__(self, replies: Iterable[Reply]) -> None:
        self.replies = iter(replies)

    async def complete(self, messages, tools, max_tokens, timeout) -> Reply:
        if reply := next(self.replies, None):
            return reply
        raise AssertionError("Unexpected model request")


def tool_reply(name: str, **arguments: str | int) -> Reply:
    return Reply(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": f"example-{name}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }],
        },
        "tool_calls",
        "scripted",
        {"prompt_tokens": 40, "completion_tokens": 20, "total_tokens": 60},
    )


def pause_after_write(event: dict) -> None:
    if event["type"] == "tool_result" and event.get("tool") == "write_file":
        raise RunPaused()


async def run_example(root: Path) -> None:
    inputs = root / "inputs"
    inputs.mkdir()
    (inputs / "task.md").write_bytes(b"The release is ready for review.\n")
    run_dir = root / "run"
    provider = ScriptedProvider([
        tool_reply("read_file", path="inputs/task.md", start_line=1, max_lines=10),
        tool_reply(
            "write_file",
            path="outputs/report.md",
            content="# Release notes\n\nThe release is ready for review. inputs/task.md:1\n",
        ),
    ])
    paused = await Runtime(
        provider, inputs, run_dir, task=get_task("document"), live=False, on_event=pause_after_write
    ).run()
    if paused["state"] != "PAUSED":
        raise RuntimeError(f"Expected PAUSED, got {paused['state']}")
    print(f"state=PAUSED model_calls={paused['model_calls']}")

    artifact = run_dir / "artifacts" / "report.md"
    before = sha256(artifact.read_bytes()).hexdigest()
    timestamp = artifact.stat().st_mtime_ns
    final = Reply(
        {"role": "assistant", "content": "The report is ready."},
        "stop",
        "scripted",
        {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50},
    )
    completed = await Runtime.from_checkpoint(ScriptedProvider([final]), run_dir).run()
    if completed["state"] != "COMPLETED" or not completed["verification"]["passed"]:
        raise RuntimeError("The recovered task did not pass verification")

    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    writes = sum(event["type"] == "tool_started" and event.get("tool") == "write_file" for event in events)
    after = sha256(artifact.read_bytes()).hexdigest()
    if writes != 1 or before != after or artifact.stat().st_mtime_ns != timestamp:
        raise RuntimeError("Recovery changed or dispatched the completed write")
    print(f"state=COMPLETED model_calls={completed['model_calls']}")
    print(f"write_dispatches={writes} artifact_unchanged=true verification=PASS")
    print(f"evidence={run_dir.relative_to(Path.cwd())}")


if __name__ == "__main__":
    runs = Path.cwd() / "runs"
    runs.mkdir(exist_ok=True)
    asyncio.run(run_example(Path(mkdtemp(prefix="quickstart-", dir=runs))))

"""The narrow command-execution port consumed by the control plane.

Creating/probing containers, image selection and cleanup are backend concerns.
The runtime supplies tool arguments and a scoped work copy, never its state root.
Long-running process lifecycle is still owned by ProcessRegistry, not this port.
"""
from pathlib import Path
from typing import Protocol, TypedDict, NotRequired


class CommandResult(TypedDict):
    exit_code: int | None
    output: str
    truncated: NotRequired[bool]
    output_bytes: NotRequired[int]
    seconds: NotRequired[float]
    container_cleanup_confirmed: NotRequired[bool]


class CommandExecutor(Protocol):
    # Cleanup uncertainty revokes execution, not persisted session ownership.
    ready: bool
    last_cleanup_confirmed: bool | None

    async def run(self, command: str, work_root: Path, timeout: float) -> CommandResult: ...

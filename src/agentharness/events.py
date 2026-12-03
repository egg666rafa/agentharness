"""One-shot operator response port. Prompt rendering belongs to the host."""
import asyncio
from uuid import uuid4


class ApprovalGate:
    timeout = 60

    def __init__(self):
        self.pending = None

    def answer(self, request_id, allowed):
        pending = self.pending
        if not pending or pending[0] != request_id or pending[1].done() or type(allowed) is not bool:
            return False
        pending[1].set_result(allowed)
        return True

    async def request(self, emit, control, remaining, *, command):
        control.raise_if_requested()
        timeout = min(self.timeout, remaining)
        if timeout <= 0:
            return False
        request_id = uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self.pending = (request_id, future)

        async def wait():
            return await future

        try:
            await emit(request_id,command,timeout)
            return await control.wait(wait, timeout)
        except TimeoutError:
            return False
        finally:
            if not future.done():
                future.cancel()
            self.pending = None

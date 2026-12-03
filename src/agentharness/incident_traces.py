"""Bounded, best-effort export of host-observed symptoms, never raw transcripts."""
import atexit
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Lock, Thread
import uuid

from .tools import ToolFailure, check_no_links

DEFAULT_ROOT = Path(__file__).resolve().parents[2] / 'tmp' / 'incident-traces'
LOG = logging.getLogger(__name__)

# These constants are the entire export vocabulary. In particular, never copy
# tool parameters, provider messages, URLs, model/user text, or filesystem paths.
RECORDS = {
    'stream': ('PROVIDER_ERROR', 'observed_context', 'Stream ended or failed protocol validation.'),
    'billing': ('PROVIDER_ERROR', 'observed_context', 'Upstream usage or billing limit could not be verified.'),
    'tool': ('AGENT_FAIL', 'bad_tool_arguments', 'Host rejected tool invocation at <WORKSPACE>.'),
    'tool_policy': ('AGENT_FAIL', 'observed_context', 'Tool handler rejected an operation at <WORKSPACE>.'),
    'missing_artifact': ('AGENT_FAIL', 'missing_artifact', 'Required candidate artifact was missing at <WORKSPACE>.'),
    'delivery': ('AGENT_FAIL', 'observed_context', 'Host rejected candidate delivery at <WORKSPACE>.'),
    'verifier_error': ('ENV_OR_GRADER_ERROR', 'observed_context', 'Host verifier did not produce a valid decision.'),
    'plain_text': ('AGENT_FAIL', 'invalid_output_format', 'Structured node output required the plain-text display fallback.'),
    'manual_retry': ('AGENT_FAIL', 'observed_context', 'Operator requested a node retry or takeover.'),
    'manual_collect': ('AGENT_FAIL', 'observed_context', 'Operator explicitly collected this node as a bad case.'),
    'manual_correction': ('AGENT_FAIL', 'observed_context', 'Operator sent a message explicitly marked as a correction.'),
}
SURFACES = frozenset({'runtime', 'workbench-node', 'workbench-planner', 'workbench-user'})
STREAM_CODES = frozenset({'malformed_stream_response', 'malformed_responses_reply',
                          'responses_request_not_completed', 'node_finish_not_stop',
                          'malformed_assistant_message', 'finish_reason_tool_mismatch', 'node_invalid_final_text'})
BILLING_CODES = frozenset({'missing_reported_usage', 'malformed_usage', 'provider_exceeded_output_limit',
                           'provider_exceeded_daily_output_limit', 'provider_exceeded_turn_output_limit'})
TOOL_CODES = frozenset({'invalid_arguments', 'path_denied', 'tool_denied', 'tool_not_allowed',
                        'permission_denied', 'unknown_tool', 'tool_or_arguments_denied', 'write_scope_or_size_denied', 'read_scope_denied',
                        'patch_out_of_scope', 'readonly_write_tool_rejected', 'node_tool_response_contract',
                        'malformed_tool_batch', 'malformed_tool_call', 'duplicate_tool_call_id',
                        'unexpected_tools_during_synthesis', 'capability_denied'})
VERIFIER_CODES = frozenset({'isolation_unavailable', 'cleanup_unconfirmed', 'verifier_scratch_scope_changed',
                            'verifier_scratch_cleanup_failed', 'verifier_execution_failed'})
NETWORK_CODES = frozenset({'server_error', 'provider_unavailable', 'provider_timeout', 'node_deadline',
                           'connection', 'rate_limit', 'channels_unavailable', 'gateway_timeout', 'upstream_error', 'http_error'})


def provider_signal(code, *, transport=None):
    if code in BILLING_CODES:
        return 'billing'
    if code in TOOL_CODES:
        return 'tool'
    if code in STREAM_CODES or transport == 'StreamEndedBeforeTerminal':
        return 'stream'
    return None


def write_trace(root, surface, signal):
    # Validate again on the writer side. No arbitrary event data crosses this boundary.
    if surface not in SURFACES or signal not in RECORDS:
        raise ValueError('Unrecognized incident vocabulary')
    status, code, detail = RECORDS[signal]
    incident = uuid.uuid4().hex
    folder = check_no_links(Path(root).absolute() / datetime.now(timezone.utc).date().isoformat())
    folder.mkdir(parents=True, exist_ok=True)
    folder = check_no_links(folder)
    target = folder / f'{incident}.jsonl'
    meta = {'schema':'evalharness-trace-v1', 'split':'dev_expansion', 'sanitized':True,
            'run_id':incident, 'harness_id':'agentharness-runtime', 'case_id':f'{surface}-{signal}',
            'source_family':'agentharness-runtime'}
    rows = [meta, {'seq':1,'kind':'evidence','code':code,'detail':detail},
            {'seq':2,'kind':'terminal','code':status,'detail':''}]
    data = ''.join(json.dumps(row, ensure_ascii=True, separators=(',', ':')) + '\n' for row in rows)
    stage = target.with_suffix('.pending')
    try:
        with stage.open('x', encoding='ascii', newline='\n') as handle:
            handle.write(data)
        os.replace(stage, target)
    finally:
        stage.unlink(missing_ok=True)
    return target


class Recorder:
    def __init__(self, capacity=128):
        self.queue = Queue(maxsize=capacity)
        self.lock = Lock()
        self.worker = None
        self.dropped = 0
        self.errors = 0

    def submit(self, surface, signal):
        if surface not in SURFACES or signal not in RECORDS:
            return False
        # Starting a worker is lazy; this path does not touch the filesystem or wait for capacity.
        with self.lock:
            try:
                if self.worker is None or not self.worker.is_alive():
                    worker = Thread(target=self._consume, daemon=True, name='incident-trace-writer')
                    worker.start()
                    self.worker = worker
                self.queue.put_nowait((DEFAULT_ROOT, surface, signal))
                return True
            except (Full, RuntimeError):
                self.dropped += 1
                return False

    def _consume(self):
        while True:
            try:
                item = self.queue.get(timeout=0.25)
            except Empty:
                # Finish only if no concurrent submission arrived.
                with self.lock:
                    if self.queue.empty():
                        self.worker = None
                        return
                continue
            try:
                write_trace(*item)
            except (OSError, ValueError, ToolFailure):
                self.errors += 1
                if self.errors == 1:
                    LOG.warning('Incident trace export failed (details suppressed)')
            finally:
                self.queue.task_done()

    def drain_at_exit(self):
        worker = self.worker
        if worker:
            worker.join(timeout=1)


RECORDER = Recorder()
atexit.register(RECORDER.drain_at_exit)


def capture(surface, signal):
    if signal:
        return RECORDER.submit(surface, signal)
    return False

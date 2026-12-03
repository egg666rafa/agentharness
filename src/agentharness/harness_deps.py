"""Deterministic admission and tool ports for the optional terminal agent."""
from dataclasses import dataclass, field
import json
import sqlite3
from time import monotonic

from .config import Limits
from .context import ConversationContext
from .control import RunControl
from .dispatcher import ToolDispatcher
from .events import ApprovalGate
from .sessions import SessionStore
from .run_storage import LocalRunStateStore
from .wiki_index import WikiError, WikiIndex
from .trial_wallet import TrialWallet, WalletLimit


class TurnStopped(Exception):
    def __init__(self, reason, *, error_detail_code=None):
        self.reason = reason
        self.error_detail_code = error_detail_code
        super().__init__(reason)


@dataclass
class HarnessDeps:
    ledger: SessionStore
    store: LocalRunStateStore
    context: ConversationContext
    dispatcher: ToolDispatcher
    control: RunControl
    approvals: ApprovalGate
    profile: str
    model_name: str
    limits: Limits
    deadline: float
    attempts: list = field(default_factory=list)
    tools: int = 0
    checked_calls: set = field(default_factory=set)
    wiki: WikiIndex | None = None
    read_only: bool = False
    instructions: str | None = None
    wallet: TrialWallet | None = None
    wallet_role: str = "executor"
    observer: object = None

    def remaining(self):
        return self.deadline - monotonic()

    def check_live(self):
        self.control.raise_if_requested()
        if self.remaining() <= 0:
            raise TurnStopped('wall_time_budget')

    @property
    def charged(self):
        return sum(item['output_charged'] for item in self.attempts)

    def reserve(self, request_size):
        """Persist full unknown-usage charge before each physical model attempt."""
        self.check_live()
        if len(self.attempts) >= min(self.limits.max_model_calls, self.limits.max_steps):
            raise TurnStopped('model_call_budget')
        cap = min(self.limits.max_output_tokens, self.limits.total_output_tokens - self.charged)
        if cap <= 0:
            raise TurnStopped('output_token_budget')
        if request_size + cap > self.limits.max_context_estimated_tokens:
            raise TurnStopped('context_budget')
        wallet_id = None
        if self.wallet is not None:
            try:
                # Use the full configured context ceiling, not the smaller heuristic.
                wallet_id = self.wallet.reserve(self.wallet_role, self.limits.max_context_estimated_tokens, cap)
            except WalletLimit as exc:
                raise TurnStopped(str(exc)) from None
        self.attempts.append({'wallet_id':wallet_id, 'call':len(self.attempts)+1, 'requested_model':self.model_name,
                              'estimated_input_bound':request_size, 'max_output_tokens':cap,
                              'output_charged':cap, 'status':'reserved_unknown_usage'})
        self.store.save_json('model-attempts.json', self.attempts)
        return cap

    def account(self, usage, output_estimate, *, model_reported=None):
        row = self.attempts[-1]
        if row['status'] != 'reserved_unknown_usage':
            raise TurnStopped('attempt_receipt_mismatch')
        if usage is not None:
            row['usage'] = usage
            if usage['output_tokens'] > row['max_output_tokens']:
                row['status'] = 'provider_exceeded_output_limit'
                row['output_charged'] = usage['output_tokens']
            else:
                row.update(status='reported',output_charged=usage['output_tokens'])
        elif self.profile == 'daily':
            row['estimated_usage'] = {'source':'estimated','method':'context_heuristic',
                                      'input_tokens':row['estimated_input_bound'],
                                      'output_tokens':output_estimate}
        else:
            row['status'] = 'missing_reported_usage'
        if model_reported is not None:
            row['model_reported'] = model_reported
        self.store.save_json('model-attempts.json', self.attempts)
        if self.wallet is not None:
            try:
                self.wallet.settle(row['wallet_id'], usage)
            except WalletLimit as exc:
                raise TurnStopped(str(exc)) from None
        if row['status'] in {'missing_reported_usage','provider_exceeded_output_limit'}:
            raise TurnStopped(row['status'])

    def before_tool(self, call_id):
        self.check_live()
        if call_id not in self.checked_calls:
            raise TurnStopped('unvalidated_tool_call')
        self.checked_calls.remove(call_id)
        if self.tools >= self.limits.max_tool_calls:
            raise TurnStopped('tool_call_budget')
        self.tools += 1

    @property
    def bash_ready(self):
        d = self.dispatcher
        return bool(not self.read_only and d.execution and d.execution.ready and d.tools.work_root is not None
                    and 'run_command' in d.policy.allowed_tools and d.execution_journal)

    async def bash(self, call_id, command, timeout_seconds, ask):
        self.before_tool(call_id)
        if not self.bash_ready:
            raise TurnStopped('isolation_unavailable')
        d = self.dispatcher
        arguments = json.dumps({'command':command,'timeout_seconds':timeout_seconds})
        args = d._execution_args('run_command', arguments)
        if not await ask(args['command']):
            # No execution intent exists on denial, and the turn cannot ask again.
            raise TurnStopped('approval_denied')
        self.check_live()
        if not self.bash_ready:
            raise TurnStopped('isolation_unavailable')
        journal = d.execution_journal
        if journal.operation(call_id):
            raise TurnStopped('tool_replay_refused')
        op = journal.prepare(call_id,'run_command',args)
        d.execution_operation = op
        try:
            receipt = await d.execute_async('run_command', arguments, self.remaining())
        finally:
            d.execution_operation = None
        if op['status'] != 'completed':
            raise TurnStopped('execution_cleanup_unconfirmed')
        if receipt.error_action == 'stop':
            raise TurnStopped('tool_' + receipt.result['error']['code'])
        result = receipt.result
        data = result.get('data',{})
        output = data.get('output')
        if isinstance(output,str) and len(output) > self.context.settings.spill_chars:
            ref = self.context.archive(output)
            result = {**result,'data':{**data,'output':output[:1000],
                       'context_ref':ref,'archived_chars':len(output)}}
        return result

    def wiki_search(self, call_id, query, limit):
        return self._wiki_call(call_id, 'search', query, limit)

    def wiki_read(self, call_id, file_path, start_line, end_line):
        return self._wiki_call(call_id, 'read', file_path, start_line, end_line)

    def _wiki_call(self, call_id, operation, *args):
        self.before_tool(call_id)
        if self.wiki is None:
            return {'ok': False, 'error': 'Wiki is not available'}
        try:
            value = self.wiki.search(*args) if operation == 'search' else self.wiki.read(*args)
        except WikiError as exc:
            return {'ok': False, 'error': str(exc)}
        except (OSError, sqlite3.Error):
            return {'ok': False, 'error': 'Wiki read failed; check the local index with /reindex'}
        self.check_live()
        return {'ok': True, 'chunks' if operation == 'search' else 'note': value}

    def read_context(self, call_id, ref, offset, max_chars):
        self.before_tool(call_id)
        return self.context.read(json.dumps({'ref':ref,'offset':offset,'max_chars':max_chars}))

    def summary(self, state, reason, final=None, *, error_detail_code=None):
        result = {'state':state, 'reason':reason, 'final':final,
                  'model_calls':len(self.attempts), 'tool_calls':self.tools, 'output_charged':self.charged}
        if error_detail_code is not None:
            result['error_detail_code'] = error_detail_code
        return result

    def commit_turn(self, summary):
        self.store.save_json('terminal-summary.json',summary)
        self.ledger.write('UPDATE turns SET state=?,reason=?,response=?,model_calls=?,tool_calls=?,output_charged=? '
                          "WHERE id=? AND state='RUNNING'",
                          (*(summary[k] for k in ('state','reason','final','model_calls','tool_calls','output_charged')),
                           self.store.root.name))

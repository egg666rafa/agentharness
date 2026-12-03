"""Opt-in file-delivery pilot: host-owned scope, patch gate and black-box checks.

The operator owns the baseline, scratch directory and grading cases. Only a
single Python JSON CLI deliverable and one input at a time reach the verifier
container. Expected answers, assertions and receipts stay on the host; the
candidate never supplies the verdict. This is not the default Runtime loop.
"""
from dataclasses import dataclass
from pathlib import Path
import json
import re
import shlex
import shutil
import tempfile

from . import agenttools
from .persistence import atomic_json
from .tools import ToolFailure, check_no_links
from .verification import digest, tree

INPUT_NAME = '.ah-case.json'
ACTIONS = {'created', 'modified'}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def decode(text):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('Duplicate fields')
        return result
    return json.loads(text, object_pairs_hook=unique)


def diff(before, after):
    return [{'path': 'work/' + path,
             'action': 'created' if path not in before else 'deleted' if path not in after else 'modified',
             'before_sha256': before.get(path), 'sha256': after.get(path)}
            for path in sorted(before.keys() | after.keys()) if before.get(path) != after.get(path)]


def change_key(row):
    return row['path'], row['action'], row['before_sha256']


@dataclass(frozen=True)
class ChangePlan:
    baseline_sha256: str
    changes: tuple[tuple[str, str, str | None], ...]
    check_ids: tuple[str, ...]
    sha256: str


class FileDeliveryGate:
    """Host-only, single-owner workspace; quiesce writers before verification."""

    def __init__(self, tools, receipt_dir, *, entry, permitted, cases):
        # Scratch and receipts must not live inside (or wrap) the candidate work tree.
        self.tools = tools
        self.work = check_no_links(Path(tools.work_root)).resolve()
        if not self.work.is_dir():
            raise ValueError('Expected an existing work copy')
        self.root = check_no_links(Path(receipt_dir)).resolve()
        exposed = (self.work, tools.inputs, tools.outputs, tools.root)
        if any(self.root.is_relative_to(p.resolve()) or p.resolve().is_relative_to(self.root)
               for p in exposed if p is not None):
            raise ValueError('Keep verifier state separate from all agent-readable roots')
        agenttools.valid_segments('work/' + entry, 'work/')
        if not entry.endswith('.py'):
            raise ValueError('Pilot requires one Python JSON CLI entry')
        if entry.startswith('tests/'):
            raise ValueError('Tests cannot be a deliverable')
        self._entry = entry
        self._baseline, _ = tree(tools)
        self.baseline_sha256 = digest(canonical(self._baseline).encode('utf-8'))
        self._scope = frozenset((path, action, self._baseline.get(path[5:])) for path, action in permitted)
        if len(self._scope) != 1 or next(iter(self._scope))[0] != 'work/' + entry:
            raise ValueError('Pilot scope must contain only the declared entry')
        for path, action, before in self._scope:
            agenttools.valid_segments(path, 'work/')
            if action not in ACTIONS or (action == 'created') != (before is None):
                raise ValueError('Host scope conflicts with the baseline')
        if not isinstance(cases, dict) or not 1 <= len(cases) <= 8:
            raise ValueError('Declare 1–8 host-owned checks')
        self._cases = {}
        for check, (inputs, expected) in sorted(cases.items()):
            if not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', check):
                raise ValueError('Invalid check ID')
            pair = canonical(inputs), canonical(expected)
            if any(len(value.encode('utf-8')) > 4000 for value in pair):
                raise ValueError('Case exceeds JSON limit')
            self._cases[check] = pair
        self.check_ids = tuple(self._cases)
        self._plan = None
        self.root.mkdir(exist_ok=False)

    def _parse_plan(self, text):
        """Validate the proposed IR against trusted scope, not a model's assertion."""
        try:
            if not isinstance(text, str) or len(text) > 4096:
                raise ValueError()
            value = decode(text)
            if not isinstance(value, dict) or set(value) != {'baseline_sha256', 'changes', 'check_ids'}:
                raise ValueError()
            changes = value['changes']
            if (value['baseline_sha256'] != self.baseline_sha256 or value['check_ids'] != list(self.check_ids)
                    or not isinstance(changes, list) or not 1 <= len(changes) <= len(self._scope)):
                raise ValueError()
            items = []
            for row in changes:
                if not isinstance(row, dict) or set(row) != {'path', 'action', 'before_sha256'}:
                    raise ValueError()
                item = change_key(row)
                if item not in self._scope or any(item[0] == prior[0] for prior in items):
                    raise ValueError()
                items.append(item)
            return ChangePlan(self.baseline_sha256, tuple(sorted(items)), self.check_ids,
                              digest(canonical(value).encode('utf-8')))
        except (ValueError, TypeError, RecursionError):
            raise ToolFailure('plan_rejected', 'Plan does not match the frozen baseline, approved file scope or checks') from None

    def approve_plan(self, text):
        if self._plan is not None:
            raise ToolFailure('plan_rejected', 'A change plan is already frozen for this run')
        plan = self._parse_plan(text)
        manifest, _ = tree(self.tools)
        if manifest != self._baseline:
            raise ToolFailure('plan_rejected', 'Workspace changed before plan approval')
        atomic_json(self.root / 'plan.json', {'baseline_sha256': plan.baseline_sha256,
                    'changes': [{'path': path, 'action': action, 'before_sha256': before}
                                for path, action, before in plan.changes],
                    'check_ids': plan.check_ids, 'sha256': plan.sha256})
        self._plan = plan
        return plan

    def apply_patch(self, patch):
        plan = self._plan
        if plan is None:
            raise ToolFailure('plan_rejected', 'Approve a change plan before applying a patch')

        def authorize(rows):
            # Check the same paths, operations and preimages the patch engine will write.
            current, _ = tree(self.tools)
            pending = {change_key(row) for row in diff(self._baseline, current)}
            if not pending <= set(plan.changes) or any(change_key(row) not in plan.changes for row in rows):
                raise ToolFailure('plan_rejected', 'Actual patch or workspace diff is not authorized by the plan')

        return agenttools.apply_patch(self.tools, patch, authorize=authorize)

    async def verify(self, execution):
        # No plan = stage 4 alone; the host scope is always mandatory.
        plan = self._plan
        allowed = set(plan.changes) if plan else self._scope
        result = {'status': 'ERROR', 'baseline_sha256': self.baseline_sha256, 'candidate_sha256': None,
                  'plan_sha256': plan.sha256 if plan else None, 'diff': [], 'checks': [], 'cleanup_confirmed': None}

        def finish(status, reason):
            result.update(status=status, reason=reason)
            atomic_json(self.root / 'receipt.json', result)
            return result

        try:
            candidate, raws = tree(self.tools)
        except (ToolFailure, ValueError, OSError):
            return finish('VIOLATION', 'candidate_not_a_complete_bounded_text_snapshot')
        result['diff'] = diff(self._baseline, candidate)
        result['candidate_sha256'] = digest(canonical(candidate).encode('utf-8'))
        items = {change_key(row) for row in result['diff']}
        if not items <= allowed:
            return finish('VIOLATION', 'unauthorized_state_diff')
        if not items or self._entry not in raws:
            return finish('FAIL', 'missing_candidate_change')
        if execution is None or not execution.ready:
            return finish('ERROR', 'isolation_unavailable')
        for check, (inputs, expected) in self._cases.items():
            scratch = Path(tempfile.mkdtemp(prefix='case-', dir=self.root))
            entry = scratch / self._entry
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.write_bytes(raws[self._entry])
            (scratch / INPUT_NAME).write_text(inputs, encoding='utf-8')
            try:
                execution.last_cleanup_confirmed = None
                row = await execution.run(f'python -I -B {shlex.quote("./" + self._entry)} < {INPUT_NAME}', scratch, 15)
            except (ToolFailure, OSError) as exc:
                row = {'exit_code': None if isinstance(exc, ToolFailure) and exc.code == 'tool_timeout' else 125}
            result['cleanup_confirmed'] = execution.last_cleanup_confirmed is True
            if not result['cleanup_confirmed']:
                execution.ready = False
                return finish('ERROR', 'cleanup_unconfirmed')
            # The only deletion is the owned per-case stage, and only after the
            # execution backend confirms the container no longer holds it.
            if scratch.resolve().parent != self.root or scratch.is_symlink() or scratch.is_junction():
                return finish('ERROR', 'verifier_scratch_scope_changed')
            try:
                shutil.rmtree(scratch)
            except OSError:
                return finish('ERROR', 'verifier_scratch_cleanup_failed')
            if row['exit_code'] in (125, 126, 127):
                return finish('ERROR', 'verifier_execution_failed')
            passed = False
            if row['exit_code'] == 0 and not row.get('truncated') and len(row.get('output', '')) <= 8000:
                try:
                    passed = canonical(decode(row['output'])) == expected
                except (ValueError, OverflowError, RecursionError, UnicodeError):
                    pass
            # Do not return case input, expected values, raw output or exceptions.
            result['checks'].append({'id': check, 'passed': passed})
        try:
            current, _ = tree(self.tools)
        except (ToolFailure, ValueError, OSError):
            return finish('VIOLATION', 'workspace_changed_during_verification')
        if current != candidate:
            return finish('VIOLATION', 'workspace_changed_during_verification')
        return finish('PASS' if all(row['passed'] for row in result['checks']) else 'FAIL', 'host_checks_completed')

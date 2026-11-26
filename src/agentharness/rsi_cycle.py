"""One bounded RSI cycle. The evaluator owns tasks and graders, not the proposer."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from .persistence import atomic_json
from .policy_bundle import content_hash
from .pre_delivery import SPEC_FIRST_SYSTEM
from .provider import ProviderFailure
from .usage import normalize_usage

SPLITS = ('dev', 'selection', 'guard')
ROLES = ('proposer', 'solver', 'verifier', 'repair')
STRATEGY = 'check_delivery'
AUDIT = 'spec_first_review'
FRAGMENTS = {
    STRATEGY: ('Before finishing, read the actual deliverable at the required path and compare '
               'its contents with the explicit public requirements. Correct concrete mismatches.'),
    AUDIT: SPEC_FIRST_SYSTEM,
}
# Closed taxonomy. Never copy arbitrary trace text, paths, labels or task IDs.
CUES = ('missing_delivery', 'explicit_contract_mismatch', 'unknown')


def exact_fields(value, fields):
    if type(value) is not dict or set(value) != set(fields):
        raise ValueError('Unexpected RSI record fields')
    return value


def integer(value, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError('Invalid RSI numeric bound')
    return value


def binary(value):
    if type(value) is not int or value not in (0, 1):
        raise ValueError('RSI requires valid binary scores')
    return value


@dataclass(frozen=True)
class Parent:
    version: int
    active: tuple[str, ...]
    parent_sha256: str | None

    @classmethod
    def parse(cls, data):
        exact_fields(data, ('version', 'active', 'parent_sha256'))
        active = data['active']
        previous = data['parent_sha256']
        version = integer(data['version'])
        if (type(active) is not list or any(type(tag) is not str or tag not in FRAGMENTS for tag in active)
                or active != sorted(set(active)) or (version == 1) != (previous is None)
                or (previous is not None and (type(previous) is not str or len(previous) != 64
                                              or any(c not in '0123456789abcdef' for c in previous)))):
            raise ValueError('Invalid RSI parent policy')
        return cls(version, tuple(active), previous)

    def child(self, change):
        if change not in FRAGMENTS or change in self.active:
            raise ValueError('Invalid RSI policy change')
        return Parent(self.version + 1, tuple(sorted((*self.active, change))), content_hash(asdict(self)))


@dataclass(frozen=True)
class Settings:
    max_requests: int
    max_tokens: int
    max_candidates: int
    dev_min_gain: int
    selection_min_gain: int

    @classmethod
    def parse(cls, value):
        exact_fields(value, cls.__dataclass_fields__)
        result = cls(**{key: integer(v) for key, v in value.items()})
        if result.max_candidates not in (1, 2):
            raise ValueError('At most two RSI candidates')
        return result


class BudgetBook:
    """Reserve before dispatch; never recycle unknown reservations after interruption."""

    def __init__(self, path, settings):
        self.path, self.settings = path, settings
        self.rows, self.stop_reason = [], None
        self.flush()

    def summary(self):
        return {
            'requests': len(self.rows),
            'input_tokens': sum(row['input_tokens'] or 0 for row in self.rows),
            'output_tokens': sum(row['output_tokens'] or 0 for row in self.rows),
            'charged_tokens': sum(row['charged_tokens'] for row in self.rows),
            'unknown_requests': sum(row['state'] != 'settled' for row in self.rows),
            'by_role': {role: sum(row['role'] == role for row in self.rows) for role in ROLES},
        }

    def flush(self):
        atomic_json(self.path, {'limits': asdict(self.settings), 'stop_reason': self.stop_reason,
                                'usage': self.summary(), 'requests': self.rows})

    async def call(self, role, slot, input_bound, output_bound, invoke):
        if role not in ROLES:
            raise ValueError('Invalid RSI model role')
        total = integer(input_bound, 0) + integer(output_bound)
        if self.stop_reason is None:
            if len(self.rows) >= self.settings.max_requests:
                self.stop_reason = 'request_cap'
            elif self.summary()['charged_tokens'] + total > self.settings.max_tokens:
                self.stop_reason = 'token_cap'
        if self.stop_reason:
            self.flush()
            raise ProviderFailure('eval_cost_cap', not_sent=True)
        row = {'id': len(self.rows) + 1, 'role': role, 'slot': slot, 'state': 'in_flight',
               'input_bound': input_bound, 'output_bound': output_bound,
               'input_tokens': None, 'output_tokens': None, 'charged_tokens': total}
        self.rows.append(row)
        self.flush()
        try:
            reply = await invoke()
            usage = normalize_usage(reply.usage)
            row.update(input_tokens=usage.input, output_tokens=usage.output)
            if usage.input is None or usage.output is None:
                self.stop_reason = 'unknown_usage'
            elif usage.input > input_bound or usage.output > output_bound:
                self.stop_reason = 'usage_exceeded_reservation'
            else:
                row.update(state='settled', charged_tokens=usage.input + usage.output)
        except BaseException:
            self.stop_reason = 'interrupted_request'
            raise
        finally:
            if row['state'] != 'settled':
                row['state'] = 'unknown'
            self.flush()
        if self.stop_reason:
            raise ProviderFailure('eval_cost_cap')
        return reply


def anonymous_failure_summary(dev):
    failures = [case for case in dev if not case.baseline]
    return {'failed_count': len(failures), 'counts': {tag: sum(case.cue == tag for case in failures) for tag in CUES}}


def parse_proposals(reply, parent, maximum):
    if reply.finish_reason != 'stop' or reply.message.get('tool_calls'):
        raise ValueError('Invalid proposer response')
    text = reply.message.get('content')
    if not isinstance(text, str) or len(text) > 1024:
        raise ValueError('Invalid proposer response')
    candidates = exact_fields(json.loads(text), ('changes',))['changes']
    if (type(candidates) is not list or not 1 <= len(candidates) <= maximum
            or any(type(tag) is not str or tag not in FRAGMENTS or tag in parent.active for tag in candidates)
            or len(set(candidates)) != len(candidates)):
        raise ValueError('Candidate not in the bounded change space')
    return candidates


class Cycle:
    """Sequential, single-writer experiment. A run directory is never reused."""

    def __init__(self, out, parent, settings, backend, provenance, *,
                 allowed_changes=tuple(FRAGMENTS), book_factory=BudgetBook, live=False):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=False)
        self.parent, self.backend, self.settings = parent, backend, settings
        if not allowed_changes or set(allowed_changes) - FRAGMENTS.keys():
            raise ValueError('Invalid cycle allowlist')
        self.allowed_changes, self.live = tuple(allowed_changes), live
        self.book = book_factory(self.out / 'ledger.json', settings)
        self.seen_ids = set()
        self.report = {'format': 'rsi-cycle-v1', 'mode': 'live' if live else 'offline_mock', 'parent': asdict(parent),
                       'parent_sha256': content_hash(asdict(parent)), 'settings': asdict(settings),
                       'provenance': provenance, 'opened_splits': [], 'split_sha256': {},
                       'final_confirmation': 'not_in_interface', 'candidates': {}, 'winner': None,
                       'decision': 'Running', 'reason': 'initializing', 'requests_are_simulated': not live,
                       'real_api_requests': 0, 'real_cost_usd': None if live else 0.0, 'next_policy': None}
        self.checkpoint('initializing')

    def checkpoint(self, phase):
        usage = self.book.summary()
        self.report.update(phase=phase, usage=usage, real_api_requests=usage['requests'] if self.live else 0)
        atomic_json(self.out / 'receipt.json', self.report)

    def load(self, split):
        if split not in SPLITS or split in self.report['opened_splits']:
            raise ValueError('Unexpected split access')
        self.report['opened_splits'].append(split)
        self.checkpoint('load_' + split)
        cases, fingerprint = self.backend.load(split)
        ids = {case.id for case in cases}
        if not ids or len(ids) != len(cases) or ids & self.seen_ids:
            raise ValueError('Empty or overlapping evaluation split')
        self.seen_ids.update(ids)
        self.report['split_sha256'][split] = fingerprint
        return cases

    async def evaluate(self, split, cases, change):
        section = self.report['candidates'][change]['splits'][split] = {'rows': [], 'net_gain': None}
        for case in cases:
            slot = f'{split}/{change}/{case.id}'
            self.checkpoint(slot)
            before = case.baseline
            control = getattr(case, 'control', None)
            if before is None:
                if split != 'selection':
                    raise ValueError('Only selection may run a fresh control')
                control_slot = f'{split}/control/{case.id}'
                self.checkpoint(control_slot)
                result = await self.backend.evaluate(case, self.parent, self.out / 'trials' / control_slot,
                                                     self.book, control_slot)
                before, control = result['score'], result['detail']
                section['controls'] = [{'id': case.id, 'score': before, 'evidence': f'trials/{control_slot}',
                                        'detail': control}]
                self.checkpoint(control_slot)
                if self.book.stop_reason:
                    return 'Stopped', self.book.stop_reason
                if before is None:
                    return 'Reject', 'invalid_selection_control'
            binary(before)
            self.checkpoint(slot)
            result = await self.backend.evaluate(case, self.parent.child(change), self.out / 'trials' / slot, self.book, slot)
            score = result['score']
            if score is not None:
                binary(score)
            section['rows'].append({'id': case.id, 'before': before, 'after': score, 'control_detail': control,
                                    'evidence': f'trials/{slot}', 'detail': result['detail']})
            self.checkpoint(slot)
            if self.book.stop_reason:
                return 'Stopped', self.book.stop_reason
            if score is None:
                return 'Reject', 'invalid_' + split + '_evaluation'
        section['net_gain'] = sum(row['after'] - row['before'] for row in section['rows'])
        self.checkpoint(split + '_complete')
        return None

    async def gates(self):
        dev = self.load('dev')
        allowed = [tag for tag in self.allowed_changes if tag not in self.parent.active]
        if not allowed or all(case.baseline for case in dev):
            return 'Reject', 'no_change_space' if not allowed else 'no_dev_failures'
        # This is the entire proposer input. No evaluator, filenames, scores per case or handles.
        request = {'anonymous_dev_failures': anonymous_failure_summary(dev),
                   'allowlisted_changes': allowed, 'max_candidates': self.settings.max_candidates}
        self.report['proposer_input'] = request
        self.checkpoint('propose')
        reply = await self.backend.propose(request, self.book)
        try:
            changes = parse_proposals(reply, self.parent, self.settings.max_candidates)
            if set(changes) - set(allowed):
                raise ValueError('Candidate outside this round allowlist')
        except ValueError:
            return 'Reject', 'invalid_proposal'
        eligible = []
        for change in changes:
            self.report['candidates'][change] = {
                'diff': {'add': change, 'scope': 'solver_strategy' if change == STRATEGY else 'independent_review',
                         'text': FRAGMENTS[change],
                         'runtime_delta': ({'solver_prompt_fragment': 'added'} if change == STRATEGY else
                                           {'independent_review': 'enabled', 'spec_first': True, 'clean_repair': True})},
                'candidate_sha256': content_hash(asdict(self.parent.child(change))),
                'splits': {},
            }
        for change in changes:
            stopped = await self.evaluate('dev', dev, change)
            if stopped:
                return stopped
            gain = self.report['candidates'][change]['splits']['dev']['net_gain']
            if gain >= self.settings.dev_min_gain:
                eligible.append((-gain, change))
        if not eligible:
            return 'Reject', 'dev_gain_below_minimum'
        _, winner = min(eligible)  # gain first; consistent tie-break independent of response order
        self.report['winner'] = winner
        for split in ('selection', 'guard'):
            cases = self.load(split)
            stopped = await self.evaluate(split, cases, winner)
            if stopped:
                return stopped
        sections = self.report['candidates'][winner]['splits']
        if any(row['after'] < row['before'] for row in sections['guard']['rows']):
            return 'Reject', 'guard_regression'
        if sections['selection']['net_gain'] < self.settings.selection_min_gain:
            return 'Reject', 'selection_gain_below_minimum'
        return 'Promote', 'dev_and_selection_gain_guard_unchanged'

    async def run(self):
        try:
            decision, reason = await self.gates()
        except ProviderFailure:
            if not self.book.stop_reason:
                self.finish('Interrupted', 'provider_failure')
                raise
            decision, reason = 'Stopped', self.book.stop_reason
        except BaseException as exc:
            self.finish('Interrupted', type(exc).__name__)
            raise
        return self.finish(decision, reason)

    def finish(self, decision, reason):
        self.report.update(decision=decision, reason=reason, decision_phase=self.report['phase'])
        if decision == 'Promote':
            # The authoritative decision record includes the approved config. The export
            # is a convenience; it cannot exist until the decision is durably recorded.
            self.report['next_policy'] = asdict(self.parent.child(self.report['winner']))
        self.report['policy_state'] = 'version_export_only' if decision == 'Promote' else 'parent_untouched_overlay_discarded'
        self.checkpoint('finished')
        if decision == 'Promote':
            atomic_json(self.out / 'next-policy.json', self.report['next_policy'])
        (self.out / 'receipt.md').write_text(markdown(self.report), encoding='utf-8')
        return self.report


def markdown(report):
    mock = report['requests_are_simulated']
    lines = [f"# RSI cycle — {report['mode']}", '',
             f"**{report['decision']} — `{report['reason']}`**", '',
             f"Parent: `{report['parent_sha256']}` · winner: `{report['winner']}` · decision phase: `{report['decision_phase']}`", '',
             f"Policy: `{report['policy_state']}` · opened: `{', '.join(report['opened_splits'])}` · final confirmation: not in interface", '',
             '| Real API requests | Real cost | Accounted attempts | Input tokens | Output tokens | Budget charged | Unknown calls |',
             '|---:|---:|---:|---:|---:|---:|---:|']
    usage = report['usage']
    cost = '$0.00' if mock else 'unverified relay tariff'
    lines += [f"| {report['real_api_requests']} | {cost} | {usage['requests']} | {usage['input_tokens']} | {usage['output_tokens']} | {usage['charged_tokens']} | {usage['unknown_requests']} |", '']
    if not mock:
        lines += [f"Reasoning tokens: {usage['reasoning_tokens']} · disconnects: {usage['disconnects']}", '']
    for name, candidate in report['candidates'].items():
        diff = '\n'.join('+ ' + line for line in candidate['diff']['text'].splitlines())
        delta = json.dumps(candidate['diff']['runtime_delta'], ensure_ascii=False)
        lines += [f'## `{name}`', '', f"Scope: `{candidate['diff']['scope']}` · Runtime delta: `{delta}`", '',
                  '```diff', diff, '```', '',
                  '| Split | Case | Frozen baseline | Candidate |', '|---|---|---:|---:|']
        for split, section in candidate['splits'].items():
            for row in section['rows']:
                score = row['after'] if row['after'] is not None else 'unscored'
                lines.append(f"| {split} | `{row['id']}` | {row['before']} | {score} |")
        if not mock:
            lines += ['']
            for section in candidate['splits'].values():
                for item in section.get('controls', []) + section['rows']:
                    review = item['detail'].get('review', {})
                    after_detail = {k: item['detail'].get(k) for k in ('checks', 'tool_schema_sizes', 'soft_refusals')}
                    after_detail['review'] = {k: review.get(k) for k in ('status', 'commit', 'defects')}
                    detail = {'control': (item.get('control_detail') or {}).get('checks'), 'trial': after_detail}
                    lines += [f"- `{item['evidence']}`", '', '```json', json.dumps(detail, ensure_ascii=False, indent=2), '```']
        lines += ['', 'Net gain: ' + ', '.join(f"{s}={v['net_gain']}" for s, v in candidate['splits'].items()), '']
    if report['next_policy']:
        lines += ['Version export: `next-policy.json` (not applied to Runtime).', '']
    return '\n'.join(lines) + '\n'

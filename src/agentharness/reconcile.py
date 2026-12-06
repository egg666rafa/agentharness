"""Independent checker for a cross-file, rule-bounded release audit.

The model must join records; this checker is not a general reasoning judge.
"""
import csv
import io
import json
from pathlib import Path
from jsonschema import Draft202012Validator, ValidationError
from .checker import SOURCE, S, obj
from .tools import FileTools, ToolFailure, snapshot

REASONS = {'consistent': '记录一致', 'status_conflict': '状态冲突', 'evidence_conflict': '验证冲突',
           'missing_status': '缺少状态', 'missing_evidence': '缺少验证'}
SCHEMA = obj({'project': obj({'name': S, 'source': SOURCE}),
    'findings': {'type': 'array', 'minItems': 1, 'items': obj({
        'id': S, 'conclusion': {'enum': ['一致', '冲突', '证据不足']},
        'reason_code': {'enum': list(REASONS)}, 'sources': {'type': 'array', 'minItems': 1, 'maxItems': 3, 'items': SOURCE}})}})


def expected_audit(inputs):
    def source(name, n, quote):
        return {'path': 'inputs/' + name, 'line': n, 'quote': quote}
    readme = (inputs/'README.md').read_text(encoding='utf-8-sig').splitlines()
    projects = [(i, text) for i, text in enumerate(readme, 1) if text.startswith('Project: ')]
    if len(projects) != 1:
        raise ValueError('Expected one project name')
    def rows(filename, header):
        lines = (inputs/filename).read_text(encoding='utf-8-sig').splitlines()
        if not lines or lines[0] != header:
            raise ValueError('Invalid audit fixture header')
        names = header.split(',')
        out = {}
        for i, line in enumerate(lines[1:], 2):
            values = next(csv.reader(io.StringIO(line)))
            if len(values) != len(names) or any(not value for value in values):
                raise ValueError('Invalid audit row')
            entry = dict(zip(names, values))
            if entry['id'] in out:
                raise ValueError('Duplicate ID')
            entry['source'] = source(filename, i, line)
            out[entry['id']] = entry
        return out
    releases = rows('release.csv', 'id,title,claim')
    statuses = rows('tickets.csv', 'id,status')
    evidence = rows('evidence.csv', 'id,result')
    findings = []
    for id, release in releases.items():
        if release['claim'] != 'done':
            raise ValueError('This bounded task requires done claims')
        ticket, proof = statuses.get(id), evidence.get(id)
        if ticket and ticket['status'] not in {'open', 'closed'}:
            raise ValueError('Invalid status')
        if proof and proof['result'] not in {'pass', 'fail'}:
            raise ValueError('Invalid evidence')
        if ticket and ticket['status'] == 'open':
            conclusion, reason = '冲突', 'status_conflict'
        elif proof and proof['result'] == 'fail':
            conclusion, reason = '冲突', 'evidence_conflict'
        elif ticket is None:
            conclusion, reason = '证据不足', 'missing_status'
        elif proof is None:
            conclusion, reason = '证据不足', 'missing_evidence'
        else:
            conclusion, reason = '一致', 'consistent'
        records = [release, *([ticket] if ticket else []), *([proof] if proof else [])]
        findings.append({'id': id, 'conclusion': conclusion, 'reason_code': reason,
                         'sources': [x['source'] for x in records]})
    n, line = projects[0]
    result = {'project': {'name': line.removeprefix('Project: '), 'source': source('README.md', n, line)}, 'findings': findings}
    Draft202012Validator(SCHEMA).validate(result)
    return result


def check_audit(inputs: Path, outputs: Path, baseline=None):
    errors = []
    try:
        tools = FileTools(inputs, outputs)
        if baseline is not None and snapshot(inputs) != baseline:
            errors.append('inputs_changed')
        expected = expected_audit(inputs)
        jp, mp = tools.resolve('outputs/report.json'), tools.resolve('outputs/report.md')
        if not jp.is_file() or not mp.is_file():
            return {'passed': False, 'errors': errors + ['missing_report_artifact']}
        if max(jp.stat().st_size, mp.stat().st_size) > 65536:
            return {'passed': False, 'errors': errors + ['artifact_limit']}
        report = json.loads(jp.read_text(encoding='utf-8'))
        if not Draft202012Validator(SCHEMA).is_valid(report):
            errors.append('invalid_audit_schema')
        else:
            def normalized(value):
                value = json.loads(json.dumps(value))
                for item in value['findings']:
                    item['sources'].sort(key=lambda s: (s['path'], s['line']))
                value['findings'].sort(key=lambda f: f['id'])
                return value
            if normalized(report) != normalized(expected):
                errors.append('cross_file_fact_or_citation_mismatch')
        markdown = mp.read_text(encoding='utf-8')
        tokens = [expected['project']['name']]
        for item in expected['findings']:
            tokens += [item['id'], item['conclusion'], REASONS[item['reason_code']]]
            tokens += [f"{s['path']}:{s['line']}" for s in item['sources']]
        if not markdown.startswith('# ') or '核对' not in markdown or any(t not in markdown for t in tokens):
            errors.append('chinese_markdown_missing_facts_or_citations')
        return {'passed': not errors, 'errors': errors,
                'scope': 'fixed cross-file join rules, exact citations, completeness, Chinese Markdown presence; not universal judgment'}
    except (OSError, UnicodeError, ValueError, ToolFailure, ValidationError, RecursionError):
        return {'passed': False, 'errors': errors + ['checker_input_or_artifact_error']}

"""Deterministic checker for the supplied inventory-review task, NOT a universal judge.

Expected facts come from the real inputs, never from model prose or a canned answer.
"""
import csv
import io
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from .tools import FileTools, ToolFailure, snapshot

SOURCE = {"type": "object", "properties": {"path": {"type": "string"}, "line": {"type": "integer", "minimum": 1}, "quote": {"type": "string", "minLength": 1}}, "required": ["path", "line", "quote"], "additionalProperties": False}
def obj(props):
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
S = {"type": "string", "minLength": 1}
REPORT_SCHEMA = obj({
    "project": obj({"name": S, "source": SOURCE}),
    "components": {"type": "array", "minItems": 1, "items": obj({"name": S, "path": S, "language": S, "source": SOURCE})},
    "issues": {"type": "array", "minItems": 1, "items": obj({"id": S, "severity": S, "summary": S, "source": SOURCE})},
    "focus_issue": obj({"id": S, "source": SOURCE}),
})


def expected_report(inputs: Path):
    def src(file, line, quote):
        return {"path": 'inputs/' + file, "line": line, "quote": quote}
    readme = (inputs/'README.md').read_text(encoding='utf-8-sig').splitlines()
    def header(prefix):
        matches = [(i, line) for i, line in enumerate(readme, 1) if line.startswith(prefix)]
        if len(matches) != 1:
            raise ValueError("Demo README must have exactly one " + prefix)
        n, text = matches[0]
        return text[len(prefix):].strip(), src('README.md', n, text)
    name, name_source = header('Project: ')
    focus, focus_source = header('Focus issue: ')
    raw = (inputs/'components.csv').read_text(encoding='utf-8-sig').splitlines()
    if not raw or raw[0] != 'name,path,language':
        raise ValueError("Demo CSV requires name,path,language header")
    components = []
    for i, line in enumerate(raw[1:], 2):
        cells = next(csv.reader(io.StringIO(line)))
        if len(cells) != 3 or not all(cells):
            raise ValueError("Demo CSV requires nonempty single-line records")
        components.append(dict(zip(('name', 'path', 'language'), cells)) | {"source": src('components.csv', i, line)})
    issues = []
    for i, line in enumerate((inputs/'issues.md').read_text(encoding='utf-8-sig').splitlines(), 1):
        if line.startswith('ISSUE-'):
            cells = line.split(' | ')
            if len(cells) != 3:
                raise ValueError("Demo issue format: ISSUE-id | severity | summary")
            issues.append(dict(zip(('id', 'severity', 'summary'), cells)) | {"source": src('issues.md', i, line)})
    result = {"project": {"name": name, "source": name_source}, "components": components,
              "issues": issues, "focus_issue": {"id": focus, "source": focus_source}}
    if focus not in [x['id'] for x in issues] or len({x['id'] for x in issues}) != len(issues) or len({x['name'] for x in components}) != len(components):
        raise ValueError("Demo requires unique IDs/names and an existing focus issue")
    Draft202012Validator(REPORT_SCHEMA).validate(result)
    return result


def check_report(inputs: Path, outputs: Path, baseline=None):
    errors = []
    try:
        tools = FileTools(inputs, outputs)
        if baseline is not None and snapshot(inputs) != baseline:
            errors.append('inputs_changed')
        expected = expected_report(inputs)
        json_path = tools.resolve('outputs/report.json')
        md_path = tools.resolve('outputs/report.md')
        if not json_path.is_file() or not md_path.is_file():
            errors.append('missing_report_artifact')
            return {"passed": False, "errors": errors}
        report = json.loads(json_path.read_text(encoding='utf-8'))
        if not Draft202012Validator(REPORT_SCHEMA).is_valid(report):
            errors.append('invalid_report_schema')
        else:
            for key in ('project', 'focus_issue'):
                if report[key] != expected[key]:
                    errors.append('fact_or_citation_mismatch:' + key)
            for key, identity in [('components', 'name'), ('issues', 'id')]:
                if sorted(report[key], key=lambda x: x[identity]) != sorted(expected[key], key=lambda x: x[identity]):
                    errors.append('fact_or_citation_mismatch:' + key)
            # Citation text and line are compared exactly above, not merely in-range.
        md = md_path.read_text(encoding='utf-8')
        required = [expected['project']['name'], expected['focus_issue']['id']]
        records = [expected['project'], expected['focus_issue'], *expected['components'], *expected['issues']]
        for record in records:
            source = record['source']
            required.append(f"{source['path']}:{source['line']}")
            required.extend(v for k, v in record.items() if k != 'source')
        if not md.startswith('# ') or any(token not in md for token in required):
            errors.append('markdown_missing_heading_fact_or_citation')
        return {"passed": not errors, "errors": errors, "scope": "demo inventory facts + exact JSON citations + Markdown fact/citation presence; not prose quality"}
    except (OSError, ValueError, ToolFailure, UnicodeError):
        return {"passed": False, "errors": errors + ['checker_input_or_artifact_error']}

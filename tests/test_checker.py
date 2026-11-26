import copy
import json
import pytest
from agentharness.checker import check_report, expected_report
from agentharness.tools import snapshot
from conftest import GOLDEN_A, GOLDEN_B, ROOT, markdown


def write(outputs, report):
    outputs.mkdir(exist_ok=True)
    (outputs/'report.json').write_text(json.dumps(report), encoding='utf-8')
    (outputs/'report.md').write_text(markdown(report), encoding='utf-8')


@pytest.mark.parametrize('case,expected', [('a', GOLDEN_A), ('b', GOLDEN_B)])
def test_checker_expected_facts_are_independent_hand_authored(case, expected):
    assert expected_report(ROOT/'demos'/case/'inputs') == expected


def test_checker_pass_and_missing_outputs(inputs, tmp_path):
    outputs = tmp_path/'out'; outputs.mkdir()
    assert check_report(inputs, outputs)['errors'] == ['missing_report_artifact']
    write(outputs, GOLDEN_A)
    assert check_report(inputs, outputs, snapshot(inputs))['passed']


@pytest.mark.parametrize('mutation', ['line', 'quote', 'fact', 'omit', 'extra', 'focus'])
def test_wrong_citation_fact_and_structure_fail(inputs, tmp_path, mutation):
    report = copy.deepcopy(GOLDEN_A)
    if mutation == 'line': report['project']['source']['line'] = 3
    if mutation == 'quote': report['project']['source']['quote'] = 'Beacon Notes'
    if mutation == 'fact': report['issues'][0]['severity'] = 'critical'
    if mutation == 'omit': report['components'].pop()
    if mutation == 'extra': report['invented'] = True
    if mutation == 'focus': report['focus_issue']['id'] = 'ISSUE-103'
    out = tmp_path/'out'; write(out, report)
    assert not check_report(inputs, out)['passed']


def test_mutated_input_requires_mutated_report(inputs, tmp_path):
    out = tmp_path/'out'; write(out, GOLDEN_A)
    baseline = snapshot(inputs)
    path = inputs/'issues.md'
    path.write_text(path.read_text().replace('ISSUE-102 | high', 'ISSUE-102 | critical'))
    result = check_report(inputs, out, baseline)
    assert 'inputs_changed' in result['errors']
    assert 'fact_or_citation_mismatch:issues' in result['errors']
    report = copy.deepcopy(GOLDEN_A)
    report['issues'][1]['severity'] = 'critical'
    report['issues'][1]['source']['quote'] = report['issues'][1]['source']['quote'].replace(' | high | ', ' | critical | ')
    write(out, report)
    assert check_report(inputs, out, snapshot(inputs))['passed']


def test_markdown_fact_citation_and_bad_json_rejected(inputs, tmp_path):
    out = tmp_path/'out'; write(out, GOLDEN_A)
    (out/'report.md').write_text('# All done')
    assert 'markdown_missing_heading_fact_or_citation' in check_report(inputs, out)['errors']
    (out/'report.json').write_text('{')
    assert not check_report(inputs, out)['passed']

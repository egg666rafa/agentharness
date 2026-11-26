import json
import os
from pathlib import Path
import subprocess
import pytest
from agentharness.tools import FileTools, ToolFailure, snapshot


@pytest.fixture
def tools(inputs, tmp_path):
    outputs = tmp_path/'outputs'
    outputs.mkdir()
    return FileTools(inputs, outputs)


def execute(tools, name, **args):
    return tools.execute(name, json.dumps(args))


def test_paginated_read_search_and_immutable_input(tools):
    before = snapshot(tools.inputs)
    page = execute(tools, 'read_file', path='inputs/README.md', start_line=2, max_lines=1)
    assert page['data']['lines'] == [{"line": 2, "text": "Project: Beacon Notes"}]
    assert page['data']['next_line'] == 3
    assert any(m['path'] == 'inputs/issues.md' and m['line'] == 4 for m in execute(tools, 'search_text', query='ISSUE-102')['data']['matches'])
    denied = execute(tools, 'write_file', path='inputs/README.md', content='bad')
    assert denied['error']['code'] == 'path_denied'
    assert snapshot(tools.inputs) == before


@pytest.mark.parametrize('path', ['../secret', 'inputs/../../secret', 'D:/secret', 'inputs/C:secret', '//server/share', 'inputs/./README.md', 'inputs/CON', 'inputs/README.md ', 'inputs/.env', 'inputs\\README.md'])
def test_denies_unsafe_paths(tools, path):
    result = execute(tools, 'read_file', path=path, start_line=1, max_lines=5)
    assert result['error']['code'] == 'path_denied'


@pytest.mark.parametrize('arguments', ['{', '[]', '{"query":1}', '{"query":"a","extra":true}', 'null'])
def test_schema_error_not_silently_coerced(tools, arguments):
    assert tools.execute('search_text', arguments)['error']['code'] == 'invalid_arguments'


def test_unknown_and_write_no_overwrite(tools):
    assert tools.execute('shell', '{}')['error']['code'] == 'unknown_tool'
    assert execute(tools, 'write_file', path='outputs/report.md', content='# yes')['ok']
    assert execute(tools, 'write_file', path='outputs/report.md', content='# no')['error']['code'] == 'already_exists'
    assert (tools.outputs/'report.md').read_text() == '# yes'


def test_missing_file_and_read_boundaries(tools):
    assert execute(tools, 'read_file', path='inputs/missing.md', start_line=1, max_lines=3)['error']['code'] == 'not_found'
    assert execute(tools, 'read_file', path='inputs/README.md', start_line=99, max_lines=3)['error']['code'] == 'invalid_arguments'
    assert execute(tools, 'read_file', path='inputs/README.md', start_line=1, max_lines=81)['error']['code'] == 'invalid_arguments'


def test_rejects_output_overlap(inputs):
    with pytest.raises(ToolFailure):
        FileTools(inputs, inputs)


def test_rejects_secretlike_input(inputs, tmp_path):
    (inputs/'.env').write_text('DUMMY=not-a-key')
    output = tmp_path/'outputs'; output.mkdir()
    with pytest.raises(ToolFailure):
        FileTools(inputs, output)


def test_junction_or_symlink_escape_rejected(tools, tmp_path):
    outside = tmp_path/'outside'; outside.mkdir()
    (outside/'sentinel.txt').write_text('harmless-test-sentinel')
    link = tools.inputs/'linked'
    if os.name == 'nt':
        result = subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(outside)], capture_output=True)
        assert result.returncode == 0
    else:
        link.symlink_to(outside, target_is_directory=True)
    result = execute(tools, 'read_file', path='inputs/linked/sentinel.txt', start_line=1, max_lines=2)
    assert result['error']['code'] == 'path_denied'
    assert (outside/'sentinel.txt').read_text() == 'harmless-test-sentinel'


def test_long_line_is_explicit_error_not_silent_truncation(tools):
    (tools.inputs/'long.txt').write_text('x' * 8001)
    assert execute(tools, 'read_file', path='inputs/long.txt', start_line=1, max_lines=2)['error']['code'] == 'result_limit'


def test_integral_float_not_accepted_as_python_line_index(tools):
    result = execute(tools, 'read_file', path='inputs/README.md', start_line=1.0, max_lines=2)
    assert result['error']['code'] == 'invalid_arguments'


def test_search_long_matches_stay_bounded_and_flag_partial_results(tools):
    (tools.inputs/'many.txt').write_text('\n'.join(['needle ' + 'x'*7000]*3))
    result = execute(tools, 'search_text', query='needle')
    assert result['ok'] and result['data']['truncated']
    assert len(json.dumps(result)) < 15000

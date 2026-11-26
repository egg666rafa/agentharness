import asyncio
from dataclasses import replace
import json

import pytest

from agentharness.control import RunControl
from agentharness.delivery import chat_task
from agentharness.dispatcher import ToolDispatcher
from agentharness.policy import PermissionPolicy
from agentharness.runtime import Runtime
from agentharness.workspace import WorkspaceTools
from conftest import ScriptedProvider, call, final, tool_reply


def scope(read=('inputs/intake.txt', 'outputs/report.md'), write=('outputs/report.md',)):
    return PermissionPolicy(allowed_tools=('read_file','write_file'), read_roots=read, write_roots=write)


def test_scoped_path_hints_match_current_policy_without_leaking_between_turns(tmp_path):
    inputs = tmp_path/'inputs'; inputs.mkdir()
    outputs = tmp_path/'out'; outputs.mkdir()
    for target in ('outputs/report.md', 'outputs/source-check.json'):
        policy = scope(read=('inputs/intake.txt', target), write=(target,))
        dispatch = ToolDispatcher(WorkspaceTools(inputs,outputs,policy),policy,RunControl())
        specs = {s['function']['name']:s['function'] for s in dispatch.specs}
        read = specs['read_file']['description']
        write = specs['write_file']['description']
        assert 'inputs/intake.txt' in read and target in read
        assert target in write and 'bare filename' in write
        assert 'inputs/intake.txt' not in write
        assert ('outputs/report.md' if target.endswith('.json') else 'outputs/source-check.json') not in (read+write)
        assert specs['write_file']['parameters']['properties']['path']['type']=='string'


def test_runtime_write_then_read_only_the_declared_delivery(tmp_path):
    inputs = tmp_path/'inputs'; inputs.mkdir()
    (inputs/'intake.txt').write_text('Synthetic receipt',encoding='utf8')
    task = replace(chat_task({'path':'outputs/report.md','headings':['# Report'],'repair_attempts':0}),policy=scope())
    provider = ScriptedProvider([
        tool_reply(call('input','read_file',path='inputs/intake.txt',start_line=1,max_lines=4)),
        tool_reply(call('write','write_file',path='outputs/report.md',content='# Report\nSynthetic receipt\n')),
        tool_reply(call('readback','read_file',path='outputs/report.md',start_line=1,max_lines=4)),
        final('Wrote outputs/report.md.'),
    ])
    run = tmp_path/'run'
    outcome = asyncio.run(Runtime(provider,inputs,run,task=task,live=False,instruction='Deliver report.').run())
    assert outcome['state']=='COMPLETED' and outcome['verification']['passed']
    actual = json.loads((run/'request_contexts/0001.json').read_text(encoding='utf8'))
    assert all('outputs/report.md' in t['function']['description'] for t in actual['tools'])
    last = json.loads(provider.requests[-1][-1]['content'])
    assert last['ok'] and last['data']['lines'][1]['text']=='Synthetic receipt'


@pytest.mark.parametrize(('tool','path'), [('write_file','report.md'), ('write_file','outputs/other.md'),
                                         ('read_file','outputs/other.md')])
def test_scoped_contract_does_not_rewrite_or_grant_other_paths(tmp_path, tool, path):
    inputs = tmp_path/'inputs'; inputs.mkdir()
    outputs = tmp_path/'out'; outputs.mkdir()
    (outputs/'other.md').write_text('Not authorized',encoding='utf8')
    policy = scope()
    dispatch = ToolDispatcher(WorkspaceTools(inputs,outputs,policy),policy,RunControl())
    args = {'path':path, **({'content':'must not write'} if tool=='write_file' else {'start_line':1,'max_lines':10})}
    outcome = dispatch.execute(tool,json.dumps(args))
    assert outcome.result['error']['code']=='path_denied' and outcome.error_action=='stop'
    assert [p.name for p in outputs.iterdir()]==['other.md']

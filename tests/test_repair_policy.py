"""E2: deterministic repair bounds, not proof of autonomous semantic progress."""
import asyncio
import json
import pytest
from agentharness.config import Limits
from agentharness.repair import RepairGuard
from agentharness.runtime import Runtime
from agentharness.tasks import get_task
from conftest import ScriptedProvider, call, tool_reply, final


def failed(code='not_found', message='missing'):
    return {'ok': False, 'error': {'code': code, 'message': message, 'category': 'correctable', 'action': 'repair'}}


def attempt(guard, path='inputs/missing.md', **kwargs):
    return guard.observe('read_file', json.dumps({'path': path, 'start_line': 1, 'max_lines': 10}), failed(**kwargs))


def test_distinct_corrections_get_more_than_three_attempts(tmp_path):
    inputs=tmp_path/'inputs';inputs.mkdir()
    p=ScriptedProvider([*[tool_reply(call(str(i),'read_file',path=f'outputs/missing{i}.md',start_line=1,max_lines=10)) for i in range(4)],
                       tool_reply(call('write','write_file',path='outputs/result.md',content='Recovered through an authorized alternative.')),final('Done')])
    result=asyncio.run(Runtime(p,inputs,tmp_path/'run',task=get_task('chat'),live=False).run())
    assert result['state']=='COMPLETED' and result['tool_calls']==5
    receipt=json.loads([m['content'] for m in p.requests[4] if m.get('role')=='tool'][-1])
    assert receipt['error']['repair_state']['repair_failures']==4
    assert not receipt['error']['repair_state']['semantic_progress_verified']
    assert (tmp_path/'run/artifacts/result.md').is_file()


def test_identical_failure_does_not_reset_after_successful_listing_or_plan():
    g=RepairGuard()
    for i in range(3):
        decision=attempt(g)
        g.observe('list_directory','{}',{'ok':True,'data':{'entries':[]}})
        g.observe('update_plan',json.dumps({'step':str(i)}),{'ok':True,'data':{'updated':True}})
    assert decision['stop_reason']=='repeated_tool_errors'


def test_ab_cycle_is_bounded_even_without_consecutive_identical_failures():
    g=RepairGuard()
    decisions=[attempt(g,path) for path in ['a','b','a','b','a']]
    assert all(d['stop_reason'] is None for d in decisions[:-1])
    assert decisions[-1]['stop_reason']=='repeated_tool_errors'


def test_random_parameter_churn_hits_total_failure_cap():
    g=RepairGuard(failure_limit=5)
    decisions=[attempt(g,str(i)) for i in range(5)]
    assert decisions[-1]['stop_reason']=='repair_attempt_budget'
    assert decisions[-1]['strategy_changed'] and not decisions[-1]['semantic_progress_verified']


def test_different_invented_tools_are_not_distinct_valid_strategies():
    g=RepairGuard()
    decisions=[g.observe('imaginary'+str(i),'{}',failed('unknown_tool')) for i in range(3)]
    assert decisions[-1]['stop_reason']=='repeated_tool_errors'


def test_error_message_noise_does_not_evade_repeat_limit():
    g=RepairGuard()
    decisions=[attempt(g,message=f'random request {i}') for i in range(3)]
    assert decisions[-1]['same_failure_count']==3


def test_only_relevant_content_version_changes_failure_identity():
    g=RepairGuard();attempt(g);attempt(g)
    g.observe('write_file','{}',{'ok':True,'data':{'path':'outputs/unrelated.md','sha256':'a'*64}})
    assert attempt(g)['stop_reason']=='repeated_tool_errors'
    g.observe('read_file','{}',{'ok':True,'data':{'path':'inputs/missing.md','sha256':'b'*64}})
    changed=attempt(g)
    assert changed['same_failure_count']==1 and changed['repair_failures']==4


def test_checkpoint_ledger_survives_restart_without_resetting_failure_counts():
    g=RepairGuard();attempt(g);attempt(g)
    restored=RepairGuard(state=json.loads(json.dumps(g.state)))
    assert attempt(restored)['stop_reason']=='repeated_tool_errors'


def test_unavailable_source_is_bounded_by_run_not_argument_repair_cap():
    g=RepairGuard()
    for _ in range(15):
        receipt=failed('search_unavailable');receipt['error']['category']='availability'
        assert g.observe('web_search','{}',receipt) is None
    assert g.state['failures']==0


@pytest.mark.parametrize('name',['update_plan','process_status','respond_to_observation'])
def test_control_receipts_are_not_new_task_evidence(name):
    assert RepairGuard().observe(name,'{}',{'ok':True,'data':{'status':'done'}}) is None


def test_total_repair_cap_is_independent_of_successful_tool_churn():
    g=RepairGuard(failure_limit=4)
    for i in range(4):
        result=attempt(g,str(i))
        g.observe('write_file','{}',{'ok':True,'data':{'path':str(i),'sha256':str(i)*64}})
    assert result['stop_reason']=='repair_attempt_budget'

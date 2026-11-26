import importlib.util,json
from pathlib import Path
import pytest
spec=importlib.util.spec_from_file_location('run_harness',Path(__file__).resolve().parents[1]/'eval/run_harness.py')
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)

def test_twelve_repair_fixtures_have_executable_independent_tests():
    cases=runner.load_cases();assert len(cases)==12
    for c in cases:
        ns={};exec(c['scripted_solution'],ns)
        assert callable(ns['solve']) and c['source']!=c['scripted_solution']
        assert 'unittest' in c['acceptance_test'] and 'scripted_solution' not in c['requirement']

def test_dataset_rejects_duplicate_ids(tmp_path):
    data=json.loads(runner.DATA.read_text('utf-8'));data['cases'][1]['id']=data['cases'][0]['id'];p=tmp_path/'data.json';p.write_text(json.dumps(data),'utf-8')
    with pytest.raises(ValueError):runner.load_cases(p)

def test_existing_evidence_is_not_overwritten(tmp_path):
    assert runner.main(['--output',str(tmp_path)])==2
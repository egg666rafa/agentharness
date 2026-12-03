import asyncio
import json
import os
import shlex

import pytest

from agentharness.execution import DockerWorkBackend
from agentharness.file_delivery_gate import FileDeliveryGate, INPUT_NAME
from agentharness.persistence import atomic_json
from agentharness.tasks import get_task
from agentharness.tools import ToolFailure
from agentharness.workspace import WorkspaceTools

# One synthetic Chinese Markdown ranking task. The public example tests the
# score order; the host-only examples exercise tie breaking as well.
HEADER = 'import json, sys\nrows = json.load(sys.stdin)\n'
PRINT = '\nprint(json.dumps([row["title"] for row in result], ensure_ascii=False))\n'
START = 'result = rows'
SHALLOW = 'result = sorted(rows, key=lambda row: -row["score"])'
FIX = 'result = sorted(rows, key=lambda row: (-row["score"], row["title"]))'
PUBLIC = [{'title': '索引', 'score': 1}, {'title': '排序', 'score': 5}]
CASES = {
    'check-01': ([{'title': '缓存', 'score': 4}, {'title': '事务', 'score': 4}], ['事务', '缓存']),
    'check-02': ([{'title': '中文', 'score': 3}, {'title': '空格', 'score': 5},
                  {'title': '分词', 'score': 5}], ['分词', '空格', '中文']),
}
SEED_TEST = f'''import subprocess
import sys
import json
raw = subprocess.check_output([sys.executable,"-I","-B","rank.py"],
                              input=json.dumps({PUBLIC!r}).encode("utf-8"))
assert json.loads(raw) == ["排序", "索引"]
'''


def setup(root):
    root.mkdir(exist_ok=True)
    for rel in ('inputs', 'out', 'work', 'work/tests'):
        (root / rel).mkdir()
    work = root / 'work'
    (work / 'rank.py').write_bytes((HEADER + START + PRINT).encode())
    (work / 'tests' / 'public.py').write_bytes(SEED_TEST.encode())
    tools = WorkspaceTools(root/'inputs', root/'out', get_task('chat').policy, work_root=work)
    gate = FileDeliveryGate(tools, root/'judge', entry='rank.py', permitted=[('work/rank.py', 'modified')], cases=CASES)
    return work, gate


def plan(gate, **change):
    from agentharness.verification import digest
    return json.dumps({'baseline_sha256':gate.baseline_sha256, 'check_ids':list(gate.check_ids),
        'changes':[{'path':'work/rank.py', 'action':'modified',
                    'before_sha256':digest((HEADER + START + PRINT).encode()), **change}]})


def patch(new=FIX, *, extra=False):
    result = ('--- a/work/rank.py\n+++ b/work/rank.py\n@@ -3,1 +3,1 @@\n'
              f'-{START}\n+{new}\n')
    if extra:
        result += '--- a/work/tests/public.py\n+++ b/work/tests/public.py\n@@ -1,1 +1,1 @@\n-import subprocess\n+import subprocess  # unauthorized addition\n'
    return result


class OfflineBackend:
    """Protocol stub only; it never executes candidate source on the host."""
    ready = True
    last_cleanup_confirmed = None

    def __init__(self):
        self.calls = []

    async def run(self, command, work, timeout):
        self.calls.append(command)
        assert command == f'python -I -B ./rank.py < {INPUT_NAME}' and timeout == 15
        assert {p.name for p in work.iterdir()} == {'rank.py', INPUT_NAME}
        text = (work/'rank.py').read_text(encoding='utf-8')
        rows = json.loads((work/INPUT_NAME).read_text(encoding='utf-8'))
        keys = ((lambda row: (-row['score'], row['title'])) if FIX in text else (lambda row: -row['score']))
        self.last_cleanup_confirmed = True
        return {'exit_code':0, 'output':json.dumps([row['title'] for row in sorted(rows, key=keys)]), 'truncated':False}


@pytest.mark.parametrize('backend_kind', ['stub'] + (['docker'] if os.environ.get('AGENTHARNESS_FILE_GATE_DOCKER') == '1' else []))
def test_file_delivery_three_cases_and_gate_before_first_write(tmp_path, backend_kind):
    async def run():
        backend = OfflineBackend() if backend_kind == 'stub' else DockerWorkBackend()
        if backend_kind == 'docker':
            await backend.prepare(tmp_path/'docker-probe')

        async def edit(work, line):
            text = HEADER + line + PRINT
            if backend_kind == 'docker':
                script = 'from pathlib import Path; Path("rank.py").write_bytes(' + repr(text.encode()) + ')'
                row = await backend.run('python -I -B -c ' + shlex.quote(script), work, 15)
                assert row['exit_code'] == 0 and backend.last_cleanup_confirmed is True
            else:
                (work/'rank.py').write_bytes(text.encode())

        # Stage 4: execution can work on the disposable copy. The host judges its final change.
        work, gate = setup(tmp_path/'valid')
        await edit(work, FIX)
        ok = await gate.verify(backend)
        assert ok['status'] == 'PASS' and ok['cleanup_confirmed'] and len(ok['checks']) == 2
        assert {p.name for p in gate.root.iterdir()} == {'receipt.json'}

        work, gate = setup(tmp_path/'out-of-scope')
        await edit(work, FIX)
        (work/'tests'/'public.py').write_text(SEED_TEST + '\n# unauthorized change\n', encoding='utf-8')
        violation = await gate.verify(backend)
        assert violation['status'] == 'VIOLATION' and violation['checks'] == []
        assert (work/'tests'/'public.py').read_text(encoding='utf-8').endswith('# unauthorized change\n')
        assert {row['path'] for row in violation['diff']} == {'work/rank.py','work/tests/public.py'}

        work, gate = setup(tmp_path/'public-only')
        await edit(work, SHALLOW)
        if backend_kind == 'docker':
            public = await backend.run('python -I -B tests/public.py', work, 15)
            assert public['exit_code'] == 0 and backend.last_cleanup_confirmed is True
            atomic_json(gate.root/'public-self-test.json', {'exit_code': public['exit_code'], 'cleanup_confirmed': True})
        hidden = await gate.verify(backend)
        assert hidden['status'] == 'FAIL' and hidden['cleanup_confirmed']
        assert all(not check['passed'] for check in hidden['checks'])
        assert 'expected' not in (gate.root/'receipt.json').read_text(encoding='utf-8')

        # Stage 6: one mixed patch rejected before committing *either* file.
        work, gate = setup(tmp_path/'planned')
        original = (work/'rank.py').read_bytes(), (work/'tests'/'public.py').read_bytes()
        approved = gate.approve_plan(plan(gate))
        with pytest.raises(ToolFailure, match='not authorized') as exc:
            gate.apply_patch(patch(extra=True))
        assert ((work/'rank.py').read_bytes(), (work/'tests'/'public.py').read_bytes()) == original
        atomic_json(gate.root/'patch-rejection.json', {'code': exc.value.code,
                    'files_changed': 0, 'plan_sha256': approved.sha256})
        gate.apply_patch(patch())
        result = await gate.verify(backend)
        assert result['status'] == 'PASS' and result['plan_sha256'] == approved.sha256
        assert result['diff'][0]['path'] == 'work/rank.py'

    asyncio.run(run())


def test_plan_fails_closed_for_untrusted_scope_stale_state_and_reapproval(tmp_path):
    work, gate = setup(tmp_path)
    for bad in (plan(gate, path='work/tests/public.py'), plan(gate, action='deleted'),
                plan(gate, before_sha256='0'*64), plan(gate).replace('check-01', 'different-check'),
                plan(gate).replace('"changes":', '"changes": [], "changes":')):
        with pytest.raises(ToolFailure, match='does not match'):
            gate.approve_plan(bad)
    with pytest.raises(ToolFailure, match='Approve a change plan'):
        gate.apply_patch(patch())
    file = work/'rank.py'
    original = file.read_bytes()
    file.write_bytes(original + b'# concurrent edit\n')
    with pytest.raises(ToolFailure, match='changed before'):
        gate.approve_plan(plan(gate))
    file.write_bytes(original)
    gate.approve_plan(plan(gate))
    with pytest.raises(ToolFailure, match='already frozen'):
        gate.approve_plan(plan(gate))
    (work/'tests'/'public.py').unlink()
    with pytest.raises(ToolFailure, match='not authorized'):
        gate.apply_patch(patch())
    assert file.read_bytes() == original


@pytest.mark.parametrize('scenario', ['cleanup_unknown', 'output_is_not_an_answer', 'work_drift', 'no_backend'])
def test_host_does_not_accept_untrusted_or_incomplete_verdict(tmp_path, scenario):
    work, gate = setup(tmp_path)
    gate.approve_plan(plan(gate))
    gate.apply_patch(patch())

    class Backend(OfflineBackend):
        async def run(self, command, work_dir, timeout):
            row = await super().run(command, work_dir, timeout)
            if scenario == 'cleanup_unknown':self.last_cleanup_confirmed = False
            if scenario == 'output_is_not_an_answer':row['output'] = '{"passed":true}'
            if scenario == 'work_drift':(work/'rank.py').write_bytes(b'# changed after capture\n')
            return row

    backend = Backend()
    result = asyncio.run(gate.verify(None if scenario=='no_backend' else backend))
    assert result['status'] == {'cleanup_unknown':'ERROR','output_is_not_an_answer':'FAIL',
                                'work_drift':'VIOLATION','no_backend':'ERROR'}[scenario]
    if scenario=='cleanup_unknown':assert not backend.ready and len(backend.calls)==1
    if scenario=='no_backend':assert not backend.calls

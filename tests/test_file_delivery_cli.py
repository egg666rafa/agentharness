import asyncio

import pytest

from agentharness.file_delivery_cli import run_request
from agentharness.file_delivery_gate import canonical
from agentharness.verification import digest

SOURCE = 'print("before")\n'
PATCH = '--- a/work/rank.py\n+++ b/work/rank.py\n@@ -1 +1 @@\n-print("before")\n+print("after")\n'


class OfflineBackend:
    ready = False
    last_cleanup_confirmed = None

    async def prepare(self, folder):
        folder.mkdir()
        self.ready = True
        self.last_cleanup_confirmed = True

    async def run(self, command, work, timeout):
        assert {p.name for p in work.iterdir()} == {'.ah-case.json', 'rank.py'}
        assert (work/'rank.py').read_bytes() == b'print("after")\n'
        assert command == 'python -I -B ./rank.py < .ah-case.json'
        self.last_cleanup_confirmed = True
        return {'exit_code': 0, 'output': '"after"', 'truncated': False}


def request(tmp_path, backend, *, patch=PATCH, raw_input=None, created=False, **override):
    baseline = {} if created else {'rank.py': SOURCE}
    sha = None if created else digest(SOURCE.encode())
    plan = {'baseline_sha256': digest(canonical({'rank.py':sha} if not created else {}).encode()),
            'changes': [{'path': 'work/rank.py', 'action': 'created' if created else 'modified', 'before_sha256': sha}],
            'check_ids': ['case-1']}
    packet = dict(schema='file-delivery-host/v1', split='development-only', dataset_id='test-fixture', id='verify',
                  mode='patch', baseline=baseline, entry='rank.py', action='created' if created else 'modified',
                  hidden_cases={'case-1': [None, 'after']}, patch=patch, plan=plan, candidate=None, public_cases=None)
    raw = canonical(packet | override).encode() if raw_input is None else raw_input
    return asyncio.run(run_request(raw, tmp_path, backend_factory=backend))


def test_host_adapter_binds_result_and_removes_owned_scratch(tmp_path):
    row = request(tmp_path, OfflineBackend)
    assert row['status'] == 'PASS' and row['phase'] == 'hidden' and row['model_requests'] == 0
    assert row['candidate_sha256'] != row['baseline_sha256'] and row['cleanup_confirmed'] is True
    assert row['checks'] == [{'id':'case-1', 'passed':True}]
    assert not list(tmp_path.iterdir())


def test_host_adapter_can_create_one_declared_entry(tmp_path):
    patch = '--- /dev/null\n+++ b/work/rank.py\n@@ -0,0 +1 @@\n+print("after")\n'
    row = request(tmp_path, OfflineBackend, created=True, patch=patch)
    assert row['status'] == 'PASS' and row['diff'][0]['action'] == 'created'


def test_host_adapter_never_starts_backend_for_bad_patch_or_audit(tmp_path):
    def forbidden():
        pytest.fail('Backend not admitted')
    row = request(tmp_path, forbidden, patch=PATCH.replace('before','wrong'))
    assert row['status'] == 'VIOLATION' and row['phase'] == 'patch' and row['diff'] == []
    assert row['candidate_sha256'] == row['baseline_sha256']
    row = request(tmp_path, forbidden, mode='audit', patch=None, plan=None,
                  candidate={'rank.py': SOURCE, 'tests/protected.py': '# unexpected\n'})
    assert row['status'] == 'VIOLATION' and row['phase'] == 'audit' and not row['checks']


def test_host_adapter_refuses_pass_and_keeps_scratch_for_unknown_cleanup(tmp_path):
    class Unknown(OfflineBackend):
        async def run(self, *args):
            row = await super().run(*args)
            self.last_cleanup_confirmed = False
            return row
    row = request(tmp_path, Unknown)
    assert (row['status'], row['reason'], row['cleanup_confirmed']) == ('ERROR', 'cleanup_unconfirmed', False)
    assert not row['checks'] and len(list(tmp_path.iterdir())) == 1


def test_host_adapter_refuses_duplicate_fields_without_staging(tmp_path):
    with pytest.raises(ValueError, match='Duplicate fields'):
        request(tmp_path, OfflineBackend, raw_input=b'{"schema":"a","schema":"b"}')
    assert not list(tmp_path.iterdir())

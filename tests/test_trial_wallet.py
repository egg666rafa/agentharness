"""Zero-token wallet tests, including shared admission across actual mock SSE stages."""
import json

import pytest

from agentharness.trial_wallet import TrialWallet, WalletLimit
from test_dual_chat import PLAN, args, run, read
from test_pai_chat import fake_keys, stream


def test_full_trial_cap_and_unknown_usage(tmp_path):
    path = tmp_path / 'wallet.json'
    wallet = TrialWallet(path, '0.35')
    for i in range(9):
        ticket = wallet.reserve('planner' if i < 4 else 'executor', 64000, 16384)
        wallet.settle(ticket, None)
    before = path.read_bytes()
    with pytest.raises(WalletLimit, match='usd_budget'):
        wallet.reserve('executor', 64000, 16384)
    assert path.read_bytes() == before
    assert read(path)['charged_nano'] == 349747200
    with pytest.raises(ValueError, match='already exists'):
        TrialWallet(path, '.35')


@pytest.mark.parametrize('amount', ['0', '-.01', '.350000001', 'NaN', 'Infinity', 'bad'])
def test_invalid_trial_budget(tmp_path, amount):
    with pytest.raises(ValueError):
        TrialWallet(tmp_path / 'wallet.json', amount)
    assert not (tmp_path / 'wallet.json').exists()


def test_reported_settlement_and_provider_overrun(tmp_path):
    wallet = TrialWallet(tmp_path / 'wallet.json', '.35')
    i = wallet.reserve('planner', 64000, 16384)
    wallet.settle(i, {'input_tokens':100, 'output_tokens':100})
    assert wallet.snapshot()['charged_nano'] == 150000
    with pytest.raises(WalletLimit, match='wallet_receipt_mismatch'):
        wallet.settle(i, {'input_tokens':0, 'output_tokens':0})
    j = wallet.reserve('executor', 64000, 16384)
    with pytest.raises(WalletLimit, match='provider_exceeded_wallet_bound'):
        wallet.settle(j, {'input_tokens':64001, 'output_tokens':16384})
    assert not wallet.snapshot()['all_reported']


def test_shared_wallet_blocks_executor_before_http(tmp_path, monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_WIKI_DIR', '')
    root = tmp_path / 'trial'
    calls = []

    def handler(request):
        calls.append(request.url)
        assert read(root / 'wallet.json')['requests'][-1]['status'] == 'reserved_unknown_usage'
        return stream(text=json.dumps(PLAN), usage=None)

    state, receipt = run(args(root, budget_usd='.05'), handler)
    score = read(receipt)
    assert state == 'EXECUTOR_STOPPED' and len(calls) == 1
    assert score['stages']['executor']['reason'] == 'usd_budget'
    assert score['wallet']['charged_nano'] == 38860800 and score['cost_usd'] is None
    with pytest.raises(ValueError, match='single-invocation'):
        run(args(root, resume=True), handler)
    assert len(calls) == 1


def test_single_and_paired_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv('AGENTHARNESS_WIKI_DIR', '')
    for single in (True, False):
        root = tmp_path / str(single)
        calls = []

        def handler(request):
            calls.append(request.url)
            wallet = read(root / 'wallet.json')
            assert len(wallet['requests']) == len(calls)
            assert wallet['charged_nano'] <= wallet['cap_nano']
            return stream(model='deepseek-flash') if request.url.host == 'api.deepseek.com' else stream(text=json.dumps(PLAN))

        status, receipt = run(args(root, budget_usd='.35', executor_only=single), handler)
        r = read(receipt)
        assert status == 'COMPLETED' and len(calls) == (1 if single else 2)
        assert r['wallet']['cap_nano'] == 350000000
        assert r['wallet']['all_reported']
        assert r['provider_profile'] == ('official-deepseek' if single else 'dual-planner-executor')
        assert r['cost_usd'] == .0000216 * len(calls)
        assert r['stages']['executor']['model_attempts'][0]['model_reported'] == 'deepseek-flash'


def test_settlement_write_failure_retains_reservation(tmp_path, monkeypatch):
    from agentharness import trial_wallet
    path = tmp_path / 'wallet.json'
    wallet = TrialWallet(path, '.35')
    ticket = wallet.reserve('planner', 64000, 16384)
    before = path.read_bytes()
    charged = wallet.snapshot()['charged_nano']

    def disk_error(*args):
        raise OSError('fixture disk failure')

    monkeypatch.setattr(trial_wallet, 'atomic_json', disk_error)
    with pytest.raises(OSError, match='fixture disk failure'):
        wallet.settle(ticket, {'input_tokens': 10, 'output_tokens': 10})
    assert path.read_bytes() == before
    assert wallet.snapshot()['charged_nano'] == charged
    assert not wallet.snapshot()['all_reported']
    with pytest.raises(WalletLimit, match='wallet_persistence_failed'):
        wallet.reserve('executor', 1, 1)

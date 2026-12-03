"""Opt-in shared trial wallet; integer nano-USD at a frozen estimated peak tariff."""
from decimal import Decimal, InvalidOperation
from .persistence import atomic_json


class WalletLimit(Exception):
    pass


class TrialWallet:
    # Prior local official peak-rate estimate; no cache discounts for admission.
    INPUT_NANO = 300
    OUTPUT_NANO = 1200

    def __init__(self, path, usd):
        try:
            cap = Decimal(str(usd)) * 1_000_000_000
            if not cap.is_finite() or not 0 < cap <= 350_000_000 or cap != cap.to_integral_value():
                raise ValueError()
        except (InvalidOperation, ValueError):
            raise ValueError('Trial budget must be positive and at most US$0.35') from None
        if path.exists():
            raise ValueError('Wallet already exists; cannot reset a trial budget')
        self.path = path
        self.cap = int(cap)
        self.rows = []
        self._write_failed = False
        self.persist()

    def snapshot(self):
        charged = sum(row['charged_nano'] for row in self.rows)
        return {'schema_version':'trial-wallet-v1', 'price_basis':'frozen-deepseek-peak-estimate-no-cache-discount',
                'input_usd_per_million':0.30, 'output_usd_per_million':1.20,
                'cap_nano':self.cap, 'charged_nano':charged, 'remaining_nano':self.cap-charged,
                'all_reported':not self._write_failed and bool(self.rows) and all(r['status']=='reported' for r in self.rows),
                'requests':self.rows}

    def persist(self):
        try:
            atomic_json(self.path, self.snapshot())
        except (OSError, ValueError):
            self._write_failed = True
            raise

    def _ensure_writable(self):
        if self._write_failed:
            raise WalletLimit('wallet_persistence_failed')

    def reserve(self, role, input_bound, output_cap):
        self._ensure_writable()
        amount = input_bound*self.INPUT_NANO + output_cap*self.OUTPUT_NANO
        if amount > self.snapshot()['remaining_nano']:
            raise WalletLimit('usd_budget')
        index = len(self.rows)
        self.rows.append({'role':role, 'input_bound':input_bound, 'output_cap':output_cap,
                          'charged_nano':amount, 'status':'reserved_unknown_usage'})
        self.persist()
        return index

    def settle(self, index, usage):
        self._ensure_writable()
        row = self.rows[index]
        if row['status'] != 'reserved_unknown_usage':
            raise WalletLimit('wallet_receipt_mismatch')
        if usage is None:
            return  # unknown/estimated usage or transport failure retains the full reservation
        inp, out = usage['input_tokens'], usage['output_tokens']
        amount = inp*self.INPUT_NANO + out*self.OUTPUT_NANO
        exceeded = inp > row['input_bound'] or out > row['output_cap']
        prior = dict(row)
        row.update(charged_nano=amount, status='provider_exceeded_bound' if exceeded else 'reported')
        try:
            self.persist()
        except (OSError, ValueError):
            # Never release an uncertain reservation in memory. No further admission.
            row.update(prior, charged_nano=max(prior['charged_nano'], amount))
            raise
        if exceeded or self.snapshot()['remaining_nano'] < 0:
            raise WalletLimit('provider_exceeded_wallet_bound')

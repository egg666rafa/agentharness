"""Opt-in workbench transport: route health and pre-send SQLite reservations."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import random
import time

import httpx2 as httpx

from .provider import ProviderFailure, reported_usage

CONNECT_SECONDS = 5
READ_SECONDS = 30
FAILURES_TO_OPEN = 3
COOLDOWN_SECONDS = 60
MAX_TRIES = 4


class Wallet:
    """Charge all network attempts (including the controller); retain uncertain usage."""

    def __init__(self, store, *, require_reported=False, daily_cap=None):
        self.store = store
        self.require_reported = require_reported
        self.daily_cap = daily_cap
        with store.transaction():
            store.db.execute('''CREATE TABLE IF NOT EXISTS wb_wallets(
                turn_id TEXT PRIMARY KEY REFERENCES turns(id), calls_cap INTEGER NOT NULL,
                tokens_cap INTEGER NOT NULL)''')
            store.db.execute('''CREATE TABLE IF NOT EXISTS wb_charges(
                turn_id TEXT REFERENCES wb_wallets(turn_id), attempt_id TEXT,
                output_cap INTEGER NOT NULL, charged INTEGER NOT NULL, status TEXT NOT NULL,
                PRIMARY KEY(turn_id,attempt_id))''')
            columns={col[1] for col in store.db.execute('PRAGMA table_info(wb_charges)')}
            if 'reported_usage' not in columns:
                store.db.execute('ALTER TABLE wb_charges ADD COLUMN reported_usage TEXT')
            if 'budget_day' not in columns:
                store.db.execute('ALTER TABLE wb_charges ADD COLUMN budget_day TEXT')
            store.db.execute('CREATE INDEX IF NOT EXISTS wb_charges_day ON wb_charges(budget_day)')

    @staticmethod
    def budget_day():
        return datetime.now(timezone(timedelta(hours=8))).date().isoformat()

    def init(self, turn, calls, tokens):
        self.store.write('INSERT OR IGNORE INTO wb_wallets VALUES(?,?,?)', (turn,calls,tokens))

    def remaining_tokens(self, turn):
        row=self.store.one('''SELECT tokens_cap-COALESCE(SUM(charged),0) available
            FROM wb_wallets LEFT JOIN wb_charges USING(turn_id) WHERE turn_id=? GROUP BY turn_id''',(turn,))
        return max(0,row['available'])

    def reserve(self, turn, attempt, tokens, *, keep_calls=0, keep_tokens=0):
        with self.store.transaction():
            db = self.store.db
            if not db.in_transaction:db.execute('BEGIN IMMEDIATE')
            caps = db.execute('SELECT calls_cap,tokens_cap FROM wb_wallets WHERE turn_id=?',(turn,)).fetchone()
            count, charged = db.execute("SELECT COUNT(*),COALESCE(SUM(charged),0) FROM wb_charges WHERE turn_id=?", (turn,)).fetchone()
            if caps is None or count + 1 + keep_calls > caps[0] or charged + tokens + keep_tokens > caps[1]:
                raise ProviderFailure('shared_budget_exhausted')
            day=self.budget_day()
            if self.daily_cap is not None:
                consumed=db.execute('SELECT COALESCE(SUM(charged),0) FROM wb_charges WHERE budget_day=?',(day,)).fetchone()[0]
                if consumed+tokens>self.daily_cap:raise ProviderFailure('daily_output_budget_exhausted')
            if db.execute('INSERT OR IGNORE INTO wb_charges (turn_id,attempt_id,output_cap,charged,status,budget_day) VALUES(?,?,?,?,?,?)', (turn,attempt,tokens,tokens,'unknown',day)).rowcount != 1:
                raise ProviderFailure('attempt_already_reserved')

    def settle(self, turn, attempt, *, usage=None, not_sent=False):
        usage=reported_usage(usage)
        reported=(usage or {}).get('completion_tokens')
        if not_sent:
            self.store.write("UPDATE wb_charges SET charged=0,status='not_sent' WHERE turn_id=? AND attempt_id=? AND status='unknown'",(turn,attempt))
        elif type(reported) is int and reported >= 0:
            with self.store.transaction() as db:
                db.execute("UPDATE wb_charges SET charged=?,status='reported',reported_usage=? WHERE turn_id=? AND attempt_id=? AND status='unknown'",
                           (reported,json.dumps(usage,separators=(',',':')),turn,attempt))
                if self.daily_cap is not None:
                    consumed=db.execute('''SELECT COALESCE(SUM(charged),0) FROM wb_charges WHERE budget_day=(
                        SELECT budget_day FROM wb_charges WHERE turn_id=? AND attempt_id=?)''',(turn,attempt)).fetchone()[0]
                    if consumed>self.daily_cap:return 'daily_output_budget_exhausted'
                over=db.execute("""SELECT SUM(charged)>tokens_cap FROM wb_wallets JOIN wb_charges USING(turn_id)
                                     WHERE turn_id=? GROUP BY turn_id""", (turn,)).fetchone()[0]
                return 'shared_budget_exhausted' if over else None


@dataclass
class Health:
    failures: int = 0
    until: float = 0.0
    probe: bool = False
    ok: bool = False


class Gateway:
    def __init__(self, changed, *, clock=time.monotonic, sleep=asyncio.sleep, jitter=random.random, max_tries=MAX_TRIES):
        self._changed, self.clock, self.sleep, self.jitter = changed, clock, sleep, jitter
        self.health = {}
        self.max_tries=max_tries

    def state(self, key):
        return self.health.setdefault(key,Health())

    def public(self, key, label):
        h = self.state(key)
        retry = max(0, h.until - self.clock())
        state = ('open' if retry else 'half_open' if h.until or h.probe else
                 'degraded' if h.failures else 'healthy' if h.ok else 'unknown')
        return {'id':key,'label':label,'state':state,**({'retry_after_seconds':int(retry+0.999)} if retry else {})}

    async def call(self, channels, invoke, wallet, turn, attempt, output_cap, deadline, *, emit,
                   keep_calls=0,keep_tokens=0):
        last = None
        previous = channels[0] if channels else None
        route_index = 0
        for i in range(self.max_tries):
            remain = deadline - self.clock()
            if remain <= 0:
                break
            choices = [(j,key) for j,key in enumerate(channels) if j>=route_index
                       and not self.state(key).probe and self.state(key).until<=self.clock()]
            if not choices:
                break
            route_index, channel = choices[0]
            h = self.state(channel)
            trial = f'{attempt}:{i}'
            wallet.reserve(turn,trial,output_cap,keep_calls=keep_calls,keep_tokens=keep_tokens)
            h.probe = bool(h.until)
            if previous is not None and previous != channel:
                emit('channel_changed',channel_id=channel,from_channel_id=previous)
            previous = channel
            try:
                emit('channel_attempt',channel_id=channel)
                async with asyncio.timeout(remain):
                    reply = await invoke(channel,httpx.Timeout(None,connect=min(CONNECT_SECONDS,remain),
                                        read=min(READ_SECONDS,remain),pool=min(CONNECT_SECONDS,remain),write=min(CONNECT_SECONDS,remain)))
            except asyncio.TimeoutError:
                last = ProviderFailure('provider_timeout',transient=True)
            except ProviderFailure as exc:
                last = exc
            else:
                h.failures, h.until, h.ok = 0, 0, True
                used = reply.usage.get('completion_tokens') if isinstance(reply.usage,dict) else None
                over=wallet.settle(turn,trial,usage=reply.usage)
                if used is not None and (type(used) is not int or used<0):raise ProviderFailure('malformed_usage')
                if wallet.require_reported and used is None:
                    raise ProviderFailure('missing_reported_usage')
                if over:
                    raise ProviderFailure(over)
                if not wallet.require_reported and type(used) is int and used > output_cap:
                    raise ProviderFailure('provider_exceeded_output_limit')
                return reply
            finally:
                h.probe = False
                self._changed()
            if last.not_sent:
                wallet.settle(turn,trial,not_sent=True)
            else:
                wallet.settle(turn,trial,usage=last.usage)
            infrastructure = last.transient or last.code in {'authentication','authorization','endpoint_or_model_not_found','malformed_response','malformed_stream_response'}
            if infrastructure:
                h.failures += 1
                if h.failures >= FAILURES_TO_OPEN:
                    h.until = self.clock()+COOLDOWN_SECONDS
                    emit('channel_open',channel_id=channel,reason_code=last.code)
                self._changed()
            # A proxy timeout, partial result or HTTP 5xx may already have reached the model.
            # Do not replay it: subsequent independent work can use an eligible backup.
            if not last.not_sent or not infrastructure:
                raise last
            if h.until > self.clock():
                route_index += 1
                continue
            delay = min(4.0,0.25*(2**i)*(1+self.jitter()))
            if i+1 == self.max_tries or self.clock()+delay>=deadline:
                break
            emit('attempt_retry',channel_id=channel,reason_code=last.code)
            await self.sleep(delay)
        raise ProviderFailure(last.code if last is not None else 'channels_unavailable')
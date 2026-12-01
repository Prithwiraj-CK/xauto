"""Durable execution accounting. No signing, RPC submission or trading I/O.

This module is a guard for a future executor, not an executor by itself.
The amounts below are the owner's authorized gross-buy requirements.
"""
import json
import math
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from callout_copy import is_negative_call

IST = ZoneInfo('Asia/Kolkata')
CHARGED = ('reserved', 'submitting', 'blocked', 'uncertain', 'confirmed', 'closed')


class Refused(ValueError):
    pass


def signal_age(signal, now):
    try:
        stamp = datetime.fromisoformat(signal['created_at'].replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError()
        age = now - stamp.timestamp()
        if not math.isfinite(age):
            raise ValueError()
        return age
    except (ValueError, TypeError, KeyError):
        raise Refused('INVALID_SOURCE_TIMESTAMP') from None


def eligible(signal, now, armed_at):
    if signal.get('status') != 'ready':
        raise Refused('SOURCE_NOT_READY')
    if is_negative_call(signal.get('thesis', '')):
        raise Refused('NEGATIVE_SOURCE_CALL')
    age = signal_age(signal, now)
    if age < 0 or age > 300:
        raise Refused('STALE_OR_FUTURE_CALL')
    # Arming never backfills calls observed while trading was disabled.
    if now - age < armed_at:
        raise Refused('PRE_ARMING_CALL')
    return True


def validate_order(order, expected_input_mint, expected_output_mint, expected_wallet,
                   expected_raw_amount, quoted_at, now, max_slippage_bps,
                   max_nonrefundable_lamports, max_rent_lamports,
                   costs_authorized=False, recoverable_rent_verified=False):
    """Validate quote metadata only; this is NOT transaction validation."""
    if not 0 <= now - quoted_at <= 10:
        raise Refused('EXPIRED_QUOTE')
    if not order.get('transaction') or not order.get('requestId'):
        raise Refused('NO_BUILDABLE_TRANSACTION')
    if order.get('taker') != expected_wallet:
        raise Refused('WRONG_WALLET')
    if order.get('inputMint') != expected_input_mint or order.get('outputMint') != expected_output_mint:
        raise Refused('WRONG_ASSETS')
    if order.get('swapMode') != 'ExactIn' or str(order.get('inAmount')) != str(expected_raw_amount):
        raise Refused('WRONG_INPUT_AMOUNT')
    try:
        usd = Decimal(str(order['inUsdValue']))
        if not usd.is_finite() or not Decimal('0') < usd <= Decimal('2'):
            raise Refused('INPUT_OVER_TWO_USD_OR_UNKNOWN')
        slippage = int(order['slippageBps'])
        if not 0 <= slippage <= 10000:
            raise Refused('INVALID_SLIPPAGE')
        if max_slippage_bps is not None and slippage > max_slippage_bps:
            raise Refused('SLIPPAGE_LIMIT')
        if int(order['outAmount']) <= 0 or int(order['otherAmountThreshold']) <= 0:
            raise Refused('INVALID_OUTPUT')
        # The owner chose no custom caps. That is an explicit configuration,
        # not an accidental fallback for missing authorization.
        if not costs_authorized:
            raise Refused('COSTS_NOT_AUTHORIZED')
        fees = int(order['signatureFeeLamports']) + int(order['prioritizationFeeLamports'])
        rent = int(order['rentFeeLamports'])
        if rent > 0 and not recoverable_rent_verified:
            raise Refused('RENT_RECOVERY_NOT_VERIFIED')
        if (fees < 0 or rent < 0 or
                (max_nonrefundable_lamports is not None and fees > max_nonrefundable_lamports) or
                (max_rent_lamports is not None and rent > max_rent_lamports)):
            raise Refused('FEE_LIMIT')
    except Refused:
        raise
    except (KeyError, TypeError, ValueError, InvalidOperation):
        raise Refused('INCOMPLETE_QUOTE_ECONOMICS') from None
    return {'input_usd': str(usd), 'metadata_validated_only': True,
            'transaction_validated': False, 'signing_allowed': False}


class Budget:
    def __init__(self, path):
        self.path = path
        with self.connect() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS execution_reservations(
              signal_id TEXT PRIMARY KEY, mint TEXT NOT NULL, ist_day TEXT NOT NULL,
              cents INTEGER NOT NULL CHECK(cents=200), state TEXT NOT NULL,
              created_at REAL NOT NULL, signature TEXT, evidence TEXT);
            CREATE TABLE IF NOT EXISTS execution_audit(
              id INTEGER PRIMARY KEY, signal_id TEXT, at REAL, event TEXT, detail TEXT);
            ''')

    def connect(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        return c

    def reserve(self, signal, now, armed_at):
        eligible(signal, now, armed_at)
        day = datetime.fromtimestamp(now, timezone.utc).astimezone(IST).date().isoformat()
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute("SELECT 1 FROM execution_reservations WHERE ist_day<>? "
                         "AND state IN ('submitting','uncertain') LIMIT 1", (day,)).fetchone():
                raise Refused('PREVIOUS_DAY_UNSETTLED')
            if c.execute('SELECT 1 FROM execution_reservations WHERE signal_id=?', (signal['id'],)).fetchone():
                raise Refused('DUPLICATE_CALL')
            marks = ','.join('?' for _ in CHARGED)
            count, cents = c.execute(
                f'SELECT count(*),coalesce(sum(cents),0) FROM execution_reservations '
                f'WHERE ist_day=? AND state IN ({marks})', (day, *CHARGED)).fetchone()
            if count >= 15 or cents + 200 > 3000:
                raise Refused('DAILY_BUY_LIMIT')
            c.execute('INSERT INTO execution_reservations VALUES (?,?,?,?,?,?,?,?)',
                      (signal['id'], signal['mint'], day, 200, 'reserved', now, None, None))
            c.execute('INSERT INTO execution_audit(signal_id,at,event,detail) VALUES (?,?,?,?)',
                      (signal['id'], now, 'reserved', json.dumps({'gross_buy_usd': 2, 'ist_day': day})))
        return {'reserved_cents': 200, 'ist_day': day}

    def transition(self, signal_id, target, now, signature=None, evidence=None):
        """No timeout can release a submitted reservation. Confirmations need evidence."""
        allowed = {'reserved': {'released', 'submitting'},
                   'submitting': {'blocked', 'uncertain', 'confirmed', 'failed'},
                   'uncertain': {'blocked', 'confirmed', 'failed'}, 'confirmed': {'closed'}}
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT * FROM execution_reservations WHERE signal_id=?', (signal_id,)).fetchone()
            if not row or target not in allowed.get(row['state'], set()):
                raise Refused('INVALID_STATE_TRANSITION')
            if target in {'confirmed', 'failed', 'closed'} and (not signature or not evidence):
                raise Refused('CHAIN_EVIDENCE_REQUIRED')
            if target == 'blocked':
                try:
                    parsed = json.loads(evidence or 'null')
                except ValueError:
                    parsed = None
                if (signature is not None or row['signature'] is not None or not isinstance(parsed, dict)
                        or parsed.get('phase') != 'blocked' or parsed.get('signed') is not False
                        or parsed.get('submitted') is not False):
                    raise Refused('PREFLIGHT_BLOCK_EVIDENCE_REQUIRED')
            day = datetime.fromtimestamp(now, timezone.utc).astimezone(IST).date().isoformat()
            if target == 'submitting' and day != row['ist_day']:
                raise Refused('RESERVATION_CROSSED_MIDNIGHT')
            if target == 'confirmed' and day != row['ist_day']:
                # Carry the charge forward conservatively when reconciliation
                # happens after midnight. No new-day entries can reserve while
                # a prior-day submission remains unresolved.
                c.execute('UPDATE execution_reservations SET ist_day=? WHERE signal_id=?', (day, signal_id))
            c.execute('UPDATE execution_reservations SET state=?,signature=coalesce(?,signature),evidence=? WHERE signal_id=?',
                      (target, signature, evidence, signal_id))
            c.execute('INSERT INTO execution_audit(signal_id,at,event,detail) VALUES (?,?,?,?)',
                      (signal_id, now, target, evidence))

    def day_usage(self, timestamp):
        day = datetime.fromtimestamp(timestamp, timezone.utc).astimezone(IST).date().isoformat()
        with self.connect() as c:
            marks = ','.join('?' for _ in CHARGED)
            n, cents = c.execute(f'SELECT count(*),coalesce(sum(cents),0) FROM execution_reservations '
                                 f'WHERE ist_day=? AND state IN ({marks})', (day, *CHARGED)).fetchone()
        return {'ist_day': day, 'entries': n, 'gross_reserved_cents': cents}


def target_reached(entry_price, observed_price):
    # Price target only. No invented stop loss, time exit, or claim of net profit.
    try:
        entry, mark = Decimal(str(entry_price)), Decimal(str(observed_price))
        return entry.is_finite() and mark.is_finite() and entry > 0 and mark >= entry * Decimal('1.10')
    except (InvalidOperation, TypeError):
        return False

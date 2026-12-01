import concurrent.futures
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from execution import Budget, Refused, eligible, target_reached, validate_order

NOW = datetime.fromisoformat('2026-11-29T09:00:00+00:00').timestamp()


def signal(n, at=NOW):
    return {'id': str(n), 'mint': 'synthetic-mint', 'status': 'ready',
            'created_at': datetime.fromtimestamp(at).astimezone().isoformat()}


class Guards(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'test.sqlite3'
        self.budget = Budget(self.path)

    def test_racing_workers_cannot_exceed_15_or_30_dollars(self):
        def attempt(n):
            try:
                self.budget.reserve(signal(n), NOW, NOW-1)
                return True
            except Refused:
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            accepted = list(pool.map(attempt, range(24)))
        self.assertEqual(sum(accepted), 15)
        self.assertEqual(self.budget.day_usage(NOW)['gross_reserved_cents'], 3000)

    def test_closed_and_uncertain_trades_keep_the_buy_budget(self):
        for n in range(15):
            self.budget.reserve(signal(n), NOW, NOW-1)
            self.budget.transition(str(n), 'submitting', NOW)
            if n:
                self.budget.transition(str(n), 'uncertain', NOW)
            else:
                self.budget.transition(str(n), 'confirmed', NOW, 'synthetic-signature', 'fixture chain confirmation')
                self.budget.transition(str(n), 'closed', NOW, 'synthetic-exit', 'fixture close confirmation')
        with self.assertRaisesRegex(Refused, 'DAILY_BUY_LIMIT'):
            self.budget.reserve(signal(16), NOW, NOW-1)

    def test_restart_does_not_forget_reservations_or_duplicate_call(self):
        self.budget.reserve(signal('same'), NOW, NOW-1)
        reopened = Budget(self.path)
        with self.assertRaisesRegex(Refused, 'DUPLICATE_CALL'):
            reopened.reserve(signal('same'), NOW, NOW-1)
        self.assertEqual(reopened.day_usage(NOW)['entries'], 1)

    def test_ist_midnight_has_separate_budget(self):
        before = datetime.fromisoformat('2026-11-29T18:29:59+00:00').timestamp()
        after = before + 1
        self.budget.reserve(signal('before', before), before, before-1)
        self.budget.reserve(signal('after', after), after, before-1)
        self.assertEqual(self.budget.day_usage(before)['ist_day'], '2026-11-29')
        self.assertEqual(self.budget.day_usage(after)['ist_day'], '2026-11-30')
        self.assertEqual(self.budget.day_usage(after)['entries'], 1)

    def test_submitted_timeout_cannot_release_budget(self):
        self.budget.reserve(signal(1), NOW, NOW-1)
        self.budget.transition('1', 'submitting', NOW)
        self.budget.transition('1', 'uncertain', NOW)
        with self.assertRaisesRegex(Refused, 'INVALID_STATE_TRANSITION'):
            self.budget.transition('1', 'released', NOW)
        with self.assertRaisesRegex(Refused, 'CHAIN_EVIDENCE_REQUIRED'):
            self.budget.transition('1', 'failed', NOW)

    def test_previous_day_pending_buys_block_new_day_until_reconciled(self):
        before = datetime.fromisoformat('2026-11-29T18:29:59+00:00').timestamp()
        after = before + 1
        self.budget.reserve(signal('old', before), before, before-1)
        self.budget.transition('old', 'submitting', before)
        with self.assertRaisesRegex(Refused, 'PREVIOUS_DAY_UNSETTLED'):
            self.budget.reserve(signal('new', after), after, before-1)
        self.budget.transition('old', 'confirmed', after, 'fixture-signature', 'fixture confirmed')
        self.assertEqual(self.budget.day_usage(after)['entries'], 1)
        self.budget.reserve(signal('new', after), after, before-1)
        self.assertEqual(self.budget.day_usage(after)['entries'], 2)

    def test_preflight_blocked_buy_keeps_same_day_charge_without_blocking_next_day(self):
        import json
        before = datetime.fromisoformat('2026-11-29T18:29:59+00:00').timestamp()
        after = before + 1
        self.budget.reserve(signal('blocked-old', before), before, before-1)
        self.budget.transition('blocked-old', 'submitting', before)
        with self.assertRaisesRegex(Refused, 'PREFLIGHT_BLOCK_EVIDENCE_REQUIRED'):
            self.budget.transition('blocked-old', 'blocked', before, None, json.dumps({'phase': 'blocked'}))
        evidence = json.dumps({'phase': 'blocked', 'error': 'UNSUPPORTED_OR_MISMATCHED_ORDER',
                               'signed': False, 'submitted': False})
        self.budget.transition('blocked-old', 'blocked', before, None, evidence)
        self.assertEqual(self.budget.day_usage(before)['entries'], 1)
        self.budget.reserve(signal('fresh-new-day', after), after, before-1)
        self.assertEqual(self.budget.day_usage(after)['entries'], 1)

    def test_old_day_reservation_cannot_submit_on_new_day(self):
        before = datetime.fromisoformat('2026-11-29T18:29:59+00:00').timestamp()
        self.budget.reserve(signal('old', before), before, before-1)
        with self.assertRaisesRegex(Refused, 'RESERVATION_CROSSED_MIDNIGHT'):
            self.budget.transition('old', 'submitting', before+1)

    def test_ready_label_does_not_override_freshness_or_arming(self):
        with self.assertRaisesRegex(Refused, 'STALE_OR_FUTURE_CALL'):
            eligible(signal(1, NOW-301), NOW, NOW-1000)
        with self.assertRaisesRegex(Refused, 'PRE_ARMING_CALL'):
            eligible(signal(1, NOW-30), NOW, NOW-1)
        with self.assertRaisesRegex(Refused, 'STALE_OR_FUTURE_CALL'):
            eligible(signal(1, NOW+1), NOW, NOW-1)

    def test_monitor_expires_old_queue_but_keeps_fresh_call(self):
        import server
        from unittest.mock import patch
        with patch.object(server, 'DB', self.path):
            server.init()
            with server.conn() as c:
                for ident, at in [('old', NOW-301), ('fresh', NOW-20)]:
                    s = signal(ident, at)
                    c.execute('INSERT INTO signals VALUES (?,?,?,?,?,?,?,?,?)',
                              (ident, 'fixture', 'synthetic-mint', s['created_at'],
                               s['created_at'], '', 1000, 'ready', 'fixture draft'))
            server.expire_signals(NOW)
            with server.conn() as c:
                states = dict(c.execute('SELECT id,status FROM signals'))
            self.assertEqual(states, {'old':'expired', 'fresh':'ready'})

    def test_only_the_authorized_price_target(self):
        self.assertFalse(target_reached(1, 1.09999))
        self.assertTrue(target_reached(1, 1.10))
        self.assertFalse(target_reached(1, .10))
        self.assertFalse(target_reached('NaN', 10))

    def test_quote_over_two_usd_or_unknown_fees_is_blocked(self):
        order = {'transaction':'synthetic', 'requestId':'fixture', 'taker':'wallet',
                 'inputMint':'SOL', 'outputMint':'TOKEN','swapMode':'ExactIn',
                 'inAmount':'123','inUsdValue':2.01,'slippageBps':100,
                 'outAmount':'10','otherAmountThreshold':'9',
                 'signatureFeeLamports':5000,'prioritizationFeeLamports':0,'rentFeeLamports':0}
        def validate(o):
            return validate_order(o,'SOL','TOKEN','wallet',123,NOW,NOW,100,None,None)
        with self.assertRaisesRegex(Refused, 'INPUT_OVER_TWO_USD'):
            validate(order)
        with self.assertRaisesRegex(Refused, 'COSTS_NOT_AUTHORIZED'):
            validate({**order,'inUsdValue':2})

    def test_owner_uncapped_choice_still_requires_rent_recovery_evidence(self):
        order = {'transaction':'synthetic','requestId':'fixture','taker':'wallet',
                 'inputMint':'SOL','outputMint':'TOKEN','swapMode':'ExactIn',
                 'inAmount':'123','inUsdValue':2,'slippageBps':200,
                 'outAmount':'10','otherAmountThreshold':'9',
                 'signatureFeeLamports':500000,'prioritizationFeeLamports':500000,
                 'rentFeeLamports':4465320}
        def check(recoverable):
            return validate_order(order,'SOL','TOKEN','wallet',123,NOW,NOW,None,None,None,
                                  costs_authorized=True,recoverable_rent_verified=recoverable)
        with self.assertRaisesRegex(Refused, 'RENT_RECOVERY_NOT_VERIFIED'):
            check(False)
        result = check(True)
        self.assertTrue(result['metadata_validated_only'])
        self.assertFalse(result['signing_allowed'])


if __name__ == '__main__':
    unittest.main()

import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from execution import Refused
from trade_worker import Coordinator, WALLET, publisher_ready


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.now=time.time();self.calls=[];self.reply={'phase':'submitted','signature':'fixture-buy','message_sha256':'fixture-message',
            'order_economics':{'input_usd':2,'output_amount':'1000'}}
        self.coordinator=Coordinator(Path(self.temp.name),adapter=self.adapter)
        self.signal={'id':'fixture','mint':'synthetic-mint','source':'fixture-caller','status':'ready',
            'created_at':datetime.fromtimestamp(self.now-.1,timezone.utc).isoformat(),
            'draft':'fixture caller called this.\nSource: https://pump.fun/profile/fixture\nCall: https://pump.fun/coin/synthetic-mint?highlight_callout=fixture'}
        self.auth={'armed_at':datetime.fromtimestamp(self.now-1,timezone.utc).isoformat()}

    def adapter(self,request):
        self.calls.append(request)
        if isinstance(self.reply,Exception):raise self.reply
        return self.reply

    def balances(self,amount):
        return [{'mint':'synthetic-mint','owner':WALLET,'uiTokenAmount':{'amount':str(amount),'decimals':2}}]

    def confirm_buy(self):
        self.coordinator.entry(self.signal,self.now,self.auth)
        self.reply={'phase':'confirmed','signature':'fixture-buy','message_sha256':'fixture-message','slot':1,'block_time':self.now,
            'pre_token_balances':self.balances(500),'post_token_balances':self.balances(1500),'network_fee_lamports':5000}
        self.coordinator.reconcile(self.now+1)

    def test_refusal_audit_distinguishes_connection_gate_from_negative_call_and_deduplicates(self):
        for _ in range(2):
            result=self.coordinator.consider_entry(self.signal,self.now,self.auth,publisher_ok=False)
            self.assertEqual(result['reason'],'PUBLISHER_UNAVAILABLE')
        self.assertEqual(self.calls,[])
        with self.coordinator.budget.connect() as c:
            rows=c.execute("SELECT detail FROM execution_audit WHERE event='entry_skipped'").fetchall()
            self.assertEqual(len(rows),1)
            self.assertEqual(json.loads(rows[0]['detail'])['reason'],'PUBLISHER_UNAVAILABLE')
        self.assertEqual(self.coordinator.budget.day_usage(self.now)['gross_reserved_cents'],0)
        self.signal['thesis']='Don’t buy'
        result=self.coordinator.consider_entry(self.signal,self.now,self.auth,publisher_ok=True)
        self.assertEqual(result['reason'],'NEGATIVE_SOURCE_CALL');self.assertEqual(self.calls,[])

    def test_submission_does_not_invent_a_fill_or_publication(self):
        self.coordinator.entry(self.signal,self.now,self.auth)
        with self.coordinator.budget.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM live_positions').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM pump_publication_tasks').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT state FROM execution_reservations').fetchone()[0],'uncertain')

    def test_confirmed_entry_tracks_only_new_tokens_and_queues_source_draft(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:
            position=c.execute('SELECT * FROM live_positions').fetchone()
            publication=c.execute('SELECT * FROM pump_publication_tasks').fetchone()
        self.assertEqual(position['raw_amount'],'1000')
        self.assertEqual(position['state'],'open')
        self.assertEqual(publication['draft'],self.signal['draft'])
        self.assertEqual(publication['state'],'awaiting_publisher')

    def test_target_sells_tracked_amount_and_preserves_existing_holdings(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:position=dict(c.execute('SELECT * FROM live_positions').fetchone())
        count=len(self.calls)
        self.assertEqual(self.coordinator.exit_at_target(position,.10,self.now+2)['phase'],'holding')
        self.assertEqual(len(self.calls),count)
        self.reply={'phase':'submitted','signature':'fixture-sell','message_sha256':'fixture-sell-message','order_economics':{}}
        self.coordinator.exit_at_target(position,.22,self.now+3)
        self.assertEqual(self.calls[-1]['action'],'execute-sell')
        self.assertEqual(self.calls[-1]['amount'],'1000')
        self.reply={'phase':'confirmed','signature':'fixture-sell','message_sha256':'fixture-sell-message','slot':2,
            'pre_token_balances':self.balances(1500),'post_token_balances':self.balances(500)}
        self.coordinator.reconcile(self.now+4)
        with self.coordinator.budget.connect() as c:
            self.assertEqual(c.execute('SELECT state FROM live_positions').fetchone()[0],'closed')
        self.assertEqual(self.coordinator.budget.day_usage(self.now)['gross_reserved_cents'],200)

    def test_sell_preflight_reopens_with_backoff_and_keeps_target(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:position=dict(c.execute('SELECT * FROM live_positions').fetchone())
        self.reply={'phase':'blocked','error':'SIMULATION_FAILED','signed':False,'submitted':False}
        with patch('trade_worker.JOURNAL',Path(self.temp.name)/'journal'):
            self.coordinator.exit_at_target(position,.22,self.now+3)
            first=self.calls[-1]['job_id']
            with self.coordinator.budget.connect() as c:
                self.assertEqual(c.execute('SELECT state FROM live_positions').fetchone()[0],'open')
                self.assertEqual(c.execute("SELECT state FROM execution_jobs WHERE side='sell'").fetchone()[0],'blocked')
            self.assertEqual(self.coordinator.exit_at_target(position,.22,self.now+4)['phase'],'sell_retry_backoff')
            self.assertEqual(self.coordinator.exit_at_target(position,.19,self.now+100)['phase'],'holding')
            self.coordinator.exit_at_target(position,.22,self.now+100)
            self.assertNotEqual(self.calls[-1]['job_id'],first)
        self.assertEqual(self.coordinator.budget.day_usage(self.now)['gross_reserved_cents'],200)

    def test_signed_sell_never_reopens(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:position=dict(c.execute('SELECT * FROM live_positions').fetchone())
        journal=Path(self.temp.name)/'journal';journal.mkdir()
        self.reply={'phase':'blocked','error':'SIMULATION_FAILED','signed':False,'submitted':False}
        with patch('trade_worker.JOURNAL',journal):
            import hashlib
            job='sell-'+hashlib.sha256(position['signal_id'].encode()).hexdigest()[:48]
            (journal/(job+'.signed')).write_text('fixture')
            self.coordinator.exit_at_target(position,.22,self.now+3)
            self.coordinator.recover_pre_signing_sells(self.now+100)
            with self.coordinator.budget.connect() as c:
                self.assertEqual(c.execute('SELECT state FROM live_positions').fetchone()[0],'selling')
                self.assertEqual(c.execute("SELECT state FROM execution_jobs WHERE side='sell'").fetchone()[0],'uncertain')

    def test_legacy_sell_block_recovers_once_but_interruption_stays_locked(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:position=dict(c.execute('SELECT * FROM live_positions').fetchone())
        self.reply={'phase':'uncertain','error':'BRIDGE_INTERRUPTED'}
        self.coordinator.exit_at_target(position,.22,self.now+3)
        with patch('trade_worker.JOURNAL',Path(self.temp.name)/'journal'):
            self.coordinator.recover_pre_signing_sells(self.now+5)
            with self.coordinator.budget.connect() as c:
                self.assertEqual(c.execute('SELECT state FROM live_positions').fetchone()[0],'selling')
                c.execute("UPDATE execution_jobs SET evidence=? WHERE side='sell'",(json.dumps({'phase':'blocked','error':'PREFLIGHT_OR_TRANSPORT_FAILED'}),))
            self.coordinator.recover_pre_signing_sells(self.now+6)
            self.coordinator.recover_pre_signing_sells(self.now+7)
            with self.coordinator.budget.connect() as c:
                self.assertEqual(c.execute('SELECT state FROM live_positions').fetchone()[0],'open')
                self.assertEqual(c.execute("SELECT count(*) FROM execution_audit WHERE event='sell_preflight_recovered'").fetchone()[0],1)

    def test_interrupted_entry_does_not_retry_or_release_budget(self):
        self.reply=TimeoutError()
        result=self.coordinator.entry(self.signal,self.now,self.auth)
        self.assertEqual(result['phase'],'uncertain')
        with self.assertRaisesRegex(Refused,'DUPLICATE_CALL'):
            self.coordinator.entry(self.signal,self.now,self.auth)
        self.assertEqual(len(self.calls),1)

    def test_preflight_blocked_entry_marks_blocked_and_does_not_deadlock_next_ist_day(self):
        before=datetime.fromisoformat('2026-11-30T17:19:02+00:00').timestamp()
        after=datetime.fromisoformat('2026-11-30T19:06:34+00:00').timestamp()
        auth={'armed_at':'2026-11-30T15:31:16+00:00'}
        s1={**self.signal,'id':'blocked-1','created_at':'2026-11-30T17:17:29+00:00',
            'draft':self.signal['draft'].replace('fixture','blocked-1')}
        self.reply={'phase':'blocked','error':'UNSUPPORTED_OR_MISMATCHED_ORDER','signed':False,'submitted':False}
        self.coordinator.entry(s1,before,auth)
        with self.coordinator.budget.connect() as c:
            self.assertEqual(c.execute("SELECT state FROM execution_reservations WHERE signal_id='blocked-1'").fetchone()[0],'blocked')
            self.assertEqual(c.execute("SELECT state FROM execution_jobs WHERE signal_id='blocked-1'").fetchone()[0],'blocked')
        s2={**self.signal,'id':'next-day-1','created_at':'2026-11-30T19:04:42+00:00',
            'draft':self.signal['draft'].replace('fixture','next-day-1')}
        self.reply={'phase':'submitted','signature':'sig-next-day','message_sha256':'hash-next-day','order_economics':{'input_usd':2,'output_amount':'1000'}}
        self.coordinator.entry(s2,after,auth)
        self.assertEqual(self.coordinator.budget.day_usage(before)['entries'],1)
        self.assertEqual(self.coordinator.budget.day_usage(after)['entries'],1)

    def test_reconciliation_recovers_after_confirmation_before_job_update(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:
            c.execute("UPDATE execution_jobs SET state='submitted'")
        self.coordinator.reconcile(self.now+2)
        with self.coordinator.budget.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM live_positions').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM pump_publication_tasks').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT state FROM execution_jobs').fetchone()[0],'confirmed')

    def test_publisher_heartbeat_rejects_stopped_stale_wrong_account_and_other_checkout(self):
        path=Path(self.temp.name)/'publisher.json'
        good={'version':1,'ready':True,'mode':'publisher_running','checked_at':self.now,
              'account':'Sinclair6969','wallet':WALLET,'root':self.temp.name}
        path.write_text(json.dumps(good))
        self.assertTrue(publisher_ready(self.temp.name,self.now,path))
        for changes in [{'ready':False},{'checked_at':self.now-31},{'checked_at':self.now+1},
                        {'account':'another-user'},{'wallet':'another-wallet'},{'root':'/another-checkout'},
                        {'mode':'check'}]:
            path.write_text(json.dumps({**good,**changes}))
            self.assertFalse(publisher_ready(self.temp.name,self.now,path),changes)

    def test_missing_public_shoutout_is_rejected_before_buy_or_budget_reservation(self):
        self.signal['draft']='unattributed hype'
        with self.assertRaisesRegex(Refused,'ATTRIBUTED_PUBLICATION_DRAFT_REQUIRED'):
            self.coordinator.entry(self.signal,self.now,self.auth)
        self.assertEqual(len(self.calls),0)
        self.assertEqual(self.coordinator.budget.day_usage(self.now)['gross_reserved_cents'],0)

    def test_publication_reports_are_durable_and_not_duplicated(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:
            c.execute("UPDATE pump_publication_tasks SET state='uncertain'")
        self.coordinator.publication_reports();self.coordinator.publication_reports()
        with self.coordinator.budget.connect() as c:
            self.assertEqual(c.execute("SELECT count(*) FROM notifications WHERE event_key LIKE 'publication:%'").fetchone()[0],1)

    def test_verified_publication_reaches_dashboard_and_starts_paper_once(self):
        import server
        from unittest.mock import patch
        root=Path(self.temp.name)
        (root/'config.json').write_text(json.dumps(server.CONFIG))
        with patch.object(server,'DB',root/'data/ledger.sqlite3'):
            server.init()
            with server.conn() as c:
                c.execute('INSERT INTO signals VALUES (?,?,?,?,?,?,?,?,?)',
                          ('fixture','fixture-caller','synthetic-mint',self.signal['created_at'],self.signal['created_at'],'',100,'ready',self.signal['draft']))
        self.confirm_buy()
        url='https://pump.fun/coin/synthetic-mint?highlight_callout=22222222-2222-4222-8222-222222222222'
        with self.coordinator.budget.connect() as c:
            c.execute("UPDATE pump_publication_tasks SET state='published',published_url=?",(url,))
        self.coordinator.publication_reports();self.coordinator.publication_reports()
        import sqlite3
        with sqlite3.connect(root/'data/ledger.sqlite3') as c:
            self.assertEqual(c.execute('SELECT url FROM publications').fetchone()[0],url)
            self.assertEqual(c.execute('SELECT count(*) FROM paper').fetchone()[0],1)


if __name__=='__main__':unittest.main()

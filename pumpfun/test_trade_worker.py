import json
from pathlib import Path
import tempfile
import time
import unittest
from datetime import datetime, timezone
from execution import Refused
from trade_worker import Coordinator, WALLET


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.now=time.time();self.calls=[];self.reply={'phase':'submitted','signature':'fixture-buy','message_sha256':'fixture-message',
            'order_economics':{'input_usd':2,'output_amount':'1000'}}
        self.coordinator=Coordinator(Path(self.temp.name),adapter=self.adapter)
        self.signal={'id':'fixture','mint':'synthetic-mint','source':'fixture-caller','status':'ready',
            'created_at':datetime.fromtimestamp(self.now-.1,timezone.utc).isoformat(),'draft':'fixture caller called this; source link'}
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

    def test_interrupted_entry_does_not_retry_or_release_budget(self):
        self.reply=TimeoutError()
        result=self.coordinator.entry(self.signal,self.now,self.auth)
        self.assertEqual(result['phase'],'uncertain')
        with self.assertRaisesRegex(Refused,'DUPLICATE_CALL'):
            self.coordinator.entry(self.signal,self.now,self.auth)
        self.assertEqual(len(self.calls),1)

    def test_reconciliation_recovers_after_confirmation_before_job_update(self):
        self.confirm_buy()
        with self.coordinator.budget.connect() as c:
            c.execute("UPDATE execution_jobs SET state='submitted'")
        self.coordinator.reconcile(self.now+2)
        with self.coordinator.budget.connect() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM live_positions').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM pump_publication_tasks').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT state FROM execution_jobs').fetchone()[0],'confirmed')


if __name__=='__main__':unittest.main()

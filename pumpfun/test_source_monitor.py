import io,json,socket,tempfile,unittest,urllib.error
from pathlib import Path
from unittest.mock import patch
import server as s

def streamed_profile():
 text='fixture long thesis\nmultibyte 🐼'
 row={'coinMint':'fixtureMint','chainId':1399811149,'callout':{'calloutId':'fixture-call','calloutTimestamp':'2026-11-29T00:00:00Z','thesis':'first\u2028second'}}
 wire='a:T'+format(len(text.encode()),'x')+','+text+'b:'+json.dumps({'positions':[row]},ensure_ascii=False)+'\n'
 return '<script>self.__next_f.push('+json.dumps([1,wire])+')</script>'

class SourceMonitor(unittest.TestCase):
 def test_byte_counted_text_and_unicode_do_not_hide_following_callout(self):
  rows=s.extract(streamed_profile());self.assertEqual(len(rows),1)
  self.assertEqual(rows[0]['calloutId'],'fixture-call');self.assertEqual(rows[0]['thesis'],'first\u2028second')
 def test_incomplete_text_record_does_not_fabricate_json(self):
  self.assertEqual(list(s.flight_json_values('a:Tffff,short')),[])
 def test_transient_timeout_is_retried_once(self):
  calls=[]
  def opener(req,timeout):
   calls.append(timeout)
   if len(calls)==1:raise TimeoutError()
   return io.BytesIO(b'profile')
  self.assertEqual(s.fetch_profile('https://pump.fun/profile/fixture',opener,lambda:0,lambda _:None),'profile');self.assertEqual(len(calls),2)
 def test_socket_timeout_during_read_is_retried(self):
  calls=[]
  class FlakyResponse:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read1(self,size):raise socket.timeout('timed out')
  def opener(req,timeout):
   calls.append(timeout)
   if len(calls)<3:return FlakyResponse()
   return io.BytesIO(b'profile-ok')
  self.assertEqual(s.fetch_profile('https://pump.fun/profile/fixture',opener,lambda:0,lambda _:None),'profile-ok')
  self.assertEqual(len(calls),3)
 def test_access_rejection_and_rate_limit_are_not_retried(self):
  for code in [403,429]:
   with self.subTest(code=code):
    calls=[]
    def opener(req,timeout):
     calls.append(1);raise urllib.error.HTTPError(req.full_url,code,'fixture',{},None)
    with self.assertRaises(urllib.error.HTTPError):s.fetch_profile('https://pump.fun/profile/fixture',opener,lambda:0,lambda _:None)
    self.assertEqual(len(calls),1)
 def test_read_deadline_stops_a_response_that_keeps_dripping_data(self):
  now=[0];reads=[]
  class Response:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read1(self,size):reads.append(1);now[0]+=7;return b'chunk'
  with self.assertRaises(TimeoutError):s.fetch_profile('https://pump.fun/profile/fixture',lambda *a,**kw:Response(),lambda:now[0],lambda _:None)
  self.assertEqual(len(reads),3)
 def test_empty_profile_html_is_retried_once_before_failing(self):
  old_db,old_config=s.DB,s.CONFIG
  try:
   with tempfile.TemporaryDirectory() as folder:
    s.DB=Path(folder)/'ledger.sqlite3';s.CONFIG={**s.CONFIG,'watchlist':[{'name':'fixture','profile':'https://pump.fun/profile/fixture'}]};s.init()
    with patch.object(s,'fetch_profile',side_effect=['<html>shell</html>',streamed_profile()]) as fp,patch.object(s.time,'sleep'):
     s.source_cycle()
    self.assertEqual(fp.call_count,2)
    with s.conn() as c:
     self.assertEqual(c.execute('select seen from sources').fetchone()[0],1)
     self.assertEqual(c.execute('select count(*) from notifications').fetchone()[0],0)
  finally:s.DB,s.CONFIG=old_db,old_config
 def test_single_poll_failure_does_not_alert_but_two_consecutive_failures_alert_and_recover(self):
  old_db,old_config=s.DB,s.CONFIG
  try:
   with tempfile.TemporaryDirectory() as folder:
    s.DB=Path(folder)/'ledger.sqlite3';s.CONFIG={**s.CONFIG,'watchlist':[{'name':'fixture','profile':'https://pump.fun/profile/fixture'}]};s.init()
    with patch.object(s,'fetch_profile',return_value=streamed_profile()),patch.object(s.time,'sleep'):s.source_cycle()
    with patch.object(s,'fetch_profile',side_effect=socket.timeout('timed out')),patch.object(s.time,'sleep'):s.source_cycle()
    with patch.object(s,'fetch_profile',return_value=streamed_profile()),patch.object(s.time,'sleep'):s.source_cycle()
    with s.conn() as c:
     self.assertEqual(c.execute("select count(*) from notifications where title like 'Source monitoring%'").fetchone()[0],0)
    with patch.object(s,'fetch_profile',side_effect=socket.timeout('timed out')),patch.object(s.time,'sleep'):
     s.source_cycle();s.source_cycle()
    with patch.object(s,'fetch_profile',return_value=streamed_profile()),patch.object(s.time,'sleep'):s.source_cycle()
    with s.conn() as c:
     self.assertEqual(c.execute("select count(*) from notifications where title='Source monitoring issue'").fetchone()[0],1)
     self.assertEqual(c.execute("select count(*) from notifications where title='Source monitoring recovered'").fetchone()[0],1)
  finally:s.DB,s.CONFIG=old_db,old_config
 def test_source_recovery_is_reported_and_empty_parse_is_not_success(self):
  old_db,old_config=s.DB,s.CONFIG
  try:
   with tempfile.TemporaryDirectory() as folder:
    s.DB=Path(folder)/'ledger.sqlite3';s.CONFIG={**s.CONFIG,'watchlist':[{'name':'fixture','profile':'https://pump.fun/profile/fixture'}]};s.init()
    with s.conn() as c:c.execute('INSERT INTO sources VALUES (?,?,?,?)',('fixture',s.utc(),'TimeoutError',0))
    with patch.object(s,'fetch_profile',return_value=streamed_profile()),patch.object(s.time,'sleep'):s.source_cycle()
    with s.conn() as c:
     self.assertEqual(c.execute('select seen from sources').fetchone()[0],1)
     self.assertEqual(c.execute("select count(*) from notifications where title='Source monitoring recovered'").fetchone()[0],1)
    with patch.object(s,'fetch_profile',return_value='<html>no profile data</html>'),patch.object(s.time,'sleep'):s.source_cycle()
    with s.conn() as c:self.assertIn('coverage unavailable',c.execute('select status from sources').fetchone()[0])
  finally:s.DB,s.CONFIG=old_db,old_config
 def test_shallow_ssr_profile_falls_back_to_public_portfolio_api(self):
  old_db,old_config=s.DB,s.CONFIG
  try:
   with tempfile.TemporaryDirectory() as folder:
    s.DB=Path(folder)/'ledger.sqlite3'
    s.CONFIG={**s.CONFIG,'watchlist':[{'name':'fixture','wallet':'fixtureWallet','profile':'https://pump.fun/profile/fixtureWallet'}]}
    s.init()
    api_payload=json.dumps({'positions':[{'coinMint':'fixtureMint','chainId':1399811149,'callout':{'calloutId':'api-call','calloutTimestamp':'2026-11-29T00:00:00Z','thesis':'api thesis'}}]})
    def fake_fetch(url):
     if 'user-portfolio/fixtureWallet/public' in url:return api_payload
     return '<html>ProfileShallowRoute</html>'
    with patch.object(s,'fetch_profile',side_effect=fake_fetch),patch.object(s.time,'sleep'):
     s.source_cycle()
    with s.conn() as c:
     self.assertEqual(c.execute('select seen from sources').fetchone()[0],1)
     self.assertEqual(c.execute('select status from sources').fetchone()[0],'ok (partial profile coverage)')
  finally:s.DB,s.CONFIG=old_db,old_config
 def test_signal_movements_record_ticks_peaks_drawdown_and_caller_close(self):
  old_db,old_config=s.DB,s.CONFIG
  try:
   with tempfile.TemporaryDirectory() as folder:
    s.DB=Path(folder)/'ledger.sqlite3'
    s.CONFIG={**s.CONFIG,'watchlist':[{'name':'fixture','wallet':'fixtureWallet','profile':'https://pump.fun/profile/fixtureWallet'}]}
    s.init()
    now_iso=s.utc()
    open_payload=json.dumps({'positions':[{'coinMint':'fixtureMint','chainId':1399811149,'isExited':False,'amountHeld':1000,'pnlUsd':50.0,'pnlPercentage':10.0,'callout':{'calloutId':'move-call','calloutTimestamp':now_iso,'thesis':'clean meme','calledOutAtMcap':25000}}]})
    with patch.object(s,'fetch_profile',return_value=open_payload),patch.object(s.time,'sleep'):
     s.source_cycle()
    with patch.object(s,'quote',side_effect=[(0.0010,20000),(0.0014,22000),(0.0008,18000)]):
     s.price_cycle();s.price_cycle();s.price_cycle()
    closed_payload=json.dumps({'positions':[{'coinMint':'fixtureMint','chainId':1399811149,'isExited':True,'updatedAt':'2026-12-01T22:00:00Z','amountHeld':0,'pnlUsd':120.0,'pnlPercentage':24.0,'callout':{'calloutId':'move-call','calloutTimestamp':now_iso,'thesis':'clean meme','calledOutAtMcap':25000}}]})
    with patch.object(s,'fetch_profile',return_value=closed_payload),patch.object(s.time,'sleep'):
     s.source_cycle()
    with s.conn() as c:
     m=dict(c.execute("SELECT * FROM signal_movements WHERE signal_id='move-call'").fetchone())
     ticks=c.execute("SELECT count(*) FROM signal_ticks WHERE signal_id='move-call'").fetchone()[0]
    self.assertEqual(ticks,3)
    self.assertAlmostEqual(m['entry_price'],0.0010)
    self.assertAlmostEqual(m['peak_price'],0.0014)
    self.assertAlmostEqual(m['peak_pct'],40.0)
    self.assertAlmostEqual(m['low_price'],0.0008)
    self.assertAlmostEqual(m['low_pct'],-20.0)
    self.assertEqual(m['caller_exited'],1)
    self.assertEqual(m['caller_exit_at'],'2026-12-01T22:00:00Z')
    self.assertAlmostEqual(m['caller_exit_price'],0.0008)
    self.assertAlmostEqual(m['caller_pnl_pct'],24.0)
  finally:s.DB,s.CONFIG=old_db,old_config

if __name__=='__main__':unittest.main()

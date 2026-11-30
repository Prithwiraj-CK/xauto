import io,json,tempfile,unittest,urllib.error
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
  self.assertEqual(s.fetch_profile('https://pump.fun/profile/fixture',opener,lambda:0),'profile');self.assertEqual(len(calls),2)
 def test_access_rejection_and_rate_limit_are_not_retried(self):
  for code in [403,429]:
   with self.subTest(code=code):
    calls=[]
    def opener(req,timeout):
     calls.append(1);raise urllib.error.HTTPError(req.full_url,code,'fixture',{},None)
    with self.assertRaises(urllib.error.HTTPError):s.fetch_profile('https://pump.fun/profile/fixture',opener,lambda:0)
    self.assertEqual(len(calls),1)
 def test_read_deadline_stops_a_response_that_keeps_dripping_data(self):
  now=[0];reads=[]
  class Response:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read1(self,size):reads.append(1);now[0]+=7;return b'chunk'
  with self.assertRaises(TimeoutError):s.fetch_profile('https://pump.fun/profile/fixture',lambda *a,**kw:Response(),lambda:now[0])
  self.assertEqual(len(reads),2)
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

if __name__=='__main__':unittest.main()

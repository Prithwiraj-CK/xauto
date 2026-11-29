import importlib.util,json,tempfile,unittest
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).parent))
import server as s
class Paper(unittest.TestCase):
 def setUp(self):
  self.original_config=s.CONFIG;s.CONFIG={**s.CONFIG,'x_scroll_enabled':True}
  self.t=tempfile.TemporaryDirectory();s.DB=Path(self.t.name)/'test.sqlite';s.init()
 def tearDown(self):
  self.t.cleanup();s.CONFIG=self.original_config
 def row(self,c):return dict(c.execute('SELECT * FROM paper').fetchone())
 def test_costs_delay_and_adverse_gap(self):
  with s.conn() as c:
   c.execute('INSERT INTO paper(signal_id,published_at,status,rules) VALUES (?,?,?,?)',('fixture',100,'waiting',json.dumps({**s.CONFIG,'paper_size_usd':100,'take_profit_multiple':2})))
   s.paper_tick(c,self.row(c),1,129);self.assertEqual(self.row(c)['status'],'waiting')
   s.paper_tick(c,self.row(c),1,130);p=self.row(c);self.assertAlmostEqual(p['qty']*p['entry']*1.01,100)
   s.paper_tick(c,p,.4,190);p=self.row(c);self.assertEqual(p['status'],'closed');self.assertAlmostEqual(p['exit'],.4*.99*.99)
   self.assertLess(p['qty']*p['exit']-p['cost'],-60)
 def test_stale_fill_is_unfilled(self):
  with s.conn() as c:
   c.execute('INSERT INTO paper(signal_id,published_at,status,rules) VALUES (?,?,?,?)',('fixture',100,'waiting',json.dumps({**s.CONFIG,'paper_size_usd':100,'take_profit_multiple':2})))
   s.paper_tick(c,self.row(c),1,431);self.assertEqual(self.row(c)['status'],'unfilled')
 def test_extract_actual_saved_profile(self):
  html=(Path(__file__).parent/'fixtures/public_profile.html').read_text()
  rows=s.extract(html);self.assertGreater(len(rows),5);self.assertEqual(len(rows),len({r['calloutId'] for r in rows}));self.assertTrue(all(r['mint'] for r in rows))
 def test_scroll_cutoff(self):
  import scroll_worker as sw
  now=float(int(time.time()))  # Exact cutoff fixture; UTC serialization rounds fractional microseconds.
  with s.conn() as c:
   for i,age in enumerate([10,17999,18000,19000,-60]):
    c.execute('INSERT INTO publications(signal_id,platform,url,published_at) VALUES (?,?,?,?)',(str(i),'x','https://x.com/SinClair_0000/status/'+str(i),s.utc(now-age)))
  self.assertEqual(len(sw.active_campaigns(now)),2)
 def test_manual_scroll_campaign_exact_cutoff_and_no_extension(self):
  import scroll_worker as sw
  url='https://x.com/SinClair_0000/status/123'
  first=sw.add_campaign(url+'?s=20',4,100)
  again=sw.add_campaign(url,4,200)
  self.assertEqual(first,again)
  self.assertEqual(len(sw.active_campaigns(100)),1)
  self.assertEqual(len(sw.active_campaigns(14499)),1)
  self.assertEqual(len(sw.active_campaigns(14500)),0)
  self.assertEqual(sw.active_campaigns(99),[])
  with s.conn() as c:
   self.assertEqual(c.execute('SELECT count(*) FROM publications').fetchone()[0],0)
   self.assertEqual(c.execute('SELECT count(*) FROM paper').fetchone()[0],0)
 def test_manual_scroll_overrides_default_without_resurrection(self):
  import scroll_worker as sw
  url='https://x.com/SinClair_0000/status/123'
  with s.conn() as c:
   c.execute('INSERT INTO publications(signal_id,platform,url,published_at) VALUES (?,?,?,?)',('fixture','x',url,s.utc(100)))
  sw.add_campaign(url,1,100)
  self.assertEqual(len(sw.active_campaigns(200)),1)
  self.assertEqual(sw.active_campaigns(3700),[])
 def test_blocked_proxy_does_not_attempt_engagement(self):
  import asyncio
  import scroll_worker as sw
  from unittest.mock import patch
  sw.add_campaign('https://x.com/SinClair_0000/status/123',4)
  with tempfile.TemporaryDirectory() as folder:
   with patch.object(sw,'DATA',Path(folder)),patch.object(sw,'proxy_ready',return_value=False),patch.object(sw.run_daily,'load_env'),patch.object(sw.orbit,'TelegramClient') as client:
    asyncio.run(sw.cycle())
    client.assert_not_called()
    self.assertEqual(json.loads((Path(folder)/'campaign.json').read_text())['status'],'blocked_proxy')
 def test_pump_only_rejects_new_x_records_and_scroll(self):
  import scroll_worker as sw
  with s.conn() as c:
   c.execute('INSERT INTO publications(signal_id,platform,url,published_at) VALUES (?,?,?,?)',('old','x','https://x.com/SinClair_0000/status/123',s.utc()))
  s.CONFIG={**s.CONFIG,'x_publishing_enabled':False,'x_scroll_enabled':False}
  with self.assertRaises(ValueError):s.register_publication('fixture','x','https://x.com/SinClair_0000/status/123')
  with self.assertRaises(ValueError):sw.add_campaign('https://x.com/SinClair_0000/status/123',4)
  self.assertEqual(sw.active_campaigns(time.time()),[])
  self.assertEqual(s.snapshot()['scroll_active'],0)
  with s.conn() as c:self.assertEqual(c.execute('SELECT count(*) FROM publications').fetchone()[0],1)
 def test_bankroll_capacity(self):
  with s.conn() as c:
   for i in range(11):
    c.execute('INSERT INTO paper(signal_id,published_at,status,rules) VALUES (?,?,?,?)',(str(i),100,'waiting',json.dumps({**s.CONFIG,'paper_size_usd':100,'take_profit_multiple':2})))
   for row in list(c.execute('SELECT * FROM paper')):s.paper_tick(c,dict(row),1,130)
   self.assertEqual(c.execute("SELECT count(*) FROM paper WHERE status='open'").fetchone()[0],10)
 def test_requested_two_dollar_ten_percent_target(self):
  with s.conn() as c:
   c.execute('INSERT INTO paper(signal_id,published_at,status,rules) VALUES (?,?,?,?)',('fixture',100,'waiting',json.dumps(s.CONFIG)))
   s.paper_tick(c,self.row(c),1,130);p=self.row(c);self.assertEqual(p['cost'],2)
   s.paper_tick(c,p,p['entry']*1.101,160);p=self.row(c);self.assertEqual(p['status'],'closed');self.assertEqual(p['reason'],'Observed take profit')
if __name__=='__main__':unittest.main()

import importlib.util,json,tempfile,unittest
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).parent))
import server as s
class Paper(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();s.DB=Path(self.t.name)/'test.sqlite';s.init()
 def tearDown(self):self.t.cleanup()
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
  now=time.time()
  with s.conn() as c:
   for i,age in enumerate([10,17999,18000,19000,-60]):
    c.execute('INSERT INTO publications(signal_id,platform,url,published_at) VALUES (?,?,?,?)',(str(i),'x','https://x.com/SinClair_0000/status/'+str(i),s.utc(now-age)))
  self.assertEqual(len(sw.active_campaigns(now)),2)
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

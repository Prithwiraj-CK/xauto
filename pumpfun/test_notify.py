import io,json,tempfile,unittest
from pathlib import Path
import server as s,notify
class Notify(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();s.DB=Path(self.t.name)/'test.db';s.init()
 def tearDown(self):self.t.cleanup()
 def test_deduplicated_confirmed_send_without_mentions(self):
  with s.conn() as c:
   notify.enqueue(c,'one','Test','@everyone');notify.enqueue(c,'one','Test','@everyone')
  sent=[]
  def opener(req,timeout):
   payload=json.loads(req.data);sent.append(payload);return io.BytesIO(b'{"id":"fixture-message"}')
  notify.flush(s.conn,opener=opener,url='https://discord.com/api/webhooks/1/test')
  notify.flush(s.conn,opener=opener,url='https://discord.com/api/webhooks/1/test')
  self.assertEqual(len(sent),1);self.assertEqual(sent[0]['allowed_mentions'],{'parse':[]})
  with s.conn() as c:self.assertEqual(c.execute('SELECT state FROM notifications').fetchone()[0],'sent')
 def test_uncertain_not_retried(self):
  with s.conn() as c:notify.enqueue(c,'two','Test','Message')
  def fail(req,timeout):raise TimeoutError('synthetic')
  notify.flush(s.conn,opener=fail,url='https://discord.com/api/webhooks/1/test')
  with s.conn() as c:self.assertEqual(c.execute('SELECT state FROM notifications').fetchone()[0],'uncertain')
if __name__=='__main__':unittest.main()

import json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from publication_recovery import recover

class Recovery(unittest.TestCase):
 def test_exact_own_record_recovers_once_but_mismatches_do_not(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'data').mkdir()
   with sqlite3.connect(root/'data/execution.sqlite3') as c:
    c.executescript('CREATE TABLE pump_publication_tasks(signal_id TEXT,mint TEXT,draft TEXT,state TEXT,created_at REAL,published_url TEXT);CREATE TABLE pump_publisher_attempts(signal_id TEXT,state TEXT,url TEXT,updated_at REAL);')
    c.execute('INSERT INTO pump_publication_tasks VALUES (?,?,?,?,?,?)',('source','mint','exact draft','uncertain',1,None))
    c.execute('INSERT INTO pump_publisher_attempts VALUES (?,?,?,?)',('source','uncertain',None,1))
   row={'calloutId':'a332da20-908c-4979-b24d-375384c3a5d4','mint':'mint','thesis':'exact draft'}
   with patch('publication_recovery.record_verified') as record:
    self.assertEqual(recover(root,[{**row,'mint':'other'}]),[])
    self.assertEqual(recover(root,[{**row,'thesis':'different'}]),[])
    self.assertEqual(recover(root,[row,{**row,'calloutId':'22222222-2222-4222-8222-222222222222'}]),[])
    result=recover(root,[row],10);self.assertEqual(len(result),1)
    self.assertIn(row['calloutId'],result[0]['published_url']);record.assert_called_once()
    self.assertEqual(recover(root,[row],11),[])
 def test_clean_multiline_anonymous_draft_recovers_across_whitespace_normalization(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);(root/'data').mkdir()
   draft='Example Gaming poll hit 40k votes.\n\nsitting around $44k mc with active X flow.'
   with sqlite3.connect(root/'data/execution.sqlite3') as c:
    c.executescript('CREATE TABLE pump_publication_tasks(signal_id TEXT,mint TEXT,draft TEXT,state TEXT,created_at REAL,published_url TEXT);CREATE TABLE pump_publisher_attempts(signal_id TEXT,state TEXT,url TEXT,updated_at REAL);')
    c.execute('INSERT INTO pump_publication_tasks VALUES (?,?,?,?,?,?)',('source','mint',draft,'uncertain',1,None))
    c.execute('INSERT INTO pump_publisher_attempts VALUES (?,?,?,?)',('source','uncertain',None,1))
   row={'calloutId':'b442da20-908c-4979-b24d-375384c3a5d4','mint':'mint','thesis':'Example Gaming poll hit 40k votes. sitting around $44k mc with active X flow.'}
   with patch('publication_recovery.record_verified') as record:
    result=recover(root,[row],10)
    self.assertEqual(len(result),1)
    self.assertTrue(result[0]['published_url'].endswith(row['calloutId']))
    record.assert_called_once()

import unittest
from callout_copy import source_draft

class CalloutCopy(unittest.TestCase):
 def test_keeps_source_reason_and_evidence_without_claiming_our_entry(self):
  source={'name':'Caller','profile':'https://pump.fun/profile/caller'}
  row={'mint':'mint','calloutId':'id','thesis':'Claim\nhttps://example.com/original','calledOutAtMcap':55124,'mediaUrl':'https://socialimages.pump.fun/chart'}
  text=source_draft(source,row)
  self.assertIn('“Claim\nhttps://example.com/original”',text)
  self.assertIn('not our entry',text)
  self.assertIn('Source attachment (not independently verified)',text)
  self.assertIn('Call: https://pump.fun/coin/mint?highlight_callout=id',text)
  self.assertNotIn('Our buy',text)
 def test_missing_material_and_oversized_thesis_do_not_invent_proof(self):
  source={'name':'Caller','profile':'https://pump.fun/profile/caller'}
  row={'mint':'mint','calloutId':'id','mediaUrl':'https://evil.example/chart','calledOutAtMcap':float('nan')}
  text=source_draft(source,row)
  self.assertIn('no written thesis',text);self.assertNotIn('evil.example',text);self.assertNotIn('market cap',text)
  row['thesis']='reason '*1000
  text=source_draft(source,row)
  self.assertLess(len(text),2000);self.assertIn('continued in source',text)

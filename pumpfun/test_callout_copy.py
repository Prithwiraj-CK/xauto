import unittest
from callout_copy import source_draft, public_draft

class CalloutCopy(unittest.TestCase):
 def test_public_copy_has_coin_angle_but_no_caller_or_entry_claim(self):
  source={'name':'slingoor','profile':'https://pump.fun/profile/caller'}
  row={'mint':'mint','calloutId':'id','coin':{'symbol':'BATHTUB'},'thesis':'paired to that goddamn duck','calledOutAtMcap':17039}
  audit=source_draft(source,row);text=public_draft(audit)
  self.assertIn('$BATHTUB — watching the duck-pairing angle.',text)
  self.assertIn('CA: mint',text)
  for private in ['slingoor','Following','Source:','highlight_callout=','17,039']:
   self.assertNotIn(private,text)
  self.assertIn('Source: https://pump.fun/profile/caller',audit)
  self.assertIn('Call: https://pump.fun/coin/mint?highlight_callout=id',audit)
 def test_missing_evidence_does_not_become_a_fake_catalyst(self):
  source={'name':'Caller','profile':'https://pump.fun/profile/caller'}
  row={'mint':'mint','calloutId':'id','thesis':'WOW ISNT THIS INSANE','mediaUrl':'https://evil.example/chart'}
  text=public_draft(source_draft(source,row))
  self.assertEqual(text,'This coin — on watch.\n\nChart: https://pump.fun/coin/mint\nCA: mint')
  row['thesis']='Caller told everyone to buy this coin'
  self.assertNotIn('Caller',public_draft(source_draft(source,row)))
  for leak in ["i read @[umbrajohn](edcd374a-05a4-490e-8ce2-bbcb19c8ba6e)'s post and said fuck it",
               "these guys been raiding me hard so showing some love. S/o @[Banf](fa65d36f-ab1e-43b3-b9ad-440d1e26d3f6)",
               "i ran pinkcoin to 6 million back during breast cancer awareness month"]:
   row['thesis']=leak
   self.assertNotIn('Angle to verify:',public_draft(source_draft(source,row)))
 def test_long_copy_is_bounded_and_image_not_claimed_as_verified(self):
  source={'name':'Caller','profile':'https://pump.fun/profile/caller'}
  row={'mint':'mint','calloutId':'id','thesis':'reason '*1000,'mediaUrl':'https://socialimages.pump.fun/chart'}
  text=public_draft(source_draft(source,row))
  self.assertLess(len(text),1000);self.assertIn('Context image (unverified)',text)

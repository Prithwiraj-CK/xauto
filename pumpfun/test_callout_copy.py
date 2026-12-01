import json
import unittest
from callout_copy import source_draft, public_draft


class CalloutCopy(unittest.TestCase):
    def test_llm_callout_is_used_when_valid_and_has_no_urls_or_caller(self):
        source = {'name': 'slingoor', 'profile': 'https://pump.fun/profile/caller'}
        row = {
            'mint': '6aiyJ9uwGYRE3tM6rk7oeqLwpdDcdtVgU7aW2mFFpump',
            'calloutId': 'id',
            'coin': {'name': 'Bathtub', 'symbol': 'BATHTUB'},
            'thesis': 'paired to that goddamn duck',
            'calledOutAtMcap': 17039,
        }
        fake_llm = lambda _prompt: json.dumps({
            'action': 'publish',
            'callout': 'clean pair play for the duck meta while attention is still rotating. sitting around $17k mc right after launch.',
            'attach_proof_image': False,
        })
        audit = source_draft(source, row, use_llm=True, runner=fake_llm)
        text = public_draft(audit)
        self.assertIn('clean pair play for the duck meta', text)
        self.assertIn('$17k mc', text)
        for forbidden in ['slingoor', 'Following', 'Source:', 'highlight_callout=', 'Chart:', 'CA:', 'solscan.io', 'on watch', 'Angle to verify', row['mint']]:
            self.assertNotIn(forbidden, text)
        self.assertIn('Source: https://pump.fun/profile/caller', audit)
        self.assertIn(f"Call: https://pump.fun/coin/{row['mint']}?highlight_callout=id", audit)

    def test_llm_output_with_forbidden_tokens_falls_back_cleanly(self):
        source = {'name': 'Caller', 'profile': 'https://pump.fun/profile/caller'}
        row = {
            'mint': '6aiyJ9uwGYRE3tM6rk7oeqLwpdDcdtVgU7aW2mFFpump',
            'calloutId': 'id',
            'coin': {'symbol': 'ORANGE'},
            'thesis': 'i ran pinkcoin to 6 million back during breast cancer awareness month',
            'calledOutAtMcap': 18500,
        }
        bad_outputs = [
            json.dumps({'action': 'publish', 'callout': 'Following Caller on $ORANGE https://pump.fun/coin/abc', 'attach_proof_image': False}),
            json.dumps({'action': 'publish', 'callout': '$ORANGE on watch! Buckle up 🚀 #solana', 'attach_proof_image': False}),
            json.dumps({'action': 'publish', 'callout': 'buy $ORANGE CA: 6aiyJ9uwGYRE3tM6rk7oeqLwpdDcdtVgU7aW2mFFpump', 'attach_proof_image': False}),
            'not valid json at all',
        ]
        for bad in bad_outputs:
            text = public_draft(source_draft(source, row, use_llm=True, runner=lambda _p, b=bad: b))
            self.assertIn('$ORANGE', text)
            self.assertIn('$18k mc', text)
            for forbidden in ['Caller', 'Following', 'https://', 'CA:', 'Chart:', 'on watch', 'Buckle up', '🚀', '#solana', 'pinkcoin']:
                self.assertNotIn(forbidden, text)

    def test_fallback_has_no_chart_ca_or_private_leaks(self):
        source = {'name': 'Caller', 'profile': 'https://pump.fun/profile/caller'}
        row = {'mint': 'mint123', 'calloutId': 'id', 'coin': {'symbol': 'BATHTUB'}, 'thesis': 'paired to that goddamn duck', 'calledOutAtMcap': 17039}
        audit = source_draft(source, row, use_llm=False)
        text = public_draft(audit)
        self.assertIn('$BATHTUB is trading as the clean pair for the duck runner.', text)
        self.assertNotIn('Chart:', text)
        self.assertNotIn('CA:', text)
        self.assertNotIn('on watch', text.lower())
        for leak in [
            "i read @[umbrajohn](edcd374a-05a4-490e-8ce2-bbcb19c8ba6e)'s post and said fuck it",
            "these guys been raiding me hard so showing some love. S/o @[Banf](fa65d36f-ab1e-43b3-b9ad-440d1e26d3f6)",
            "i ran pinkcoin to 6 million back during breast cancer awareness month",
        ]:
            row['thesis'] = leak
            t = public_draft(source_draft(source, row, use_llm=False))
            self.assertNotIn('umbrajohn', t)
            self.assertNotIn('Banf', t)
            self.assertNotIn('pinkcoin', t)
            self.assertLess(len(t), 600)


if __name__ == '__main__':
    unittest.main()

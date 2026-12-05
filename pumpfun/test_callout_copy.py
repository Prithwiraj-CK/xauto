import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import callout_copy as cc
import catalyst_enrichment as ce
import execution
import server as s


def _flight_coin_html(mint, coin, callouts=None):
    positions = [{'coinMint': mint, 'chainId': 1399811149, 'coin': coin, 'callout': c} for c in (callouts or [])]
    wire = 'a:' + json.dumps({'mint': mint, 'coin': coin, 'positions': positions}, ensure_ascii=False) + '\n'
    return '<script>self.__next_f.push(' + json.dumps([1, wire]) + ')</script>'


class CalloutCopy(unittest.TestCase):
    def test_negative_call_screen_blocks_jimbo_vamp_and_other_warnings_without_false_positives(self):
        # Real 1c6142ea ($JIMBO) case
        self.assertTrue(cc.is_negative_call('This is a vamp don’t buy'))
        self.assertTrue(cc.is_negative_call("don't buy this, it's a rug"))
        self.assertTrue(cc.is_negative_call('dont buy wrong one'))
        self.assertTrue(cc.is_negative_call('honeypot stay away'))
        self.assertTrue(cc.is_negative_call('this is a scam'))
        # Real non-negative signals mentioning vamp in context must NOT be blocked
        self.assertFalse(cc.is_negative_call('Vamp just bonded, this is the og Trump In Box'))
        self.assertFalse(cc.is_negative_call('Vampsem - play on words for ansem. Paired with $Vamp. 5% to Ansem'))
        self.assertFalse(cc.is_negative_call('Calling the bottom on pirate ship token. For some reason a float coin just vamped it'))

    def test_server_and_execution_refuse_jimbo_vamp_before_buy(self):
        old_db, old_config = s.DB, s.CONFIG
        try:
            with tempfile.TemporaryDirectory() as folder:
                s.DB = Path(folder) / 'ledger.sqlite3'
                s.CONFIG = {**s.CONFIG, 'watchlist': [{'name': 'slingoor', 'profile': 'https://pump.fun/profile/caller'}]}
                s.init()
                now_iso = s.utc()
                row = {
                    'coinMint': 'HEXewWGsbqMgsLK8NBvNmk89PGi6xsLixLJXibsapump',
                    'chainId': 1399811149,
                    'coin': {'name': 'Jimbo', 'symbol': 'JIMBO'},
                    'callout': {
                        'calloutId': '1c6142ea-5b21-4de0-a945-025ba3dea6a8',
                        'calloutTimestamp': now_iso,
                        'thesis': 'This is a vamp don’t buy',
                        'calledOutAtMcap': 4435.0,
                    },
                }
                wire = 'b:' + json.dumps({'positions': [row]}) + '\n'
                html = '<script>self.__next_f.push(' + json.dumps([1, wire]) + ')</script>'
                with patch.object(s, 'fetch_profile', return_value=html), patch.object(s.time, 'sleep'):
                    s.source_cycle()
                with s.conn() as c:
                    sig = dict(c.execute('SELECT * FROM signals WHERE id=?', ('1c6142ea-5b21-4de0-a945-025ba3dea6a8',)).fetchone())
                self.assertEqual(sig['status'], 'skipped_negative')
                with self.assertRaisesRegex(execution.Refused, 'NEGATIVE_SOURCE_CALL'):
                    execution.eligible({**sig, 'status': 'ready'}, s.time.time(), 0)
        finally:
            s.DB, s.CONFIG = old_db, old_config

    def test_enrichment_fetches_pump_dex_and_x_catalyst_for_fortfinite_style_coin(self):
        mint = '6mXFCoZ515w37YfmwXGJMPfQfiK5tr9WkihW3oN9pump'
        coin_html = _flight_coin_html(
            mint,
            {
                'name': 'FortFinite',
                'symbol': 'FORTFINITE',
                'description': 'viral gaming meme community',
                'twitter': 'https://x.com/exampledev/status/2123976985533681872',
                'website': 'https://fortfinite.example',
                'usd_market_cap': 43637,
            },
            callouts=[{'thesis': 'community raiding non stop on x'}],
        )
        dex_json = json.dumps([{
            'baseToken': {'address': mint, 'name': 'FortFinite', 'symbol': 'FORTFINITE'},
            'marketCap': 44000,
            'liquidity': {'usd': 19500},
            'volume': {'h24': 280000},
            'info': {
                'websites': [{'url': 'https://fortfinite.example'}],
                'socials': [{'type': 'twitter', 'url': 'https://x.com/exampledev/status/2123976985533681872'}],
            },
        }])
        x_json = json.dumps({
            'text': 'poll hit 40k votes in two hours for the new map',
            'favorite_count': 4200,
            'conversation_count': 310,
            'user': {'name': 'Example Gaming', 'screen_name': 'exampledev'},
            'mediaDetails': [{'media_url_https': 'https://pbs.twimg.com/media/G9proof123.jpg'}],
        })

        def opener(req, timeout=4):
            u = req.full_url
            if 'pump.fun/coin/' in u:
                return io.BytesIO(coin_html.encode())
            if 'api.dexscreener.com' in u:
                return io.BytesIO(dex_json.encode())
            if 'cdn.syndication.twimg.com' in u:
                return io.BytesIO(x_json.encode())
            raise AssertionError('unexpected url: ' + u)

        enriched = ce.enrich_signal(mint, row={'thesis': 'huge poll traction'}, opener=opener)
        self.assertEqual(enriched['symbol'], 'FORTFINITE')
        self.assertEqual(enriched['liquidity_usd'], 19500)
        self.assertEqual(enriched['x_post']['author_handle'], 'exampledev')
        self.assertEqual(enriched['proof_image_url'], 'https://pbs.twimg.com/media/G9proof123.jpg')

        res = cc.generate_callout_result(
            {'name': 'schoen', 'profile': 'https://pump.fun/profile/caller'},
            {'mint': mint, 'calloutId': 'id1', 'thesis': 'huge poll traction', 'calledOutAtMcap': 43637},
            enriched=enriched,
            use_llm=True,
            runner=lambda _p: json.dumps({
                'action': 'publish',
                'callout': 'Example Gaming poll just crossed 40k votes in two hours and $FORTFINITE is the clean ticker catching the wave.\n\nsitting around $44k mc with real liquidity and active X flow.',
                'attach_proof_image': True,
            }),
        )
        self.assertEqual(res['action'], 'publish')
        self.assertTrue(res['attach_proof_image'])
        self.assertEqual(res['proof_image_url'], 'https://pbs.twimg.com/media/G9proof123.jpg')
        for forbidden in ['schoen', 'Chart:', 'CA:', 'solscan.io', 'on watch', 'socialimages.pump.fun']:
            self.assertNotIn(forbidden, res['callout'])

    def test_real_pons_and_ceo_cases_strip_caller_info_and_raw_media_urls(self):
        cases = [
            (
                'PoorGoat',
                {
                    'mint': 'FfpFYBVWHHHmAvh67A1xrQxZNGvURSvMzUjyFNPfLoat',
                    'calloutId': 'aa7bc565-fd94-4b1f-92c9-213185beb3b6',
                    'coin': {'name': 'Chief Executive Cat', 'symbol': 'CEO'},
                    'thesis': 'Viral cat on x. Also x acct got crazy engagement yesterday. https://socialimages.pump.fun/community-media/084dd8ed/img.png',
                    'calledOutAtMcap': 163346,
                },
                '$CEO',
                '$163k mc',
            ),
            (
                'cupsey',
                {
                    'mint': '62LP1eFb7ot5DQCz8VgNsdGsqA2VELvepq5gtby2pump',
                    'calloutId': '9ab1dcb3-2b25-4a83-a6dd-7eea0a5ed468',
                    'coin': {'name': 'Pons', 'symbol': 'PONS'},
                    'thesis': 'i ran this meta before, @[Banf](fa65d36f-ab1e-43b3-b9ad-440d1e26d3f6) meme ticker moving fast',
                    'calledOutAtMcap': 24500,
                },
                '$PONS',
                '$24k mc',
            ),
        ]
        for caller, row, ticker, mcap in cases:
            audit = cc.source_draft({'name': caller, 'profile': 'https://pump.fun/profile/caller'}, row, use_llm=False)
            text = cc.public_draft(audit)
            self.assertIn(ticker, text)
            self.assertNotIn(mcap, text)
            for forbidden in [caller, 'Following', 'Chart:', 'CA:', 'solscan.io', 'socialimages.pump.fun', 'Banf', 'i ran', 'on watch', 'Angle to verify']:
                self.assertNotIn(forbidden, text)
            self.assertIn('Source: https://pump.fun/profile/caller', audit)
            self.assertIn(f"Call: https://pump.fun/coin/{row['mint']}?highlight_callout={row['calloutId']}", audit)

    def test_source_quote_is_not_current_and_positive_copy_cannot_be_vetoed_by_writer(self):
        source = {'name': 'jackduvalcalls', 'profile': 'https://pump.fun/profile/private'}
        row = {'mint': 'mint', 'coin': {'symbol': 'PRUNCE'}, 'calledOutAtMcap': 13000,
               'thesis': 'Matthew Prince parody meme'}
        self.assertIsNone(cc._build_inputs(source, row)['current_market_cap_usd'])
        result = cc.generate_callout_result(source, row, runner=lambda _: '{"action":"skip_negative"}')
        self.assertEqual(result['action'], 'publish')
        self.assertIn('Matthew Prince', result['callout']); self.assertIn('parody', result['callout'])
        self.assertNotIn('13000', result['callout'])
        self.assertNotIn('volume', result['callout'])
        self.assertNotIn('jackduvalcalls', result['callout'])
        row['thesis'] = 'Don’t buy'
        self.assertEqual(cc.generate_callout_result(source, row)['action'], 'skip_negative')

    def test_coge_fallback_keeps_actual_meme_angle_without_claiming_external_proof(self):
        result = cc.generate_callout_result({'name': 'jackduvalcalls'}, {
            'coin': {'symbol': 'COGE'}, 'thesis': 'a cat that is also a dog/shiba', 'calledOutAtMcap': 15000})
        self.assertIn('cat/dog crossover', result['callout'])
        self.assertNotIn('picking up', result['callout'])
        self.assertNotIn('15k', result['callout'])


    def test_original_post_link_and_media_survive_writer_opt_out_and_timeout(self):
        source = {'name': 'privatecaller'}
        row = {'mint': 'mint', 'coin': {'name': 'Little Viking', 'symbol': 'Viking'}}
        post = {'url': 'https://x.com/artist/status/123456', 'author_name': 'Artist',
                'text': 'This AI audio of a viking kid and his father singing is beautiful.',
                'proof_image_url': 'https://pbs.twimg.com/media/real.jpg'}
        enriched = {'x_post': post, 'market_cap_usd': 17000}
        for output in [None, json.dumps({'action': 'publish', 'callout':
                '$Viking turns the father-and-son song into a Little Viking meme. Around $17k mc.',
                'attach_proof_image': False})]:
            result = cc.generate_callout_result(source, row, enriched, runner=lambda _: output)
            self.assertIn('Post: ' + post['url'], result['callout'])
            self.assertEqual(result['proof_image_url'], post['proof_image_url'])
            self.assertTrue(result['attach_proof_image'])
            self.assertNotIn('speculative meme position', result['callout'])
        fallback = cc.generate_callout_result(source, row, enriched)['callout']
        self.assertIn('singing is beautiful.', fallback)
        self.assertNotIn('singing is”', fallback)

    def test_evidence_cannot_leak_any_followed_caller_in_model_fallback_or_url(self):
        source = {'name': 'privatecaller', 'private_caller_names': ['AnotherCaller']}
        row = {'mint': 'mint', 'coin': {'name': 'AnotherCaller', 'symbol': 'MEME'}}
        for who in ['privatecaller', 'AnotherCaller']:
            for url in [f'https://x.com/{who}/status/12345', 'https://x.com/artist/status/12345']:
                enriched = {'x_post': {'url': url, 'author_name': who, 'text': who + ' made this meme',
                            'proof_image_url': 'https://pbs.twimg.com/media/real.jpg'}}
                for output in [None, json.dumps({'action': 'publish', 'callout':
                        who + ' is buying this coin. Following the same play.'})]:
                    result = cc.generate_callout_result(source, row, enriched, runner=lambda _: output)
                    self.assertNotIn(who.lower(), result['callout'].lower())
                    self.assertNotIn('AnotherCaller', result['callout'])
                    self.assertNotIn('https://', result['callout'])
                    self.assertIsNone(result['proof_image_url'])

    def test_writer_cannot_supply_a_fake_receipt_or_unrelated_media(self):
        result = cc.generate_callout_result({'name': 'caller'}, {'coin': {'symbol': 'MEME'}},
            {'proof_image_url': 'https://pbs.twimg.com/media/unrelated.jpg'}, runner=lambda _:
            json.dumps({'action': 'publish', 'callout': 'Buy the coin https://x.com/fake/status/12345',
                        'attach_proof_image': True}))
        self.assertNotIn('https://', result['callout'])
        self.assertIsNone(result['proof_image_url'])
        self.assertTrue(cc._post_excerpt('a long post ' * 60).endswith('…'))

    def test_explicit_catalyst_link_precedes_metadata_and_oembed_uses_post_only(self):
        row = {'thesis': 'the joke https://x.com/artist/status/12345',
               'coin': {'twitter': 'https://x.com/old/status/99999'}}
        response = {'author_name': 'Artist', 'html':
                    '<blockquote><p>Actual &amp; complete post.</p>&mdash; Artist (artist) date</blockquote>'}
        def opener(req, timeout=4):
            if 'cdn.syndication' in req.full_url:
                raise TimeoutError()
            if 'publish.twitter.com' in req.full_url:
                self.assertIn('12345', req.full_url)
                return io.BytesIO(json.dumps(response).encode())
            if 'api.dexscreener.com' in req.full_url:
                return io.BytesIO(b'[]')
            return io.BytesIO(b'')
        result = ce.enrich_signal('mint', row=row, opener=opener)
        self.assertEqual(result['x_post']['url'], 'https://x.com/artist/status/12345')
        self.assertEqual(result['x_post']['text'], 'Actual & complete post.')
        self.assertIsNone(result['proof_image_url'])


    def test_fifi_without_readable_post_is_held_even_if_writer_invents_a_hook(self):
        row = {'mint': 'F5Cd4wWe7PgvgQkRWcCRYPJGyQPjKPLE7xDx22YMpump',
               'thesis': 'bought sold holding a moonbag no idea what animal this is'}
        enriched = {'symbol': 'FIFI', 'coin_name': 'Fifi', 'market_cap_usd': 11000,
                    'x_post': None, 'evidence_status': 'POST_UNREADABLE'}
        def timeout(_):
            raise cc.WriterUnavailable('CLI_TIMEOUT')
        for runner, expected in [(timeout, 'CLI_TIMEOUT'), (lambda _: 'broken JSON', 'INVALID_JSON'),
                (lambda _: json.dumps({'action': 'publish', 'callout':
                   '$FIFI is the viral hippo everybody is buying right now.'}), 'REJECTED_COPY')]:
            result = cc.generate_callout_result({'name': 'slingoor'}, row, enriched, runner=runner)
            self.assertEqual(result['action'], 'hold_copy')
            self.assertEqual(result['callout'], '')
            self.assertEqual(result['copy_diagnostic']['writer_status'], 'SKIPPED_NO_CONTEXT')
            self.assertEqual(result['copy_diagnostic']['evidence_status'], 'POST_UNREADABLE')
            self.assertIsNone(result['proof_image_url'])

    def test_generic_model_copy_uses_specific_fetched_evidence_instead(self):
        post = {'url': 'https://x.com/artist/status/12345', 'author_name': 'Artist',
                'text': 'A father and son singing together beside a waterfall.'}
        result = cc.generate_callout_result({}, {'coin': {'symbol': 'Viking'}}, {'x_post': post},
             runner=lambda _: json.dumps({'action': 'publish', 'callout': '$Viking: a meme position. Around $11k mc.'}))
        self.assertEqual(result['action'], 'publish')
        self.assertIn('father and son singing', result['callout'])
        self.assertNotIn('meme position', result['callout'])
        self.assertEqual(result['copy_diagnostic']['writer_status'], 'REJECTED_COPY')

    def test_writer_timeout_keeps_evidence_and_diagnostic_without_filler(self):
        def timeout(_):
            raise cc.WriterUnavailable('CLI_TIMEOUT')
        post = {'url': 'https://x.com/artist/status/12345', 'author_name': 'Artist',
                'text': 'A father and son singing together beside a waterfall.'}
        result = cc.generate_callout_result({}, {'coin': {'symbol': 'Viking'}}, {'x_post': post}, runner=timeout)
        self.assertEqual(result['copy_diagnostic']['writer_status'], 'CLI_TIMEOUT')
        self.assertIn('father and son singing', result['callout'])

    def test_short_reaction_is_not_a_coin_explanation(self):
        post = {'url': 'https://x.com/beffjezos/status/2129010843090358287',
                'author_name': 'Beff (e/acc)', 'text': 'Big if true'}
        with patch.object(cc, '_default_llm_runner') as writer:
            result = cc.generate_callout_result({}, {'coin': {'symbol': 'PNIS'}},
                {'x_post': post, 'market_cap_usd': 426000}, use_llm=True)
        writer.assert_not_called()
        self.assertEqual(result['action'], 'hold_copy')
        self.assertFalse(result['callout'])
        self.assertTrue(result['copy_diagnostic']['has_post'])

    def test_cli_timeout_reason_is_preserved_without_subprocess_output(self):
        with patch.object(cc.subprocess, 'run', side_effect=cc.subprocess.TimeoutExpired('codex', 12)):
            with self.assertRaisesRegex(cc.WriterUnavailable, 'CLI_TIMEOUT'):
                cc._run_codex('untrusted data')


    def test_openai_and_gemini_http_runners_and_timeout_fallback(self):
        openai_resp = json.dumps({'choices': [{'message': {'content': json.dumps({
            'action': 'publish',
            'callout': '$CEO is catching real X cat-meme flow right around $163k mc.',
            'attach_proof_image': False,
        })}}]})
        out = cc._call_openai('inputs', 'test-key', opener=lambda req, timeout=8: io.BytesIO(openai_resp.encode()))
        self.assertIn('$CEO', out)

        gemini_resp = json.dumps({'candidates': [{'content': {'parts': [{'text': json.dumps({
            'action': 'publish',
            'callout': '$PONS catching early trench rotation around $24k mc.',
            'attach_proof_image': False,
        })}]}}]})
        out2 = cc._call_gemini('inputs', 'test-key', opener=lambda req, timeout=8: io.BytesIO(gemini_resp.encode()))
        self.assertIn('$PONS', out2)

        # Timeout gracefully falls back to clean deterministic copy
        row = {'mint': 'mint123', 'calloutId': 'id', 'coin': {'symbol': 'PONS'}, 'thesis': 'meme', 'calledOutAtMcap': 24000}
        def raise_timeout(_p):
            return None
        text = cc.public_draft(cc.source_draft({'name': 'cupsey', 'profile': 'https://pump.fun/profile/c'}, row, use_llm=True, runner=raise_timeout))
        self.assertIn('$PONS', text)
        self.assertNotIn('$24k', text)
        self.assertNotIn('volume', text)


if __name__ == '__main__':
    unittest.main()

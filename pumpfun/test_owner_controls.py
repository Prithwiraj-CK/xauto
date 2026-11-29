import json,tempfile,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
import owner_controls as oc

class OwnerControls(unittest.TestCase):
    def test_served_approval_script_parses_and_money_controls_start_disabled(self):
        script=oc.PAGE.split('<script nonce="__NONCE__">',1)[1].split('</script>',1)[0]
        result=subprocess.run(['node','--check','--input-type=commonjs'],input=script,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('<button id="start" disabled>',oc.PAGE)
        self.assertIn('<button id="grant" disabled>',oc.PAGE)
    def test_browser_requests_require_exact_origin_host_token_and_json(self):
        h={'Host':'127.0.0.1:8792','Origin':oc.ORIGIN,'X-Setup-CSRF':'fixture','Content-Type':'application/json'}
        self.assertTrue(oc.allowed_headers(h,'fixture','chrome-extension://fixture','fixture'))
        for changes in [{'Origin':'https://pump.fun'},{'Host':'evil.example:8792'},{'X-Setup-CSRF':'wrong'},{'Content-Type':'text/plain'}]:
            self.assertFalse(oc.allowed_headers({**h,**changes},'fixture','chrome-extension://fixture','fixture'))
    def test_only_the_prepared_extension_origin_can_send_extension_requests(self):
        h={'Host':'127.0.0.1:8792','Origin':'chrome-extension://fixture','X-Extension-ID':'fixture','X-Setup-CSRF':'nonce','Content-Type':'application/json'}
        self.assertTrue(oc.allowed_headers(h,'nonce','chrome-extension://fixture','fixture',True))
        self.assertFalse(oc.allowed_headers({**h,'Origin':'https://pump.fun'},'nonce','chrome-extension://fixture','fixture',True))
        self.assertFalse(oc.allowed_headers({**h,'X-Extension-ID':'another-extension'},'nonce','chrome-extension://fixture','fixture',True))
        self.assertFalse(oc.allowed_headers({k:v for k,v in h.items() if k!='Origin'},'nonce','chrome-extension://fixture','fixture',True))
    def test_grant_and_start_need_distinct_explicit_acknowledgments_but_stop_does_not_need_risk_acceptance(self):
        self.assertTrue(oc.confirmed_action('grant',{'confirmation':'GRANT','accept_application_limits':True}))
        self.assertFalse(oc.confirmed_action('start',{'confirmation':'GRANT','accept_application_limits':True}))
        self.assertFalse(oc.confirmed_action('start',{'confirmation':'START','accept_application_limits':False}))
        self.assertTrue(oc.confirmed_action('stop',{'confirmation':'STOP','accept_application_limits':False}))
    def fixture(self,folder,blocked=False):
        root=Path(folder);(root/'pump-extension').mkdir()
        (root/'pump-extension/connection.json').write_text(json.dumps({'extension_id':'fixture','origin':'chrome-extension://fixture'}))
        with patch.object(oc.Controls,'command',return_value={'needs_review':blocked}):return oc.Controls(root)
    def test_wrong_account_or_unproven_wallet_cannot_enable_entry_heartbeat(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc,'DIR',Path(folder)):
            c=self.fixture(folder)
            self.assertTrue(c.extension_action('tick',{'identity':{'account':'someone-else'}})['require_profile'])
            self.assertFalse(json.loads((Path(folder)/'pump-publisher-readiness.json').read_text())['ready'])
            self.assertTrue(c.extension_action('tick',{'identity':{'account':'Sinclair6969'}})['require_profile'])
            self.assertEqual(c.extension_action('tick',{'identity':{'account':'Sinclair6969','wallet':oc.WALLET}}),{'task':None})
            self.assertTrue(json.loads((Path(folder)/'pump-publisher-readiness.json').read_text())['ready'])
            self.assertEqual(c.jobs,{})
    def test_unresolved_publication_blocks_reconnection_after_restart(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc,'DIR',Path(folder)):
            c=self.fixture(folder,True)
            for _ in range(2):
                self.assertTrue(c.extension_action('tick',{'identity':{'account':'Sinclair6969','wallet':oc.WALLET}})['needs_review'])
                self.assertFalse(json.loads((Path(folder)/'pump-publisher-readiness.json').read_text())['ready'])

if __name__=='__main__':unittest.main()

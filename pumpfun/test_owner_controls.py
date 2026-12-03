import json,tempfile,unittest,subprocess,threading,time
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

    def test_recovered_queue_clears_pause_without_starting_trading(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc,'DIR',Path(folder)):
            c=self.fixture(folder,blocked=True)
            with patch.object(c,'command',return_value={'needs_review':False}):
                self.assertEqual(c.extension_action('tick',{'identity':{'account':'Sinclair6969','wallet':oc.WALLET}}),{'task':None})
            self.assertFalse(c.blocked)
            self.assertEqual(c.jobs,{})

    def test_slow_provider_status_does_not_stall_state_or_heartbeat(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc,'DIR',Path(folder)):
            c=self.fixture(folder);entered=threading.Event();release=threading.Event()
            def slow(*args,**kwargs):
                entered.set();release.wait(2);return {'wallet_verified':True}
            with patch.object(c,'command',side_effect=slow):
                start=time.monotonic();state=c.state()
                self.assertLess(time.monotonic()-start,0.2)
                self.assertTrue(entered.wait(1))
                start=time.monotonic()
                c.extension_action('tick',{'identity':{'account':'Sinclair6969','wallet':oc.WALLET}})
                self.assertLess(time.monotonic()-start,0.2)
                release.set()
                with c.meta_lock:pass

    def test_claim_enrichment_does_not_lock_state_or_duplicate_claim(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc,'DIR',Path(folder)):
            c=self.fixture(folder);c.meta_at=time.time()
            entered=threading.Event();release=threading.Event()
            def slow(*args,**kwargs):
                entered.set();release.wait(2);return {'task':None}
            identity={'identity':{'account':'Sinclair6969','wallet':oc.WALLET}}
            with patch.object(c,'private',return_value={'live_authorized':True}),patch.object(c,'command',side_effect=slow) as command:
                worker=threading.Thread(target=c.extension_action,args=('tick',identity));worker.start()
                try:
                    self.assertTrue(entered.wait(1));start=time.monotonic()
                    self.assertTrue(c.state()['extension_connected'])
                    self.assertEqual(c.extension_action('tick',identity),{'task':None})
                    self.assertLess(time.monotonic()-start,0.2);self.assertEqual(command.call_count,1)
                finally:release.set();worker.join()

    def test_uncertain_claim_immediately_clears_entry_heartbeat(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc,'DIR',Path(folder)):
            c=self.fixture(folder)
            with patch.object(c,'private',return_value={'live_authorized':True}),patch.object(c,'command',side_effect=TimeoutError):
                with self.assertRaises(TimeoutError):
                    c.extension_action('tick',{'identity':{'account':'Sinclair6969','wallet':oc.WALLET}})
            self.assertTrue(c.blocked);self.assertFalse(c.connected);self.assertFalse(c.claim_pending)
            self.assertFalse(json.loads((Path(folder)/'pump-publisher-readiness.json').read_text())['ready'])

class PendingStart(unittest.TestCase):
    body={'confirmation':'START','accept_application_limits':True}
    def fixture(self,folder):
        c=OwnerControls().fixture(folder)
        c.state=lambda:{'wallet_verified':True,'extension_connected':False,'signer_configured':True,'live_authorized':False}
        return c
    def test_owner_can_request_start_while_disconnected_without_launching_a_process(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc.threading,'Thread') as thread,patch.object(oc.subprocess,'Popen') as launch:
            c=self.fixture(folder);c.owner_action('start',self.body)
            self.assertTrue(c.pending_start);launch.assert_not_called();thread.return_value.start.assert_called_once()
            with self.assertRaisesRegex(ValueError,'ALREADY_RUNNING'):c.owner_action('start',self.body)
            c.owner_action('stop',{'confirmation':'STOP'})
            self.assertFalse(c.pending_start);launch.assert_not_called()
    def test_only_fresh_proven_connection_releases_the_owner_request(self):
        with tempfile.TemporaryDirectory() as folder:
            c=self.fixture(folder);request=c.pending_start=object();c.connected=True;c.wallet_verified=True;c.last_tick=100
            with patch.object(oc.time,'time',return_value=110),patch.object(c,'owner_action') as launch:
                c.wait_for_connection(self.body,request)
                launch.assert_called_once_with('start',self.body);self.assertFalse(c.pending_start)
    def test_stale_connection_times_out_without_launch_and_cancelled_request_cannot_reappear(self):
        with tempfile.TemporaryDirectory() as folder:
            c=self.fixture(folder);request=c.pending_start=object();c.connected=True;c.wallet_verified=True;c.last_tick=0
            with patch.object(oc.time,'time',return_value=100),patch.object(oc.time,'monotonic',side_effect=[0,1,91]),patch.object(oc.time,'sleep'),patch.object(c,'owner_action') as launch:
                c.wait_for_connection(self.body,request);launch.assert_not_called();self.assertFalse(c.pending_start)
            newer=c.pending_start=object()
            with patch.object(c,'owner_action') as launch:
                c.wait_for_connection(self.body,request);launch.assert_not_called();self.assertIs(c.pending_start,newer)
    def test_review_block_cannot_be_bypassed_by_pending_start(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(oc.threading,'Thread') as thread:
            c=self.fixture(folder);c.blocked=True
            with self.assertRaisesRegex(ValueError,'PUBLICATION_REVIEW'):c.owner_action('start',self.body)
            thread.assert_not_called()
    def test_browser_button_remains_clickable_during_connection_gap_but_not_pending_or_blocked(self):
        fn=oc.PAGE.split('function buttons(){',1)[1].split("for(const id",1)[0]
        script="const fields={};const document={querySelector:k=>fields[k]||(fields[k]={checked:true})};let state={wallet_verified:true,owner_assigned:true,policy_format_accepted:true,signer_configured:true,extension_connected:false,jobs:{},live_authorized:false};function buttons(){"+fn+"buttons();const normal=fields['#start'].disabled;state.jobs={start:'waiting_for_connection'};buttons();const waiting=fields['#start'].disabled;state.jobs={};state.publication_blocked=true;buttons();console.log(JSON.stringify([normal,waiting,fields['#start'].disabled]));"
        result=subprocess.run(['node','--input-type=commonjs'],input=script,text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout),[False,True,True])

if __name__=='__main__':unittest.main()

"""Loopback owner controls. Agent may serve/read; only owner clicks grant/start.

The extension uses the existing Pump session. No Google auth, cookies, wallet
keys or browser-debugging interfaces are read, exported or modified here.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json, os, secrets, shutil, signal, subprocess, threading, time

os.umask(0o077)
ROOT=Path(__file__).resolve().parent
DIR=Path.home()/'.config/sinclair-call-desk'
ORIGIN='http://127.0.0.1:8792'
WALLET='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL'

def allowed_headers(headers, token, extension_origin, extension_id, extension=False):
    if headers.get('Host')!='127.0.0.1:8792' or headers.get('X-Setup-CSRF')!=token:
        return False
    if headers.get('Content-Type')!='application/json':return False
    if extension:
        return headers.get('Origin')==extension_origin and headers.get('X-Extension-ID')==extension_id
    return headers.get('Origin')==ORIGIN

def confirmed_action(action,body):
    if action=='stop':return body.get('confirmation')=='STOP' and set(body)<={'confirmation','accept_application_limits'}
    expected={'grant':'GRANT','start':'START'}.get(action)
    return expected is not None and body=={'confirmation':expected,'accept_application_limits':True}

class Controls:
    def __init__(self,root=ROOT):
        self.root=Path(root).resolve();self.lock=threading.RLock();self.jobs={}
        self.token=secrets.token_urlsafe(32);self.active=None;self.connected=False;self.last_tick=0;self.pending_start=False
        self.wallet_verified=False;self.blocked=False;self.notice='Trading is off. Start waits up to 90 seconds for a verified Pump connection. Keep your connected Pump tab open.'
        self.node=shutil.which('node');self.meta={};self.meta_at=0;self.meta_lock=threading.Lock();self.claim_pending=False;self.connector_version=None
        spec=json.loads((self.root/'pump-extension/connection.json').read_text())
        self.extension_id=spec['extension_id'];self.extension_origin=spec['origin']
        try:self.blocked=self.command('extension-queue.mjs',[str(self.root)],{'action':'status'}).get('needs_review',True)
        except Exception:self.blocked=True
    def private(self,name):
        try:return json.loads((DIR/name).read_text())
        except (OSError,ValueError):return {}
    def command(self,filename,args,body=None):
        result=subprocess.run([self.node,str(self.root/'signing/privy'/filename),*args],
                              input=json.dumps(body) if body is not None else None,
                              text=True,capture_output=True,timeout=30)
        lines=[line for line in result.stdout.splitlines() if line.startswith('{')]
        if not lines:raise ValueError('LOCAL_ACTION_DID_NOT_COMPLETE')
        value=json.loads(lines[-1])
        if result.returncode or value.get('error'):raise ValueError('LOCAL_ACTION_REJECTED')
        return value
    def metadata(self):
        # Provider status may take 30 seconds. Never hold the connection lock or
        # stall the browser's heartbeat while waiting for a remote provider.
        if time.time()-self.meta_at>15 and self.meta_lock.acquire(blocking=False):
            def refresh():
                try:
                    try:value=self.command('owner-setup.mjs',['--status','--root',str(self.root)])
                    except Exception:value={'wallet_verified':False}
                    self.meta=value;self.meta_at=time.time()
                finally:self.meta_lock.release()
            threading.Thread(target=refresh,daemon=True).start()
        return self.meta if time.time()-self.meta_at<=45 else {}
    def write_heartbeat(self,ready):
        value={'version':1,'account':'Sinclair6969','wallet':WALLET,'root':str(self.root),
               'mode':'publisher_running','ready':bool(ready),'checked_at':time.time(),
               'pid':os.getpid(),'transport':'owner-approved Pump-only extension',
               'connector_version':self.connector_version,
               'scope':'DOM identity and connection; not a verified publication or trade'}
        path=DIR/'pump-publisher-readiness.json';temp=path.with_suffix('.extension-next')
        temp.write_text(json.dumps(value));temp.chmod(0o600);temp.replace(path)
    def state(self):
        with self.lock:
            meta=self.metadata();authorization=self.private('privy-live-authorization.json')
            review=self.private('privy-trading-policy-review.json')
            return {'wallet_verified':meta.get('wallet_verified',False),'owner_assigned':meta.get('owner_assigned',False),
                    'extension_connected':self.connected and time.time()-self.last_tick<=30,
                    'policy_format_accepted':review.get('provider',{}).get('schema_accepted',False),
                    'signer_configured':meta.get('additional_signers',0)==1 and bool(self.private('privy-delegation-receipt.json')),
                    'live_authorized':authorization.get('live_authorized',False),
                    'jobs':{**{name:('running' if p.poll() is None else 'completed' if p.returncode==0 else 'failed') for name,p in self.jobs.items()},**({'start':'waiting_for_connection'} if self.pending_start else {})},
                    'publication_blocked':self.blocked,'connector_version':self.connector_version,
                    'notice':self.notice,'extension_id':self.extension_id}
    def owner_action(self,action,body):
        if not confirmed_action(action,body):raise ValueError('EXPLICIT_OWNER_CONFIRMATION_REQUIRED')
        with self.lock:
            state=self.state()
            if action=='stop':
                if self.pending_start:
                    self.pending_start=False;self.notice='Pending start cancelled. Trading remains off.';return
                p=self.jobs.get('start')
                if not p or p.poll() is not None:raise ValueError('NO_MANAGED_LIVE_WORKER')
                p.send_signal(signal.SIGINT);self.notice='Stopping. Open positions are not liquidated.';return
            if action not in ('grant','start'):raise ValueError('UNKNOWN_OWNER_ACTION')
            if self.pending_start or any(p.poll() is None for p in self.jobs.values()):raise ValueError('OWNER_ACTION_ALREADY_RUNNING')
            if not state['wallet_verified']:raise ValueError('VERIFY_WALLET_FIRST')
            if action=='start':
                if not state['signer_configured'] or state['live_authorized']:raise ValueError('SIGNER_MISSING_OR_ALREADY_ACTIVE')
                if self.blocked:raise ValueError('PUBLICATION_REVIEW_REQUIRED')
                if not state['extension_connected']:
                    self.pending_start=object();self.notice='Your Start request is waiting for a fresh Pump connection (up to 90 seconds). Keep the connected Pump tab open. Stop cancels this request.'
                    threading.Thread(target=self.wait_for_connection,args=(dict(body),self.pending_start),daemon=True).start();return
            elif not state['extension_connected']:raise ValueError('CONNECT_EXTENSION_FIRST')
            args=['--grant-reviewed-policy' if action=='grant' else '--start-live','--accept-application-enforced-limits','--root',str(self.root)]
            p=subprocess.Popen([self.node,str(self.root/'signing/privy/owner-setup.mjs'),*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            self.jobs[action]=p;self.notice='Owner-requested '+action+' is running.'
            def finish():
                last_error=None
                for line in p.stdout:
                    try:
                        item=json.loads(line)
                        error=item.get('error','')
                        if isinstance(error,str) and error.isupper() and len(error)<100:last_error=error
                    except (ValueError,AttributeError):pass
                p.wait()
                with self.lock:
                    self.meta_at=0;self.notice=('Owner-requested '+action+' completed.' if p.returncode==0 else 'Owner-requested '+action+' failed; trading status must be checked.'+((' '+last_error) if last_error else ''))
            threading.Thread(target=finish,daemon=True).start()
    def wait_for_connection(self,body,request):
        deadline=time.monotonic()+90
        while time.monotonic()<deadline:
            with self.lock:
                if self.pending_start is not request:return
                if self.blocked:
                    self.pending_start=False;self.notice='Publication review required. Pending start cancelled.';return
                if self.connected and self.wallet_verified and 0<=time.time()-self.last_tick<=30:
                    self.pending_start=False
                    try:self.owner_action('start',body)
                    except Exception:self.notice='Start did not complete. Check connection and retry.'
                    return
            time.sleep(1)
        with self.lock:
            if self.pending_start is request:
                self.pending_start=False;self.notice='No fresh Pump connection within 90 seconds. Trading remains off. Reconnect the extension, then click Start again.'

    def extension_tick(self,body):
        with self.lock:
            version=body.get('connector_version')
            if isinstance(version,str) and len(version)<=20 and all(c in '0123456789.' for c in version):self.connector_version=version
            identity=body.get('identity',{})
            if identity.get('account')!='Sinclair6969':
                self.connected=False;self.write_heartbeat(False);return {'require_profile':True}
            if identity.get('wallet')==WALLET:self.wallet_verified=True
            if not self.wallet_verified:return {'require_profile':True}
            if self.blocked:
                # A verified receipt recovery resolves the queue, not a
                # permanent in-memory pause. Never clear unresolved work.
                try:self.blocked=self.command('extension-queue.mjs',[str(self.root)],{'action':'status'}).get('needs_review',True)
                except Exception:self.blocked=True
                if self.blocked:
                    self.connected=False;self.write_heartbeat(False);return {'needs_review':True}
                self.notice='Publication review resolved. Pump connection verified.'
            self.connected=True;self.last_tick=time.time();self.write_heartbeat(True)
            if self.active or self.claim_pending:return {'task':None}
            # Claiming cannot occur until the OWNER has enabled money mode.
            if self.private('privy-live-authorization.json').get('live_authorized') is not True:return {'task':None}
            self.claim_pending=True
        try:
            r=self.command('extension-queue.mjs',[str(self.root)],{'action':'claim'})
            with self.lock:
                if r.get('needs_review'):
                    self.blocked=True;self.connected=False;self.write_heartbeat(False);self.notice='A previous publication needs review. New entries paused.'
                if r.get('task'):self.active=r['task']['signal_id']
                return r
        except Exception:
            with self.lock:
                self.blocked=True;self.connected=False;self.write_heartbeat(False)
                self.notice='Publisher claim did not complete. Queue inspection is required before new entries.'
            raise
        finally:
            with self.lock:self.claim_pending=False

    def extension_action(self,action,body):
        if action=='tick':return self.extension_tick(body)
        with self.lock:
            if body.get('signal_id')!=self.active:raise ValueError('PUBLICATION_TASK_MISMATCH')
            r=self.command('extension-queue.mjs',[str(self.root)],{**body,'action':action})
            if action in ('receipt','failed'):
                self.active=None
                if action=='failed':self.blocked=True;self.connected=False;self.write_heartbeat(False);self.notice='Publication failed or is uncertain. Inspect before restarting.'
            return r

PAGE=r'''<!doctype html><html><head><meta charset="utf-8"><title>Sinclair owner approvals</title><style>
body{font:17px/1.5 system-ui;background:#111b17;color:#eef5ef;max-width:840px;margin:36px auto;padding:20px}button{font:inherit;padding:14px;margin:12px 8px 12px 0}label{display:block;margin:16px 0}pre{white-space:pre-wrap;background:#19251e;padding:15px}a{color:#a2d7b0}.risk{border:1px solid #ba9755;padding:16px}
</style></head><body><h1>Sinclair: owner approval</h1><p>Jupiter trades · Pump publishes · wallet ending noHL</p><p>No Google login or wallet key is needed here. Keep your signed-in Pump tab open.</p>
<ol><li>Install the prepared extension from <code>/Users/prithiraj/sinclair-call-desk/pump-extension</code>. Its host permissions are Pump and the local address 127.0.0.1. Chrome grants local-address access across ports; this code only contacts port 8792.</li><li>Click the extension's <b>Connect Pump tab</b> button.</li><li>Review the permission below, then grant and start separately.</li></ol>
<pre id="state">Checking current state…</pre>
<div class="risk"><b>Review before granting</b><p>The $2 entry, $30/day cap, and some swap-destination checks rely on our application. Privy's policy alone cannot prevent misuse of stolen bot credentials, including swap output sent elsewhere. The first real buy → post → sell cycle is not yet verified.</p>
<label><input id="accept" type="checkbox"> I accept the application-enforced limits and the policy limitations.</label><button id="grant" disabled>Grant reviewed signing permission</button></div>
<label><input id="money" type="checkbox"> I want real-money trading: $2 entries, $30/15 buys per IST day, +10% price target. No stop/time exit. Fees are additional.</label>
<button id="start" disabled>Start real-money trading</button><button id="stop" disabled>Stop trading worker</button><p>Stopping does not sell open positions.</p><p id="notice"></p>
<script nonce="__NONCE__">const csrf='__NONCE__';let state={};
async function refresh(){const r=await fetch('/api/state');state=await r.json();document.querySelector('#state').textContent=['Wallet: '+(state.wallet_verified?'verified':'not verified'),'Pump tab: '+(state.extension_connected?'connected':'not connected'),'Connector: '+(state.connector_version||'version not reported; reload the prepared extension'),'Signing permission: '+(state.signer_configured?'configured':'not granted'),'Trading: '+(state.live_authorized?'ACTIVE':'OFF'),state.notice].join('\n');buttons();}
function buttons(){const connected=state.extension_connected&&state.wallet_verified;const busy=Object.values(state.jobs||{}).some(v=>v==='running'||v==='waiting_for_connection');document.querySelector('#grant').disabled=!connected||!state.owner_assigned||!state.policy_format_accepted||!document.querySelector('#accept').checked||busy;document.querySelector('#start').disabled=!state.wallet_verified||state.publication_blocked||!state.signer_configured||!document.querySelector('#accept').checked||!document.querySelector('#money').checked||busy||state.live_authorized;document.querySelector('#stop').disabled=!['running','waiting_for_connection'].includes(state.jobs?.start);}
for(const id of ['accept','money'])document.querySelector('#'+id).onchange=buttons;
for(const action of ['grant','start','stop'])document.querySelector('#'+action).onclick=async()=>{const r=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Setup-CSRF':csrf},body:JSON.stringify({confirmation:action==='grant'?'GRANT':action==='start'?'START':'STOP',accept_application_limits:document.querySelector('#accept').checked})});document.querySelector('#notice').textContent=r.ok?'Request sent. Checking actual state…':'Request rejected. Check connection and approvals.';await refresh();};
refresh();setInterval(refresh,5000);</script></body></html>'''

def make_handler(controls):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,status,value,kind='application/json'):
            data=value if isinstance(value,str) else json.dumps(value)
            self.send_response(status)
            for key,value in {'Content-Type':kind,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-"+controls.token+"'; connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"}.items():self.send_header(key,value)
            if self.headers.get('Origin')==controls.extension_origin:self.send_header('Access-Control-Allow-Origin',controls.extension_origin)
            self.end_headers();self.wfile.write(data.encode())
        def do_OPTIONS(self):
            if self.headers.get('Host')!='127.0.0.1:8792' or self.headers.get('Origin')!=controls.extension_origin:return self.send(403,{})
            self.send_response(204);self.send_header('Access-Control-Allow-Origin',controls.extension_origin);self.send_header('Access-Control-Allow-Methods','GET, POST');self.send_header('Access-Control-Allow-Headers','Content-Type, X-Setup-CSRF, X-Extension-ID');self.end_headers()
        def do_GET(self):
            if self.headers.get('Host')!='127.0.0.1:8792':return self.send(403,{})
            if self.path=='/':return self.send(200,PAGE.replace('__NONCE__',controls.token),'text/html; charset=utf-8')
            if self.path=='/api/state':return self.send(200,controls.state())
            if self.path=='/extension/bootstrap' and self.headers.get('X-Extension-ID')==controls.extension_id and self.headers.get('Origin') in (None,controls.extension_origin):return self.send(200,{'csrf':controls.token})
            return self.send(404,{})
        def do_POST(self):
            extension=self.path.startswith('/extension/')
            if not allowed_headers(self.headers,controls.token,controls.extension_origin,controls.extension_id,extension):return self.send(403,{})
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=18000:raise ValueError('INVALID_SIZE')
                body=json.loads(self.rfile.read(size))
                if not isinstance(body,dict):raise ValueError('INVALID_BODY')
                action=self.path.rsplit('/',1)[-1]
                if extension and action in ('tick','submitting','receipt','failed'):return self.send(200,controls.extension_action(action,body))
                if self.path in ('/api/grant','/api/start','/api/stop'):
                    controls.owner_action(action,body);return self.send(200,{'accepted':True})
                return self.send(404,{})
            except Exception as e:return self.send(409,{'error':str(e) if isinstance(e,ValueError) and str(e).isupper() else 'REQUEST_DID_NOT_COMPLETE'})
    return Handler

if __name__=='__main__':
    DIR.mkdir(mode=0o700,parents=True,exist_ok=True)
    controls=Controls();print('Owner approval page: '+ORIGIN,flush=True)
    ThreadingHTTPServer(('127.0.0.1',8792),make_handler(controls)).serve_forever()

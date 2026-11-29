// Ciphertext-only bridge. It has no wallet-key, export, RPC or trading endpoint.
import {createServer} from 'node:http';
import {randomBytes,randomUUID} from 'node:crypto';
import {readFileSync,writeFileSync,statSync,lstatSync,mkdirSync} from 'node:fs';
import {homedir} from 'node:os';
import {join,resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {build} from 'esbuild';
export const EXPECTED='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
export const ORIGIN='http://127.0.0.1:8789',FRAME='http://127.0.0.1:8790';
const PROFILE=process.env.SINCLAIR_PRIVY_SETUP_PROFILE||'';
if(PROFILE&&!/^[a-z0-9][a-z0-9-]{0,48}$/.test(PROFILE))throw Error('Invalid setup profile');
const DIR=join(homedir(),'.config/sinclair-call-desk',PROFILE),RECEIPT=join(DIR,'privy-import-status.json');
export const DENY_POLICY={version:'1.0',name:'Sinclair import setup deny all',chain_type:'solana',rules:[{name:'No signing transfers or exports during setup',method:'*',conditions:[],action:'DENY'}]};
export function allowedRequest(req,csrf){return req.headers.host==='127.0.0.1:8789'&&req.headers.origin===ORIGIN&&req.headers['x-setup-csrf']===csrf&&req.headers['content-type']==='application/json';}
function base64Length(value,length){return typeof value==='string'&&/^[A-Za-z0-9+/]+={0,2}$/.test(value)&&Buffer.from(value,'base64').length===length&&Buffer.from(value,'base64').toString('base64')===value;}
export function encryptedBody(body){return body&&Object.keys(body).sort().join(',')==='ciphertext,encapsulated_key'&&base64Length(body.ciphertext,80)&&base64Length(body.encapsulated_key,65);}
export function isDenyPolicy(policy){return policy?.chain_type==='solana'&&policy.rules?.length===1&&policy.rules[0].method==='*'&&policy.rules[0].action==='DENY'&&policy.rules[0].conditions?.length===0;}
function credentials(){
 const path=join(DIR,'privy.env'),s=lstatSync(path);
 if(s.isSymbolicLink()||!s.isFile()||s.uid!==process.getuid()||(s.mode&0o077))throw Error('Unsafe credential file');
 const values={};
 for(const raw of readFileSync(path,'utf8').split(/\r?\n/)){
  const line=raw.trim();if(!line||line.startsWith('#'))continue;
  const m=line.match(/^(PRIVY_APP_ID|PRIVY_APP_SECRET|PRIVY_WALLET_ID)=(.*)$/);
  if(!m||m[1] in values)throw Error('Unexpected credential field');
  values[m[1]]=m[2].trim().replace(/^(['"])(.*)\1$/,'$2');
 }
 if(!values.PRIVY_APP_ID||!values.PRIVY_APP_SECRET)throw Error('Missing app credentials');return values;
}
async function api(path,body,idempotency){
 const values=credentials(),headers={'privy-app-id':values.PRIVY_APP_ID,Authorization:'Basic '+Buffer.from(values.PRIVY_APP_ID+':'+values.PRIVY_APP_SECRET).toString('base64'),'User-Agent':'sinclair-privy-setup/1.0'};
 if(body)headers['Content-Type']='application/json';if(idempotency)headers['privy-idempotency-key']=idempotency;
 const response=await fetch('https://api.privy.io'+path,{method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined,redirect:'error',signal:AbortSignal.timeout(25000)});
 if(!response.ok)throw Error('Provider request rejected');return response.json();
}
const css='body{font:17px/1.5 system-ui;color:#eff5f1;background:#101614;max-width:780px;margin:35px auto;padding:22px}button,input{font:inherit;padding:12px}button{margin:12px 12px 12px 0}code{overflow-wrap:anywhere}iframe{width:100%;height:290px;border:2px solid #6ca487}#status{padding:15px;border:1px solid #6ca487}input{box-sizing:border-box;width:100%}';
const page=`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Sinclair · Privy encrypted import</title><style>${css}</style></head><body><h1>Import your linked Pump wallet</h1><p>Expected address: <code>${EXPECTED}</code></p><p>Your key is encrypted in a separate browser frame for Privy. The local server receives ciphertext only. No wallet key is saved in a file or sent in plaintext to the server.</p><p>This creates a Privy copy of the same wallet key; it does not move funds. A deny-all policy will block signing and exports through Privy. The registered owner is assigned during import. No delegated signer or trading is enabled.</p><p id="status">Ready to prepare the encrypted channel.</p><button id="prepare">Prepare encrypted channel</button><iframe hidden src="${FRAME}/" title="Isolated wallet key entry" sandbox="allow-scripts allow-same-origin"></iframe><button id="finish" disabled>Import encrypted wallet</button><script type="module" src="/app.js"></script></body></html>`;
const framePage=`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Private key encryption</title><style>${css}</style></head><body><label for="key">Pump wallet private key (base58; never a seed phrase)</label><input id="key" type="password" autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="100"><button disabled>Encrypt in this browser</button><p id="status">Waiting for the encrypted channel.</p><script type="module" src="/frame.js"></script></body></html>`;
export function importPayload(body,policyId,ownerId){
 if(!encryptedBody(body)||!policyId||typeof ownerId!=='string'||!ownerId.trim())throw Error('Verified owner is required before import');
 return {wallet:{address:EXPECTED,chain_type:'solana',entropy_type:'private-key',encryption_type:'HPKE',ciphertext:body.ciphertext,encapsulated_key:body.encapsulated_key},owner_id:ownerId,policy_ids:[policyId],additional_signers:[]};
}
export async function startServer(){
 const app=credentials();if(!/^[a-z0-9]+$/.test(app.PRIVY_APP_ID))throw Error('Invalid app ID');mkdirSync(DIR,{recursive:true,mode:0o700});
 const bundle=async file=>(await build({entryPoints:[join(import.meta.dirname,file)],bundle:true,write:false,format:'esm',platform:'browser'})).outputFiles[0].contents;
 const [mainJs,frameJs]=await Promise.all([bundle('page.mjs'),bundle('frame.mjs')]);
 const csrf=randomBytes(32).toString('hex');let state={phase:'idle',signing_enabled:false};let challenge=null,readyAt=0;
 try{const old=JSON.parse(readFileSync(RECEIPT,'utf8'));if(old.phase!=='idle')state={...old,phase:old.phase==='completed'?'completed':'inspection_required'};}catch(e){if(e.code!=='ENOENT')throw Error('Unreadable receipt');}
 function record(patch){state={...state,...patch,at:new Date().toISOString(),signing_enabled:false};writeFileSync(RECEIPT,JSON.stringify(state,null,2)+'\n',{mode:0o600});}
 function send(res,code,body,type='application/json',isFrame=false){
  const policy=`default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src ${isFrame?"'none'":"'self'"}; frame-src ${isFrame?"'none'":FRAME}; frame-ancestors ${isFrame?ORIGIN:"'none'"}; base-uri 'none'; form-action 'none'`;
  res.writeHead(code,{'Content-Type':type,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','Content-Security-Policy':policy});res.end(typeof body==='string'||body instanceof Uint8Array?body:JSON.stringify(body));
 }
 const frameServer=createServer((req,res)=>{
  if(req.headers.host!=='127.0.0.1:8790'||req.method!=='GET')return send(res,403,{},undefined,true);
  if(req.url==='/')return send(res,200,framePage,'text/html; charset=utf-8',true);
  if(req.url==='/frame.js')return send(res,200,frameJs,'text/javascript',true);
  send(res,404,{},undefined,true);
 });
 const server=createServer(async(req,res)=>{
  if(req.headers.host!=='127.0.0.1:8789')return send(res,403,{});
  if(req.method==='GET'){
   if(req.url==='/')return send(res,200,page.replace('</h1>','</h1><p>Privy app ID: <code>'+app.PRIVY_APP_ID+'</code></p>'),'text/html; charset=utf-8');
   if(req.url==='/app.js')return send(res,200,mainJs,'text/javascript');
   if(req.url==='/setup')return send(res,200,{csrf,phase:state.phase});
   return send(res,404,{});
  }
  if(req.method!=='POST'||!allowedRequest(req,csrf))return send(res,403,{});
  let raw='';try{
   for await(const chunk of req){raw+=chunk;if(raw.length>2048)return send(res,413,{error:'Request too large'});}
   let body;try{body=JSON.parse(raw);}catch{return send(res,400,{error:'Invalid JSON'});}
   if(req.url==='/prepare'){
    if(!body||Object.keys(body).length||state.phase!=='idle')return send(res,409,{error:'Setup unavailable; inspect account state'});
    const owner=JSON.parse(readFileSync(join(DIR,'privy-owner-registration.json'),'utf8'));
    if(owner.phase!=='registered'||!owner.quorum_id||!owner.public_key)throw Error('Owner registration required');
    const quorum=await api('/v1/key_quorums/'+encodeURIComponent(owner.quorum_id));
    if(quorum.authorization_threshold!==1||quorum.authorization_keys?.length!==1||quorum.authorization_keys[0].public_key!==owner.public_key||quorum.user_ids?.length||quorum.key_quorum_ids?.length)throw Error('Owner quorum not verified');
    record({phase:'preparing',owner_id:owner.quorum_id});
    const existing=await api('/v1/wallets?'+new URLSearchParams({address:EXPECTED,chain_type:'solana',limit:'100'}));
    if(!Array.isArray(existing.data)||existing.data.length||existing.next_cursor)throw Error('Wallet state requires inspection');
    const created=await api('/v1/policies',{...DENY_POLICY,owner_id:state.owner_id},randomUUID());
    if(!created.id||created.owner_id!==state.owner_id||!isDenyPolicy(created))throw Error('Policy not confirmed');
    record({policy_id:created.id});
    const policy=await api('/v1/policies/'+encodeURIComponent(created.id));if(policy.owner_id!==state.owner_id||!isDenyPolicy(policy))throw Error('Policy not verified');
    challenge=await api('/v1/wallets/import/init',{address:EXPECTED,chain_type:'solana',entropy_type:'private-key',encryption_type:'HPKE'},randomUUID());
    if(challenge.encryption_type!=='HPKE'||!base64Length(challenge.encryption_public_key,65))throw Error('Invalid encryption channel');
    readyAt=Date.now();record({phase:'ready'});return send(res,200,{encryption_public_key:challenge.encryption_public_key});
   }
   if(req.url==='/finish'){
    if(!encryptedBody(body))return send(res,400,{error:'Only the exact encrypted payload is accepted'});
    if(state.phase!=='ready'||Date.now()-readyAt>600000)return send(res,409,{error:'Channel unavailable or expired'});
    const policy=await api('/v1/policies/'+encodeURIComponent(state.policy_id));if(policy.owner_id!==state.owner_id||!isDenyPolicy(policy))throw Error('Setup policy changed');
    const idempotency=randomUUID();record({phase:'submitting',idempotency_key:idempotency});
    const wallet=await api('/v1/wallets/import/submit',importPayload(body,state.policy_id,state.owner_id),idempotency);
    const verified=await api('/v1/wallets/'+encodeURIComponent(wallet.id));
    if(verified.owner_id!==state.owner_id||!state.owner_id||verified.address!==EXPECTED||verified.chain_type!=='solana'||!verified.imported_at||verified.archived_at||verified.policy_ids?.length!==1||verified.policy_ids[0]!==state.policy_id||verified.additional_signers?.length!==0)throw Error('Wallet verification failed');
    record({phase:'completed',wallet_id:verified.id,address_matches:true,deny_policy_verified:true});challenge=null;
    return send(res,200,{address_matches:true,signing_enabled:false});
   }
   return send(res,404,{});
  }catch{record({phase:state.phase==='submitting'?'uncertain':'blocked'});return send(res,409,{error:'Setup did not complete. Account inspection is required; no automatic retry.'});}
 });
 const listen=(s,p)=>new Promise((ok,fail)=>{s.once('error',fail);s.listen(p,'127.0.0.1',ok);});
 try{await listen(frameServer,8790);await listen(server,8789);}catch(e){frameServer.close();server.close();throw e;}
 console.log('Privy encrypted import: '+ORIGIN+' (trading disabled)');return {server,frameServer};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href)startServer().catch(()=>{console.error('Could not start Privy import setup');process.exitCode=1;});

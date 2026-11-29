// Owner-operated setup and final activation. Agents must not run grant/start modes.
// Authorization keys are service P-256 keys, never Solana private keys.
import {PrivyClient} from '@privy-io/node';
import {readFileSync,writeFileSync,renameSync,copyFileSync,existsSync,lstatSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {homedir} from 'node:os';
import {join,resolve} from 'node:path';
import {loadCredentialFile,fingerprint,policyShape,policyFingerprint,verifyRuntimeAccess} from './transport.mjs';
import {policyCandidate} from './policy-candidate.mjs';
import {WALLET} from './validate-transaction.mjs';
const dir=join(homedir(),'.config/sinclair-call-desk'),args=process.argv.slice(2);
const grant=args.includes('--grant-reviewed-policy'),start=args.includes('--start-live'),status=args.includes('--status');
if([grant,start,status].filter(Boolean).length!==1){
 console.log('Owner-only: --status | --grant-reviewed-policy --accept-application-enforced-limits | --start-live --accept-application-enforced-limits [--root /absolute/call-desk]');process.exit(0);
}
const rootAt=args.indexOf('--root'),root=resolve(rootAt<0?join(import.meta.dirname,'../..'):args[rootAt+1]||'INVALID');
const authPath=join(dir,'privy-live-authorization.json'),configPath=join(root,'config.json');
const readPrivate=path=>{const st=lstatSync(path);if(!st.isFile()||st.isSymbolicLink()||st.uid!==process.getuid()||(st.mode&0o077))throw Error('UNSAFE_SETUP_FILE');return JSON.parse(readFileSync(path,'utf8'));};
const write=(path,value)=>{writeFileSync(path+'.next',JSON.stringify(value,null,2)+'\n',{mode:0o600});renameSync(path+'.next',path);};
function planVerified(c){
 const p=c.live_trade_plan;
 return p?.size_usd===2&&p.daily_buy_budget_usd===30&&p.max_daily_entries===15&&p.take_profit_price_pct===10&&p.stop_loss_pct===null&&p.costs_authorized===true&&p.require_recoverable_rent===true&&p.max_slippage_bps===null&&p.max_network_fee_usd===null&&p.max_account_rent_usd===null&&c.x_publishing_enabled===false&&c.x_scroll_enabled===false&&c.mega_enabled===false;
}
let child;
try{
 const app=loadCredentialFile(join(dir,'privy.env'),['PRIVY_APP_ID','PRIVY_APP_SECRET','PRIVY_WALLET_ID']);
 const bot=loadCredentialFile(join(dir,'privy-signer.env'),['PRIVY_SIGNER_QUORUM_ID','PRIVY_SIGNER_AUTHORIZATION_KEY']);
 const c=new PrivyClient({appId:app.PRIVY_APP_ID,appSecret:app.PRIVY_APP_SECRET});
 const wallet=await c.wallets().get(app.PRIVY_WALLET_ID);
 if(wallet.address!==WALLET||!wallet.owner_id||wallet.archived_at)throw Error('REPAIRED_WALLET_NOT_VERIFIED');
 if(status){console.log(JSON.stringify({wallet_verified:true,owner_assigned:true,additional_signers:wallet.additional_signers.length,live_authorization_exists:existsSync(authPath),financial_actions_performed:false}));}
 else{
  if(!args.includes('--accept-application-enforced-limits'))throw Error('REVIEW_APPLICATION_ONLY_LIMITS_FIRST');
  const review=readPrivate(join(dir,'privy-trading-policy-review.json'));
  if(!review.provider?.schema_accepted||review.provider.attached_to_wallet)throw Error('REVIEW_ARTIFACT_NOT_READY');
  const policy=await c.policies().get(review.provider.policy_id);
  if(policy.owner_id!==wallet.owner_id||fingerprint(policyShape(policy))!==fingerprint(policyShape(policyCandidate().policy)))throw Error('REVIEWED_POLICY_CHANGED');
  if(grant){
   const existing=wallet.additional_signers;
   const matches=existing.length===1&&existing[0].signer_id===bot.PRIVY_SIGNER_QUORUM_ID&&existing[0].override_policy_ids?.length===1&&existing[0].override_policy_ids[0]===policy.id;
   if(existing.length&&!matches)throw Error('EXISTING_DELEGATION_REQUIRES_INSPECTION');
   const owner=loadCredentialFile(join(dir,'privy-owner.env'),['PRIVY_OWNER_QUORUM_ID','PRIVY_OWNER_AUTHORIZATION_KEY']);
   if(owner.PRIVY_OWNER_QUORUM_ID!==wallet.owner_id)throw Error('OWNER_MISMATCH');
   const updated=matches?wallet:await c.wallets().update(wallet.id,{additional_signers:[{signer_id:bot.PRIVY_SIGNER_QUORUM_ID,override_policy_ids:[policy.id]}],authorization_context:{authorization_private_keys:[owner.PRIVY_OWNER_AUTHORIZATION_KEY]},request_expiry:Date.now()+15000});
   if(updated.owner_id!==wallet.owner_id||updated.additional_signers?.length!==1||updated.additional_signers[0].signer_id!==bot.PRIVY_SIGNER_QUORUM_ID||updated.additional_signers[0].override_policy_ids?.[0]!==policy.id)throw Error('DELEGATION_RESULT_REQUIRES_INSPECTION');
   write(join(dir,'privy-delegation-receipt.json'),{version:1,wallet_id:wallet.id,signer_id:bot.PRIVY_SIGNER_QUORUM_ID,policy_id:policy.id,policy_fingerprint:policyFingerprint(policy),at:new Date().toISOString(),live_enabled:false});
   const config=JSON.parse(readFileSync(configPath,'utf8'));
   config.execution_feasibility={...config.execution_feasibility,signer_connected:true,privy_restricted_policy_attached:true,privy_signing_live_verified:false};
   config.live_trade_plan.signing_setup_candidate='Reviewed delegation configured; real signing and trade cycle remain unverified.';write(configPath,config);
   console.log('Reviewed delegation configured. Trading is not started. Keep the owner credential outside runtime.');
  }else{
   const config=JSON.parse(readFileSync(configPath,'utf8'));
   if(!planVerified(config)||config.live_trade_plan.enabled)throw Error('PLAN_MISMATCH_OR_ALREADY_ENABLED');
   const heartbeat=readPrivate(join(dir,'pump-publisher-readiness.json')),age=Date.now()/1000-heartbeat.checked_at;
   if(!heartbeat.ready||heartbeat.mode!=='publisher_running'||heartbeat.account!=='Sinclair6969'||heartbeat.wallet!==WALLET||resolve(heartbeat.root)!==root||age<0||age>30)throw Error('START_AND_VERIFY_PUMP_PUBLISHER_FIRST');
   const authorization={version:1,wallet:WALLET,wallet_id:wallet.id,owner_quorum_id:wallet.owner_id,signer_quorum_id:bot.PRIVY_SIGNER_QUORUM_ID,signer_policy_id:policy.id,signer_policy_fingerprint:policyFingerprint(policy),live_authorized:true,pump_publisher_ready:true,runtime_root:root,armed_at:new Date().toISOString(),operator_accepts_application_enforced_limits:true};
   await verifyRuntimeAccess({...app,...bot},authorization);
   if(existsSync(authPath)&&readPrivate(authPath).live_authorized)throw Error('EXISTING_ACTIVATION_REQUIRES_INSPECTION');
   // All writes below happen only after the owner explicitly starts this mode.
   if(existsSync(authPath))copyFileSync(authPath,authPath+'.before-'+Date.now());
   copyFileSync(configPath,configPath+'.before-live-'+Date.now());
   write(authPath,authorization);config.live_trade_plan.enabled=true;
   config.live_trade_plan.status='Owner-started live worker; outcomes require chain confirmation. Publisher heartbeat gates entries.';write(configPath,config);
   console.log('LIVE MONEY MODE: $2 gross entries; $30 / 15 buys per IST day; +10% sampled-price sell target. No guaranteed fill or profit. Ctrl+C stops the worker. Existing open positions then require attention.');
   try{
    child=spawn('python3',[join(root,'trade_worker.py'),'--live'],{stdio:'inherit'});
    const stop=()=>child.kill('SIGINT');process.on('SIGINT',stop);process.on('SIGTERM',stop);
    await new Promise((ok,fail)=>{child.once('error',fail);child.once('exit',ok);});
    process.off('SIGINT',stop);process.off('SIGTERM',stop);
   }finally{
    authorization.live_authorized=false;write(authPath,authorization);
    const current=JSON.parse(readFileSync(configPath,'utf8'));current.live_trade_plan.enabled=false;current.live_trade_plan.status='Owner-started worker stopped. Inspect any open positions before restarting.';write(configPath,current);
   }
  }
 }
}catch(e){console.log(JSON.stringify({completed:false,error:/^[A-Z_]+$/.test(e.message)?e.message:'SETUP_OR_PROVIDER_FAILED',http_status:e.status??null}));process.exitCode=1;}

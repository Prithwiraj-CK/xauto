// User-owned execution adapter. Importing this module performs no network I/O.
// The agent must not run live signing/submission or activate financial trading.
import {readFileSync,writeFileSync,mkdirSync,openSync,closeSync,lstatSync} from 'node:fs';
import {join} from 'node:path';
import {homedir} from 'node:os';
import {createHash,randomUUID} from 'node:crypto';
import {generateAuthorizationSignature} from '@privy-io/node';
import {VersionedTransaction,PublicKey,Connection} from '@solana/web3.js';
import {ed25519} from '@noble/curves/ed25519.js';
import {base58} from '@scure/base';
import {validateTransaction,WALLET} from './validate-transaction.mjs';
import {assertPolicyCompatible} from './policy-compatibility.mjs';
const DIR=join(homedir(),'.config/sinclair-call-desk');
const canonical=value=>Array.isArray(value)?value.map(canonical):value&&typeof value==='object'?Object.fromEntries(Object.keys(value).sort().map(k=>[k,canonical(value[k])])):value;
export const fingerprint=value=>createHash('sha256').update(JSON.stringify(canonical(value))).digest('hex');
// Provider rule IDs and ordering are not authorization semantics. Preserve IDL
// account/argument order, but compare unordered rules/conditions consistently.
export function policyShape(policy){
 const sorted=items=>items.sort((a,b)=>fingerprint(a).localeCompare(fingerprint(b)));
 return {version:policy.version,name:policy.name,chain_type:policy.chain_type,
  rules:sorted(policy.rules.map(r=>({name:r.name,method:r.method,action:r.action,conditions:sorted(r.conditions.map(c=>({...c})))})))};
}
export const policyFingerprint=policy=>fingerprint({owner_id:policy.owner_id,...policyShape(policy)});
export function loadCredentialFile(path,allowed){
 const stat=lstatSync(path);if(!stat.isFile()||stat.isSymbolicLink()||stat.uid!==process.getuid()||(stat.mode&0o077))throw Error('UNSAFE_CREDENTIAL_FILE');
 const values={};for(const raw of readFileSync(path,'utf8').split(/\r?\n/)){
  const line=raw.trim();if(!line||line.startsWith('#'))continue;const i=line.indexOf('=');
  if(i<0||!allowed.includes(line.slice(0,i).trim())||line.slice(0,i).trim() in values)throw Error('UNEXPECTED_CREDENTIAL_FIELD');
  values[line.slice(0,i).trim()]=line.slice(i+1).trim().replace(/^(['"])(.*)\1$/,'$2');
 }return values;
}
export function loadRuntimeCredentials(){
 const app=loadCredentialFile(join(DIR,'privy.env'),['PRIVY_APP_ID','PRIVY_APP_SECRET','PRIVY_WALLET_ID']);
 const signer=loadCredentialFile(join(DIR,'privy-signer.env'),['PRIVY_SIGNER_QUORUM_ID','PRIVY_SIGNER_AUTHORIZATION_KEY']);
 if(Object.values(app).some(x=>!x)||Object.values(signer).some(x=>!x)||Object.keys(app).length!==3||Object.keys(signer).length!==2)throw Error('INCOMPLETE_RUNTIME_CREDENTIALS');
 // The owner authorization key is deliberately never loaded by this module.
 return {...app,...signer};
}
async function provider(credentials,path,body,authorize=false,idempotency=randomUUID(),fetcher=fetch){
 const url='https://api.privy.io'+path,method=body?'POST':'GET',headers={'privy-app-id':credentials.PRIVY_APP_ID,'User-Agent':'sinclair-privy-executor/1.0'};
 if(body){headers['privy-idempotency-key']=idempotency;headers['privy-request-expiry']=String(Date.now()+15000);}
 if(authorize)headers['privy-authorization-signature']=generateAuthorizationSignature({authorizationPrivateKey:credentials.PRIVY_SIGNER_AUTHORIZATION_KEY,input:{version:1,method,url,headers:Object.fromEntries(Object.entries(headers).filter(([k])=>k.startsWith('privy-'))),body}});
 headers.Authorization='Basic '+Buffer.from(credentials.PRIVY_APP_ID+':'+credentials.PRIVY_APP_SECRET).toString('base64');if(body)headers['Content-Type']='application/json';
 const r=await fetcher(url,{method,headers,body:body?JSON.stringify(body):undefined,redirect:'error',signal:AbortSignal.timeout(20000)});
 if(!r.ok){const e=Error('PRIVY_REQUEST_REJECTED');e.http_status=r.status;throw e;}return r.json();
}
export async function verifyRuntimeAccess(credentials,authorization,{fetcher=fetch,requirePublisher=true,readPublisher=()=>JSON.parse(readFileSync(join(DIR,'pump-publisher-readiness.json'),'utf8'))}={}){
 if(authorization?.version!==1||authorization.wallet!==WALLET||authorization.live_authorized!==true||authorization.wallet_id!==credentials.PRIVY_WALLET_ID||authorization.signer_quorum_id!==credentials.PRIVY_SIGNER_QUORUM_ID||!authorization.owner_quorum_id||authorization.owner_quorum_id===authorization.signer_quorum_id)throw Error('OWNER_ACTIVATION_REQUIRED');
 const wallet=await provider(credentials,'/v1/wallets/'+encodeURIComponent(credentials.PRIVY_WALLET_ID),undefined,false,undefined,fetcher);
 if(wallet.address!==WALLET||wallet.owner_id!==authorization.owner_quorum_id||wallet.chain_type!=='solana')throw Error('WALLET_OWNER_NOT_CONFIGURED');
 const signer=wallet.additional_signers?.find(s=>s.signer_id===authorization.signer_quorum_id);
 if(signer?.override_policy_ids?.length!==1||signer.override_policy_ids[0]!==authorization.signer_policy_id)throw Error('RESTRICTED_SIGNER_NOT_CONFIGURED');
 const policy=await provider(credentials,'/v1/policies/'+encodeURIComponent(authorization.signer_policy_id),undefined,false,undefined,fetcher);
 if(policy.owner_id!==authorization.owner_quorum_id||policyFingerprint(policy)!==authorization.signer_policy_fingerprint)throw Error('SIGNER_POLICY_CHANGED');
 for(const method of ['exportPrivateKey','exportSeedPhrase','signMessage'])if(!policy.rules?.some(r=>r.method===method&&r.action==='DENY'&&r.conditions.length===0))throw Error('MISSING_EXPLICIT_PERMISSION_DENIAL');
 if(requirePublisher){
  const publisher=readPublisher(),age=Date.now()/1000-publisher.checked_at;
  if(!publisher.ready||publisher.mode!=='publisher_running'||publisher.account!=='Sinclair6969'||publisher.wallet!==WALLET||publisher.root!==authorization.runtime_root||!Number.isFinite(age)||age<0||age>30)throw Error('PUMP_PUBLISHER_NOT_READY');
 }
 return {wallet_owner_verified:true,signer_policy_verified:true};
}
export async function executeValidatedOrder({order,contract,quotedAt,jobId,journalDirectory,allowLive=false,authorization},dependencies={}){
 // The live path requires an explicit owner-started caller and prepared grants.
 if(!allowLive)throw Error('LIVE_EXECUTION_DISABLED');
 if(!/^[a-zA-Z0-9_-]{1,100}$/.test(jobId??''))throw Error('INVALID_JOB_ID');
 const credentials=dependencies.credentials??loadRuntimeCredentials();
 await (dependencies.verifyAccess??verifyRuntimeAccess)(credentials,authorization,{requirePublisher:contract.side==='buy'});
 const validation=await (dependencies.validate??validateTransaction)(order,contract);
 if(!validation.validated||Date.now()-quotedAt>10000||Date.now()<quotedAt)throw Error('QUOTE_EXPIRED_AFTER_VALIDATION');
 (dependencies.policyCompatible??assertPolicyCompatible)(order.transaction,contract.side);
 if(contract.side==='buy'){
  const sourceAt=Date.parse(contract.sourceCreatedAt),armedAt=Date.parse(contract.armedAt),age=Date.now()-sourceAt;
  if(!Number.isFinite(sourceAt)||!Number.isFinite(armedAt)||sourceAt<armedAt||age<0||age>300000)throw Error('SOURCE_EXPIRED_BEFORE_SIGNING');
 }
 const transactionHash=createHash('sha256').update(Buffer.from(order.transaction,'base64')).digest('hex');
 mkdirSync(journalDirectory,{recursive:true,mode:0o700});const path=join(journalDirectory,jobId+'.json'),lock=join(journalDirectory,jobId+'.lock');
 const fd=openSync(lock,'wx',0o600);closeSync(fd); // Never silently retry a previous job.
 const messageHash=createHash('sha256').update(VersionedTransaction.deserialize(Buffer.from(order.transaction,'base64')).message.serialize()).digest('hex');
 let record={job_id:jobId,phase:'signing',transaction_hash:transactionHash,message_sha256:messageHash,request_id:order.requestId,
  economics:{input_usd:order.inUsdValue,output_usd:order.outUsdValue,input_amount:order.inAmount,output_amount:order.outAmount},at:new Date().toISOString()};
 const save=patch=>{record={...record,...patch,at:new Date().toISOString()};writeFileSync(path,JSON.stringify(record,null,2)+'\n',{mode:0o600});};save({});
 try{
  const sign=dependencies.sign??(async()=>{
   const response=await provider(credentials,'/v1/wallets/'+encodeURIComponent(credentials.PRIVY_WALLET_ID)+'/rpc',{method:'signTransaction',params:{transaction:order.transaction,encoding:'base64'}},true,jobId);
   return response.data?.signed_transaction;
  });
  const encoded=await sign(order,credentials),signed=VersionedTransaction.deserialize(Buffer.from(encoded,'base64')),original=VersionedTransaction.deserialize(Buffer.from(order.transaction,'base64'));
  if(!Buffer.from(signed.message.serialize()).equals(Buffer.from(original.message.serialize()))||signed.signatures.length!==1||!ed25519.verify(signed.signatures[0],signed.message.serialize(),new PublicKey(WALLET).toBytes()))throw Error('INVALID_REMOTE_SIGNATURE');
  const signature=base58.encode(signed.signatures[0]);
  save({phase:'signed',signature});
  // A signed transaction is a spending capability. Store only in ignored,
  // mode-0600 runtime state, never output it or send it to Discord.
  writeFileSync(join(journalDirectory,jobId+'.signed'),encoded,{mode:0o600});
  save({phase:'broadcasting'});
  const execute=dependencies.execute??(async body=>{
   const r=await fetch('https://api.jup.ag/swap/v2/execute',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),redirect:'error',signal:AbortSignal.timeout(20000)});if(!r.ok)throw Error('EXECUTION_HTTP_REJECTED');return r.json();
  });
  const response=await execute({signedTransaction:encoded,requestId:order.requestId});
  if(response.signature&&response.signature!==signature)throw Error('EXECUTION_SIGNATURE_MISMATCH');
  save({phase:'submitted',provider_status:response.status??'unknown'});
  return {phase:'submitted',signature,message_sha256:messageHash,chain_confirmation_pending:true,validation:{...validation,transaction:undefined}};
 }catch(e){
  save({phase:record.phase==='signing'&&e.http_status?'signing_rejected':'uncertain',error:/^[A-Z_]+$/.test(e.message)?e.message:'TRANSPORT_FAILURE'});
  return {phase:record.phase,signature:record.signature??null,automatic_retry_allowed:false};
 }
}
export async function reconcileSignature(signature,{connection=new Connection('https://api.mainnet-beta.solana.com','confirmed')}={}){
 const {value}=await connection.getSignatureStatuses([signature],{searchTransactionHistory:true}),status=value[0];
 if(!status)return {phase:'uncertain',signature};
 if(status.err)return {phase:'chain_failed',signature,slot:status.slot};
 if(!['confirmed','finalized'].includes(status.confirmationStatus))return {phase:'submitted',signature};
 const transaction=await connection.getTransaction(signature,{commitment:'confirmed',maxSupportedTransactionVersion:0});
 if(!transaction?.meta||transaction.meta.err)return {phase:'uncertain',signature};
 return {phase:'confirmed',signature,message_sha256:createHash('sha256').update(transaction.transaction.message.serialize()).digest('hex'),slot:transaction.slot,block_time:transaction.blockTime,network_fee_lamports:transaction.meta.fee,
  pre_token_balances:transaction.meta.preTokenBalances,post_token_balances:transaction.meta.postTokenBalances,
  pre_balances:transaction.meta.preBalances,post_balances:transaction.meta.postBalances};
}

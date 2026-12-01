import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync,existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {PublicKey,TransactionInstruction,SystemProgram,TransactionMessage,VersionedTransaction,AddressLookupTableAccount} from '@solana/web3.js';
import {TOKEN_PROGRAM_ID,TOKEN_2022_PROGRAM_ID,getAssociatedTokenAddressSync} from '@solana/spl-token';
import {decodeRoute} from './route-decoder.mjs';
import {validateRouteInstruction,validateInstructions,WALLET,SOL,JUP} from './validate-transaction.mjs';
import {executeValidatedOrder,verifyRuntimeAccess,reconcileSignature,policyFingerprint} from './transport.mjs';
import {prepareTwoDollarBuy,preparePositionSell,USDC} from './orders.mjs';
import {assertPolicyCompatible} from './policy-compatibility.mjs';

const mint='6aiyJ9uwGYRE3tM6rk7oeqLwpdDcdtVgU7aW2mFFpump';
const wallet=new PublicKey(WALLET),input=getAssociatedTokenAddressSync(new PublicKey(SOL),wallet),output=getAssociatedTokenAddressSync(new PublicKey(mint),wallet,false,TOKEN_2022_PROGRAM_ID);
const data=Buffer.from('bb64facc31c4af14003fab0100000000978414883e00000064000a000000020000001a10270001c10110270102','hex');
const contract={wallet:WALLET,side:'buy',inputMint:SOL,outputMint:mint,amount:'28000000',tokenPrograms:{[SOL]:TOKEN_PROGRAM_ID.toBase58(),[mint]:TOKEN_2022_PROGRAM_ID.toBase58()}};
const order={inAmount:'28000000',outAmount:'268571018391',slippageBps:100,feeBps:10};
function route(keys){return new TransactionInstruction({programId:new PublicKey(JUP),keys:keys.map(pubkey=>({pubkey,isSigner:false,isWritable:true})),data});}
const keys=[wallet,input,output,new PublicKey(SOL),new PublicKey(mint),TOKEN_PROGRAM_ID,TOKEN_2022_PROGRAM_ID,new PublicKey(JUP),new PublicKey(JUP),new PublicKey(JUP)];

test('current on-chain v2 route decoder consumes all bytes',()=>{
 const decoded=decodeRoute(data);assert.equal(decoded.name,'routeV2');assert.equal(decoded.args.inAmount,28000000n);assert.equal(decoded.args.routePlan.length,2);
 assert.throws(()=>decodeRoute(Buffer.concat([data,Buffer.from([0])])),/TRAILING_ROUTE_BYTES/);
});
test('wrong token destination or decoded amount is rejected',()=>{
 assert.equal(validateRouteInstruction(route(keys),contract,order),'routeV2');
 const wrong=[...keys];wrong[2]=wallet;assert.throws(()=>validateRouteInstruction(route(wrong),contract,order),/WRONG_SWAP_ACCOUNTS/);
 assert.throws(()=>validateRouteInstruction(route(keys),{...contract,amount:'28000001'},order),/ROUTE_QUOTE_MISMATCH/);
});
test('extra SOL transfer cannot hide beside a valid swap',()=>{
 const funding=SystemProgram.transfer({fromPubkey:wallet,toPubkey:input,lamports:28000000});
 assert.equal(validateInstructions([funding,route(keys)],contract,order).routeName,'routeV2');
 const theft=SystemProgram.transfer({fromPubkey:wallet,toPubkey:output,lamports:1});
 assert.throws(()=>validateInstructions([funding,route(keys),theft],contract,order),/UNEXPECTED_SOL_TRANSFER/);
});
test('disabled transport never loads credentials, signs or sends',async()=>{
 let calls=0;await assert.rejects(executeValidatedOrder({allowLive:false},{verifyAccess:async()=>{calls++},sign:async()=>{calls++},execute:async()=>{calls++}}),/LIVE_EXECUTION_DISABLED/);assert.equal(calls,0);
});
test('missing live ownership blocks before signing',async()=>{
 const authorization={version:1,wallet:WALLET,live_authorized:true,wallet_id:'wallet-id',owner_quorum_id:'owner',signer_quorum_id:'signer'};
 await assert.rejects(verifyRuntimeAccess({PRIVY_WALLET_ID:'wallet-id',PRIVY_SIGNER_QUORUM_ID:'signer',PRIVY_APP_ID:'fixture',PRIVY_APP_SECRET:'not-a-real-secret'},authorization,{fetcher:async()=>({ok:true,json:async()=>({address:WALLET,chain_type:'solana',owner_id:null})})}),/WALLET_OWNER_NOT_CONFIGURED/);
});
test('expired validated order produces no signing job',async()=>{
 const directory=join(tmpdir(),'sinclair-expired-'+Date.now());let signed=0;
 await assert.rejects(executeValidatedOrder({allowLive:true,jobId:'test',journalDirectory:directory,quotedAt:Date.now()-11000,order:{transaction:'fixture'},contract:{}},{credentials:{},verifyAccess:async()=>{},validate:async()=>({validated:true}),sign:async()=>{signed++}}),/QUOTE_EXPIRED_AFTER_VALIDATION/);
 assert.equal(signed,0);assert.equal(existsSync(directory),false);
});
test('failed signing is uncertain and cannot be retried automatically',async()=>{
 const directory=mkdtempSync(join(tmpdir(),'sinclair-journal-'));let attempted=0;
 const unsigned=new VersionedTransaction(new TransactionMessage({payerKey:wallet,recentBlockhash:'11111111111111111111111111111111',instructions:[]}).compileToV0Message());
 const input={allowLive:true,jobId:'test',journalDirectory:directory,quotedAt:Date.now(),order:{transaction:Buffer.from(unsigned.serialize()).toString('base64'),requestId:'fixture'},contract:{}};
 const deps={credentials:{},verifyAccess:async()=>{},validate:async()=>({validated:true}),policyCompatible:()=>true,sign:async()=>{attempted++;throw Error('NETWORK_TIMEOUT')}};
 try{const result=await executeValidatedOrder(input,deps);assert.equal(result.phase,'uncertain');assert.equal(result.automatic_retry_allowed,false);await assert.rejects(executeValidatedOrder(input,deps),/EEXIST/);assert.equal(attempted,1);}finally{rmSync(directory,{recursive:true,force:true});}
});
test('Jupiter response alone never supplies chain confirmation',async()=>{
 const connection={getSignatureStatuses:async()=>({value:[{err:null,confirmationStatus:'confirmed',slot:10}]}),getTransaction:async()=>null};
 assert.equal((await reconcileSignature('fixture',{connection})).phase,'uncertain');
});
test('buy sizing requotes above $2 without setting a custom slippage cap',async()=>{
 let requests=0;
 const fetcher=async url=>{
  const params=new URL(url).searchParams;requests++;assert.equal(params.has('slippageBps'),false);assert.equal(params.get('excludeRouters'),'jupiterz,dflow,okx');
  const probe=!params.has('taker');
  return {ok:true,json:async()=>({inputMint:params.get('inputMint'),outputMint:params.get('outputMint'),inAmount:params.get('amount'),outAmount:'1000',inUsdValue:probe?100:requests===2?2.0004:1.9999,transaction:probe?null:'unsigned-fixture',taker:probe?null:WALLET,requestId:'fixture'})};
 };
 const result=await prepareTwoDollarBuy(mint,{fetcher});assert.equal(requests,3);assert.ok(result.order.inUsdValue<=2);assert.equal(result.contract.side,'buy');
});
test('sell quote uses the position amount instead of the whole wallet balance',async()=>{
 let requested;
 const fetcher=async url=>{const p=new URL(url).searchParams;requested=p.get('amount');return {ok:true,json:async()=>({inputMint:mint,outputMint:SOL,inAmount:requested,outAmount:'123',transaction:'unsigned-fixture',taker:WALLET,requestId:'fixture'})};};
 const result=await preparePositionSell(mint,'47',{fetcher});assert.equal(requested,'47');assert.equal(result.contract.amount,'47');
});
test('publisher failure blocks new signing for buys without blocking verified sell access',async()=>{
 const policy={owner_id:'owner',rules:['exportPrivateKey','exportSeedPhrase','signMessage'].map(method=>({method,action:'DENY',conditions:[]}))};
 const authorization={version:1,wallet:WALLET,live_authorized:true,wallet_id:'wallet-id',owner_quorum_id:'owner',signer_quorum_id:'signer',signer_policy_id:'policy',signer_policy_fingerprint:policyFingerprint(policy),runtime_root:'/fixture'};
 const credentials={PRIVY_WALLET_ID:'wallet-id',PRIVY_SIGNER_QUORUM_ID:'signer',PRIVY_APP_ID:'fixture',PRIVY_APP_SECRET:'not-a-real-secret'};
 const wallet={address:WALLET,owner_id:'owner',chain_type:'solana',additional_signers:[{signer_id:'signer',override_policy_ids:['policy']}]};
 const fetcher=async url=>({ok:true,json:async()=>url.includes('/policies/')?policy:wallet});
 let reads=0;const readPublisher=()=>{reads++;return {ready:false,checked_at:Date.now()/1000};};
 await assert.rejects(verifyRuntimeAccess(credentials,authorization,{fetcher,readPublisher}),/PUMP_PUBLISHER_NOT_READY/);
 assert.equal(reads,1);
 const result=await verifyRuntimeAccess(credentials,authorization,{fetcher,readPublisher,requirePublisher:false});
 assert.equal(result.signer_policy_verified,true);assert.equal(reads,1);
});
test('reviewed policy rejects ALT-loaded critical accounts before signing',()=>{
 const message=tables=>new TransactionMessage({payerKey:wallet,recentBlockhash:'11111111111111111111111111111111',instructions:[route(keys)]}).compileToV0Message(tables);
 const encode=m=>Buffer.from(new VersionedTransaction(m).serialize()).toString('base64');
 assert.equal(assertPolicyCompatible(encode(message([])),'buy'),true);
 const table=new AddressLookupTableAccount({key:new PublicKey(mint),state:{deactivationSlot:18446744073709551615n,lastExtendedSlot:0,lastExtendedSlotStartIndex:0,authority:undefined,addresses:[input]}});
 assert.throws(()=>assertPolicyCompatible(encode(message([table])),'buy'),/POLICY_ADDRESS_NOT_STATIC/);
});

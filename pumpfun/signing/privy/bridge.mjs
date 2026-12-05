// One JSON job on stdin; one sanitized JSON result on stdout. No autostart.
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {homedir} from 'node:os';
import {prepareTwoDollarBuy,preparePositionSell} from './orders.mjs';
import {executeValidatedOrder,reconcileSignature,loadCredentialFile} from './transport.mjs';
import {validateTransaction} from './validate-transaction.mjs';
import {assertPolicyCompatible} from './policy-compatibility.mjs';
import {DatabaseSync} from 'node:sqlite';
let result,stage='request';
try{
 const text=readFileSync(0,'utf8');if(text.length>4096)throw Error('REQUEST_TOO_LARGE');const request=JSON.parse(text);
 if(request.action==='prepare-buy'){
  result=await prepareTwoDollarBuy(request.mint);
 }else if(request.action==='prepare-sell'){
  result=await preparePositionSell(request.mint,request.amount);
 }else if(request.action==='reconcile'){
  result=await reconcileSignature(request.signature);
 }else if(request.action==='preview-buy'){
  const prepared=await prepareTwoDollarBuy(request.mint),validation=await validateTransaction(prepared.order,prepared.contract);delete validation.transaction;
  let policyCompatible=false;try{policyCompatible=assertPolicyCompatible(prepared.order.transaction,'buy');}catch{}
  result={phase:'preview_validated',input_usd:prepared.order.inUsdValue,...validation,reviewed_policy_static_addresses_compatible:policyCompatible,signed:false,submitted:false};
 }else if(['execute-buy','execute-sell'].includes(request.action)){
  if(request.owner_started_live!==true)throw Error('LIVE_EXECUTION_DISABLED');
  const authorization=JSON.parse(readFileSync(join(homedir(),'.config/sinclair-call-desk/privy-live-authorization.json'),'utf8'));
  const database=new DatabaseSync(request.budget_db,{readOnly:true});
  try{
   if(request.action==='execute-buy'){
    const reservation=database.prepare('SELECT * FROM execution_reservations WHERE signal_id=?').get(request.signal_id);
    if(!reservation||reservation.mint!==request.mint||reservation.state!=='submitting'||reservation.cents!==200)throw Error('NO_ACTIVE_BUDGET_RESERVATION');
    const day=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
    if(reservation.ist_day!==day)throw Error('RESERVATION_CROSSED_MIDNIGHT');
    const usage=database.prepare("SELECT count(*) AS n,sum(cents) AS cents FROM execution_reservations WHERE ist_day=? AND state IN ('reserved','submitting','blocked','uncertain','confirmed','closed')").get(day);
    if(usage.n>15||usage.cents>3000)throw Error('DAILY_BUY_LIMIT');
   }else{
    const position=database.prepare('SELECT * FROM live_positions WHERE signal_id=?').get(request.signal_id);
    if(!position||position.state!=='selling'||position.mint!==request.mint||position.raw_amount!==String(request.amount))throw Error('SELL_NOT_MATCHING_TRACKED_POSITION');
   }
  }finally{database.close();}
  stage='quote';
  const prepared=request.action==='execute-buy'?await prepareTwoDollarBuy(request.mint):await preparePositionSell(request.mint,request.amount);
  prepared.contract={...prepared.contract,sourceCreatedAt:request.source_created_at,armedAt:authorization.armed_at};
  stage='validation_or_execution';
  result=await executeValidatedOrder({...prepared,jobId:request.job_id,journalDirectory:join(homedir(),'.config/sinclair-call-desk/execution-journal'),allowLive:true,authorization});
  if(result.phase==='submitted')result.order_economics={input_usd:prepared.order.inUsdValue,output_usd:prepared.order.outUsdValue,input_amount:prepared.order.inAmount,output_amount:prepared.order.outAmount};
 }else throw Error('UNKNOWN_ACTION');
}catch(e){result={phase:'blocked',error:/^[A-Z_0-9]+$/.test(e.message)?e.message:'PREFLIGHT_OR_TRANSPORT_FAILED',stage,
 error_type:['TokenInvalidAccountError','TokenInvalidAccountSizeError','TokenAccountNotFoundError','SolanaJSONRPCError','TimeoutError','TypeError','Error'].includes(e.name)?e.name:'OtherError',signed:false,submitted:false};}
console.log(JSON.stringify(result));

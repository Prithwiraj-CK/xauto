// Read-only validation and simulation. Never signs or broadcasts.
import {Connection,VersionedTransaction,PublicKey,SystemInstruction,TransactionInstruction} from '@solana/web3.js';
import {TOKEN_PROGRAM_ID,TOKEN_2022_PROGRAM_ID,ASSOCIATED_TOKEN_PROGRAM_ID,NATIVE_MINT,getAssociatedTokenAddressSync,unpackAccount,unpackMint,getExtensionTypes,ExtensionType} from '@solana/spl-token';
import {decodeRoute} from './route-decoder.mjs';
export const WALLET='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
export const SOL=NATIVE_MINT.toBase58(),JUP='JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4';
const SYSTEM='11111111111111111111111111111111',COMPUTE='ComputeBudget111111111111111111111111111111';
const owner=new PublicKey(WALLET),ata=(mint,program=TOKEN_PROGRAM_ID.toBase58())=>getAssociatedTokenAddressSync(new PublicKey(mint),owner,false,new PublicKey(program)).toBase58();
const tokenPrograms=[TOKEN_PROGRAM_ID.toBase58(),TOKEN_2022_PROGRAM_ID.toBase58()];
const eq=(a,b)=>a===b;
export function validateRouteInstruction(ix,contract,order){
 const route=decodeRoute(ix.data),a=Object.fromEntries(route.accounts.map((name,i)=>[name,ix.keys[i]?.pubkey.toBase58()]));
 const input=ata(contract.inputMint,contract.tokenPrograms?.[contract.inputMint]),output=ata(contract.outputMint,contract.tokenPrograms?.[contract.outputMint]),args=route.args;
 if(a.userTransferAuthority!==WALLET)throw Error('WRONG_SWAP_AUTHORITY');
 if(['route','routeV2'].includes(route.name)){
  if(a.userSourceTokenAccount!==input||a.userDestinationTokenAccount!==output||a.destinationMint!==contract.outputMint||![output,JUP].includes(a.destinationTokenAccount))throw Error('WRONG_SWAP_ACCOUNTS');
 }else if(a.sourceTokenAccount!==input||a.destinationTokenAccount!==output||a.sourceMint!==contract.inputMint||a.destinationMint!==contract.outputMint)throw Error('WRONG_SWAP_ACCOUNTS');
 if(route.name.endsWith('V2')&&(a.sourceMint!==contract.inputMint||a.sourceTokenProgram!==contract.tokenPrograms[contract.inputMint]||a.destinationTokenProgram!==contract.tokenPrograms[contract.outputMint]))throw Error('WRONG_ROUTE_TOKEN_PROGRAM');
 if(args.inAmount!==BigInt(contract.amount)||args.quotedOutAmount!==BigInt(order.outAmount)||args.slippageBps!==order.slippageBps||args.platformFeeBps!==order.feeBps)throw Error('ROUTE_QUOTE_MISMATCH');
 if(!args.routePlan.length)throw Error('EMPTY_ROUTE');
 return route.name;
}
export function validateInstructions(instructions,contract,order){
 let routes=0,transfers=0n,routeName=null;const input=ata(contract.inputMint,contract.tokenPrograms?.[contract.inputMint]),output=ata(contract.outputMint,contract.tokenPrograms?.[contract.outputMint]),wsol=ata(SOL);
 const created=new Set();
 for(const ix of instructions){
  const program=ix.programId.toBase58(),accounts=ix.keys.map(k=>k.pubkey.toBase58()),data=Buffer.from(ix.data);
  if(program===COMPUTE){if(![1,2,3,4].includes(data[0])||!([1,2,4].includes(data[0])?data.length===5:data.length===9))throw Error('INVALID_COMPUTE_INSTRUCTION');continue;}
  if(program===ASSOCIATED_TOKEN_PROGRAM_ID.toBase58()){
   if(!(data.length===0||(data.length===1&&[0,1].includes(data[0])))||accounts[0]!==WALLET||accounts[2]!==WALLET||!tokenPrograms.includes(accounts[5])||accounts[1]!==ata(accounts[3],accounts[5])||accounts[4]!==SYSTEM||contract.tokenPrograms[accounts[3]]!==accounts[5])throw Error('UNSAFE_ACCOUNT_CREATION');
   created.add(accounts[1]);continue;
  }
  if(program===SYSTEM){
   if(SystemInstruction.decodeInstructionType(ix)!=='Transfer')throw Error('UNSUPPORTED_SYSTEM_INSTRUCTION');
   const transfer=SystemInstruction.decodeTransfer(ix);
   if(contract.inputMint!==SOL||transfer.fromPubkey.toBase58()!==WALLET||transfer.toPubkey.toBase58()!==input)throw Error('UNEXPECTED_SOL_TRANSFER');
   transfers+=BigInt(transfer.lamports);continue;
  }
  if(program===TOKEN_PROGRAM_ID.toBase58()){
   if(data.length===1&&data[0]===17&&accounts.length===1&&accounts[0]===wsol)continue;
   if(data.length===1&&data[0]===9&&accounts.length===3&&accounts[0]===wsol&&accounts[1]===WALLET&&accounts[2]===WALLET)continue;
   throw Error('UNEXPECTED_TOKEN_OPERATION');
  }
  if(program===JUP){routes++;routeName=validateRouteInstruction(ix,contract,order);continue;}
  throw Error('UNSUPPORTED_PROGRAM');
 }
 if(routes!==1||(contract.inputMint===SOL&&transfers!==BigInt(contract.amount))||(contract.inputMint!==SOL&&transfers!==0n))throw Error('INCORRECT_SWAP_OR_FUNDING_COUNT');
 return {routeName,created:[...created],input,output,wsol};
}
function accountFromSimulation(a){if(!a)return null;if(!Array.isArray(a.data)||a.data[1]!=='base64')throw Error('UNSUPPORTED_SIMULATION_DATA');return {...a,owner:new PublicKey(a.owner),data:Buffer.from(a.data[0],'base64')};}
function token(address,info){return info&&tokenPrograms.includes(info.owner.toBase58())?unpackAccount(new PublicKey(address),info,info.owner):null;}
function safeExtensions(tlv){const allowed=[ExtensionType.ImmutableOwner,ExtensionType.MetadataPointer,ExtensionType.TokenMetadata];if(getExtensionTypes(tlv).some(t=>!allowed.includes(t)))throw Error('UNSUPPORTED_TOKEN_EXTENSION');}
export async function validateTransaction(order,contract,{connection=new Connection('https://api.mainnet-beta.solana.com','confirmed')}={}){
 if(contract.wallet!==WALLET||!['buy','sell'].includes(contract.side)||contract.inputMint===contract.outputMint||order.taker!==WALLET||order.inputMint!==contract.inputMint||order.outputMint!==contract.outputMint||String(order.inAmount)!==String(contract.amount)||order.swapMode!=='ExactIn'||order.router!=='metis'||order.gasless||order.errorCode)throw Error('UNSUPPORTED_OR_MISMATCHED_ORDER');
 if(contract.side==='buy'&&(contract.inputMint!==SOL||!Number.isFinite(order.inUsdValue)||order.inUsdValue<=0||order.inUsdValue>2))throw Error('BUY_SIZE_INVALID');
 if(contract.side==='sell'&&contract.outputMint!==SOL)throw Error('SELL_DESTINATION_INVALID');
 if(!order.transaction||!order.requestId||!/^\d+$/.test(String(contract.amount))||BigInt(contract.amount)<=0n||!/^\d+$/.test(order.otherAmountThreshold)||BigInt(order.otherAmountThreshold)<=0n)throw Error('INVALID_ORDER');
 const transaction=VersionedTransaction.deserialize(Buffer.from(order.transaction,'base64')),message=transaction.message;
 if(message.version!==0||message.header.numRequiredSignatures!==1||transaction.signatures.length!==1||transaction.signatures[0].some(b=>b!==0)||message.staticAccountKeys[0].toBase58()!==WALLET)throw Error('UNEXPECTED_SIGNERS_OR_VERSION');
 const tables=[];
 for(const lookup of message.addressTableLookups){const {value}=await connection.getAddressLookupTable(lookup.accountKey);if(!value)throw Error('LOOKUP_TABLE_UNAVAILABLE');tables.push(value);}
 const keys=message.getAccountKeys({addressLookupTableAccounts:tables}),addresses=Array.from({length:keys.length},(_,i)=>keys.get(i).toBase58());
 const instructions=message.compiledInstructions.map(ix=>new TransactionInstruction({programId:keys.get(ix.programIdIndex),keys:Array.from(ix.accountKeyIndexes,i=>({pubkey:keys.get(i),isSigner:message.isAccountSigner(i),isWritable:message.isAccountWritable(i)})),data:Buffer.from(ix.data)}));
 const mintPrograms=new Map(),freezableMints=new Set();
 for(const ix of instructions)if(ix.programId.equals(ASSOCIATED_TOKEN_PROGRAM_ID)){const mint=ix.keys[3]?.pubkey.toBase58(),program=ix.keys[5]?.pubkey.toBase58();if(mint&&program)mintPrograms.set(mint,program);}
 for(const mint of [contract.inputMint,contract.outputMint])if(!mintPrograms.has(mint))mintPrograms.set(mint,null);
 const mintAddresses=[...mintPrograms.keys()],mintInfos=await connection.getMultipleAccountsInfo(mintAddresses.map(m=>new PublicKey(m)));
 for(let i=0;i<mintAddresses.length;i++){
  const info=mintInfos[i],program=info?.owner.toBase58();
  if(!tokenPrograms.includes(program)||(mintPrograms.get(mintAddresses[i])&&mintPrograms.get(mintAddresses[i])!==program))throw Error('MINT_PROGRAM_MISMATCH');
  const mint=unpackMint(new PublicKey(mintAddresses[i]),info,info.owner);safeExtensions(mint.tlvData);
  if(mint.freezeAuthority){
   if([contract.inputMint,contract.outputMint].includes(mintAddresses[i]))throw Error('FREEZABLE_MINT_RENT_NOT_VERIFIABLE');
   freezableMints.add(mintAddresses[i]);
  }
  mintPrograms.set(mintAddresses[i],program);
 }
 contract={...contract,tokenPrograms:Object.fromEntries(mintPrograms)};
 const checked=validateInstructions(instructions,contract,order);
 const writable=addresses.filter((_,i)=>message.isAccountWritable(i));
 if(writable.length>100)throw Error('TOO_MANY_WRITABLE_ACCOUNTS');
 const before=await connection.getMultipleAccountsInfoAndContext(writable.map(a=>new PublicKey(a)));
 const simulation=await connection.simulateTransaction(transaction,{sigVerify:false,replaceRecentBlockhash:true,minContextSlot:before.context.slot,accounts:{encoding:'base64',addresses:writable}});
 if(simulation.value.err||simulation.value.accounts?.length!==writable.length)throw Error('SIMULATION_FAILED');
 const after=simulation.value.accounts.map(accountFromSimulation),index=a=>writable.indexOf(a),newRentAccounts=[];
 const walletIndex=index(WALLET);if(walletIndex<0||!before.value[walletIndex]||!after[walletIndex])throw Error('WALLET_STATE_UNAVAILABLE');
 for(let i=0;i<writable.length;i++){
  const pre=token(writable[i],before.value[i]),post=token(writable[i],after[i]);
  if(pre?.owner.equals(owner)&&![checked.input,checked.output,checked.wsol].includes(writable[i])&&(!post||post.amount<pre.amount))throw Error('UNRELATED_USER_TOKEN_DEBIT');
  if(post?.owner.equals(owner)){
   safeExtensions(post.tlvData);
   if(post.delegate||post.isFrozen||(post.closeAuthority&&!post.closeAuthority.equals(owner)))throw Error('UNSAFE_TOKEN_OWNERSHIP');
  }
  if(!before.value[i]&&after[i]?.lamports>0){
   if(!checked.created.includes(writable[i])||!post?.owner.equals(owner))throw Error('UNRECOVERABLE_NEW_ACCOUNT');
   // Freeze authority matters to recovery of newly funded rent, not to rent
   // already paid for an existing intermediate ATA. Simulation still checks
   // token ownership, exact input debit, SOL proceeds and all new accounts.
   if(freezableMints.has(post.mint.toBase58()))throw Error('FREEZABLE_MINT_RENT_NOT_VERIFIABLE');
   newRentAccounts.push({address:writable[i],mint:post.mint.toBase58(),lamports:after[i].lamports,close_authority:WALLET,requires_zero_token_balance:true});
   if(![checked.input,checked.output,checked.wsol].includes(writable[i])&&post.amount!==0n)throw Error('INTERMEDIATE_TOKEN_BALANCE_REMAINS');
  }
 }
 const outIndex=index(checked.output);let outputDelta;
 if(contract.outputMint===SOL){
  outputDelta=BigInt(after[walletIndex].lamports)-BigInt(before.value[walletIndex].lamports);
  // Network fees reduce wallet SOL proceeds; rent returned by WSOL cleanup may
  // increase them. Token debit and decoded route are checked independently.
 }else{
  if(outIndex<0)throw Error('OUTPUT_NOT_WRITABLE');
  const pre=token(checked.output,before.value[outIndex]),post=token(checked.output,after[outIndex]);
  if(!post?.owner.equals(owner)||post.mint.toBase58()!==contract.outputMint)throw Error('WRONG_OUTPUT_TOKEN');
  outputDelta=post.amount-(pre?.amount??0n);
  if(outputDelta<BigInt(order.otherAmountThreshold))throw Error('OUTPUT_BELOW_THRESHOLD');
 }
 if(contract.inputMint!==SOL){
  const i=index(checked.input),pre=i>=0?token(checked.input,before.value[i]):null,post=i>=0?token(checked.input,after[i]):null;
  if(!pre?.owner.equals(owner)||pre.mint.toBase58()!==contract.inputMint||pre.amount-(post?.amount??0n)!==BigInt(contract.amount))throw Error('WRONG_TOKEN_DEBIT');
 }
 const fee=await connection.getFeeForMessage(message);if(fee.value===null)throw Error('EXPIRED_BLOCKHASH');
 const rent=newRentAccounts.reduce((sum,a)=>sum+BigInt(a.lamports),0n);
 if(contract.inputMint===SOL){
  const debit=BigInt(before.value[walletIndex].lamports)-BigInt(after[walletIndex].lamports);
  if(debit>BigInt(contract.amount)+BigInt(fee.value)+rent)throw Error('EXCESS_SOL_DEBIT');
 }else if(outputDelta+BigInt(fee.value)+rent<BigInt(order.otherAmountThreshold))throw Error('SOL_PROCEEDS_BELOW_THRESHOLD');
 return {validated:true,wallet:WALLET,side:contract.side,input_mint:contract.inputMint,output_mint:contract.outputMint,input_amount:String(contract.amount),observed_output_delta:outputDelta.toString(),lookup_tables_resolved:tables.length,route:checked.routeName,network_fee_lamports:fee.value,rent_recovery_accounts:newRentAccounts,rent_recovery_scope:'Owner and close authority checked; tokens must be sold or burned before closing. Recovery is not guaranteed.',validated_at:Date.now(),transaction};
}

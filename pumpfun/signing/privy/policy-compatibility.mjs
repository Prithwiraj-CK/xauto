// Privy cannot resolve address conditions against ALT-loaded addresses.
// Reject incompatible quotes before requesting any signature; never broaden policy.
import {VersionedTransaction} from '@solana/web3.js';
import {getAssociatedTokenAddressSync,TOKEN_PROGRAM_ID,TOKEN_2022_PROGRAM_ID} from '@solana/spl-token';
import {PublicKey} from '@solana/web3.js';
import {WALLET,SOL,JUP} from './validate-transaction.mjs';
import {decodeRoute} from './route-decoder.mjs';
const wsol=getAssociatedTokenAddressSync(new PublicKey(SOL),new PublicKey(WALLET)).toBase58();
export function assertPolicyCompatible(encoded,side){
 if(!['buy','sell'].includes(side))throw Error('POLICY_SIDE_REQUIRED');
 const message=VersionedTransaction.deserialize(Buffer.from(encoded,'base64')).message;
 const keys=message.staticAccountKeys,staticAt=(ix,index,expected)=>{
  const key=keys[ix.accountKeyIndexes[index]];
  if(!key||key.toBase58()!==expected)throw Error('POLICY_ADDRESS_NOT_STATIC_OR_MISMATCHED');
 };
 let routes=0;
 for(const ix of message.compiledInstructions){
  const program=keys[ix.programIdIndex]?.toBase58(),data=Buffer.from(ix.data);
  if(program===JUP){
   if(decodeRoute(data).name!=='routeV2')throw Error('ROUTE_NOT_IN_REVIEWED_POLICY');
   staticAt(ix,0,WALLET);staticAt(ix,side==='buy'?1:2,wsol);routes++;
  }else if(program==='11111111111111111111111111111111'&&data.length>=4&&data.readUInt32LE(0)===2){
   staticAt(ix,0,WALLET);staticAt(ix,1,wsol);
  }else if([TOKEN_PROGRAM_ID.toBase58(),TOKEN_2022_PROGRAM_ID.toBase58()].includes(program)&&data[0]===9){
   staticAt(ix,1,WALLET);staticAt(ix,2,WALLET);
  }
 }
 if(routes!==1)throw Error('ONE_POLICY_COMPATIBLE_ROUTE_REQUIRED');return true;
}

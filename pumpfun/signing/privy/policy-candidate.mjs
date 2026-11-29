// Generates a review artifact only. No credentials, provider writes or grants.
import {readFileSync} from 'node:fs';
import {TOKEN_PROGRAM_ID,TOKEN_2022_PROGRAM_ID,ASSOCIATED_TOKEN_PROGRAM_ID,getAssociatedTokenAddressSync} from '@solana/spl-token';
import {PublicKey} from '@solana/web3.js';
import {WALLET,SOL,JUP} from './validate-transaction.mjs';
const raw=JSON.parse(readFileSync(new URL('./jupiter-onchain-idl.json',import.meta.url)));
const strip=v=>Array.isArray(v)?v.map(strip):v&&typeof v==='object'?Object.fromEntries(Object.entries(v).filter(([k])=>!['docs','metadata','errors','events','constants'].includes(k)).map(([k,v])=>[k,strip(v)])):v;
export function routeIdl(){
 const instruction=raw.instructions.find(i=>i.name==='route_v2');
 const needed=new Set();
 function scan(v){
  if(!v||typeof v!=='object')return;
  if(v.defined){const name=typeof v.defined==='string'?v.defined:v.defined.name;if(!needed.has(name)){needed.add(name);const t=raw.types.find(t=>t.name===name);if(!t)throw Error('UNKNOWN_IDL_TYPE');scan(t);}}
  for(const child of Object.values(v))if(typeof child==='object')scan(child);
 }
 scan(instruction);
 const idl=strip({address:JUP,instructions:[instruction],types:raw.types.filter(t=>needed.has(t.name))});
 if(Buffer.byteLength(JSON.stringify(idl))>32768)throw Error('IDL_TOO_LARGE');return idl;
}
const condition=(field_source,field,operator,value)=>({field_source,field,operator,value});
const program=id=>condition('solana_program_instruction','programId','eq',id);
const tokenPrograms=[TOKEN_PROGRAM_ID.toBase58(),TOKEN_2022_PROGRAM_ID.toBase58()];
const rule=(name,conditions)=>({name,method:'signTransaction',conditions,action:'ALLOW'});
export function policyCandidate(){
 const idl=routeIdl(),wsol=getAssociatedTokenAddressSync(new PublicKey(SOL),new PublicKey(WALLET)).toBase58();
 const account=(name,value)=>({...condition('solana_instruction_data','route_v2.accounts.'+name,'eq',value),idl});
 const policy={version:'1.0',name:'REVIEW ONLY — Sinclair Jupiter route_v2',chain_type:'solana',rules:[
  ...['exportPrivateKey','exportSeedPhrase','signMessage'].map(method=>({name:'Deny '+method,method,conditions:[],action:'DENY'})),
  rule('Compute budget only',[program('ComputeBudget111111111111111111111111111111')]),
  rule('ATA creation; app ownership validation',[program(ASSOCIATED_TOKEN_PROGRAM_ID.toBase58())]),
  rule('Fund only own WSOL account',[program('11111111111111111111111111111111'),condition('solana_system_program_instruction','instructionName','eq','Transfer'),condition('solana_system_program_instruction','Transfer.from','eq',WALLET),condition('solana_system_program_instruction','Transfer.to','eq',wsol)]),
  rule('Sync native only',[condition('solana_program_instruction','programId','in',tokenPrograms),condition('solana_token_program_instruction','instructionName','eq','SyncNative')]),
  rule('Close token account only back to wallet',[condition('solana_program_instruction','programId','in',tokenPrograms),condition('solana_token_program_instruction','instructionName','eq','CloseAccount'),condition('solana_token_program_instruction','CloseAccount.destination','eq',WALLET),condition('solana_token_program_instruction','CloseAccount.authority','eq',WALLET)]),
  rule('Jupiter buy; app checks output',[program(JUP),account('user_transfer_authority',WALLET),account('user_source_token_account',wsol)]),
  rule('Jupiter sell; app checks source',[program(JUP),account('user_transfer_authority',WALLET),account('user_destination_token_account',wsol)])
 ]};
 const bytes=policy.rules.flatMap(r=>r.conditions).filter(c=>c.idl).reduce((sum,c)=>sum+Buffer.byteLength(JSON.stringify(c.idl)),0);
 if(bytes>131072)throw Error('POLICY_IDLS_TOO_LARGE');
 return {policy,review:{ready_for_delegation:false,idl_bytes_per_condition:Buffer.byteLength(JSON.stringify(idl)),combined_idl_bytes:bytes,
  limitations:[
   'Not a provider-enforced $2 or $30/day cap. USD sizing and daily count are enforced by the local execution database and validator.',
   'Buy output destination, sell source quantity and associated-account ownership still require the local validator. This policy alone does not protect against misuse of bot credentials.',
   'Address conditions reject transactions if the relevant account is in an ALT. No fallback broad policy is allowed.',
   'Only route_v2 is included; other Jupiter route variants are denied.',
   'No fee/slippage cap was added, per owner choice. Rent refunds are not implemented or guaranteed.',
   'Schema acceptance by Privy is not an execution or security enforcement test. Do not attach without owner review.'
  ]}};
}

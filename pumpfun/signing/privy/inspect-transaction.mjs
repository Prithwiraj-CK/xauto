// Read-only Solana wire summary. NOT a transaction safety validator or signer.
import {base58} from '@scure/base';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const EXPECTED='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
export function inspectTransaction(encoded){
 const bytes=Buffer.from(encoded,'base64');let offset=0;
 const take=n=>{if(!Number.isSafeInteger(n)||n<0||offset+n>bytes.length)throw Error('TRUNCATED_TRANSACTION');const out=bytes.subarray(offset,offset+n);offset+=n;return out;};
 const byte=()=>take(1)[0];
 const short=()=>{let result=0;for(let n=0;n<3;n++){const b=byte();result+=(b&127)*2**(7*n);if(!(b&128)){if(result>65535)throw Error('INVALID_SHORTVEC');return result;}}throw Error('INVALID_SHORTVEC');};
 const signatures=short();take(signatures*64);const prefix=byte();let version='legacy',required;
 if(prefix&128){version=prefix&127;if(version!==0)throw Error('UNSUPPORTED_TRANSACTION_VERSION');required=byte();}else required=prefix;
 const readonlySigned=byte(),readonlyUnsigned=byte(),keyCount=short();
 if(signatures!==required||required>keyCount||readonlySigned>required||readonlyUnsigned>keyCount-required)throw Error('INVALID_HEADER');
 const keys=[];for(let i=0;i<keyCount;i++)keys.push(base58.encode(take(32)));take(32);
 const count=short(),indices=[];for(let i=0;i<count;i++){indices.push(byte());take(short());take(short());}
 let lookupCount=0;
 if(version===0){lookupCount=short();for(let i=0;i<lookupCount;i++){take(32);take(short());take(short());}}
 if(offset!==bytes.length)throw Error('TRAILING_TRANSACTION_BYTES');
 return {transaction_version:version,required_signatures:required,payer_matches:keys[0]===EXPECTED,
  static_program_ids:[...new Set(indices.filter(i=>i<keys.length).map(i=>keys[i]))],
  unresolved_program_instructions:indices.filter(i=>i>=keys.length).length,
  lookup_table_count:lookupCount,instruction_count:count,
  transaction_validated:false,signing_allowed:false};
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{const order=JSON.parse(readFileSync(process.argv[2],'utf8'));console.log(JSON.stringify(inspectTransaction(order.transaction),null,2));}
 catch{console.error('Cannot inspect unsigned transaction');process.exitCode=1;}
}

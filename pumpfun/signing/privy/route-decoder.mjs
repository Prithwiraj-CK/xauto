import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const idl=JSON.parse(readFileSync(new URL('./jupiter-onchain-idl.json',import.meta.url),'utf8'));
const definitions=new Map(idl.types.map(t=>[t.name,t.type]));
const snake=name=>name.replace(/[A-Z]/g,m=>'_'+m.toLowerCase());
const camel=name=>name.replace(/_([a-z])/g,(_,c)=>c.toUpperCase());
export const routeSpecs=idl.instructions.filter(i=>['route','shared_accounts_route','route_v2','shared_accounts_route_v2'].includes(i.name));
export function decodeRoute(data){
 data=Buffer.from(data);let offset=8;
 const spec=routeSpecs.find(s=>Buffer.from(s.discriminator??createHash('sha256').update('global:'+snake(s.name)).digest().subarray(0,8)).equals(data.subarray(0,8)));
 if(!spec)throw Error('UNSUPPORTED_JUPITER_INSTRUCTION');
 const take=n=>{if(n<0||offset+n>data.length)throw Error('TRUNCATED_ROUTE');const b=data.subarray(offset,offset+n);offset+=n;return b;};
 function decode(type,depth=0){
  if(depth>20)throw Error('ROUTE_RECURSION_LIMIT');
  if(typeof type==='string'){
   if(type==='bool'){const n=take(1)[0];if(n>1)throw Error('INVALID_BOOLEAN');return !!n;}
   if(/^u(8|16|32|64|128)$/.test(type)){const n=Number(type.slice(1))/8,b=take(n);let v=0n;for(let i=n-1;i>=0;i--)v=v*256n+BigInt(b[i]);return n<=4?Number(v):v;}
   throw Error('UNSUPPORTED_IDL_TYPE');
  }
  if(type.defined)return decode(definitions.get(typeof type.defined==='string'?type.defined:type.defined.name),depth+1);
  if(type.vec){const n=decode('u32');if(n>128)throw Error('ROUTE_VECTOR_LIMIT');return Array.from({length:n},()=>decode(type.vec,depth+1));}
  if(type.array)return Array.from({length:type.array[1]},()=>decode(type.array[0],depth+1));
  if(type.option){const tag=decode('u8');if(tag>1)throw Error('INVALID_OPTION');return tag?decode(type.option,depth+1):null;}
  if(type.kind==='struct')return Object.fromEntries(type.fields.map(f=>[f.name,decode(f.type,depth+1)]));
  if(type.kind==='enum'){
   const variant=type.variants[decode('u8')];if(!variant)throw Error('UNSUPPORTED_ROUTE_VARIANT');
   return {variant:variant.name,fields:(variant.fields??[]).map(f=>decode(f.type??f,depth+1))};
  }
  throw Error('UNSUPPORTED_IDL_TYPE');
 }
 const args=Object.fromEntries(spec.args.map(a=>[camel(a.name),decode(a.type)]));
 if(offset!==data.length)throw Error('TRAILING_ROUTE_BYTES');
 return {name:camel(spec.name),args,accounts:spec.accounts.map(a=>camel(a.name))};
}

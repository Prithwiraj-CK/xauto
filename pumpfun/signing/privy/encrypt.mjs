// Browser-only plaintext processing. No network or storage APIs in this module.
import {CipherSuite,DhkemP256HkdfSha256,HkdfSha256} from '@hpke/core';
import {Chacha20Poly1305} from '@hpke/chacha20poly1305';
import {base58,base64} from '@scure/base';
import {ed25519} from '@noble/curves/ed25519.js';
export const EXPECTED='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
export function suite(){return new CipherSuite({kem:new DhkemP256HkdfSha256(),kdf:new HkdfSha256(),aead:new Chacha20Poly1305()});}
export async function encryptForPrivy(text,publicKey,expected=EXPECTED){
 let key;
 try{
  if(typeof text!=='string'||text.length<80||text.length>100)throw Error('INVALID_KEY');
  key=base58.decode(text.trim());
  if(key.length!==64)throw Error('INVALID_KEY');
  const derived=ed25519.getPublicKey(key.subarray(0,32));
  if(base58.encode(derived)!==expected||!derived.every((b,i)=>b===key[i+32]))throw Error('ADDRESS_MISMATCH');
  const s=suite(),pub=await s.kem.deserializePublicKey(base64.decode(publicKey).buffer);
  const ctx=await s.createSenderContext({recipientPublicKey:pub});
  const ciphertext=await ctx.seal(key.buffer);
  return {ciphertext:base64.encode(new Uint8Array(ciphertext)),encapsulated_key:base64.encode(new Uint8Array(ctx.enc))};
 }finally{key?.fill(0);text='';}
}

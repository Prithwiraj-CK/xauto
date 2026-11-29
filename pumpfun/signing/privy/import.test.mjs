import test from 'node:test';
import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import {base58,base64} from '@scure/base';
import {ed25519} from '@noble/curves/ed25519.js';
import {encryptForPrivy,suite} from './encrypt.mjs';
import {allowedRequest,encryptedBody,isDenyPolicy,DENY_POLICY,importPayload} from './import-server.mjs';

test('HPKE round trip preserves a synthetic 64-byte test key',async()=>{
 const seed=randomBytes(32),pub=ed25519.getPublicKey(seed),synthetic=new Uint8Array([...seed,...pub]);
 const s=suite(),pair=await s.kem.generateKeyPair();
 const encryptionPublicKey=base64.encode(new Uint8Array(await s.kem.serializePublicKey(pair.publicKey)));
 const encrypted=await encryptForPrivy(base58.encode(synthetic),encryptionPublicKey,base58.encode(pub));
 assert.ok(encryptedBody(encrypted));
 const receiver=await s.createRecipientContext({recipientKey:pair.privateKey,enc:base64.decode(encrypted.encapsulated_key)});
 const decrypted=new Uint8Array(await receiver.open(base64.decode(encrypted.ciphertext)));
 assert.deepEqual(decrypted,synthetic);decrypted.fill(0);synthetic.fill(0);seed.fill(0);
});
test('wrong wallet is rejected before encryption',async()=>{
 const seed=randomBytes(32),key=new Uint8Array([...seed,...ed25519.getPublicKey(seed)]);
 await assert.rejects(encryptForPrivy(base58.encode(key),'invalid'),/ADDRESS_MISMATCH/);key.fill(0);seed.fill(0);
});
test('plaintext fields and extra address overrides never enter submission',()=>{
 assert.equal(encryptedBody({private_key:'synthetic-not-a-key'}),false);
 const encrypted={ciphertext:Buffer.alloc(80).toString('base64'),encapsulated_key:Buffer.alloc(65).toString('base64')};
 assert.equal(encryptedBody(encrypted),true);
 assert.equal(encryptedBody({...encrypted,address:'another-wallet'}),false);
 assert.equal(encryptedBody({...encrypted,private_key:'synthetic-not-a-key'}),false);
});
test('cross-origin, DNS rebinding and missing-CSRF requests are rejected',()=>{
 const req={headers:{host:'127.0.0.1:8789',origin:'http://127.0.0.1:8789','x-setup-csrf':'test-token','content-type':'application/json'}};
 assert.equal(allowedRequest(req,'test-token'),true);
 for(const [field,value] of [['host','evil.example:8789'],['origin','https://evil.example'],['x-setup-csrf','wrong']])assert.equal(allowedRequest({headers:{...req.headers,[field]:value}},'test-token'),false);
});
test('setup policy must deny every method without conditions',()=>{
 assert.ok(isDenyPolicy(DENY_POLICY));
 assert.equal(isDenyPolicy({...DENY_POLICY,rules:[{...DENY_POLICY.rules[0],action:'ALLOW'}]}),false);
 assert.equal(isDenyPolicy({...DENY_POLICY,rules:[...DENY_POLICY.rules,{method:'signTransaction',action:'ALLOW',conditions:[]}]}),false);
});

test('import requires an owner in the initial encrypted submission',()=>{
 const body={ciphertext:Buffer.alloc(80).toString('base64'),encapsulated_key:Buffer.alloc(65).toString('base64')};
 for(const owner of [undefined,null,'',' '])assert.throws(()=>importPayload(body,'deny-policy',owner),/owner/);
 const payload=importPayload(body,'deny-policy','verified-owner');
 assert.equal(payload.owner_id,'verified-owner');
 assert.deepEqual(payload.policy_ids,['deny-policy']);
 assert.deepEqual(payload.additional_signers,[]);
 assert.equal('private_key' in payload.wallet,false);
});

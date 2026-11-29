import test from 'node:test';
import assert from 'node:assert/strict';
import {policyCandidate,routeIdl} from './policy-candidate.mjs';
import {JUP,WALLET} from './validate-transaction.mjs';
import {policyFingerprint} from './transport.mjs';
test('review policy preserves complete route_v2 instruction and referenced types within Privy size limits',()=>{
 const idl=routeIdl(),candidate=policyCandidate();
 assert.deepEqual(idl.instructions.map(x=>x.name),['route_v2']);
 assert.equal(idl.instructions[0].accounts[0].name,'user_transfer_authority');
 assert.equal(idl.instructions[0].args.find(x=>x.name==='route_plan').type.vec.defined.name,'RoutePlanStepV2');
 assert.ok(idl.types.some(t=>t.name==='RoutePlanStepV2'));
 assert.ok(candidate.review.idl_bytes_per_condition<=32768);assert.ok(candidate.review.combined_idl_bytes<=131072);
 assert.equal(candidate.review.ready_for_delegation,false);
});
test('provider ordering and generated IDs do not change permission identity; a destination change does',()=>{
 const policy={owner_id:'owner',...policyCandidate().policy};
 const reordered=structuredClone(policy);reordered.rules.reverse();for(const r of reordered.rules){r.conditions.reverse();r.id='provider-id';}
 assert.equal(policyFingerprint(policy),policyFingerprint(reordered));
 reordered.rules.find(r=>r.conditions.some(c=>c.field==='Transfer.to')).conditions.find(c=>c.field==='Transfer.to').value='another-recipient';
 assert.notEqual(policyFingerprint(policy),policyFingerprint(reordered));
});
test('all Jupiter rules bind the real program and wallet authority; no export or message allowance',()=>{
 const {policy}=policyCandidate();
 for(const r of policy.rules.filter(r=>r.conditions.some(c=>c.idl))){
  assert.ok(r.conditions.some(c=>c.field==='programId'&&c.value===JUP));
  assert.ok(r.conditions.some(c=>c.field==='route_v2.accounts.user_transfer_authority'&&c.value===WALLET));
 }
 for(const method of ['exportPrivateKey','exportSeedPhrase','signMessage'])assert.ok(policy.rules.some(r=>r.method===method&&r.action==='DENY'));
 assert.equal(policy.rules.some(r=>r.method==='*'&&r.action==='ALLOW'),false);
 assert.equal(policy.rules.some(r=>r.method==='signAndSendTransaction'&&r.action==='ALLOW'),false);
 assert.ok(policy.rules.every(r=>r.name.length<50));
});

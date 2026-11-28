import {test} from 'node:test';import assert from 'node:assert/strict';
import {allowedRequest,encryptedBody} from './import-server.mjs';
test('setup requires exact localhost host, origin, content type and nonce',()=>{
 const h={host:'127.0.0.1:8788',origin:'http://127.0.0.1:8788','content-type':'application/json','x-setup-csrf':'fixture'};
 assert.equal(allowedRequest({headers:h},'fixture'),true);
 for(const field of Object.keys(h)){assert.equal(allowedRequest({headers:{...h,[field]:'wrong'}},'fixture'),false);}
});
test('reject plain wallet material and unexpected fields',()=>{
 assert.equal(encryptedBody({privateKey:'sensitive'}),false);
 assert.equal(encryptedBody({encryptedBundle:'a'.repeat(88)}),false);
 assert.equal(encryptedBody({encryptedBundle:'a'.repeat(300),privateKey:'sensitive'}),false);
 assert.equal(encryptedBody({encryptedBundle:'a'.repeat(300)}),true);
 assert.equal(encryptedBody({encryptedBundle:'a'.repeat(262145)}),false);
});

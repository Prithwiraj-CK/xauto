import test from 'node:test';import assert from 'node:assert/strict';import {readFileSync} from 'node:fs';import vm from 'node:vm';
const dir=new URL('../../pump-extension/',import.meta.url);
test('connector has no Google, cookies, debugger or all-sites permission',()=>{
 const m=JSON.parse(readFileSync(new URL('manifest.json',dir)));
 assert.deepEqual(m.permissions,['storage']);
 assert.deepEqual(m.host_permissions,['https://pump.fun/*','http://127.0.0.1/*']);
 assert.deepEqual(m.content_scripts[0].matches,['https://pump.fun/*']);
 assert.equal(m.externally_connectable,undefined);
});
test('messages from an unconnected tab cannot invoke the local broker',async()=>{
 let listener,calls=0;
 const chrome={runtime:{id:'fixture',onMessage:{addListener:f=>listener=f}},storage:{local:{get:async()=>({connectedTab:1})}}};
 vm.runInNewContext(readFileSync(new URL('background.js',dir),'utf8'),{chrome,fetch:async()=>{calls++;throw Error('UNEXPECTED_NETWORK');}});
 const reply=await new Promise(resolve=>listener({type:'tick',identity:{account:'Sinclair6969'}},{id:'fixture',tab:{id:2,url:'https://pump.fun/profile/Sinclair6969'}},resolve));
 assert.equal(reply.error,'UNCONNECTED_TAB');assert.equal(calls,0);
});

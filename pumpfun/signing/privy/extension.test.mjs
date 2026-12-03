import test from 'node:test';import assert from 'node:assert/strict';import {readFileSync} from 'node:fs';import vm from 'node:vm';
const dir=new URL('../../pump-extension/',import.meta.url);
test('connector has no Google, cookies, debugger or all-sites permission',()=>{
 const m=JSON.parse(readFileSync(new URL('manifest.json',dir)));
 assert.deepEqual(m.permissions,['storage']);
 assert.deepEqual(m.host_permissions,['https://pump.fun/*','https://pbs.twimg.com/*','http://127.0.0.1/*']);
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

test('eligible holder with the standard $1 notice reaches submission preparation',async()=>{
 let filled='',submitting=false;
 const submit={textContent:'Call $inu',disabled:false,getClientRects:()=>[{}]};
 const dialog={textContent:'Add your callout',innerText:'Add your callout. Posting a callout requires holding $1 of $inu.',getClientRects:()=>[{}],
  querySelector:()=>field,querySelectorAll:()=>[submit]};
 const header={getClientRects:()=>[{}],getAttribute:k=>k==='aria-label'?'View profile':k==='href'?'/profile/Sinclair6969':null};
 const call={textContent:'Callout',getClientRects:()=>[{}],click:()=>{}};
 const create={textContent:'Create',getClientRects:()=>[{}],click:()=>{}};
 class Area{dispatchEvent(){}}
 Object.defineProperty(Area.prototype,'value',{set(v){filled=v;}});
 const field=new Area();
 const document={images:[],querySelector:q=>q.startsWith('[role=')?null:({}),querySelectorAll:q=>q==='a[href]'?[header]:q==='[role="dialog"]'?[dialog]:[create,call]};
 const chrome={runtime:{sendMessage:async m=>{if(m.type==='submitting'){submitting=true;return {error:'TEST_STOP_BEFORE_POST'};}return {};}}};
 let code=readFileSync(new URL('content.js',dir),'utf8').replace('setInterval(tick,5000);tick();','globalThis.runWork=work;');
 const sandbox={chrome,document,HTMLTextAreaElement:Area,Event:class{},location:{pathname:'/coin/mint'},setTimeout};
 vm.createContext(sandbox);vm.runInContext(code,sandbox);
 await assert.rejects(sandbox.runWork({phase:'prepare',mint:'mint',signal_id:'signal',draft:'attributed source draft'}),/TEST_STOP_BEFORE_POST/);
 assert.equal(filled,'attributed source draft');assert.equal(submitting,true);
});
test('published profile list item is verified without clicking submit again',async()=>{
 const calls=[];
 const card={textContent:'fixture thesis',innerText:'fixture thesis',querySelectorAll:()=>[]};
 const document={querySelectorAll:selector=>selector==='article,li'?[card]:[],images:[]};
 const chrome={runtime:{sendMessage:async m=>{calls.push(m.type);return {url:'verified-existing-post'};}}};
 const code=readFileSync(new URL('content.js',dir),'utf8').replace('setInterval(tick,5000);tick();','globalThis.runWork=work;');
 const sandbox={chrome,document,location:{pathname:'/profile/Sinclair6969'},setTimeout};
 vm.createContext(sandbox);vm.runInContext(code,sandbox);
 await sandbox.runWork({phase:'verify',draft:'fixture thesis',signal_id:'fixture',mint:'mint'});
 assert.deepEqual(calls,['receipt']);
});
test('Account label recognizes only the same signed-in profile; old and wrong identities remain checked',()=>{
 const code=readFileSync(new URL('content.js',dir),'utf8').replace('setInterval(tick,5000);tick();','globalThis.readIdentity=identity;');
 for(const [label,href,visible,expected] of [
  ['Account','/profile/Sinclair6969',true,'Sinclair6969'],
  ['View profile','/profile/Sinclair6969',true,'Sinclair6969'],
  ['Account','/profile/somebodyelse',true,null],
  ['Account','/profile/Sinclair6969',false,null],
  ['Some other link','/profile/Sinclair6969',true,null]]){
  const header={getClientRects:()=>visible?[{}]:[],getAttribute:key=>key==='href'?href:key==='aria-label'?label:null};
  const sandbox={chrome:{},document:{images:[],querySelector:()=>null,querySelectorAll:()=>[header]},location:{pathname:'/profile/Sinclair6969'},setTimeout};
  vm.createContext(sandbox);vm.runInContext(code,sandbox);assert.equal(sandbox.readIdentity().account,expected);
 }
});
test('new Pump layout requires wallet ownership controls or the signed-in Account dialog',()=>{
 const wallet='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
 const code=readFileSync(new URL('content.js',dir),'utf8').replace('setInterval(tick,5000);tick();','globalThis.readIdentity=identity;');
 function read({ownWallet=false,edit=false,menuHref=null,menuName='@Sinclair6969'}){
  const visible={getClientRects:()=>[{}]},link={...visible,textContent:menuName,getAttribute:k=>k==='href'?menuHref:null};
  const menu=menuHref?{querySelectorAll:()=>[link]}:null;
  const document={images:ownWallet?[{...visible,alt:wallet+"'s profile picture"}]:[],querySelector:()=>menu,
   querySelectorAll:q=>q==='a[href]'?[]:edit?[{...visible,textContent:'Edit profile'}]:[]};
  const sandbox={chrome:{},document,location:{pathname:'/profile/Sinclair6969'},setTimeout};
  vm.createContext(sandbox);vm.runInContext(code,sandbox);return sandbox.readIdentity();
 }
 assert.equal(read({ownWallet:true,edit:true}).account,'Sinclair6969');
 assert.equal(read({ownWallet:true}).account,null);
 assert.equal(read({edit:true}).account,null);
 assert.equal(read({menuHref:'/profile/Sinclair6969'}).account,'Sinclair6969');
 assert.equal(read({menuHref:'/profile/Sinclair6969',menuName:'Sinclair69696RP9…noHL'}).account,'Sinclair6969');
 assert.equal(read({menuHref:'/profile/somebodyelse',menuName:'Sinclair69696RP9…noHL'}).account,null);
 assert.equal(read({menuHref:'/profile/somebodyelse'}).account,null);
 assert.equal(read({menuHref:'/profile/Sinclair6969',menuName:'@somebodyelse'}).account,null);
});
test('coin page recognizes signed-in topbar avatar after hydration and rejects other users',async()=>{
 const code=readFileSync(new URL('content.js',dir),'utf8').replace('setInterval(tick,5000);tick();','globalThis.check=checkedIdentity;');
 let hydrated=false;setTimeout(()=>{hydrated=true;},10);
 const visible={getClientRects:()=>[{}]};
 const document={images:[],querySelector:()=>null,querySelectorAll:q=>{
  if(q==='header button img,nav button img')return hydrated?[{...visible,alt:'Sinclair6969'}]:[];
  return [];
 }};
 const sandbox={chrome:{},document,location:{pathname:'/coin/FfpFYBVWHHHmAvh67A1xrQxZNGvURSvMzUjyFNPfLoat'},setTimeout};
 vm.createContext(sandbox);vm.runInContext(code,sandbox);
 assert.equal((await sandbox.check(true)).account,'Sinclair6969');
 const wrongDoc={images:[],querySelector:()=>null,querySelectorAll:q=>q==='header button img,nav button img'?[{...visible,alt:'somebodyelse'}]:[]};
 const sandbox2={chrome:{},document:wrongDoc,location:{pathname:'/coin/FfpFYBVWHHHmAvh67A1xrQxZNGvURSvMzUjyFNPfLoat'},setTimeout};
 vm.createContext(sandbox2);vm.runInContext(code,sandbox2);
 assert.equal((await sandbox2.check(false)).account,null);
});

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
 vm.runInNewContext(readFileSync(new URL('background.js',dir),'utf8'),{chrome,URL,AbortController,setTimeout,clearTimeout,fetch:async()=>{calls++;throw Error('UNEXPECTED_NETWORK');}});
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
  const sandbox={chrome:{},document:{images:[],querySelector:()=>null,querySelectorAll:q=>q==='a[href]'?[header]:[]},location:{pathname:'/profile/Sinclair6969'},setTimeout};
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
   querySelectorAll:q=>q==='button,[role="menuitem"],[role="button"],a'&&edit?[{...visible,textContent:'Edit profile'}]:[]};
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

function portfolioFixture({href='/profile/Sinclair6969',label='Portfolio$0.00',linkVisible=true,badgeVisible=true,badgeLabel='Connected with Pump wallet · Google',controlVisible=true}={}){
 const shown={getClientRects:()=>[{}]};
 const link={textContent:label,getClientRects:()=>linkVisible?[{}]:[],getAttribute:k=>k==='href'?href:null};
 const badge={getClientRects:()=>badgeVisible?[{}]:[],getAttribute:k=>k==='aria-label'?badgeLabel:null};
 const control={getClientRects:()=>controlVisible?[{}]:[],querySelector:()=>badge,click:()=>{throw Error('ACCOUNT_MENU_MUST_NOT_BE_NEEDED');}};
 return {images:[],querySelector:()=>null,querySelectorAll:q=>{
  if(q==='a[href]')return [link];
  if(q==='header a[data-testid="topbar-wallet-positions-link"],nav a[data-testid="topbar-wallet-positions-link"]')return [link];
  if(q==='button[aria-label="Account"],[role="button"][aria-label="Account"]')return [control];
  return [];
 }};
}
function connectorSandbox(document,extra={}){
 const code=readFileSync(new URL('content.js',dir),'utf8').replace('setInterval(tick,5000);tick();','globalThis.readIdentity=identity;globalThis.runWork=work;');
 const sandbox={chrome:{},document,location:{pathname:'/coin/HUNVfzysgYuRPj6AGvt71qMqsXcTjXX6QR5YR2qQpump'},setTimeout,...extra};
 vm.createContext(sandbox);vm.runInContext(code,sandbox);return sandbox;
}
test('real coin-page Portfolio evidence verifies the signed-in user without opening Account',()=>{
 const sandbox=connectorSandbox(portfolioFixture());
 assert.equal(sandbox.readIdentity().account,'Sinclair6969');
 assert.equal(sandbox.readIdentity().wallet,null); // Do not invent wallet proof from a profile name.
});
test('Portfolio identity rejects another user, hidden UI, missing connection and misleading labels',()=>{
 for(const config of [{href:'/profile/another-user'},{linkVisible:false},{badgeVisible:false},{controlVisible:false},{badgeLabel:'Sign in'},{label:'Sinclair6969'}]){
  assert.equal(connectorSandbox(portfolioFixture(config)).readIdentity().account,null,JSON.stringify(config));
 }
});
test('coin-page task with the live Portfolio layout reaches preparation without account-menu clicks',async()=>{
 const document=portfolioFixture(),oldQuery=document.querySelectorAll;let filled='',prepared=false;
 class Area{dispatchEvent(){}}
 Object.defineProperty(Area.prototype,'value',{set(v){filled=v;}});
 const field=new Area(),visible={getClientRects:()=>[{}]};
 const submit={...visible,textContent:'Call $HUN',disabled:false};
 const dialog={...visible,textContent:'Add your callout',querySelector:()=>field,querySelectorAll:q=>q==='a[href]'?[]:[submit]};
 const trigger={...visible,click:()=>{}};
 document.querySelector=q=>q.startsWith('a[href="https://solscan.io/')?{}:q==='[data-testid="create-callout-upsell-trigger"]'?trigger:null;
 document.querySelectorAll=q=>q==='[role="dialog"]'?[dialog]:oldQuery(q);
 const sandbox=connectorSandbox(document,{HTMLTextAreaElement:Area,Event:class{},chrome:{runtime:{sendMessage:async m=>{
  if(m.type==='submitting'){prepared=true;return {error:'TEST_STOP_BEFORE_POST'};}return {};
 }}}});
 await assert.rejects(sandbox.runWork({phase:'prepare',mint:'HUNVfzysgYuRPj6AGvt71qMqsXcTjXX6QR5YR2qQpump',signal_id:'fixture',draft:'A grounded coin-focused fixture thesis.'}),/TEST_STOP_BEFORE_POST/);
 assert.equal(prepared,true);assert.equal(filled,'A grounded coin-focused fixture thesis.');
});

function bindingFixture({connectedTab=1,pendingTask,liveTabs=[]}={}){
 let listener;const state={connectedTab,pendingTask},calls=[];
 const chrome={runtime:{id:'fixture',getManifest:()=>({version:'0.1.9'}),onMessage:{addListener:f=>listener=f}},
  storage:{local:{get:async()=>({...state}),set:async v=>Object.assign(state,v)}},
  tabs:{get:async id=>{if(liveTabs.includes(id))return {id};throw Error('No tab with id');}}};
 const fetch=async (url,options)=>{calls.push({url,body:options?.body});return {ok:true,json:async()=>url.endsWith('/extension/bootstrap')?{csrf:'fixture-nonce'}:{task:null}};};
 vm.runInNewContext(readFileSync(new URL('background.js',dir),'utf8'),{chrome,fetch,URL,Date,AbortController,setTimeout,clearTimeout});
 return {state,calls,send:(id,identity,overrides={})=>new Promise(resolve=>listener({type:'tick',identity,...overrides.message},{id:'fixture',tab:{id,url:'https://pump.fun/profile/Sinclair6969?tab=closed'},...overrides.sender},resolve))};
}
const ownProfileIdentity={account:'Sinclair6969',wallet:'6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL'};
test('closed connected tab recovers on a replacement with exact profile and wallet proof',async()=>{
 const f=bindingFixture();const r=await f.send(2,ownProfileIdentity);
 assert.equal(r.error,undefined);assert.equal(f.state.connectedTab,2);
 assert.equal(f.state.lastConnectionRecovery.reason,'closed_tab_replaced');
 assert.equal(f.calls.filter(x=>x.url.endsWith('/extension/tick')).length,1);
});
test('automatic reconnect cannot take over a live tab, start a first connection or resume a pending post',async()=>{
 for(const options of [{liveTabs:[1]},{connectedTab:null},{pendingTask:{signal_id:'pending',phase:'submitting'}},{pendingTask:{signal_id:'pending',phase:'prepare'}}]){
  const f=bindingFixture(options),prior=f.state.connectedTab;const r=await f.send(2,ownProfileIdentity);
  assert.equal(r.error,'UNCONNECTED_TAB');assert.equal(f.state.connectedTab,prior);assert.equal(f.calls.length,0);
 }
});
test('replacement tab recovery rejects wrong accounts, wrong wallets, coin pages and other origins',async()=>{
 for(const [identity,overrides] of [
  [{...ownProfileIdentity,account:'another-user'},{}],
  [{...ownProfileIdentity,wallet:null},{}],
  [{...ownProfileIdentity,wallet:'another-wallet'},{}],
  [ownProfileIdentity,{sender:{tab:{id:2,url:'https://pump.fun/coin/somecoin'}}}],
  [ownProfileIdentity,{sender:{tab:{id:2,url:'https://evil.example/profile/Sinclair6969'}}}],
  [ownProfileIdentity,{sender:{id:'another-extension',tab:{id:2,url:'https://pump.fun/profile/Sinclair6969'}}}],
  [ownProfileIdentity,{message:{type:'submitting',signal_id:'pending'}}]
 ]){
  const f=bindingFixture();assert.equal((await f.send(2,identity,overrides)).error,'UNCONNECTED_TAB');
  assert.equal(f.state.connectedTab,1);assert.equal(f.calls.length,0);
 }
});
test('concurrent replacement tabs cannot both become the connected publisher',async()=>{
 const f=bindingFixture({liveTabs:[2,3]});
 const results=await Promise.all([f.send(2,ownProfileIdentity),f.send(3,ownProfileIdentity)]);
 assert.equal(results.filter(x=>!x.error).length,1);assert.equal(f.state.connectedTab,2);
 assert.equal(f.calls.filter(x=>x.url.endsWith('/extension/tick')).length,1);
});

test('original post media is placed in the composer before submission preparation',async()=>{
 const document=portfolioFixture(),oldQuery=document.querySelectorAll,calls=[];
 class Area{dispatchEvent(){}}
 Object.defineProperty(Area.prototype,'value',{set(){}});
 const field=new Area(),visible={getClientRects:()=>[{}]},fileInput={dispatchEvent:e=>calls.push(e.type)};
 const submit={...visible,textContent:'Call $MEME',disabled:false};
 const dialog={...visible,textContent:'Add your callout',querySelector:q=>q==='input[type="file"]'?fileInput:field,querySelectorAll:()=>[submit]};
 document.querySelector=q=>q.startsWith('a[href="https://solscan.io/')?{}:q==='[data-testid="create-callout-upsell-trigger"]'?{...visible,click(){}}:null;
 document.querySelectorAll=q=>q==='[role="dialog"]'?[dialog]:oldQuery(q);
 class Transfer{constructor(){this.files=[];this.items={add:f=>this.files.push(f)};}}
 const sandbox=connectorSandbox(document,{HTMLTextAreaElement:Area,Event:class{constructor(type){this.type=type;}},
  DataTransfer:Transfer,File:class{constructor(parts,name,options){Object.assign(this,{parts,name,...options});}},atob,
  chrome:{runtime:{sendMessage:async m=>{
   calls.push(m.type);
   if(m.type==='fetch_image')return {ok:true,base64:btoa('authentic-fixture-bytes'),type:'image/png'};
   if(m.type==='submitting')return {error:'TEST_STOP_BEFORE_POST'};
   return {};
  }}}});
 await assert.rejects(sandbox.runWork({phase:'prepare',mint:'HUNVfzysgYuRPj6AGvt71qMqsXcTjXX6QR5YR2qQpump',signal_id:'fixture',
  draft:'The actual meme and its original public post.\n\nPost: https://x.com/artist/status/12345',proof_image_url:'https://pbs.twimg.com/media/original.png'}),/TEST_STOP_BEFORE_POST/);
 assert.deepEqual(calls,['fetch_image','change','submitting']);
 assert.equal(fileInput.files.length,1);assert.equal(fileInput.files[0].type,'image/png');
 assert.equal(new TextDecoder().decode(fileInput.files[0].parts[0]),'authentic-fixture-bytes');
});

test('a stalled broker header or JSON body times out and the next request recovers',async()=>{
 for(const stalled of ['bootstrap','headers','body']){
  const timers=new Map();let next=1,healthy=false,aborted=false;
  const setTimeout=(f,ms)=>{const id=next++;timers.set(id,{f,ms});return id;};
  const clearTimeout=id=>timers.delete(id);
  const storage={pendingTask:{signal_id:'already-submitted',phase:'submitting'}};
  const fetch=async(url,options)=>{
   options.signal?.addEventListener('abort',()=>{aborted=true;});
   if(!healthy&&((stalled==='bootstrap'&&url.endsWith('/bootstrap'))||
       (stalled==='headers'&&!url.endsWith('/bootstrap'))))return new Promise(()=>{});
   return {ok:true,json:()=>!healthy&&stalled==='body'&&!url.endsWith('/bootstrap')?
     new Promise(()=>{}):Promise.resolve(url.endsWith('/bootstrap')?{csrf:'fixture-nonce'}:{task:null})};
  };
  const sandbox={chrome:{runtime:{id:'fixture',onMessage:{addListener(){}}},storage:{local:{get:async()=>storage}}},
   URL,AbortController,fetch,setTimeout,clearTimeout};
  vm.createContext(sandbox);vm.runInContext(readFileSync(new URL('background.js',dir),'utf8')+'\nglobalThis.callApi=api;',sandbox);
  const first=sandbox.callApi('/extension/tick',{});
  // Drain promise continuations so both bootstrap and request can start.
  for(let n=0;n<12;n++)await Promise.resolve();
  const pending=[...timers.values()];assert.equal(pending.length,1);
  assert.equal(pending[0].ms,stalled==='bootstrap'?5000:40000);
  pending[0].f();await assert.rejects(first,/LOCAL_SETUP_TIMEOUT/);
  assert.equal(aborted,true);assert.equal(timers.size,0);
  assert.equal(storage.pendingTask.phase,'submitting'); // Never erase or replay a post.
  healthy=true;assert.equal((await sandbox.callApi('/extension/tick',{})).task,null);
  assert.equal(timers.size,0);
 }
});

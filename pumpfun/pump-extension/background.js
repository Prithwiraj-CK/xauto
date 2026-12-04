const BASE='http://127.0.0.1:8792';let csrf;
const ACCOUNT='Sinclair6969',WALLET='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
let bindingWork=Promise.resolve();
function connectedSender(message,sender){
 // Serialize rebinding so two replacement tabs cannot both claim a task.
 const check=bindingWork.then(async()=>{
  if(sender.id!==chrome.runtime.id||!Number.isInteger(sender.tab?.id)||!sender.tab.url?.startsWith('https://pump.fun/'))throw Error('UNCONNECTED_TAB');
  const {connectedTab,pendingTask}=await chrome.storage.local.get(['connectedTab','pendingTask']);
  if(sender.tab.id===connectedTab)return;
  // First-ever connection still requires the owner's Connect button. Recovery
  // requires the complete wallet proof from our own signed-in profile page.
  if(!Number.isInteger(connectedTab)||message.type!=='tick'||pendingTask||
     new URL(sender.tab.url).pathname!=='/profile/'+ACCOUNT||
     message.identity?.account!==ACCOUNT||message.identity?.wallet!==WALLET)throw Error('UNCONNECTED_TAB');
  let priorExists=true;
  try{await chrome.tabs.get(connectedTab);}catch{priorExists=false;}
  if(priorExists)throw Error('UNCONNECTED_TAB');
  const latest=await chrome.storage.local.get(['connectedTab','pendingTask']);
  if(latest.connectedTab!==connectedTab||latest.pendingTask)throw Error('UNCONNECTED_TAB');
  await chrome.storage.local.set({connectedTab:sender.tab.id,lastConnectionRecovery:{at:Date.now(),reason:'closed_tab_replaced'}});
 });
 bindingWork=check.catch(()=>{});return check;
}
async function localJson(path,options,timeout,refusal){
 const controller=new AbortController();let timer;
 const deadline=new Promise((_,reject)=>{timer=setTimeout(()=>{
  controller.abort();reject(Error('LOCAL_SETUP_TIMEOUT'));
 },timeout);});
 try{
  // Bound headers AND body decoding. An unresolved request must not leave
  // the content script's busy flag set forever. No publication is retried here.
  return await Promise.race([(async()=>{
   const r=await fetch(BASE+path,{...options,signal:controller.signal,credentials:'omit'});
   if(!r.ok)throw Error(refusal);return await r.json();
  })(),deadline]);
 }finally{clearTimeout(timer);}
}
async function api(path,body){
 try{
  if(!csrf)csrf=(await localJson('/extension/bootstrap',{headers:{'X-Extension-ID':chrome.runtime.id}},5000,'LOCAL_SETUP_UNAVAILABLE')).csrf;
  // Broker commands have a 30-second deadline; allow them to finish first.
  return await localJson(path,{method:'POST',headers:{'Content-Type':'application/json','X-Extension-ID':chrome.runtime.id,'X-Setup-CSRF':csrf},body:JSON.stringify(body)},40000,'LOCAL_SETUP_REJECTED_REQUEST');
 }catch(e){csrf=null;throw e;}
}
chrome.runtime.onMessage.addListener((message,sender,reply)=>{
 (async()=>{
  if(message.type==='connect'&&sender.id===chrome.runtime.id&&!sender.tab){
   const tabs=await chrome.tabs.query({url:'https://pump.fun/*'}),tab=tabs.find(t=>t.url==='https://pump.fun/profile/Sinclair6969')||tabs[0];
   if(!tab)throw Error('OPEN_YOUR_PUMP_TAB_FIRST');
   await chrome.storage.local.set({connectedTab:tab.id});
   await chrome.tabs.reload(tab.id);
   return {ok:true};
  }
  await connectedSender(message,sender);
  if(message.type==='tick'){
   const r=await api('/extension/tick',{identity:message.identity,connector_version:chrome.runtime.getManifest().version});
   if(r.task)await chrome.storage.local.set({pendingTask:r.task});
   return {...r,pendingTask:(await chrome.storage.local.get('pendingTask')).pendingTask||null};
  }
  if(message.type==='submitting')return api('/extension/submitting',{signal_id:message.signal_id});
  if(message.type==='receipt'){
   const r=await api('/extension/receipt',{signal_id:message.signal_id,evidence:message.evidence});
   if(r.url)await chrome.storage.local.remove('pendingTask');return r;
  }
  if(message.type==='failed'){
   const r=await api('/extension/failed',{signal_id:message.signal_id,error:message.error||null});await chrome.storage.local.remove('pendingTask');return r;
  }
  if(message.type==='phase'){
   const p=(await chrome.storage.local.get('pendingTask')).pendingTask;
   if(!p||p.signal_id!==message.signal_id)throw Error('TASK_MISMATCH');
   await chrome.storage.local.set({pendingTask:{...p,phase:message.phase}});return {ok:true};
  }
  if(message.type==='fetch_image'){
   const u=String(message.url||'');
   if(!/^https:\/\/pbs\.twimg\.com\/media\//.test(u))throw Error('DISALLOWED_IMAGE_ORIGIN');
   const ac=new AbortController(),timer=setTimeout(()=>ac.abort(),4000);
   try{
    const r=await fetch(u,{signal:ac.signal,credentials:'omit'});
    if(!r.ok)throw Error('IMAGE_FETCH_FAILED');
    const buf=await r.arrayBuffer();
    if(!buf.byteLength||buf.byteLength>5*1024*1024)throw Error('IMAGE_SIZE_INVALID');
    const bytes=new Uint8Array(buf);let bin='';
    for(let i=0;i<bytes.length;i++)bin+=String.fromCharCode(bytes[i]);
    return {ok:true,base64:btoa(bin),type:r.headers.get('content-type')||'image/jpeg'};
   }finally{clearTimeout(timer);}
  }
  throw Error('UNKNOWN_CONNECTOR_MESSAGE');
 })().then(reply).catch(e=>reply({ok:false,error:/^[A-Z_]+$/.test(e.message)?e.message:'CONNECTOR_UNAVAILABLE'}));
 return true;
});

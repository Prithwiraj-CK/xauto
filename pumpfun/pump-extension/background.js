const BASE='http://127.0.0.1:8792';let csrf;
async function api(path,body){
 if(!csrf){const r=await fetch(BASE+'/extension/bootstrap',{headers:{'X-Extension-ID':chrome.runtime.id},credentials:'omit'});if(!r.ok)throw Error('LOCAL_SETUP_UNAVAILABLE');csrf=(await r.json()).csrf;}
 const r=await fetch(BASE+path,{method:'POST',headers:{'Content-Type':'application/json','X-Extension-ID':chrome.runtime.id,'X-Setup-CSRF':csrf},body:JSON.stringify(body),credentials:'omit'});
 if(!r.ok){csrf=null;throw Error('LOCAL_SETUP_REJECTED_REQUEST');}return r.json();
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
  const {connectedTab}=await chrome.storage.local.get('connectedTab');
  if(sender.id!==chrome.runtime.id||sender.tab?.id!==connectedTab||!sender.tab?.url?.startsWith('https://pump.fun/'))throw Error('UNCONNECTED_TAB');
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

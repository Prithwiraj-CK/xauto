// Isolated content script. No cookies, storage tokens, Google pages or trade UI.
if(!globalThis.sinclairPumpConnector){
 globalThis.sinclairPumpConnector=true;
 const ACCOUNT='Sinclair6969',WALLET='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
 const normalized=t=>t.replace(/\s+/g,' ').trim();
 const message=async m=>{const r=await chrome.runtime.sendMessage(m);if(r?.error)throw Error(r.error);return r;};
 const visible=e=>!!(e?.getClientRects?.().length);
 const buttons=(root,label)=>[...root.querySelectorAll('button,[role="menuitem"],[role="button"],a')].filter(e=>visible(e)&&(typeof label==='string'?normalized(e.textContent)===label:label.test(normalized(e.textContent))));
 const wait=async fn=>{for(let n=0;n<80;n++){const v=fn();if(v)return v;await new Promise(r=>setTimeout(r,250));}throw Error('PUMP_UI_TIMEOUT');};
 const topbarAvatar=()=>[...document.querySelectorAll('header button img,nav button img')].some(i=>visible(i)&&i.alt===ACCOUNT)&&!buttons(document,/^(Sign|Log) in$/i).length;
 const portfolioIdentity=()=>{
  // Current Pump coin pages have blank avatar alt text and no View-profile
  // label. The signed-in topbar links Portfolio to the active user's profile.
  // Do not infer ownership from an arbitrary profile link in a callout/feed.
  const portfolio=[...document.querySelectorAll('header a[data-testid="topbar-wallet-positions-link"],nav a[data-testid="topbar-wallet-positions-link"]')]
   .find(a=>visible(a)&&a.getAttribute('href')==='/profile/'+ACCOUNT&&/^Portfolio(?:\$|\s|$)/.test(normalized(a.textContent)));
  const control=[...document.querySelectorAll('button[aria-label="Account"],[role="button"][aria-label="Account"]')].find(visible);
  const badge=control?.querySelector?.('[data-testid="connection-method-badge"]');
  return !!(portfolio&&visible(badge)&&/^Connected with /.test(badge.getAttribute('aria-label')||''));
 };
 const identity=()=>{
  const header=[...document.querySelectorAll('a[href]')].find(a=>visible(a)&&(['View profile','Account'].includes(a.getAttribute('aria-label'))||a.getAttribute('title')==='View profile'));
  const ownWallet=location.pathname==='/profile/'+ACCOUNT&&[...document.images].some(i=>visible(i)&&i.alt===WALLET+"'s profile picture");
  const ownerControls=ownWallet&&buttons(document,'Edit profile').length===1;
  const menus=[document.querySelector('[role="dialog"][aria-label="Account"]'),...document.querySelectorAll('[role="dialog"],[role="menu"],[data-radix-popper-content-wrapper]')].filter(Boolean);
  const menuProfile=menus.flatMap(m=>[...(m.querySelectorAll?.('a[href]')||[])]).find(a=>visible(a)&&a.getAttribute('href')==='/profile/'+ACCOUNT&&new RegExp('^@?'+ACCOUNT+'(?:$|\\s|6RP9[.…])').test(normalized(a.textContent)));
  return {account:header?.getAttribute('href')==='/profile/'+ACCOUNT||ownerControls||menuProfile||topbarAvatar()||portfolioIdentity()?ACCOUNT:null,
   wallet:ownWallet?WALLET:null};
 };
 async function checkedIdentity(waitHydration=false){
  const rounds=waitHydration?80:1;
  for(let r=0;r<rounds;r++){
   let current=identity();if(current.account)return current;
   const account=document.querySelector('[role="button"][aria-label="Account"],button[aria-label="Account"]')
    ||[...document.querySelectorAll('button')].find(b=>visible(b)&&[...(b.querySelectorAll?.('img')||[])].some(i=>i.alt===ACCOUNT));
   if(visible(account)){
    account.click();
    try{return await wait(()=>{current=identity();return current.account?current:null;});}
    finally{if(document.querySelector('[role="dialog"][aria-label="Account"]')||account.getAttribute?.('aria-expanded')==='true')account.click();}
   }
   if(r+1<rounds)await new Promise(res=>setTimeout(res,250));
  }
  return identity();
 }
 let busy=false,lastConnectionError=null;
 async function work(task){
  if(task.phase==='submitting')throw Error('INTERRUPTED_SUBMISSION_REQUIRES_REVIEW');
  const coin='/coin/'+task.mint;
  if(task.phase==='verify'){
   if(location.pathname!=='/profile/'+ACCOUNT){location.assign('https://pump.fun/profile/'+ACCOUNT);return;}
   const callouts=[...document.querySelectorAll('[role="tab"]')].find(t=>visible(t)&&normalized(t.textContent)==='Callouts');
   if(callouts&&callouts.getAttribute('aria-selected')!=='true')callouts.click();
   // Pump profile feeds use list items; coin feeds may use articles.
   const cards=()=>[...document.querySelectorAll('article,li')].filter(a=>a.textContent.includes(task.draft.split('\n')[0]));
   await wait(()=>cards().length);
   for(const a of cards()){
    for(const b of buttons(a,'Show more'))b.click();
    const evidence={text:a.innerText,links:[...a.querySelectorAll('a[href]')].map(n=>({href:n.getAttribute('href'),name:n.getAttribute('aria-label')}))};
    try{const r=await message({type:'receipt',signal_id:task.signal_id,evidence});if(r.url)return;}catch{}
   }
   throw Error('PUBLICATION_RECEIPT_UNVERIFIED');
  }
  if(location.pathname!==coin){location.assign('https://pump.fun'+coin);return;}
  let step='solscan';
  try{
  await wait(()=>document.querySelector('a[href="https://solscan.io/account/'+task.mint+'"]'));
  step='identity';
  if((await checkedIdentity(true)).account!==ACCOUNT)throw Error('PUMP_ACCOUNT_NOT_VERIFIED');
  step='trigger';
  const qv=s=>{const e=document.querySelector(s);return visible(e)?e:null;};
  const trigger=await wait(()=>{
   const direct=qv('[data-testid="create-callout-upsell-trigger"]');
   if(direct)return {direct};
   const nav=qv('[data-testid="topbar-create-button-compact"]')||qv('[data-testid="topbar-create-button"]')||buttons(document,'Create')[0]||buttons(document,'+')[0]||qv('header button[aria-label*="Create" i],nav button[aria-label*="Create" i]');
   return visible(nav)?{nav}:null;
  });
  if(trigger.direct){trigger.direct.click();}
  else{
   trigger.nav.click();
   step='callout_menu';
   const call=await wait(()=>buttons(document,'Callout')[0]);call.click();
  }
  step='dialog';
  const dialog=await wait(()=>[...document.querySelectorAll('[role="dialog"]')].find(d=>visible(d)&&(d.textContent.includes('Add your callout')||d.querySelector('textarea'))));
  // Pump displays the $1 notice even for eligible holders. Fill first and
  // use the actual submit-button state; notice text is not a rejection.
  step='field';
  const field=dialog.querySelector('textarea[aria-label="Create a callout and alert your followers"],textarea[placeholder="Create a callout and alert your followers"],textarea');
  if(!field)throw Error('CALL_FIELD_NOT_FOUND');
  Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(field,task.draft);
  field.dispatchEvent(new Event('input',{bubbles:true}));field.dispatchEvent(new Event('change',{bubbles:true}));
  if(task.proof_image_url&&/^https:\/\/pbs\.twimg\.com\/media\//.test(task.proof_image_url)){
   try{
    const fileInput=dialog.querySelector('input[type="file"]');
    if(fileInput){
     const img=await message({type:'fetch_image',url:task.proof_image_url});
     if(img?.ok&&img.base64){
      const raw=atob(img.base64),bytes=new Uint8Array(raw.length);
      for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
      const ext=(img.type||'').includes('png')?'png':'jpg';
      const dt=new DataTransfer();
      dt.items.add(new File([bytes],'proof.'+ext,{type:img.type||'image/jpeg'}));
      fileInput.files=dt.files;
      fileInput.dispatchEvent(new Event('change',{bubbles:true}));
      await new Promise(r=>setTimeout(r,400));
     }
    }
   }catch{}
  }
  step='submit';
  const submit=await wait(()=>buttons(dialog,/^(?:Call|Post|Publish|Submit)\b/i).find(b=>!b.disabled));
  await message({type:'submitting',signal_id:task.signal_id});
  await message({type:'phase',signal_id:task.signal_id,phase:'submitting'});
  submit.click();
  step='dialog_close';
  await wait(()=>!dialog.isConnected||!visible(dialog));
  await message({type:'phase',signal_id:task.signal_id,phase:'verify'});
  location.assign('https://pump.fun/profile/'+ACCOUNT);
  }catch(e){throw Error(step+':'+(e?.message||'ERR'));}
 }
 async function tick(){
  if(busy)return;busy=true;let task;
  try{
   const r=await message({type:'tick',identity:await checkedIdentity()});task=r.pendingTask;
   if(r.require_profile&&!task&&location.pathname!=='/profile/'+ACCOUNT)location.assign('https://pump.fun/profile/'+ACCOUNT);
   if(task)await work(task);
   if(lastConnectionError){console.info('Sinclair connector recovered.');lastConnectionError=null;}
  }catch(err){
   const detail=String(err?.message||'');
   const safe=/^[A-Za-z_]+(?::[A-Za-z_]+){0,2}$/.test(detail)&&detail.length<=160?detail:'CONNECTOR_UNAVAILABLE';
   if(lastConnectionError!==safe){console.warn('Sinclair connector paused: '+safe);lastConnectionError=safe;}
   if(task)try{await message({type:'failed',signal_id:task.signal_id,error:detail.slice(0,120)});}catch{}
  }
  finally{busy=false;}
 }
 setInterval(tick,5000);tick();
}

import {IframeStamper,KeyFormat} from '@turnkey/iframe-stamper';
const status=document.querySelector('#status'),prepare=document.querySelector('#prepare'),finish=document.querySelector('#finish');
let frame=null,csrf=null;
async function post(path,body={}){
 const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Setup-CSRF':csrf},body:JSON.stringify(body)});
 const d=await r.json();if(!r.ok)throw Error(d.error||'Setup request failed');return d;
}
prepare.onclick=async()=>{
 prepare.disabled=true;status.textContent='Checking service identity and preparing encrypted import…';
 try{
  const info=await fetch('/setup').then(r=>r.json());csrf=info.csrf;
  const bundle=await post('/prepare');
  frame=new IframeStamper({iframeUrl:'https://import.turnkey.com',iframeContainer:document.querySelector('#frame'),iframeElementId:'turnkey-secure-import'});
  await frame.init();
  if(await frame.injectImportBundle(bundle.importBundle,bundle.organizationId,bundle.userId)!==true)throw Error('Turnkey rejected the encrypted channel');
  finish.disabled=false;
  status.textContent='Encrypted channel ready. Enter only this Pump wallet’s Solana private key inside the Turnkey frame below. Do not paste a seed phrase. Then click Import wallet. Trading remains disabled.';
 }catch(e){status.textContent=e.message;prepare.disabled=false;if(frame){await frame.clear();frame=null;}}
};
finish.onclick=async()=>{
 finish.disabled=true;
 try{
  // The official cross-origin frame returns ciphertext only. Never read its field.
  const encryptedBundle=await frame.extractKeyEncryptedBundle(KeyFormat.Solana);
  if(typeof encryptedBundle!=='string'||encryptedBundle.length<200)throw Error('No valid encrypted bundle returned');
  status.textContent='Submitting encrypted import. Do not retry or close this tab.';
  const result=await post('/finish',{encryptedBundle});
  await frame.clear();document.querySelector('#frame').replaceChildren();
  status.textContent=result.address_matches?'Import confirmed and address matched. Trading is still disabled. Tell Codex the import is complete.':'Imported address did not match. Trading remains disabled; stop setup.';
 }catch(e){status.textContent=e.message+' Trading remains disabled. Do not resubmit; ask Codex to check the import status.';}
};

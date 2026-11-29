const status=document.querySelector('#status'),prepare=document.querySelector('#prepare'),frame=document.querySelector('iframe'),finish=document.querySelector('#finish');
const setup=await (await fetch('/setup')).json();let challenge=null,encrypted=null;
async function post(path,body){const res=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Setup-CSRF':setup.csrf},body:JSON.stringify(body)});const data=await res.json();if(!res.ok)throw Error(data.error||'Setup failed');return data;}
function sendChallenge(){if(challenge)frame.contentWindow.postMessage({type:'challenge',...challenge},'http://127.0.0.1:8790');}
frame.addEventListener('load',sendChallenge);
addEventListener('message',event=>{
 if(event.origin!=='http://127.0.0.1:8790'||event.source!==frame.contentWindow)return;
 if(event.data?.type==='frame-ready')sendChallenge();
 if(event.data?.type==='encrypted-import'){
  encrypted={ciphertext:event.data.ciphertext,encapsulated_key:event.data.encapsulated_key};
  finish.disabled=false;status.textContent='Key encrypted. Click Import encrypted wallet to send ciphertext to Privy with the deny-all setup policy.';
 }
});
prepare.addEventListener('click',async()=>{
 prepare.disabled=true;
 try{challenge=await post('/prepare',{});frame.hidden=false;sendChallenge();status.textContent='Encrypted channel prepared. Enter your wallet key inside the isolated box below.';}
 catch(e){status.textContent=e.message;}
});
finish.addEventListener('click',async()=>{
 if(!encrypted)return;finish.disabled=true;
 try{await post('/finish',encrypted);encrypted=null;challenge=null;frame.remove();status.textContent='Imported. Matching address and deny-all policy verified. Trading remains disabled.';}
 catch(e){encrypted=null;frame.remove();status.textContent=e.message+' Do not retry until account state has been checked.';}
});
if(setup.phase!=='idle'){prepare.disabled=true;status.textContent='Previous setup state: '+setup.phase+'. Have the account state checked before starting another import.';}

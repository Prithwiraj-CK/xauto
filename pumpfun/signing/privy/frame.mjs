import {encryptForPrivy} from './encrypt.mjs';
const parentOrigin='http://127.0.0.1:8789';
const input=document.querySelector('#key'),button=document.querySelector('button'),status=document.querySelector('#status');
let encryptionKey=null,used=false;
addEventListener('message',event=>{
 if(event.origin!==parentOrigin||event.source!==parent||event.data?.type!=='challenge'||used)return;
 encryptionKey=event.data.encryption_public_key;button.disabled=false;
 status.textContent='Ready. Enter the base58 private key for the Pump wallet ending noHL.';
});
button.addEventListener('click',async()=>{
 if(used||!encryptionKey)return;button.disabled=true;
 let text=input.value;input.value='';
 try{
  const encrypted=await encryptForPrivy(text,encryptionKey);text='';used=true;encryptionKey=null;
  parent.postMessage({type:'encrypted-import',...encrypted},parentOrigin);
  status.textContent='Encrypted and handed to the import page. Key field cleared.';input.disabled=true;
 }catch(error){text='';status.textContent=error.message==='ADDRESS_MISMATCH'?'Wrong wallet. Use the wallet ending noHL.':'Could not validate or encrypt. Use the base58 64-byte Solana private key, not a seed phrase.';button.disabled=false;}
});
addEventListener('pagehide',()=>{input.value='';encryptionKey=null;});
parent.postMessage({type:'frame-ready'},parentOrigin);

document.querySelector('#connect').onclick=async()=>{
 const r=await chrome.runtime.sendMessage({type:'connect'});document.querySelector('#status').textContent=r.ok?'Pump tab selected. Check identity on the approval page.':'Not connected: '+r.error;
};
document.querySelector('#controls').onclick=()=>chrome.tabs.create({url:'http://127.0.0.1:8792/'});

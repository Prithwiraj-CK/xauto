// Owner-started browser publisher. The agent must not run this browser driver.
// Uses a dedicated Chrome profile; never reads/copies cookies or wallet keys.
import {chromium} from 'playwright';
import {mkdirSync,writeFileSync,renameSync,existsSync} from 'node:fs';
import {homedir} from 'node:os';
import {resolve,join} from 'node:path';
import {PublicationQueue,ACCOUNT,PUMP_WALLET,accountVerified,publishTask} from './publisher-core.mjs';
const args=process.argv.slice(2),live=args.includes('--live'),login=args.includes('--login'),check=args.includes('--check');
if([live,login,check].filter(Boolean).length!==1){console.log('Owner use: node pump-publisher.mjs --login | --check | --live [--root /absolute/call-desk]');process.exit(0);}
const rootIndex=args.indexOf('--root'),root=resolve(rootIndex<0?join(import.meta.dirname,'../..'):args[rootIndex+1]||'INVALID');
const dir=join(homedir(),'.config/sinclair-call-desk'),profile=join(dir,'pump-publisher-profile'),readiness=join(dir,'pump-publisher-readiness.json');
mkdirSync(profile,{recursive:true,mode:0o700});
const status=(ready,error=null)=>{
 const body={version:1,account:ACCOUNT,wallet:PUMP_WALLET,ready:ready&&live,mode:live?'publisher_running':login?'login':'check',checked_at:Date.now()/1000,pid:process.pid,root,error,scope:'Browser account and wallet identity only; does not prove successful publication or trading.'};
 writeFileSync(readiness+'.next',JSON.stringify(body,null,2),{mode:0o600});renameSync(readiness+'.next',readiness);
};
let context,queue,timer;
try{
 status(false);
 context=await chromium.launchPersistentContext(profile,{channel:'chrome',headless:false});
 const page=context.pages()[0]||await context.newPage();
 await page.goto('https://pump.fun/profile/'+ACCOUNT,{waitUntil:'domcontentloaded'});
 if(login){console.log('Log into Pump in this dedicated Chrome window. Close that window when finished. No posting or trading in login mode.');await context.waitForEvent('close',{timeout:0});}
 else{
  await page.getByRole('link',{name:'View profile',exact:true}).waitFor({timeout:20000});
  if(!await accountVerified(page)||!await page.getByRole('img',{name:PUMP_WALLET+"'s profile picture",exact:true}).count())throw Error('PUMP_ACCOUNT_OR_WALLET_NOT_VERIFIED');
  if(check){console.log(JSON.stringify({account_verified:true,wallet_verified:true,publishing_enabled:false,trading_enabled:false}));}
  else{
   const db=join(root,'data/execution.sqlite3');if(!existsSync(db))throw Error('EXECUTION_DATABASE_NOT_INITIALIZED');
   queue=new PublicationQueue(db);
   if(queue.hasUnresolved())throw Error('EXISTING_PUBLICATION_NEEDS_REVIEW');
   // Do not manufacture a verified-publication claim from this heartbeat.
   timer=setInterval(async()=>{try{status(await accountVerified(page));}catch{status(false,'BROWSER_UNAVAILABLE');}},5000);
   status(true);console.log('Pump publisher running. Only confirmed open-position tasks are eligible. No trading is performed by this process.');
   while(true){
    const task=queue.claim();
    if(task){try{await publishTask(page,task,queue);console.log(JSON.stringify({signal_id:task.signal_id,state:'published'}));}
     catch(e){queue.fail(task.signal_id,e.message);console.log(JSON.stringify({signal_id:task.signal_id,state:'needs_review'}));throw Error('PUBLICATION_NEEDS_REVIEW');}}
    await new Promise(r=>setTimeout(r,2000));
   }
  }
 }
}catch(e){status(false,/^[A-Z_]+$/.test(e.message)?e.message:'PUBLISHER_NOT_READY');console.log(JSON.stringify({ready:false,error:'PUBLISHER_NOT_READY',financial_actions_performed:false}));process.exitCode=1;}
finally{clearInterval(timer);status(false);queue?.close();await context?.close();}

// Local extension broker: social queue operations only, never signing/trading.
import {readFileSync} from 'node:fs';import {resolve,join} from 'node:path';import {spawnSync} from 'node:child_process';
import {PublicationQueue,receiptUrl} from './publisher-core.mjs';
function claimRewriter(root){
 return row=>{
  const out=spawnSync('/usr/bin/python3',[join(root,'callout_copy.py'),'--claim-rewrite','--root',root,'--signal-id',row.signal_id,'--mint',row.mint],{encoding:'utf8',timeout:22000});
  if(out.error?.code==='ETIMEDOUT'||out.signal==='SIGTERM')throw Error('COPY_REWRITE_TIMEOUT');
  if(out.status!==0||!out.stdout)throw Error('COPY_REWRITE_FAILED');
  try{return JSON.parse(out.stdout.trim());}catch{throw Error('COPY_REWRITE_INVALID_JSON');}
 };
}
let q;
try{
 const raw=readFileSync(0,'utf8');if(raw.length>20000)throw Error('PAYLOAD_TOO_LARGE');
 const r=JSON.parse(raw),root=resolve(process.argv[2]);q=new PublicationQueue(join(root,'data/execution.sqlite3'));
 let result={};
 if(r.action==='status')result={needs_review:q.hasUnresolved()};
 else if(r.action==='claim'){const unresolved=q.hasUnresolved();result={task:unresolved?null:q.claim(Date.now()/1000,claimRewriter(root))||null,needs_review:unresolved};}
 else{
  const task=q.db.prepare('SELECT * FROM pump_publication_tasks WHERE signal_id=?').get(r.signal_id);
  if(!task)throw Error('UNKNOWN_PUBLICATION_TASK');
  if(r.action==='submitting'){q.submitting(task.signal_id);result={accepted:true};}
  else if(r.action==='receipt')result={url:q.finish(task,receiptUrl(r.evidence,task))};
  else if(r.action==='failed'){const detail=typeof r.error==='string'&&r.error?('EXTENSION_PUBLISHING_FAILED:'+r.error.slice(0,80)):'EXTENSION_PUBLISHING_FAILED';q.fail(task.signal_id,detail);result={needs_review:true};}
  else throw Error('UNKNOWN_QUEUE_ACTION');
 }
 console.log(JSON.stringify(result));
}catch(e){console.log(JSON.stringify({error:/^[A-Z_]+$/.test(e.message)?e.message:'QUEUE_FAILED'}));process.exitCode=1;}
finally{q?.close();}

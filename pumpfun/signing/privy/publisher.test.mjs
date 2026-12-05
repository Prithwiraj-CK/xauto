import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {tmpdir} from 'node:os';
import {DatabaseSync} from 'node:sqlite';
import {PublicationQueue,validTask,verifiedUrl,accountVerified,receiptUrl,anonymousCopy} from './publisher-core.mjs';
const mint='6aiyJ9uwGYRE3tM6rk7oeqLwpdDcdtVgU7aW2mFFpump';
const id='11111111-1111-4111-8111-111111111111';
const url='https://pump.fun/coin/'+mint+'?highlight_callout='+id;
const task={signal_id:id,mint,draft:'fixture caller called this.\nSource: https://pump.fun/profile/fixture\nCall: '+url};
function fixture(){
 const dir=mkdtempSync(join(tmpdir(),'publisher-fixture-')),path=join(dir,'db.sqlite3'),db=new DatabaseSync(path);
 db.exec(`CREATE TABLE live_positions(signal_id TEXT PRIMARY KEY,state TEXT,entry_signature TEXT);
 CREATE TABLE pump_publication_tasks(signal_id TEXT PRIMARY KEY,mint TEXT,draft TEXT,state TEXT,created_at REAL,published_url TEXT);`);
 db.prepare('INSERT INTO live_positions VALUES (?,?,?)').run(id,'open','3'.repeat(88));
 db.prepare('INSERT INTO pump_publication_tasks VALUES (?,?,?,?,?,NULL)').run(id,mint,'$TEST turns the father-and-son song into a Viking meme.\n\n[Internal provenance — never publish]\nSource: https://pump.fun/profile/fixture\nCall: '+url,'awaiting_publisher',1);db.close();
 const q=new PublicationQueue(path);return {q,cleanup(){q.close();rmSync(dir,{recursive:true,force:true});}};
}
test('public source call must be attributed and individually identified',()=>{
 assert.equal(validTask(task),task);
 assert.throws(()=>validTask({...task,draft:'we found this gem'}),/SOURCE_ATTRIBUTION/);
 assert.throws(()=>validTask({...task,draft:task.draft.replace(id,'another-call')}),/SOURCE_ATTRIBUTION/);
});
test('publication receipt must identify this mint on Pump, not another URL',()=>{
 assert.equal(verifiedUrl(url,mint),url);
 for(const href of [url.replace('pump.fun','evil.example'),url.replace(mint,'othermint'),'https://pump.fun/profile/Sinclair6969'])assert.throws(()=>verifiedUrl(href,mint),/UNVERIFIED_PUBLICATION_URL/);
});
test('only confirmed, still-open positions may reach the composer',()=>{
 const {q,cleanup}=fixture();try{
  q.db.prepare("UPDATE live_positions SET entry_signature=NULL").run();assert.equal(q.claim(),undefined);
  q.db.prepare("UPDATE live_positions SET entry_signature='3333333333333333333333333333333333333333333333333333333333333333333333333333333333333333',state='closed'").run();assert.equal(q.claim(),undefined);
  q.db.prepare("UPDATE live_positions SET state='open'").run();assert.equal(q.claim().signal_id,id);
 }finally{cleanup();}
});
test('interrupted or uncertain posts are never blindly retried',()=>{
 const {q,cleanup}=fixture();try{
  q.claim();assert.equal(q.claim(),undefined);q.submitting(id);q.fail(id,'NETWORK_TIMEOUT');
  assert.equal(q.db.prepare('SELECT state FROM pump_publication_tasks').get().state,'uncertain');
  assert.equal(q.hasUnresolved(),true);
  assert.equal(q.claim(),undefined);
 }finally{cleanup();}
});
test('closing a position before submit cancels the post; confirmation needs a receipt',()=>{
 const {q,cleanup}=fixture();try{
  q.claim();q.db.prepare("UPDATE live_positions SET state='closed'").run();assert.throws(()=>q.submitting(id),/POSITION_NO_LONGER_OPEN/);
  assert.throws(()=>q.finish(task,url),/NO_SUBMISSION/);
  q.db.prepare("UPDATE live_positions SET state='open'").run();q.submitting(id);assert.equal(q.finish(task,url),url);
  assert.equal(q.db.prepare('SELECT state FROM pump_publication_tasks').get().state,'published');
 }finally{cleanup();}
});
test('wrong account or missing login never qualifies for publishing',async()=>{
 const fake=(href,count=1)=>({getByRole:()=>({count:async()=>count,getAttribute:async()=>href})});
 assert.equal(await accountVerified(fake('/profile/Sinclair6969')),true);
 assert.equal(await accountVerified(fake('/profile/someoneelse')),false);
 assert.equal(await accountVerified(fake(null,0)),false);
});
test('shortened rendered links are verified by href; a source call is never our publication receipt',()=>{
 const published=url.replace(id,'22222222-2222-4222-8222-222222222222');
 const evidence={text:'fixture caller called this. Source: pump.fun/profile/fi… Call: pump.fun/coin/6ai…',links:[
  {href:'https://pump.fun/profile/fixture',name:null},{href:url,name:null},{href:published,name:"Open Sinclair6969's callout"}]};
 assert.equal(receiptUrl(evidence,task),published);
 assert.throws(()=>receiptUrl({...evidence,links:evidence.links.slice(0,2)},task),/UNVERIFIED_PUBLICATION_RECEIPT/);
 assert.throws(()=>receiptUrl({...evidence,links:evidence.links.slice(1)},task),/UNVERIFIED_PUBLICATION_CONTENT/);
});

test('reviewed pre-submission failure preserves history and never retries the old post',()=>{
 const {q,cleanup}=fixture();try{
  q.claim();q.fail(id,'EXTENSION_PUBLISHING_FAILED');
  assert.equal(q.hasUnresolved(),true);
  q.reviewBlocked(id,'GENERIC_HOLDING_NOTICE_FIXED');
  assert.equal(q.hasUnresolved(),false);assert.equal(q.claim(),undefined);
  const old=JSON.parse(q.db.prepare('SELECT prior_attempt FROM pump_publication_reviews').get().prior_attempt);
  assert.equal(old.state,'blocked');assert.equal(old.error,'EXTENSION_PUBLISHING_FAILED');
  assert.equal(q.db.prepare('SELECT state FROM pump_publication_tasks').get().state,'reviewed_skipped');
 }finally{cleanup();}
});
test('a possibly submitted call cannot be cleared through the pre-submission review',()=>{
 const {q,cleanup}=fixture();try{
  q.claim();q.submitting(id);q.fail(id,'NETWORK_TIMEOUT');
  assert.throws(()=>q.reviewBlocked(id,'GENERIC_HOLDING_NOTICE_FIXED'),/ONLY_PRE_SUBMISSION/);
  assert.equal(q.hasUnresolved(),true);
 }finally{cleanup();}
});
test('claimed copy strips private provenance and solscan/CA boilerplate and cannot be claimed twice',()=>{
 const {q,cleanup}=fixture();try{
  const sig='3'.repeat(88);
  q.db.prepare('UPDATE live_positions SET entry_signature=?').run(sig);
  const claimed=q.claim(1,()=>({
   callout:'Example Gaming poll hit 40k votes and $FORTFINITE is catching the wave.\n\nsitting around $44k mc.',
   proof_image_url:'https://pbs.twimg.com/media/G9proof123.jpg',
  }));
  assert.ok(!claimed.draft.includes('solscan.io/tx/'));
  assert.ok(!claimed.draft.includes('Source:'));
  assert.ok(claimed.draft.includes('$FORTFINITE'));
  assert.equal(claimed.proof_image_url,'https://pbs.twimg.com/media/G9proof123.jpg');
  assert.equal(q.db.prepare('SELECT draft FROM pump_publication_tasks').get().draft,claimed.draft);
  assert.equal(q.claim(),undefined);
 }finally{cleanup();}
});
test('claim rewriter rejects disallowed image origins such as caller community-media',()=>{
 const {q,cleanup}=fixture();try{
  const claimed=q.claim(1,()=>({
   callout:'clean ticker play sitting around $24k mc while volume builds.',
   proof_image_url:'https://socialimages.pump.fun/community-media/caller-uuid/img.png',
  }));
  assert.equal(claimed.proof_image_url,undefined);
 }finally{cleanup();}
});
test('real profile plain-text attribution and callouts URL verify the same post',()=>{
 const own='a332da20-908c-4979-b24d-375384c3a5d4';
 const href='https://pump.fun/callouts/'+mint+'/'+own;
 const evidence={text:'Sinclair6969 '+task.draft,links:[{href,name:"Open Sinclair6969's callout"}]};
 assert.equal(receiptUrl(evidence,task),'https://pump.fun/coin/'+mint+'?highlight_callout='+own);
 assert.throws(()=>receiptUrl({...evidence,text:task.draft.split('\n')[0]},task),/UNVERIFIED_PUBLICATION_CONTENT/);
 assert.throws(()=>receiptUrl({...evidence,links:[{href,name:"Open somebodyelse's callout"}]},task),/UNVERIFIED_PUBLICATION_RECEIPT/);
});
test('private tracking is stripped before publication; anonymous receipt needs complete copy',()=>{
 const sourceDraft='$BATHTUB is trading as the clean pair for the duck runner.\n\nsitting around $17k mc if rotation keeps flowing in.\n\n[Internal provenance — never publish]\nSource: https://pump.fun/profile/fixture\nCall: '+url;
 const publicDraft=anonymousCopy({...task,draft:sourceDraft});
 assert.ok(!publicDraft.includes('fixture'));assert.ok(!publicDraft.includes('Source:'));assert.ok(!publicDraft.includes('CA:'));
 const t={...task,draft:publicDraft};validTask(t,{allowPublicCopy:true});
 const own='22222222-2222-4222-8222-222222222222';
 const evidence={text:publicDraft,links:[{href:'https://pump.fun/callouts/'+mint+'/'+own,name:"Open Sinclair6969's callout"}]};
 assert.ok(receiptUrl(evidence,t).endsWith(own));
 const liveCard={text:publicDraft,links:[
  {href:'/profile/Sinclair6969',name:"Open Sinclair6969's profile"},
  {href:'/callouts/'+mint+'/'+own,name:'Open post'},
  {href:'/coin/'+mint+'?highlight_callout='+own,name:'View $BATHTUB'}]};
 assert.equal(receiptUrl(liveCard,t),'https://pump.fun/coin/'+mint+'?highlight_callout='+own);
 const otherCard={text:publicDraft,links:[
  {href:'/profile/somebodyelse',name:"Open somebodyelse's profile"},
  {href:'/callouts/'+mint+'/'+own,name:'Open post'}]};
 assert.throws(()=>receiptUrl(otherCard,t),/UNVERIFIED_PUBLICATION_RECEIPT/);
 assert.throws(()=>receiptUrl({...evidence,text:publicDraft.split('\n')[0]},t),/UNVERIFIED_PUBLICATION_CONTENT/);
});

test('copy enrichment permits a concurrent fill write and rechecks position before claiming',()=>{
 const {q,cleanup}=fixture();try{
  const concurrent=new DatabaseSync(q.db.location());
  concurrent.exec('PRAGMA busy_timeout=50');
  try{
   const task=q.claim(10,()=>{
    concurrent.prepare("UPDATE live_positions SET state='closed'").run();
    return {callout:'This coin is a speculative meme position.'};
   });
   assert.equal(task,undefined);
   assert.equal(q.db.prepare('SELECT count(*) n FROM pump_publisher_attempts').get().n,0);
  }finally{concurrent.close();}
 }finally{cleanup();}
});
test('sanitized extension step survives failure reporting without accepting arbitrary messages',()=>{
 const {q,cleanup}=fixture();try{
  q.claim();q.fail(id,'EXTENSION_PUBLISHING_FAILED:dialog:PUMP_UI_TIMEOUT');
  assert.equal(q.db.prepare('SELECT error FROM pump_publisher_attempts').get().error,'EXTENSION_PUBLISHING_FAILED:dialog:PUMP_UI_TIMEOUT');
  q.fail(id,'https://secret.example/token');
  assert.equal(q.db.prepare('SELECT error FROM pump_publisher_attempts').get().error,'PUBLISHER_UI_FAILURE');
 }finally{cleanup();}
});

test('a competing claim during enrichment has exactly one winner',()=>{
 const {q,cleanup}=fixture();const competitor=new PublicationQueue(q.db.location());
 try{
  let winner;
  const loser=q.claim(10,()=>{winner=competitor.claim(11);return {callout:'Speculative position in this meme coin.'};});
  assert.equal(winner.signal_id,id);assert.equal(loser,undefined);
  assert.equal(q.db.prepare('SELECT count(*) n FROM pump_publisher_attempts').get().n,1);
 }finally{competitor.close();cleanup();}
});

test('thin or failed rewrites are held per post, recorded, and never sent to the composer',()=>{
 for(const rewrite of [()=>({action:'hold_copy',callout:'',copy_diagnostic:{writer_status:'CLI_TIMEOUT',writer_ms:12000,evidence_status:'POST_UNREADABLE'}}),()=>null,()=>{throw Error('COPY_REWRITE_TIMEOUT');},()=>({callout:'$FIFI: a meme position. Around $11k mc.'})]){
  const {q,cleanup}=fixture();try{
   assert.equal(q.claim(1,rewrite),undefined);
   assert.equal(q.db.prepare('SELECT state FROM pump_publication_tasks').get().state,'copy_review');
   assert.equal(q.db.prepare('SELECT count(*) AS n FROM pump_publisher_attempts').get().n,0);
   assert.equal(q.hasUnresolved(),false);
   assert.equal(q.db.prepare('SELECT state FROM live_positions').get().state,'open');
   const d=q.db.prepare('SELECT * FROM pump_copy_diagnostics').get();assert.equal(d.status,'held');
   const note=q.db.prepare('SELECT * FROM notifications').get();assert.equal(note.state,'queued');
   assert.ok(note.body.includes('holds the public post only'));assert.equal(q.claim(),undefined);
   assert.equal(q.db.prepare('SELECT count(*) AS n FROM notifications').get().n,1);
   const next='22222222-2222-4222-8222-222222222222';
   q.db.prepare('INSERT INTO live_positions VALUES (?,?,?)').run(next,'open','3'.repeat(88));
   q.db.prepare('INSERT INTO pump_publication_tasks VALUES (?,?,?,?,?,NULL)').run(next,mint,task.draft.replaceAll(id,next),'awaiting_publisher',2);
   const result=q.claim(2,()=>({callout:'$TEST is the father-and-son song meme, with the original clip behind the ticker.'}));
   assert.equal(result.signal_id,next); // Unrelated publishing keeps working.
  }finally{cleanup();}
 }
});

test('closed identity-stage failures retire once without retry; open and uncertain posts stay blocked',()=>{
 for(const [position,error,afterSubmit,expected] of [
  ['closed','EXTENSION_PUBLISHING_FAILED:identity:PUMP_ACCOUNT_NOT_VERIFIED',false,false],
  ['open','EXTENSION_PUBLISHING_FAILED:identity:PUMP_ACCOUNT_NOT_VERIFIED',false,true],
  ['closed','EXTENSION_PUBLISHING_FAILED:identity:PUMP_ACCOUNT_NOT_VERIFIED',true,true],
  ['closed','EXTENSION_PUBLISHING_FAILED:dialog:PUMP_UI_TIMEOUT',false,true]]){
  const {q,cleanup}=fixture();try{
   q.claim();if(afterSubmit)q.submitting(id);q.fail(id,error);
   q.db.prepare('UPDATE live_positions SET state=?').run(position);
   assert.equal(q.hasUnresolved(),expected);
   if(!expected){
    assert.equal(q.db.prepare('SELECT state FROM pump_publisher_attempts').get().state,'reviewed_skipped');
    const review=q.db.prepare('SELECT * FROM pump_publication_reviews').get();assert.equal(review.reason,'POSITION_CLOSED_PRE_SUBMIT');
    assert.equal(JSON.parse(review.prior_attempt).error,error);
    assert.equal(q.claim(),undefined);assert.equal(q.hasUnresolved(),false);
    assert.equal(q.db.prepare('SELECT count(*) AS n FROM pump_publication_reviews').get().n,1);
   }
  }finally{cleanup();}
 }
});

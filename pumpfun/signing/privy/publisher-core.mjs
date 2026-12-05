// Social publishing only. No wallet signing, buying, selling or internal Pump API.
import {DatabaseSync} from 'node:sqlite';
export const ACCOUNT='Sinclair6969';
export const PUMP_WALLET='6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL';
export const normalize=text=>text.replace(/\s+/g,' ').trim();
const INTERNAL_MARKER='\n\n[Internal provenance — never publish]\n';
const PRIVATE_LEAK=/Following |\btake \(quoted\)|Source:|highlight_callout=|pump\.fun\/(profile|callouts)\//i;
const GENERIC_COPY=/\b(?:a (?:speculative )?meme position|small speculative position|public draft awaiting evidence|trade is recorded in the position card)\b/i;
export function anonymousCopy(task){
 const draft=task.draft.includes(INTERNAL_MARKER)?task.draft.split(INTERNAL_MARKER)[0].trim():
  'Small speculative position. Our trade is recorded in the position card.';
 if(PRIVATE_LEAK.test(draft))throw Error('PRIVATE_PROVENANCE_IN_PUBLIC_COPY');
 return draft;
}
export function validTask(task,{allowPublicCopy=false}={}){
 if(!task||!/^\w[\w-]{0,199}$/.test(task.signal_id)||!/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(task.mint))throw Error('INVALID_PUBLICATION_TASK');
 if(typeof task.draft!=='string'||task.draft.length>2000||!normalize(task.draft))throw Error('SOURCE_ATTRIBUTION_REQUIRED');
 const audit=task.draft.includes('Source: https://pump.fun/profile/')&&task.draft.includes('https://pump.fun/coin/'+task.mint+'?highlight_callout='+task.signal_id);
 const publicCopy=allowPublicCopy&&!task.draft.includes(INTERNAL_MARKER)&&!PRIVATE_LEAK.test(task.draft)&&normalize(task.draft).length>=12;
 if(!audit&&!publicCopy)throw Error('SOURCE_ATTRIBUTION_REQUIRED');
 return task;
}
export function verifiedUrl(href,mint){
 const u=new URL(href,'https://pump.fun');
 const path=u.pathname.split('/');
 if(u.origin==='https://pump.fun'&&path.length===4&&path[1]==='callouts'&&path[2]===mint&&/^[0-9a-f-]{36}$/i.test(path[3])){
  return 'https://pump.fun/coin/'+mint+'?highlight_callout='+path[3];
 }
 if(u.origin!=='https://pump.fun'||u.pathname!=='/coin/'+mint||! /^[0-9a-f-]{36}$/i.test(u.searchParams.get('highlight_callout')||''))throw Error('UNVERIFIED_PUBLICATION_URL');
 return u.href;
}
export function receiptUrl(evidence,task){
 validTask(task,{allowPublicCopy:true});
 const source=task.draft.split('\n').find(line=>line.startsWith('Source: '))?.slice(8);
 const urls=evidence.links.map(l=>{try{return new URL(l.href,'https://pump.fun').href;}catch{return '';}});
 const sourceCall='https://pump.fun/coin/'+task.mint+'?highlight_callout='+task.signal_id;
 // Profile cards can render URLs as plain text. Require the full draft in
 // that case; linked cards still require the exact attribution URLs.
 const completeText=normalize(evidence.text).includes(normalize(task.draft));
 const linkedProof=!!source&&normalize(evidence.text).includes(normalize(task.draft.split('\n')[0]))&&urls.includes(source)&&urls.includes(sourceCall);
 if(!completeText&&!linkedProof)throw Error('UNVERIFIED_PUBLICATION_CONTENT');
 const author=evidence.links.some(l=>l.name==="Open "+ACCOUNT+"'s profile");
 const own=[...new Set(evidence.links.filter(l=>l.name==="Open "+ACCOUNT+"'s callout"||(author&&(l.name==='Open post'||/^View \S/.test(l.name||'')))).map(l=>{try{return verifiedUrl(l.href,task.mint);}catch{return null;}}).filter(url=>url&&new URL(url).searchParams.get('highlight_callout')!==task.signal_id))];
 if(own.length!==1)throw Error('UNVERIFIED_PUBLICATION_RECEIPT');return own[0];
}
export class PublicationQueue{
 constructor(path){
  this.db=new DatabaseSync(path);this.db.exec('PRAGMA busy_timeout=10000');
  this.db.exec(`CREATE TABLE IF NOT EXISTS pump_publisher_attempts(signal_id TEXT PRIMARY KEY,state TEXT NOT NULL,started_at REAL NOT NULL,updated_at REAL NOT NULL,url TEXT,error TEXT)`);
  this.db.exec(`CREATE TABLE IF NOT EXISTS pump_copy_diagnostics(signal_id TEXT PRIMARY KEY,at REAL,status TEXT,reason TEXT,writer_status TEXT,writer_ms INTEGER,has_post INTEGER,has_media INTEGER)`);
  if(!this.db.prepare('PRAGMA table_info(pump_copy_diagnostics)').all().some(c=>c.name==='evidence_status'))this.db.exec('ALTER TABLE pump_copy_diagnostics ADD COLUMN evidence_status TEXT');
 }
 claim(now=Date.now()/1000,rewriter=null){
  // Network enrichment must not block the trade worker's database writes.
  const select=`SELECT t.*,p.entry_signature FROM pump_publication_tasks t JOIN live_positions p ON p.signal_id=t.signal_id
    WHERE t.state='awaiting_publisher' AND p.state='open' AND p.entry_signature IS NOT NULL
    AND NOT EXISTS(SELECT 1 FROM pump_publisher_attempts a WHERE a.signal_id=t.signal_id)`;
  const row=this.db.prepare(select+' ORDER BY t.created_at LIMIT 1').get();
  if(!row)return;
  validTask(row);row.draft=anonymousCopy(row);
  let copyHold=null,diagnostic={};
  if(typeof rewriter==='function'){
   try{
    const enriched=rewriter(row);
    diagnostic=enriched?.copy_diagnostic||{};
    if(!enriched||enriched.action==='hold_copy'||!enriched.callout?.trim())copyHold='INSUFFICIENT_PUBLIC_CONTEXT';
    if(enriched&&typeof enriched.callout==='string'&&enriched.callout.trim()){
     const candidate=enriched.callout.trim();validTask({...row,draft:candidate},{allowPublicCopy:true});row.draft=candidate;
    }
    if(enriched&&typeof enriched.proof_image_url==='string'&&/^https:\/\/pbs\.twimg\.com\/media\//.test(enriched.proof_image_url))row.proof_image_url=enriched.proof_image_url;
   }catch(e){copyHold=['COPY_REWRITE_TIMEOUT','COPY_REWRITE_FAILED','COPY_REWRITE_INVALID_JSON'].includes(e.message)?e.message:'COPY_REWRITE_FAILED';}
  }
  if(GENERIC_COPY.test(row.draft))copyHold=copyHold||'GENERIC_PUBLIC_COPY';
  validTask(row,{allowPublicCopy:true});
  this.db.exec('BEGIN IMMEDIATE');
  try{
   // Recheck after network I/O. A competing claim or a sell wins atomically.
   if(!this.db.prepare(select+' AND t.signal_id=?').get(row.signal_id)){
    this.db.exec('COMMIT');return;
   }
   const code=v=>typeof v==='string'&&/^[A-Z_]{1,60}$/.test(v)?v:null;
   this.db.prepare('INSERT OR REPLACE INTO pump_copy_diagnostics VALUES (?,?,?,?,?,?,?,?,?)').run(
    row.signal_id,Date.now()/1000,copyHold?'held':'ready',copyHold||'SPECIFIC_COPY',code(diagnostic.writer_status),
    Number.isSafeInteger(diagnostic.writer_ms)&&diagnostic.writer_ms>=0?diagnostic.writer_ms:null,diagnostic.has_post===true?1:0,diagnostic.has_media===true?1:0,code(diagnostic.evidence_status));
   if(copyHold){
    // A copy review is local to this post. It must not pause unrelated entries,
    // invent a publication attempt, or interfere with managing the position.
    this.db.prepare("UPDATE pump_publication_tasks SET state='copy_review' WHERE signal_id=?").run(row.signal_id);
    this.db.exec(`CREATE TABLE IF NOT EXISTS notifications(event_key TEXT PRIMARY KEY,title TEXT,body TEXT,state TEXT DEFAULT 'queued',attempts INTEGER DEFAULT 0,retry_at REAL DEFAULT 0,message_id TEXT,error TEXT)`);
    this.db.prepare('INSERT OR IGNORE INTO notifications(event_key,title,body) VALUES (?,?,?)').run(
     'pump-copy-review:'+row.signal_id,'Pump callout needs copy review',
     'Mint: '+row.mint+'\nPublic post held: '+copyHold+'.\nWriter: '+(code(diagnostic.writer_status)||'UNAVAILABLE')+'.\nEvidence: '+(code(diagnostic.evidence_status)||'UNAVAILABLE')+'.\nThis holds the public post only; position management continues.');
    this.db.exec('COMMIT');return;
   }
   this.db.prepare('UPDATE pump_publication_tasks SET draft=? WHERE signal_id=?').run(row.draft,row.signal_id);
   this.db.prepare('INSERT INTO pump_publisher_attempts VALUES (?,?,?,?,NULL,NULL)').run(row.signal_id,'preparing',now,now);
   this.db.prepare("UPDATE pump_publication_tasks SET state='preparing' WHERE signal_id=?").run(row.signal_id);
   this.db.exec('COMMIT');return row;
  }catch(e){this.db.exec('ROLLBACK');throw e;}
 }
 positionOpen(id){return this.db.prepare("SELECT 1 FROM live_positions WHERE signal_id=? AND state='open'").get(id)!==undefined;}
 hasUnresolved(){
  // A sold position's proven identity-stage failure can no longer be posted.
  // Retire only this known pre-submit case, keeping the original audit record.
  const stale=this.db.prepare(`SELECT a.signal_id FROM pump_publisher_attempts a JOIN live_positions p ON p.signal_id=a.signal_id
   JOIN pump_publication_tasks t ON t.signal_id=a.signal_id
   WHERE a.state='blocked' AND t.state='blocked' AND a.url IS NULL AND p.state='closed'
   AND a.error IN ('EXTENSION_PUBLISHING_FAILED:identity:PUMP_ACCOUNT_NOT_VERIFIED','EXTENSION_PUBLISHING_FAILED:identity:WRONG_PUMP_ACCOUNT')`).all();
  for(const row of stale){
   try{this.reviewBlocked(row.signal_id,'POSITION_CLOSED_PRE_SUBMIT');}
   catch(e){if(this.db.prepare('SELECT state FROM pump_publisher_attempts WHERE signal_id=?').get(row.signal_id)?.state!=='reviewed_skipped')throw e;}
  }
  return this.db.prepare("SELECT 1 FROM pump_publisher_attempts WHERE state NOT IN ('published','reviewed_skipped') LIMIT 1").get()!==undefined;
 }
 reviewBlocked(id,reason){
  if(!['GENERIC_HOLDING_NOTICE_FIXED','COIN_PAGE_TOPBAR_IDENTITY_FIXED','POSITION_CLOSED_PRE_SUBMIT'].includes(reason))throw Error('EXPLICIT_REVIEW_REASON_REQUIRED');
  this.db.exec('BEGIN IMMEDIATE');
  try{
   const a=this.db.prepare('SELECT * FROM pump_publisher_attempts WHERE signal_id=?').get(id);
   const t=this.db.prepare('SELECT state FROM pump_publication_tasks WHERE signal_id=?').get(id);
   if(a?.state!=='blocked'||t?.state!=='blocked'||a.url)throw Error('ONLY_PRE_SUBMISSION_FAILURE_CAN_BE_REVIEWED');
   if(reason==='POSITION_CLOSED_PRE_SUBMIT'&&(!this.db.prepare("SELECT 1 FROM live_positions WHERE signal_id=? AND state='closed'").get(id)||
    !['EXTENSION_PUBLISHING_FAILED:identity:PUMP_ACCOUNT_NOT_VERIFIED','EXTENSION_PUBLISHING_FAILED:identity:WRONG_PUMP_ACCOUNT'].includes(a.error)))throw Error('CLOSED_PRE_SUBMIT_IDENTITY_FAILURE_REQUIRED');
   this.db.exec('CREATE TABLE IF NOT EXISTS pump_publication_reviews(signal_id TEXT,at REAL,reason TEXT,prior_attempt TEXT)');
   const now=Date.now()/1000;
   this.db.prepare('INSERT INTO pump_publication_reviews VALUES (?,?,?,?)').run(id,now,reason,JSON.stringify(a));
   this.db.prepare("UPDATE pump_publisher_attempts SET state='reviewed_skipped',updated_at=? WHERE signal_id=?").run(now,id);
   this.db.prepare("UPDATE pump_publication_tasks SET state='reviewed_skipped' WHERE signal_id=?").run(id);
   this.db.exec('COMMIT');
  }catch(e){this.db.exec('ROLLBACK');throw e;}
 }
 submitting(id){
  if(!this.positionOpen(id))throw Error('POSITION_NO_LONGER_OPEN');
  const r=this.db.prepare("UPDATE pump_publisher_attempts SET state='submitting',updated_at=? WHERE signal_id=? AND state='preparing'").run(Date.now()/1000,id);
  if(r.changes!==1)throw Error('PUBLICATION_ALREADY_ATTEMPTED');
  this.db.prepare("UPDATE pump_publication_tasks SET state='submitting' WHERE signal_id=?").run(id);
 }
 finish(task,url){
  const verified=verifiedUrl(url,task.mint);this.db.exec('BEGIN IMMEDIATE');
  try{
   const result=this.db.prepare("UPDATE pump_publisher_attempts SET state='published',url=?,updated_at=? WHERE signal_id=? AND state='submitting'").run(verified,Date.now()/1000,task.signal_id);
   if(result.changes!==1)throw Error('NO_SUBMISSION_TO_VERIFY');
   this.db.prepare("UPDATE pump_publication_tasks SET state='published',published_url=? WHERE signal_id=?").run(verified,task.signal_id);
   this.db.exec('COMMIT');return verified;
  }catch(e){this.db.exec('ROLLBACK');throw e;}
 }
 fail(id,error){
  const prior=this.db.prepare('SELECT state FROM pump_publisher_attempts WHERE signal_id=?').get(id);
  const state=prior?.state==='submitting'?'uncertain':'blocked';
  const safe=/^[A-Za-z_]+(?::[A-Za-z_]+){0,2}$/.test(error)&&error.length<=160?error:'PUBLISHER_UI_FAILURE';
  this.db.prepare('UPDATE pump_publisher_attempts SET state=?,error=?,updated_at=? WHERE signal_id=?').run(state,safe,Date.now()/1000,id);
  this.db.prepare('UPDATE pump_publication_tasks SET state=? WHERE signal_id=?').run(state,id);
 }
 close(){this.db.close();}
}
export async function accountVerified(page){
 const profile=page.getByRole('link',{name:'View profile',exact:true});
 return await profile.count()===1&&await profile.getAttribute('href')==='/profile/'+ACCOUNT;
}
export async function publishTask(page,task,queue){
 validTask(task);
 await page.goto('https://pump.fun/coin/'+task.mint,{waitUntil:'domcontentloaded'});
 await page.getByRole('link',{name:'View profile',exact:true}).waitFor({timeout:20000});
 if(!await accountVerified(page))throw Error('WRONG_PUMP_ACCOUNT');
 // Check the mint displayed by the coin header, not chart/portfolio text.
 const coinExplorer=page.locator('a[href="https://solscan.io/account/'+task.mint+'"]');
 await coinExplorer.waitFor({timeout:10000});
 if(await coinExplorer.count()!==1)throw Error('WRONG_COIN_PAGE');
 await page.getByRole('button',{name:'Create',exact:true}).click();
 await page.getByRole('menuitem',{name:'Callout',exact:true}).click();
 const dialog=page.getByRole('dialog');
 const text=await dialog.innerText();
 if(text.includes('Posting a callout requires holding'))throw Error('HOLDING_NOT_ELIGIBLE');
 await dialog.getByRole('textbox',{name:'Create a callout and alert your followers',exact:true}).fill(task.draft);
 const submit=dialog.getByRole('button',{name:/^Call \$/});
 if(!await submit.isEnabled())throw Error('CALL_BUTTON_DISABLED');
 if(!await accountVerified(page))throw Error('WRONG_PUMP_ACCOUNT');
 queue.submitting(task.signal_id); // Durable before the only submit click.
 await submit.click();
 await dialog.waitFor({state:'hidden',timeout:20000});
 await page.goto('https://pump.fun/profile/'+ACCOUNT,{waitUntil:'domcontentloaded'});
 // A closed composer or success toast alone is not publication evidence.
 const articles=page.getByRole('article').filter({hasText:task.draft.split('\n')[0]});
 await articles.first().waitFor({timeout:20000});
 const matching=[];
 for(let i=0;i<await articles.count();i++){
  const article=articles.nth(i),expand=article.getByRole('button',{name:'Show more',exact:true});
  if(await expand.count()===1)await expand.click();
  const evidence={text:await article.innerText(),links:await article.locator('a[href]').evaluateAll(nodes=>nodes.map(n=>({href:n.getAttribute('href'),name:n.getAttribute('aria-label')})))};
  try{matching.push(receiptUrl(evidence,task));}catch{}
 }
 const receipts=[...new Set(matching)];
 if(receipts.length!==1)throw Error('UNVERIFIED_PUBLICATION_RECEIPT');
 return queue.finish(task,receipts[0]);
}

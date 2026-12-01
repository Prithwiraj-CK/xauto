#!/usr/bin/env python3
"""Local-only call monitor and prospective paper ledger. Never executes trades."""
import argparse,csv,http.client,io,json,os,re,socket,sqlite3,threading,time,urllib.request,urllib.parse,urllib.error
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import notify
import execution
from callout_copy import source_draft, public_draft, is_negative_call
os.umask(0o077)
ROOT=Path(__file__).resolve().parent
CONFIG=json.loads((ROOT/'config.json').read_text())
DB=ROOT/'data'/'ledger.sqlite3'
LOCK=threading.Lock()
def utc(ts=None):return datetime.fromtimestamp(time.time() if ts is None else ts,timezone.utc).isoformat()
def conn():
 c=sqlite3.connect(DB,timeout=30);c.row_factory=sqlite3.Row;return c
def init():
 ROOT.joinpath('data').mkdir(exist_ok=True)
 with conn() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY,checked_at TEXT,status TEXT,seen INTEGER);CREATE TABLE IF NOT EXISTS source_health(name TEXT PRIMARY KEY,fail_streak INTEGER NOT NULL DEFAULT 0,alerted INTEGER NOT NULL DEFAULT 0);CREATE TABLE IF NOT EXISTS signals(id TEXT PRIMARY KEY,source TEXT,mint TEXT,created_at TEXT,observed_at TEXT,thesis TEXT,market_cap REAL,status TEXT,draft TEXT);CREATE TABLE IF NOT EXISTS publications(id INTEGER PRIMARY KEY,signal_id TEXT,platform TEXT,url TEXT UNIQUE,published_at TEXT);CREATE TABLE IF NOT EXISTS paper(id INTEGER PRIMARY KEY,signal_id TEXT UNIQUE,published_at REAL,entry_at REAL,entry REAL,mark REAL,exit REAL,exit_at REAL,qty REAL,cost REAL,status TEXT,reason TEXT,peak REAL,low REAL,quoted_at REAL,rules TEXT);CREATE TABLE IF NOT EXISTS scroll_campaigns(id TEXT PRIMARY KEY,url TEXT UNIQUE,published_at TEXT,ends_at TEXT);CREATE TABLE IF NOT EXISTS quotes(id INTEGER PRIMARY KEY,mint TEXT,at REAL,price REAL,liquidity REAL);CREATE TABLE IF NOT EXISTS signal_movements(signal_id TEXT PRIMARY KEY,source TEXT NOT NULL,mint TEXT NOT NULL,called_at REAL NOT NULL,call_mcap REAL,entry_price REAL,entry_at REAL,last_price REAL,last_liquidity REAL,last_at REAL,peak_price REAL,peak_at REAL,peak_pct REAL,low_price REAL,low_at REAL,low_pct REAL,caller_exited INTEGER NOT NULL DEFAULT 0,caller_exit_at TEXT,caller_exit_observed_at REAL,caller_exit_price REAL,caller_pnl_usd REAL,caller_pnl_pct REAL,caller_amount_held REAL,track_until REAL NOT NULL);CREATE TABLE IF NOT EXISTS signal_ticks(id INTEGER PRIMARY KEY,signal_id TEXT NOT NULL,at REAL NOT NULL,price REAL NOT NULL,liquidity REAL,UNIQUE(signal_id,at));CREATE INDEX IF NOT EXISTS idx_signal_ticks_sid_at ON signal_ticks(signal_id,at);''')
  notify.init(c)
  c.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',('started_at',utc()))
  c.execute('INSERT OR IGNORE INTO meta VALUES (?,?)',('paused','false'))
def request_json(url):
 req=urllib.request.Request(url,headers={'User-Agent':'SinclairCallDesk/1.0'})
 with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)
def fetch_profile(url,opener=None,clock=None,sleeper=None):
 opener=opener or urllib.request.urlopen;clock=clock or time.monotonic;sleeper=sleeper or time.sleep
 deadline=clock()+20
 for attempt in range(3):
  try:
   remaining=deadline-clock()
   if remaining<=0:raise TimeoutError('Profile request deadline')
   req=urllib.request.Request(url,headers={'User-Agent':'SinclairCallDesk/1.0','Origin':'https://pump.fun'})
   with opener(req,timeout=min(10,remaining)) as response:
    chunks=[];size=0
    while True:
     if clock()>=deadline:raise TimeoutError('Profile read deadline')
     chunk=response.read1(65536)
     if not chunk:break
     size+=len(chunk)
     if size>16*1024*1024:raise ValueError('Profile response too large')
     chunks.append(chunk)
    return b''.join(chunks).decode()
  except urllib.error.HTTPError as e:
   if e.code<500 or attempt>=2 or clock()>=deadline:raise
  except (urllib.error.URLError,TimeoutError,socket.timeout,http.client.HTTPException,ConnectionResetError):
   if attempt>=2 or clock()>=deadline:raise
  wait=min(0.5*(attempt+1),max(0.0,deadline-clock()))
  if wait>0:sleeper(wait)
 raise TimeoutError('Profile request deadline')

def flight_json_values(text):
 # React Flight text records carry a UTF-8 byte count, not a line count.
 # Their raw newlines must not hide the JSON record immediately after them.
 data=text.encode('utf-8');offset=0
 while offset<len(data):
  colon=data.find(b':',offset)
  if colon<0:return
  start=colon+1
  if data[start:start+1]==b'T':
   comma=data.find(b',',start)
   if comma<0:return
   try:size=int(data[start+1:comma],16)
   except ValueError:return
   offset=comma+1+size
   if offset>len(data):return
   continue
  end=data.find(b'\n',start)
  if end<0:end=len(data)
  try:yield json.loads(data[start:end])
  except ValueError:pass
  offset=end+1

def extract(html):
 rows={}
 def walk(v):
  if isinstance(v,dict):
   call=v.get('callout')
   if isinstance(call,dict) and call.get('calloutId') and v.get('coinMint') and v.get('chainId')==1399811149:
    pos={k:v.get(k) for k in ('isExited','updatedAt','amountHeld','pnlUsd','pnlPercentage','tokenPriceUsd') if k in v}
    rows[call['calloutId']]={**call,'mint':v['coinMint'],'coin':v.get('coin') or {},**({'_position':pos} if pos else {})}
   for child in v.values():walk(child)
  elif isinstance(v,list):
   for child in v:walk(child)
 stripped=(html or '').lstrip()
 if stripped.startswith(('{','[')):
  try:
   walk(json.loads(stripped))
   return list(rows.values())
  except ValueError:pass
 chunks=[]
 for s in re.findall(r'<script[^>]*>(.*?)</script>',html,re.S):
  m=re.fullmatch(r'self\.__next_f\.push\((.*)\)',s)
  if m:
   try:
    a=json.loads(m[1]);chunks.append(a[1] if isinstance(a[1],str) else '')
   except (ValueError,IndexError):pass
 for value in flight_json_values(''.join(chunks)):walk(value)
 return list(rows.values())

def fetch_portfolio_callouts(wallet):
 if not wallet:return []
 rows={}
 for filt in ('open','closed'):
  url=f'https://frontend-api-v3.pump.fun/user-portfolio/{urllib.parse.quote(wallet,safe="")}/public?filter={filt}&page=0&pageSize=100'
  for row in extract(fetch_profile(url)):
   rows[row['calloutId']]=row
 return list(rows.values())
MOVEMENT_TRACK_HOURS=24
def ensure_movement(c,signal_id,source_name,mint,called_at,call_mcap):
 c.execute('INSERT OR IGNORE INTO signal_movements(signal_id,source,mint,called_at,call_mcap,track_until) VALUES (?,?,?,?,?,?)',(signal_id,source_name,mint,float(called_at),call_mcap,float(called_at)+MOVEMENT_TRACK_HOURS*3600))
def record_caller_position(c,signal_id,pos,now):
 if not isinstance(pos,dict) or not pos:return
 m=c.execute('SELECT * FROM signal_movements WHERE signal_id=?',(signal_id,)).fetchone()
 if not m:return
 exited=1 if pos.get('isExited') is True else 0
 held=pos.get('amountHeld');pnl_u=pos.get('pnlUsd');pnl_p=pos.get('pnlPercentage')
 if exited and not m['caller_exited']:
  exit_price=m['last_price'] if m['last_price'] is not None else pos.get('tokenPriceUsd')
  c.execute('UPDATE signal_movements SET caller_exited=1,caller_exit_at=?,caller_exit_observed_at=?,caller_exit_price=?,caller_pnl_usd=?,caller_pnl_pct=?,caller_amount_held=? WHERE signal_id=?',(pos.get('updatedAt'),now,exit_price,pnl_u,pnl_p,held,signal_id))
 else:
  c.execute('UPDATE signal_movements SET caller_pnl_usd=?,caller_pnl_pct=?,caller_amount_held=? WHERE signal_id=?',(pnl_u,pnl_p,held,signal_id))
def record_movement_tick(c,signal_id,price,liquidity,at):
 c.execute('INSERT OR IGNORE INTO signal_ticks(signal_id,at,price,liquidity) VALUES (?,?,?,?)',(signal_id,at,price,liquidity))
 m=c.execute('SELECT * FROM signal_movements WHERE signal_id=?',(signal_id,)).fetchone()
 if not m:return
 entry=m['entry_price'] if m['entry_price'] is not None else price
 entry_at=m['entry_at'] if m['entry_at'] is not None else at
 peak=max(m['peak_price'],price) if m['peak_price'] is not None else price
 peak_at=m['peak_at'] if (m['peak_price'] is not None and m['peak_price']>=price) else at
 low=min(m['low_price'],price) if m['low_price'] is not None else price
 low_at=m['low_at'] if (m['low_price'] is not None and m['low_price']<=price) else at
 peak_pct=((peak/entry)-1.0)*100.0 if entry else None
 low_pct=((low/entry)-1.0)*100.0 if entry else None
 c.execute('UPDATE signal_movements SET entry_price=?,entry_at=?,last_price=?,last_liquidity=?,last_at=?,peak_price=?,peak_at=?,peak_pct=?,low_price=?,low_at=?,low_pct=? WHERE signal_id=?',(entry,entry_at,price,liquidity,at,peak,peak_at,peak_pct,low,low_at,low_pct,signal_id))
SOURCE_ALERT_CONSECUTIVE_FAILURES=2
def _source_health(c,name):
 row=c.execute('SELECT fail_streak,alerted FROM source_health WHERE name=?',(name,)).fetchone()
 return (int(row['fail_streak']),int(row['alerted'])) if row else (None,None)
def _set_source_health(c,name,fail_streak,alerted):
 c.execute('INSERT OR REPLACE INTO source_health VALUES (?,?,?)',(name,int(fail_streak),int(alerted)))
def source_cycle():
 expire_signals()
 with conn() as c:started=c.execute("SELECT value FROM meta WHERE key='started_at'").fetchone()[0]
 start_ts=datetime.fromisoformat(started).timestamp()
 for source in CONFIG['watchlist']:
  try:
   html=fetch_profile(source['profile'])
   rows=extract(html)
   if not rows and source.get('wallet'):
    rows=fetch_portfolio_callouts(source['wallet'])
   elif not rows:
    time.sleep(1)
    rows=extract(fetch_profile(source['profile']))
   now=time.time()
   with conn() as c:
    for row in rows:
     stamp=row.get('calloutTimestamp')
     if not stamp:continue
     try:created=datetime.fromisoformat(stamp.replace('Z','+00:00')).timestamp()
     except ValueError:continue
     existing=c.execute('SELECT status FROM signals WHERE id=?',(row['calloutId'],)).fetchone()
     if not existing:
      fresh=created>=start_ts and 0<=now-created<=CONFIG['max_new_call_age_seconds']
      negative=is_negative_call(row.get('thesis',''))
      cap=row.get('calledOutAtMcap')
      draft=source_draft(source,row,use_llm=False)
      status_val='skipped_negative' if (fresh and negative) else ('ready' if fresh else 'baseline')
      c.execute('INSERT OR IGNORE INTO signals VALUES (?,?,?,?,?,?,?,?,?)',(row['calloutId'],source['name'],row['mint'],stamp,utc(),row.get('thesis',''),cap,status_val,draft))
     else:
      status_val=existing['status']
     if status_val!='baseline' or (now-created<=MOVEMENT_TRACK_HOURS*3600 and created>=start_ts):
      if status_val!='baseline':
       ensure_movement(c,row['calloutId'],source['name'],row['mint'],created,row.get('calledOutAtMcap'))
      record_caller_position(c,row['calloutId'],row.get('_position'),now)
    for signal in c.execute("SELECT * FROM signals WHERE source=? AND status='ready'",(source['name'],)).fetchall():
     notify.enqueue(c,'signal:'+signal['id'],'New source call · '+signal['source'],f"Mint: {signal['mint']}\nSource time: {signal['created_at']}\nDetected: {signal['observed_at']}\nSource: {source['profile']}\n\nSource thesis (unverified claims): {signal['thesis'][:550]}\n\nPublic call preview (caller tracking stays private):\n{public_draft(signal['draft'])}\n\nSource detected only: this alert does not confirm a buy or a published callout. Buy/sell confirmations and publication results are reported separately.")
    old=c.execute('SELECT status FROM sources WHERE name=?',(source['name'],)).fetchone()
    streak,alerted=_source_health(c,source['name'])
    status='ok (partial profile coverage)' if rows else 'No callouts extracted; coverage unavailable'
    if rows:
     was_alerted=(alerted==1) if alerted is not None else bool(old and not old[0].startswith('ok'))
     if was_alerted:
      notify.enqueue(c,'source-recovered:'+source['name']+':'+str(int(now//3600)),'Source monitoring recovered',source['name']+': profile fetch and parsing succeeded; '+str(len(rows))+' visible callouts checked. Profile coverage remains partial.')
     _set_source_health(c,source['name'],0,0)
    else:
     new_streak=(streak or 0)+1
     new_alerted=alerted or 0
     if new_streak>=SOURCE_ALERT_CONSECUTIVE_FAILURES and (not new_alerted or not old or old[0]!=status):
      notify.enqueue(c,'source-empty:'+source['name']+':'+str(int(now//3600)),'Source coverage unavailable',source['name']+': the profile returned no extractable Solana callouts. This is not evidence of no new calls.')
      new_alerted=1
     _set_source_health(c,source['name'],new_streak,new_alerted)
    c.execute('INSERT OR REPLACE INTO sources VALUES (?,?,?,?)',(source['name'],utc(),status,len(rows)))
  except Exception as e:
   with conn() as c:
    safe_error=f'{type(e).__name__}'+(f' HTTP {e.code}' if hasattr(e,'code') else '')
    if isinstance(e,urllib.error.URLError) and not hasattr(e,'code'):safe_error+=' ('+type(e.reason).__name__+')'
    old=c.execute('SELECT status FROM sources WHERE name=?',(source['name'],)).fetchone()
    streak,alerted=_source_health(c,source['name'])
    new_streak=(streak or 0)+1
    new_alerted=alerted or 0
    if new_streak>=SOURCE_ALERT_CONSECUTIVE_FAILURES and (not new_alerted or not old or old[0]!=safe_error):
     notify.enqueue(c,'source-error:'+source['name']+':'+str(int(time.time()//3600)),'Source monitoring issue',source['name']+': '+safe_error+'; coverage may be incomplete.')
     new_alerted=1
    _set_source_health(c,source['name'],new_streak,new_alerted)
    c.execute('INSERT OR REPLACE INTO sources VALUES (?,?,?,?)',(source['name'],utc(),safe_error,0))
   if getattr(e,'code',None)==429:break
  time.sleep(.3)
def expire_signals(now=None):
 now=time.time() if now is None else now
 with conn() as c:
  for row in c.execute("SELECT id,created_at,status FROM signals WHERE status='ready'").fetchall():
   try:execution.eligible(dict(row),now,0)
   except execution.Refused:c.execute("UPDATE signals SET status='expired' WHERE id=? AND status='ready'",(row['id'],))
def quote(mint):
 d=request_json('https://api.dexscreener.com/token-pairs/v1/solana/'+urllib.parse.quote(mint,safe=''))
 pairs=[p for p in d if p.get('baseToken',{}).get('address')==mint and float(p.get('priceUsd') or 0)>0]
 if not pairs:return None
 p=max(pairs,key=lambda p:float((p.get('liquidity') or {}).get('usd') or 0))
 return float(p['priceUsd']),float((p.get('liquidity') or {}).get('usd') or 0)
def paper_tick(c,p,price,at):
 rules=json.loads(p['rules']);fee=rules['fee_pct_per_side']/100;slip=rules['slippage_pct_per_side']/100
 if p['status']=='waiting':
  if at<p['published_at']+rules['entry_delay_seconds']:return
  if at>p['published_at']+rules['entry_delay_seconds']+300:
   c.execute('UPDATE paper SET status=?,reason=? WHERE id=?',('unfilled','No eligible observed fill within five minutes',p['id']));return
  deployed=c.execute("SELECT coalesce(sum(cost),0) FROM paper WHERE status='open'").fetchone()[0]
  realized=0
  for old in c.execute("SELECT qty,exit,cost FROM paper WHERE status='closed'"):
   realized+=old['qty']*old['exit']-old['cost']
  cost=rules['paper_size_usd']
  if deployed+cost>rules['paper_bankroll_usd']+realized:
   c.execute('UPDATE paper SET reason=? WHERE id=?',('Waiting for demo bankroll capacity',p['id']));return
  entry=price*(1+slip);qty=cost/(entry*(1+fee))
  c.execute('UPDATE paper SET status=?,entry=?,mark=?,qty=?,cost=?,entry_at=?,peak=?,low=?,quoted_at=? WHERE id=?',('open',entry,price,qty,cost,at,price,price,at,p['id']));return
 peak=max(p['peak'],price);low=min(p['low'],price);reason=None
 if price/p['entry']>=rules['take_profit_multiple']:reason='Observed take profit'
 elif price/p['entry']<=rules['stop_loss_multiple']:reason='Observed stop loss'
 elif at-p['entry_at']>=rules['max_hold_hours']*3600:reason='Time exit'
 if reason:c.execute('UPDATE paper SET status=?,mark=?,exit=?,exit_at=?,reason=?,peak=?,low=?,quoted_at=? WHERE id=?',('closed',price,price*(1-slip)*(1-fee),at,reason,peak,low,at,p['id']))
 else:c.execute('UPDATE paper SET mark=?,peak=?,low=?,quoted_at=? WHERE id=?',(price,peak,low,at,p['id']))
def price_cycle():
 now=time.time()
 with conn() as c:
  positions=[dict(p) for p in c.execute("SELECT paper.*,signals.mint FROM paper JOIN signals ON signal_id=signals.id WHERE paper.status IN ('waiting','open')")]
  tracked=[dict(m) for m in c.execute('SELECT signal_id,mint FROM signal_movements WHERE track_until>=? ORDER BY called_at DESC LIMIT 25',(now,))]
 mints=[]
 for item in positions+tracked:
  if item['mint'] not in mints:mints.append(item['mint'])
 quotes_by_mint={}
 for mint in mints:
  try:
   q=quote(mint)
   if q:quotes_by_mint[mint]=q
  except Exception as e:
   for p in positions:
    if p['mint']==mint:
     with conn() as c:c.execute('UPDATE paper SET reason=? WHERE id=?',(f'Quote unavailable: {type(e).__name__}',p['id']))
 ts=time.time()
 for p in positions:
  q=quotes_by_mint.get(p['mint'])
  if not q:continue
  price,liquidity=q
  if liquidity<10000:
   with conn() as c:c.execute('UPDATE paper SET reason=? WHERE id=?',('Quote liquidity below $10,000; fill unavailable',p['id']))
   continue
  with conn() as c:
   c.execute('INSERT INTO quotes(mint,at,price,liquidity) VALUES (?,?,?,?)',(p['mint'],ts,price,liquidity));paper_tick(c,p,price,ts)
 with conn() as c:
  for m in tracked:
   q=quotes_by_mint.get(m['mint'])
   if q:record_movement_tick(c,m['signal_id'],q[0],q[1],ts)
def report_events():
 with conn() as c:
  for row in c.execute("SELECT paper.*,signals.mint,signals.source FROM paper JOIN signals ON signal_id=signals.id WHERE paper.status IN ('open','closed','unfilled')").fetchall():
   p=dict(row);price=p['exit'] if p['exit'] is not None else None
   net=(p['qty']*price-p['cost']) if price is not None and p['qty'] is not None else None
   detail=f"Source: {p['source']}\nMint: {p['mint']}\nStatus: {p['status']}\nSize: ${p['cost'] or json.loads(p['rules'])['paper_size_usd']:.2f}\nEntry: {p['entry']}\nExit: {p['exit']}\nReason: {p['reason'] or 'Observed quote entry'}"
   if net is not None:detail+=f"\nNet PAPER PnL after estimated costs: ${net:+.4f}"
   notify.enqueue(c,'paper:'+str(p['id'])+':'+p['status'],'Paper position · '+p['status'],detail+'\nSimulation only; no real transaction.')

def snapshot():
 with conn() as c:
  meta=dict(c.execute('SELECT key,value FROM meta'))
  signals=[dict(r) for r in c.execute("SELECT * FROM signals WHERE status!='baseline' ORDER BY created_at DESC LIMIT 200")]
  paper=[dict(r) for r in c.execute('SELECT paper.*,signals.source,signals.mint FROM paper JOIN signals ON signal_id=signals.id ORDER BY paper.id DESC')]
  for p in paper:
   if p['qty'] is None:p['net_pnl']=None;continue
   r=json.loads(p['rules']);exit_price=p['exit'] if p['exit'] is not None else p['mark']*(1-r['slippage_pct_per_side']/100)*(1-r['fee_pct_per_side']/100)
   p['net_pnl']=p['qty']*exit_price-p['cost']
  return {'scroll_active':(sum(0<=time.time()-datetime.fromisoformat(x['published_at']).timestamp()<18000 for x in c.execute("SELECT published_at FROM publications WHERE platform='x' AND url NOT IN (SELECT url FROM scroll_campaigns)"))+sum(datetime.fromisoformat(x['published_at']).timestamp()<=time.time()<datetime.fromisoformat(x['ends_at']).timestamp() for x in c.execute('SELECT * FROM scroll_campaigns'))) if CONFIG.get('x_scroll_enabled',False) else 0, 'notifications':{'configured':notify.SECRET.exists(),'counts':dict(c.execute('SELECT state,count(*) FROM notifications GROUP BY state'))},'meta':meta,'config':json.loads((ROOT/'config.json').read_text()),'sources':[dict(r) for r in c.execute('SELECT * FROM sources')],'signals':signals,'paper':paper,'publications':[dict(r) for r in c.execute('SELECT * FROM publications ORDER BY id DESC')],'baseline_count':c.execute("SELECT count(*) FROM signals WHERE status='baseline'").fetchone()[0]}
def register_publication(signal_id,platform,url):
 if platform not in ('x','pump'):raise ValueError('Invalid platform')
 if platform=='x' and not CONFIG.get('x_publishing_enabled',False):raise ValueError('Pump-only workflow: new X publications are disabled')
 pattern=r'https://x\.com/SinClair_0000/status/(\d+)' if platform=='x' else r'https://pump\.fun/(?:coin|post)/[^\s]+'
 if not re.fullmatch(pattern,url):raise ValueError('Expected own X status URL or public Pump post/coin URL')
 now=time.time()
 if platform=='x':
  ident=int(url.rsplit('/',1)[1]);now=((ident>>22)+1288834974657)/1000
  if abs(time.time()-now)>600:raise ValueError('Record X publication within 10 minutes. Older records cannot get a prospective entry.')
 with conn() as c:
  sig=c.execute('SELECT * FROM signals WHERE id=? AND status!=?',(signal_id,'baseline')).fetchone()
  if not sig:raise ValueError('No eligible monitored call')
  # This is an operator attestation. Never marks an API send as complete by itself.
  c.execute('INSERT OR IGNORE INTO publications(signal_id,platform,url,published_at) VALUES (?,?,?,?)',(signal_id,platform,url,utc(now)))
  c.execute('INSERT OR IGNORE INTO paper(signal_id,published_at,status,rules) VALUES (?,?,?,?)',(signal_id,now,'waiting',json.dumps(CONFIG)))
  notify.enqueue(c,'publication:'+platform+':'+url,'Publication recorded · '+platform,f"Source: {sig['source']}\nMint: {sig['mint']}\nURL: {url}\nPublication: {utc(now)}\nPaper ledger scheduled. Pump-only workflow; X engagement disabled. Operator-attested publication.")
 return {'recorded':True,'verification':'operator-attested URL; actual posting is not performed by the dashboard'}
def recover_publication_receipts():
 # A browser timeout is not a failed post. Reconcile against our public
 # profile, requiring exact mint + full text + unique own callout ID.
 # This path never submits or retries a callout.
 execution_db=ROOT/'data/execution.sqlite3'
 if not execution_db.exists():return []
 try:
  with sqlite3.connect(execution_db) as c:
   if not c.execute("SELECT 1 FROM sqlite_master WHERE name='pump_publication_tasks'").fetchone():return []
   if not c.execute("SELECT 1 FROM pump_publication_tasks WHERE state='uncertain' LIMIT 1").fetchone():return []
  from publication_recovery import recover,PROFILE
  rows=extract(fetch_profile(PROFILE))
  if not rows:rows=fetch_portfolio_callouts('6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL')
  return recover(ROOT,rows)
 except Exception as e:
  with conn() as c:c.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',('publication_recovery_error',type(e).__name__))
  return []

def worker():
 while True:
  try:
   with conn() as c:paused=c.execute("SELECT value FROM meta WHERE key='paused'").fetchone()[0]=='true'
   if not paused:source_cycle()
   recover_publication_receipts()
   price_cycle()
   report_events()
   notify.flush(conn)
   with conn() as c:c.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',('heartbeat',utc()))
  except Exception as e:
   with conn() as c:c.execute('INSERT OR REPLACE INTO meta VALUES (?,?)',('last_error',f'{type(e).__name__}: {str(e)[:160]}'))
  time.sleep(CONFIG['source_poll_seconds'])
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def send(self,status,body,typ='application/json'):
  self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'");self.end_headers();self.wfile.write(body)
 def do_GET(self):
  if self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost'):self.send(403,b'{}');return
  if self.path=='/api/state':self.send(200,json.dumps(snapshot()).encode())
  elif self.path=='/api/backtest.json':
   with conn() as c:
    movements=[dict(r) for r in c.execute('SELECT * FROM signal_movements ORDER BY called_at DESC')]
    ticks=[dict(r) for r in c.execute('SELECT signal_id,at,price,liquidity FROM signal_ticks ORDER BY signal_id,at')]
   self.send(200,json.dumps({'movements':movements,'ticks':ticks}).encode())
  elif self.path=='/api/backtest.csv':
   with conn() as c:movements=[dict(r) for r in c.execute('SELECT * FROM signal_movements ORDER BY called_at DESC')]
   buf=io.StringIO()
   if movements:
    w=csv.DictWriter(buf,fieldnames=list(movements[0]));w.writeheader();w.writerows(movements)
   else:buf.write('signal_id,source,mint,called_at,peak_pct,low_pct,caller_exited\n')
   self.send(200,buf.getvalue().encode(),'text/csv')
  elif self.path=='/api/export':
   data=snapshot()['paper'];buf=io.StringIO()
   if data:
    w=csv.DictWriter(buf,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
   else:buf.write('signal_id,status,net_pnl\n')
   self.send(200,buf.getvalue().encode(),'text/csv')
  elif self.path in ('/','/index.html'):self.send(200,(ROOT/'index.html').read_bytes(),'text/html; charset=utf-8')
  else:self.send(404,b'{}')
 def do_POST(self):self.send(405,b'{"error":"Read-only dashboard. Use the CLI to record confirmed publications."}')
def main():
 init();a=argparse.ArgumentParser();a.add_argument('--once',action='store_true');a.add_argument('--record',nargs=3,metavar=('SIGNAL_ID','PLATFORM','URL'));args=a.parse_args()
 if args.record:print(json.dumps(register_publication(*args.record)));return
 if args.once:source_cycle();price_cycle();print(json.dumps({'sources':snapshot()['sources']}));return
 threading.Thread(target=worker,daemon=True).start();print('Private Call Desk: http://127.0.0.1:8787',flush=True);ThreadingHTTPServer(('127.0.0.1',8787),Handler).serve_forever()
if __name__=='__main__':main()

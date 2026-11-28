#!/usr/bin/env python3
"""Rotate verified X campaign links under one Telegram ten-new-link cadence."""
import argparse,asyncio,fcntl,json,os,re,sys,time
from urllib.parse import urlsplit
import urllib.request,urllib.error
from datetime import datetime,timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parent
XAUTO_ROOT=Path(os.environ.get('XAUTO_ROOT',str(ROOT.parent))).resolve()
sys.path.insert(0,str(XAUTO_ROOT))
from integrations import orbit
import run_daily
orbit.ROOT=XAUTO_ROOT
import server
DATA=ROOT/'data'/'scroll'
def init_campaigns():
 with server.conn() as c:
  c.execute('CREATE TABLE IF NOT EXISTS scroll_campaigns(id TEXT PRIMARY KEY,url TEXT UNIQUE,published_at TEXT,ends_at TEXT)')
def add_campaign(url,hours,now=None):
 if not server.CONFIG.get('x_scroll_enabled',False):raise ValueError('Pump-only workflow: X campaigns disabled')
 now=time.time() if now is None else now
 if not 0<hours<=24:raise ValueError('Duration must be between 0 and 24 hours')
 parsed=urlsplit(url)
 if parsed.scheme!='https' or parsed.netloc!='x.com' or not re.fullmatch(r'/SinClair_0000/status/[0-9]+',parsed.path):
  raise ValueError('Expected an own Sinclair X post URL')
 url='https://x.com'+parsed.path
 init_campaigns()
 with server.conn() as c:
  # Re-running setup must not extend an already registered campaign.
  c.execute('INSERT OR IGNORE INTO scroll_campaigns VALUES (?,?,?,?)',('manual-'+parsed.path.rsplit('/',1)[1],url,server.utc(now),server.utc(now+hours*3600)))
  return dict(c.execute('SELECT * FROM scroll_campaigns WHERE url=?',(url,)).fetchone())
def active_campaigns(now):
 if not server.CONFIG.get('x_scroll_enabled',False):return []
 init_campaigns()
 with server.conn() as c:
  rows=[dict(r) for r in c.execute("SELECT * FROM publications WHERE platform='x' ORDER BY published_at")]
  manual=[dict(r) for r in c.execute('SELECT * FROM scroll_campaigns ORDER BY published_at')]
 for r in rows:
  r['ends_at']=server.utc(datetime.fromisoformat(r['published_at']).timestamp()+5*3600)
 # Explicit campaigns override the default post-relative window, including expiry.
 override={r['url'] for r in manual}
 rows=[r for r in rows if r['url'] not in override]+manual
 return [r for r in rows if datetime.fromisoformat(r['published_at']).timestamp()<=now<datetime.fromisoformat(r['ends_at']).timestamp()]
def proxy_ready():
 proxy=os.environ.get('X_BOT_PROXY')
 if not proxy:return False
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({'http':proxy,'https':proxy}))
 try:
  with opener.open('https://x.com',timeout=20):return True
 except urllib.error.HTTPError as exc:
  return exc.code not in (402,407,429,500,502,503,504)
 except (urllib.error.URLError,OSError):return False
async def cycle():
 run_daily.load_env();now=time.time();rows=active_campaigns(now)
 if not rows:return
 statepath=DATA/'campaign.json'
 state=json.loads(statepath.read_text()) if statepath.exists() else {}
 if not proxy_ready():
  state['status']='blocked_proxy';state['checked_at']=server.utc();statepath.write_text(json.dumps(state));print('Scroll blocked: proxy health check failed; no X actions attempted',flush=True);return
 state['status']='running';state['checked_at']=server.utc()
 pending=next((r for r in rows if r['url']==state.get('inflight')),None)
 selected=pending or rows[int(state.get('next_index',0))%len(rows)]
 state['inflight']=selected['url'];statepath.write_text(json.dumps(state))
 start=datetime.fromisoformat(selected['published_at']).astimezone(orbit.IST);end=datetime.fromisoformat(selected['ends_at']).astimezone(orbit.IST)
 campaign_dir=DATA/str(selected['id']);campaign_dir.mkdir(exist_ok=True)
 orbit.STATE=campaign_dir/'orbit_state.json';orbit.OUT=campaign_dir
 orbit.post_scroll_window=lambda when:(start,end,selected['url']) if start<=when<end else None
 # Count ten new member links after ANY of our previous shares, including other active tweets.
 client=orbit.TelegramClient(str(XAUTO_ROOT/'out'/'telegram'),int(os.environ['TG_API_ID']),os.environ['TG_API_HASH'])
 await client.connect()
 try:
  if not await client.is_user_authorized():raise RuntimeError('Telegram session not authorized')
  me=await client.get_me()
  def own_share(messages,url):
   own=[m for m in messages if getattr(m,'sender_id',None)==me.id and orbit.TWEET.search(getattr(m,'message','') or '')]
   return max(own,key=lambda m:m.id) if own else None
  orbit.latest_own_share=own_share
  before=orbit.load_state().get(start.date().isoformat()+':scroll:last_anchor')
  await orbit.execute_post_scroll(client,orbit.now_ist(),False)
  after=orbit.load_state().get(start.date().isoformat()+':scroll:last_anchor')
  if after!=before:
   with server.conn() as db:server.notify.enqueue(db,'scroll:'+str(after),'Scroll cycle complete',f"Tweet: {selected['url']}\nTelegram share: {after}\nCutoff: {end.isoformat()}\nTen-new-member-link cadence completed.")
   state['inflight']=None;state['next_index']=int(state.get('next_index',0))+1;state['last_share_at']=server.utc();state['last_shared_url']=selected['url'];statepath.write_text(json.dumps(state))
 finally:await client.disconnect()
def main():
 server.init();DATA.mkdir(exist_ok=True);(XAUTO_ROOT/'out').mkdir(exist_ok=True)
 parser=argparse.ArgumentParser();parser.add_argument('--add');parser.add_argument('--hours',type=float,default=4);parser.add_argument('--list',action='store_true');args=parser.parse_args()
 if args.add:print(json.dumps(add_campaign(args.add,args.hours)));return
 if args.list:print(json.dumps(active_campaigns(time.time())));return
 with (DATA/'worker.lock').open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return
  # Avoid sharing a Telegram session or X cadence with the legacy runner.
  with (XAUTO_ROOT/'out'/'.orbit.lock').open('a') as legacy:
   try:fcntl.flock(legacy,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:return
   asyncio.run(cycle())
if __name__=='__main__':main()

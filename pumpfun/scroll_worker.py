#!/usr/bin/env python3
"""Rotate verified X campaign links under one Telegram ten-new-link cadence."""
import asyncio,fcntl,json,os,sys,time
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
def active_campaigns(now):
 with server.conn() as c:rows=[dict(r) for r in c.execute("SELECT * FROM publications WHERE platform='x' ORDER BY published_at")]
 return [r for r in rows if 0<=(now-datetime.fromisoformat(r['published_at']).timestamp())<5*3600]
async def cycle():
 run_daily.load_env();now=time.time();rows=active_campaigns(now)
 if not rows:return
 statepath=DATA/'campaign.json'
 state=json.loads(statepath.read_text()) if statepath.exists() else {}
 pending=next((r for r in rows if r['url']==state.get('inflight')),None)
 selected=pending or rows[int(state.get('next_index',0))%len(rows)]
 state['inflight']=selected['url'];statepath.write_text(json.dumps(state))
 start=datetime.fromisoformat(selected['published_at']).astimezone(orbit.IST);end=start+timedelta(hours=5)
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
 with (DATA/'worker.lock').open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return
  # Avoid sharing a Telegram session or X cadence with the legacy runner.
  with (XAUTO_ROOT/'out'/'.orbit.lock').open('a') as legacy:
   try:fcntl.flock(legacy,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:return
   asyncio.run(cycle())
if __name__=='__main__':main()

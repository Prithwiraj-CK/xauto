"""Discord webhook outbox. Secrets never enter payloads, logs or public state."""
import json,time,urllib.request,urllib.error
from pathlib import Path
SECRET=Path.home()/'.config'/'sinclair-call-desk'/'discord_webhook'
def init(c):
 c.execute('''CREATE TABLE IF NOT EXISTS notifications(event_key TEXT PRIMARY KEY,title TEXT,body TEXT,state TEXT DEFAULT 'queued',attempts INTEGER DEFAULT 0,retry_at REAL DEFAULT 0,message_id TEXT,error TEXT)''')
def enqueue(c,key,title,body):
 c.execute('INSERT OR IGNORE INTO notifications(event_key,title,body) VALUES (?,?,?)',(key,title[:180],body[:1600]))
def flush(connect,opener=None,url=None):
 if url is None:
  if not SECRET.exists():return
  url=SECRET.read_text().strip()
 if not url.startswith('https://discord.com/api/webhooks/'):raise ValueError('Invalid webhook destination')
 opener=opener or urllib.request.urlopen
 # A crash after sending may be uncertain. Do not silently double-post on recovery.
 with connect() as c:
  c.execute("UPDATE notifications SET state='uncertain',error='Interrupted send; inspect Discord before retry' WHERE state='sending'")
  pending=[dict(x) for x in c.execute("SELECT * FROM notifications WHERE state IN ('queued','retry') AND retry_at<=? ORDER BY rowid LIMIT 8",(time.time(),))]
 for event in pending:
  content='**'+event['title']+'**\n'+event['body']
  payload=json.dumps({'content':content,'allowed_mentions':{'parse':[]}}).encode()
  request=urllib.request.Request(url+('?' if '?' not in url else '&')+'wait=true',data=payload,headers={'Content-Type':'application/json','User-Agent':'SinclairCallDesk/1.0'},method='POST')
  with connect() as c:c.execute("UPDATE notifications SET state='sending',attempts=attempts+1 WHERE event_key=?",(event['event_key'],))
  try:
   with opener(request,timeout=20) as response:
    data=json.load(response)
    if not data.get('id'):raise ValueError('Discord response missing message id')
   with connect() as c:c.execute("UPDATE notifications SET state='sent',message_id=?,error=NULL WHERE event_key=?",(str(data['id']),event['event_key']))
  except urllib.error.HTTPError as error:
   # Explicit HTTP rejection can be retried. Never include request URLs or response secrets.
   retry=error.code==429 or error.code>=500
   with connect() as c:c.execute('UPDATE notifications SET state=?,retry_at=?,error=? WHERE event_key=?',('retry' if retry else 'failed',time.time()+max(60,min(3600,60*(event['attempts']+1))),f'Discord HTTP {error.code}',event['event_key']))
   break
  except Exception as error:
   with connect() as c:c.execute("UPDATE notifications SET state='uncertain',error=? WHERE event_key=?",(f'{type(error).__name__}: send outcome unknown; inspect Discord',event['event_key']))
   break

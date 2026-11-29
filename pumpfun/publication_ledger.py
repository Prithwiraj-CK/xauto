"""Copy verified Pump receipts into the dashboard and prospective paper ledger."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import time
from urllib.parse import urlparse, parse_qs


def record_verified(root, task, now=None):
    root = Path(root)
    if task['state'] != 'published':
        raise ValueError('PUBLICATION_NOT_VERIFIED')
    url = task['published_url']
    parsed = urlparse(url)
    own_id = parse_qs(parsed.query).get('highlight_callout', [''])[0]
    if (parsed.scheme != 'https' or parsed.netloc != 'pump.fun'
            or parsed.path != '/coin/'+task['mint']
            or not re.fullmatch(r'[0-9a-fA-F-]{36}', own_id)
            or own_id == task['signal_id']):
        raise ValueError('INVALID_OWN_PUBLICATION_RECEIPT')
    db = root/'data/ledger.sqlite3'
    if not db.exists():
        raise ValueError('DASHBOARD_LEDGER_MISSING')
    now = time.time() if now is None else now
    with sqlite3.connect(db) as c:
        signal = c.execute("SELECT mint FROM signals WHERE id=? AND status!='baseline'", (task['signal_id'],)).fetchone()
        if not signal or signal[0] != task['mint']:
            raise ValueError('SOURCE_SIGNAL_MISMATCH')
        c.execute('INSERT OR IGNORE INTO publications(signal_id,platform,url,published_at) VALUES (?,?,?,?)',
                  (task['signal_id'], 'pump', url, datetime.fromtimestamp(now, timezone.utc).isoformat()))
        rules = json.loads((root/'config.json').read_text())
        c.execute('INSERT OR IGNORE INTO paper(signal_id,published_at,status,rules) VALUES (?,?,?,?)',
                  (task['signal_id'], now, 'waiting', json.dumps(rules)))

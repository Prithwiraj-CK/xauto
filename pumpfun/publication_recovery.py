"""Recover lost receipts from exact, public own-profile records. Never repost."""
import json
import re
import sqlite3
import time
from callout_copy import public_draft
from publication_ledger import record_verified

PROFILE = 'https://pump.fun/profile/Sinclair6969'


def _norm(text):
    return ' '.join(str(text or '').split())


def recover(root, rows, now=None):
    now = time.time() if now is None else now
    recovered = []
    with sqlite3.connect(root / 'data/execution.sqlite3') as c:
        c.row_factory = sqlite3.Row
        c.execute('''CREATE TABLE IF NOT EXISTS pump_publication_recoveries
                     (signal_id TEXT PRIMARY KEY, observed_at REAL, evidence TEXT)''')
        tasks = c.execute("SELECT * FROM pump_publication_tasks WHERE state='uncertain'").fetchall()
        for task in tasks:
            expected = _norm(public_draft(task['draft']))
            if not expected:
                continue
            matches = {r['calloutId']: r for r in rows
                       if r.get('mint') == task['mint'] and _norm(r.get('thesis')) == expected
                       and r.get('calloutId') != task['signal_id']}
            if len(matches) != 1:
                continue
            own_id, row = next(iter(matches.items()))
            if not re.fullmatch(r'[0-9a-fA-F-]{36}', own_id):
                continue
            url = 'https://pump.fun/coin/' + task['mint'] + '?highlight_callout=' + own_id
            evidence = json.dumps({'profile': PROFILE, 'callout': row}, ensure_ascii=False)
            c.execute('INSERT OR IGNORE INTO pump_publication_recoveries VALUES (?,?,?)',
                      (task['signal_id'], now, evidence))
            c.execute("UPDATE pump_publication_tasks SET state='published',published_url=? WHERE signal_id=? AND state='uncertain'",
                      (url, task['signal_id']))
            c.execute("UPDATE pump_publisher_attempts SET state='published',url=?,updated_at=? WHERE signal_id=? AND state='uncertain'",
                      (url, now, task['signal_id']))
            recovered.append({**dict(task), 'state': 'published', 'published_url': url})
    for task in recovered:
        record_verified(root, task, now)
    return recovered

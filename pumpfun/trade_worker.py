"""Owner-started trade coordinator. Default is a read-only status report.

Never run --live from an agent. Live mode requires a separately reviewed owner
authorization file and an enabled configuration, neither created by this module.
"""
import argparse
from datetime import datetime, timezone
from decimal import Decimal
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
import urllib.request
import notify
from publication_ledger import record_verified
from execution import Budget, Refused, eligible, target_reached

os.umask(0o077)
ROOT = Path(__file__).resolve().parent
WALLET = '6RP9c2A4Q9fW4qW37sdf4v84Qiu5V1wttWm2qHj7noHL'
AUTH = Path.home() / '.config/sinclair-call-desk/privy-live-authorization.json'
PUBLISHER = Path.home() / '.config/sinclair-call-desk/pump-publisher-readiness.json'
JOURNAL = Path.home() / '.config/sinclair-call-desk/execution-journal'


def journal_clean(job_id):
    return not any((JOURNAL / (job_id + suffix)).exists() for suffix in ('.lock', '.json', '.signed'))


def pre_signing_block(result, job_id):
    return (result.get('phase') == 'blocked' and result.get('signed') is False
            and result.get('submitted') is False and not result.get('signature') and journal_clean(job_id))


def sell_retry_delay(attempt):
    return min(3600, 60 * 2 ** min(6, max(0, attempt - 1)))


def publisher_ready(root=ROOT, now=None, path=PUBLISHER):
    """A stopped browser must stop new entries without stopping sell monitoring."""
    now = time.time() if now is None else now
    try:
        record = json.loads(Path(path).read_text())
        age = now - record['checked_at']
        return (record.get('version') == 1 and record.get('ready') is True
                and record.get('mode') == 'publisher_running'
                and record.get('account') == 'Sinclair6969' and record.get('wallet') == WALLET
                and Path(record['root']).resolve() == Path(root).resolve()
                and 0 <= age <= 30)
    except (OSError, ValueError, TypeError, KeyError):
        return False


def bridge(request):
    result = subprocess.run(['node', str(ROOT/'signing/privy/bridge.mjs')],
                            input=json.dumps(request), text=True, capture_output=True, timeout=120)
    # Never forward subprocess stderr: vendor exceptions can contain credentials.
    try:
        return json.loads(result.stdout)
    except (ValueError, TypeError):
        return {'phase':'uncertain', 'error':'BRIDGE_RESULT_UNAVAILABLE'}


def token_total(rows, mint):
    selected = [r for r in rows or [] if r.get('owner') == WALLET and r.get('mint') == mint]
    return sum(int(r['uiTokenAmount']['amount']) for r in selected), (selected[0]['uiTokenAmount']['decimals'] if selected else None)


class Coordinator:
    def __init__(self, root=ROOT, adapter=bridge):
        self.root, self.adapter = Path(root), adapter
        self.root.joinpath('data').mkdir(exist_ok=True)
        self.budget = Budget(self.root/'data/execution.sqlite3')
        with self.budget.connect() as c:
            notify.init(c)
            c.executescript('''
            CREATE TABLE IF NOT EXISTS execution_jobs(job_id TEXT PRIMARY KEY,signal_id TEXT,mint TEXT,
              side TEXT,state TEXT,signature TEXT,economics TEXT,created_at REAL,evidence TEXT);
            CREATE TABLE IF NOT EXISTS live_positions(signal_id TEXT PRIMARY KEY,mint TEXT,raw_amount TEXT,
              decimals INTEGER,entry_unit_usd TEXT,entry_signature TEXT,entry_at REAL,state TEXT,exit_signature TEXT);
            CREATE TABLE IF NOT EXISTS pump_publication_tasks(signal_id TEXT PRIMARY KEY,mint TEXT,draft TEXT,
              state TEXT,created_at REAL,published_url TEXT);
            ''')

    def consider_entry(self, signal, now, authorization, reports_ready=True, publisher_ok=None):
        """Keep the existing entry gates, but retain each distinct refusal reason."""
        try:
            armed = datetime.fromisoformat(authorization['armed_at'].replace('Z','+00:00')).timestamp()
            eligible(signal, now, armed)
            if not reports_ready:raise Refused('PUBLICATION_REPORTING_UNAVAILABLE')
            if not (publisher_ready() if publisher_ok is None else publisher_ok):
                raise Refused('PUBLISHER_UNAVAILABLE')
            return self.entry(signal, now, authorization)
        except Refused as error:
            reason=str(error)
            if not reason or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ_' for c in reason):reason='ENTRY_REFUSED'
            detail=json.dumps({'reason':reason})
            with self.budget.connect() as c:
                c.execute("INSERT INTO execution_audit(signal_id,at,event,detail) SELECT ?,?,'entry_skipped',? "
                          "WHERE NOT EXISTS(SELECT 1 FROM execution_audit WHERE signal_id=? AND event='entry_skipped' AND detail=?)",
                          (signal['id'],now,detail,signal['id'],detail))
            return {'phase':'skipped','reason':reason}

    def entry(self, signal, now, authorization):
        draft = signal.get('draft', '')
        if ('Source: https://pump.fun/profile/' not in draft or
                'https://pump.fun/coin/'+signal['mint']+'?highlight_callout='+signal['id'] not in draft):
            raise Refused('ATTRIBUTED_PUBLICATION_DRAFT_REQUIRED')
        armed = datetime.fromisoformat(authorization['armed_at'].replace('Z','+00:00')).timestamp()
        self.budget.reserve(signal, now, armed)
        job_id = 'buy-'+hashlib.sha256(signal['id'].encode()).hexdigest()[:48]
        with self.budget.connect() as c:
            c.execute('INSERT INTO execution_jobs VALUES (?,?,?,?,?,?,?,?,?)',
                      (job_id,signal['id'],signal['mint'],'buy','preparing',None,None,now,None))
        self.budget.transition(signal['id'],'submitting',now)
        try:
            result = self.adapter({'action':'execute-buy','owner_started_live':True,'job_id':job_id,
                                   'mint':signal['mint'],'signal_id':signal['id'],
                                   'source_created_at':signal['created_at'],
                                   'budget_db':str(self.budget.path)})
        except Exception:
            result = {'phase':'uncertain','error':'BRIDGE_INTERRUPTED'}
        # Even an explicit rejection is not automatically retried or refunded;
        # this conservative accounting avoids duplicate buys after lost replies.
        # A deterministic pre-signing block keeps the same-day charge without
        # leaving an ambiguous submission that deadlocks the next IST day.
        journal = Path.home() / '.config/sinclair-call-desk/execution-journal'
        preflight_blocked = (result.get('phase') == 'blocked' and result.get('signed') is False
                             and result.get('submitted') is False and not result.get('signature')
                             and not (journal / (job_id + '.lock')).exists()
                             and not (journal / (job_id + '.json')).exists())
        evidence = json.dumps({'phase': result.get('phase'), 'error': result.get('error'),
                               **({'signed': False, 'submitted': False} if preflight_blocked else {})})
        if preflight_blocked:
            self.budget.transition(signal['id'], 'blocked', time.time(), None, evidence)
        else:
            self.budget.transition(signal['id'], 'uncertain', time.time())
        economics={**(result.get('order_economics') or {}),'message_sha256':result.get('message_sha256'),'source_draft':signal.get('draft',''),
                   'source_created_at':signal.get('created_at')}
        with self.budget.connect() as c:
            c.execute('UPDATE execution_jobs SET state=?,signature=?,economics=?,evidence=? WHERE job_id=?',
                      ('submitted' if result.get('phase')=='submitted' else 'blocked' if preflight_blocked else 'uncertain',result.get('signature'),
                       json.dumps(economics),evidence,job_id))
            notify.enqueue(c,'entry-job:'+job_id,'Entry job · '+result.get('phase','unknown'),
                           'Source: '+str(signal.get('source','unknown'))+'\nMint: '+signal['mint']+'\nNo fill is claimed until chain confirmation.\nStatus: '+str(result.get('phase')))
        return result

    def publication_reports(self):
        with self.budget.connect() as c:
            for task in c.execute("SELECT * FROM pump_publication_tasks WHERE state IN ('published','blocked','uncertain')").fetchall():
                if task['state'] == 'published':
                    record_verified(self.root, task)
                notify.enqueue(c,'publication:'+task['signal_id']+':'+task['state'],
                               'Pump publication · '+task['state'],
                               'Mint: '+task['mint']+'\n'+(task['published_url'] or 'No verified publication URL. Inspect before retrying.')+'\n\n'+task['draft'])

    def reconcile(self, now):
        self.recover_pre_signing_sells(now)
        # Recover a known public signature if the child completed its durable
        # journal write but its stdout reply was lost. Never rebroadcast it.
        journal=Path.home()/'.config/sinclair-call-desk/execution-journal'
        with self.budget.connect() as c:
            for row in c.execute("SELECT * FROM execution_jobs WHERE state='uncertain' AND signature IS NULL").fetchall():
                try:receipt=json.loads((journal/(row['job_id']+'.json')).read_text())
                except (FileNotFoundError,ValueError):continue
                if receipt.get('signature') and receipt.get('message_sha256'):
                    economics={**receipt.get('economics',{}),**(json.loads(row['economics'] or 'null') or {})}
                    economics['message_sha256']=receipt['message_sha256']
                    c.execute('UPDATE execution_jobs SET signature=?,economics=? WHERE job_id=?',
                              (receipt['signature'],json.dumps(economics),row['job_id']))
        with self.budget.connect() as c:
            jobs = [dict(r) for r in c.execute("SELECT * FROM execution_jobs WHERE state IN ('submitted','uncertain') AND signature IS NOT NULL")]
        for job in jobs:
            evidence = self.adapter({'action':'reconcile','signature':job['signature']})
            if evidence.get('phase') not in {'confirmed','chain_failed'}:
                continue
            serialized = json.dumps(evidence)
            if evidence['phase']=='chain_failed':
                if job['side']=='buy':
                    with self.budget.connect() as c:
                        state=c.execute('SELECT state FROM execution_reservations WHERE signal_id=?',(job['signal_id'],)).fetchone()[0]
                    if state!='failed':self.budget.transition(job['signal_id'],'failed',now,job['signature'],serialized)
                with self.budget.connect() as c:
                    c.execute("UPDATE execution_jobs SET state='failed',evidence=? WHERE job_id=?",(serialized,job['job_id']))
                    if job['side']=='sell':
                        c.execute("UPDATE live_positions SET state='manual_review' WHERE signal_id=?",(job['signal_id'],))
                continue
            before, _ = token_total(evidence.get('pre_token_balances'),job['mint'])
            after, decimals = token_total(evidence.get('post_token_balances'),job['mint'])
            economics = json.loads(job['economics'] or 'null') or {}
            if not economics.get('message_sha256') or economics['message_sha256']!=evidence.get('message_sha256'):
                with self.budget.connect() as c:
                    c.execute("UPDATE execution_jobs SET state='manual_review',evidence=? WHERE job_id=?",(serialized,job['job_id']))
                continue
            if job['side']=='buy':
                qty = after-before
                usd = economics.get('input_usd')
                if qty<=0 or decimals is None or not isinstance(usd,(int,float)) or not 0<usd<=2:
                    with self.budget.connect() as c:
                        c.execute("UPDATE execution_jobs SET state='manual_review',evidence=? WHERE job_id=?",(serialized,job['job_id']))
                    continue
                # USD book entry is quote-derived; quantities/signature/fees are
                # chain-confirmed. It is not a claimed historical USD oracle.
                unit = Decimal(str(usd))/(Decimal(qty)/(Decimal(10)**decimals))
                with self.budget.connect() as c:
                    reservation=c.execute('SELECT state FROM execution_reservations WHERE signal_id=?',(job['signal_id'],)).fetchone()
                if reservation['state'] not in {'confirmed','closed'}:
                    self.budget.transition(job['signal_id'],'confirmed',now,job['signature'],serialized)
                with self.budget.connect() as c:
                    c.execute('INSERT OR IGNORE INTO live_positions VALUES (?,?,?,?,?,?,?,?,?)',
                              (job['signal_id'],job['mint'],str(qty),decimals,str(unit),job['signature'],
                               evidence.get('block_time') or now,'open',None))
                    c.execute("INSERT OR IGNORE INTO pump_publication_tasks VALUES (?,?,?,?,?,?)",
                              (job['signal_id'],job['mint'],economics.get('source_draft',''),'awaiting_publisher',now,None))
            else:
                with self.budget.connect() as c:
                    p = c.execute('SELECT * FROM live_positions WHERE signal_id=?',(job['signal_id'],)).fetchone()
                    if not p or before-after!=int(p['raw_amount']):
                        c.execute("UPDATE live_positions SET state='manual_review' WHERE signal_id=?",(job['signal_id'],))
                        continue
                    c.execute("UPDATE live_positions SET state='closed',exit_signature=? WHERE signal_id=?",(job['signature'],job['signal_id']))
                with self.budget.connect() as c:
                    reservation=c.execute('SELECT state FROM execution_reservations WHERE signal_id=?',(job['signal_id'],)).fetchone()
                if reservation['state']!='closed':
                    self.budget.transition(job['signal_id'],'closed',now,job['signature'],serialized)
            with self.budget.connect() as c:
                c.execute("UPDATE execution_jobs SET state='confirmed',evidence=? WHERE job_id=?",(serialized,job['job_id']))
                notify.enqueue(c,'chain-confirmed:'+job['job_id'],'Chain-confirmed '+job['side'],
                               'Mint: '+job['mint']+'\nTransaction: https://solscan.io/tx/'+job['signature']+
                               '\nSlot: '+str(evidence.get('slot'))+'\nNetwork fee: '+str(evidence.get('network_fee_lamports'))+' lamports.\nPump publication remains a separate task.')

    def recover_pre_signing_sells(self, now):
        """Repair old pre-signing failures; unknown or signed outcomes stay locked.

        The old bridge's outer catch always supplied signed/submitted false,
        but the old worker discarded those fields. Only its exact legacy
        blocked evidence is accepted, together with absence of every journal.
        """
        with self.budget.connect() as c:
            rows=c.execute("SELECT * FROM execution_jobs WHERE side='sell' AND state='uncertain' AND signature IS NULL").fetchall()
            for row in rows:
                try:evidence=json.loads(row['evidence'] or '{}')
                except ValueError:continue
                legacy=(set(evidence)=={'phase','error'} and evidence.get('phase')=='blocked'
                        and evidence.get('error') in {'UNSUPPORTED_TOKEN_EXTENSION','PREFLIGHT_OR_TRANSPORT_FAILED'})
                if not (legacy or pre_signing_block(evidence,row['job_id'])) or not journal_clean(row['job_id']):continue
                c.execute("UPDATE execution_jobs SET state='blocked' WHERE job_id=? AND state='uncertain' AND signature IS NULL",(row['job_id'],))
                c.execute("UPDATE live_positions SET state='open' WHERE signal_id=? AND state='selling' AND NOT EXISTS "
                          "(SELECT 1 FROM execution_jobs WHERE signal_id=? AND side='sell' AND state IN ('preparing','submitted','uncertain','manual_review'))",
                          (row['signal_id'],row['signal_id']))
                c.execute("INSERT INTO execution_audit(signal_id,at,event,detail) VALUES (?,?,'sell_preflight_recovered',?)",
                          (row['signal_id'],now,json.dumps({'job_id':row['job_id'],'reason':evidence.get('error')})))

    def exit_at_target(self, position, market_price, now):
        if not target_reached(position['entry_unit_usd'],market_price):
            return {'phase':'holding'}
        with self.budget.connect() as c:
            prior=c.execute("SELECT count(*) AS n,coalesce(max(created_at),0) AS last FROM execution_jobs WHERE signal_id=? AND side='sell'",(position['signal_id'],)).fetchone()
        attempt=prior['n']
        if attempt and now<prior['last']+sell_retry_delay(attempt):return {'phase':'sell_retry_backoff'}
        seed=position['signal_id'] if not attempt else position['signal_id']+':sell-retry:'+str(attempt)
        job_id = 'sell-'+hashlib.sha256(seed.encode()).hexdigest()[:48]
        with self.budget.connect() as c:
            changed=c.execute("UPDATE live_positions SET state='selling' WHERE signal_id=? AND state='open'",(position['signal_id'],)).rowcount
            if not changed:
                return {'phase':'already_handled'}
            c.execute('INSERT INTO execution_jobs VALUES (?,?,?,?,?,?,?,?,?)',
                      (job_id,position['signal_id'],position['mint'],'sell','preparing',None,None,now,None))
        try:
            result=self.adapter({'action':'execute-sell','owner_started_live':True,'job_id':job_id,
                                 'mint':position['mint'],'amount':position['raw_amount'],
                                 'signal_id':position['signal_id'],'budget_db':str(self.budget.path)})
        except Exception:
            result={'phase':'uncertain','error':'BRIDGE_INTERRUPTED'}
        blocked=pre_signing_block(result,job_id)
        evidence={'phase':result.get('phase'),'error':result.get('error')}
        for field in ('stage','error_type'):
            if field in result:evidence[field]=result[field]
        if blocked:evidence.update(signed=False,submitted=False)
        with self.budget.connect() as c:
            c.execute('UPDATE execution_jobs SET state=?,signature=?,economics=?,evidence=? WHERE job_id=?',
                      ('submitted' if result.get('phase')=='submitted' else 'blocked' if blocked else 'uncertain',result.get('signature'),
                       json.dumps({**(result.get('order_economics') or {}),'message_sha256':result.get('message_sha256')}),json.dumps(evidence),job_id))
            if blocked:
                c.execute("UPDATE live_positions SET state='open' WHERE signal_id=? AND state='selling'",(position['signal_id'],))
                notify.enqueue(c,'sell-preflight:'+job_id,'Sell blocked before signing',
                               'Mint: '+position['mint']+'\nReason: '+str(result.get('error'))+
                               '\nNothing signed or submitted. The +10% target watcher remains active; retries use backoff.')
        return result


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--live',action='store_true');parser.add_argument('--once',action='store_true')
    args=parser.parse_args();config=json.loads((ROOT/'config.json').read_text())
    if not args.live:
        print(json.dumps({'live_enabled':False,'mode':'read_only','message':'No signing or execution. Owner activation, wallet grants and publisher integration are still required.'}));return
    if not config['live_trade_plan']['enabled']:
        raise SystemExit('Live configuration is disabled. No trades attempted.')
    authorization=json.loads(AUTH.read_text())
    if authorization.get('live_authorized') is not True or authorization.get('pump_publisher_ready') is not True:
        raise SystemExit('Reviewed owner activation and functioning Pump publisher are required. No trades attempted.')
    # Process singleton lock prevents two coordinators from racing state changes.
    lock=(ROOT/'data/trade-worker.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    coordinator=Coordinator()
    while True:
        now=time.time();coordinator.reconcile(now)
        reports_ready=True
        try:coordinator.publication_reports()
        except Exception:
            reports_ready=False
            print(json.dumps({'phase':'publication_reporting_failed','new_entries_paused':True,'exits_continue':True}),flush=True)
        with coordinator.budget.connect() as c:
            positions=[dict(r) for r in c.execute("SELECT * FROM live_positions WHERE state='open'")]
        # Use the same sampled market price basis as the established plan.
        from server import quote
        for position in positions:
            try:
                mark=quote(position['mint'])
                if mark:coordinator.exit_at_target(position,mark[0],time.time())
            except Exception:
                pass  # Keep position and reservation intact; never invent a fill.
        with sqlite3.connect('file:'+str(ROOT/'data/ledger.sqlite3')+'?mode=ro',uri=True) as c:
            c.row_factory=sqlite3.Row;signals=[dict(r) for r in c.execute("SELECT * FROM signals WHERE status='ready' ORDER BY created_at")]
        # Exits above continue even when the social publisher disconnects.
        for signal in signals:
            coordinator.consider_entry(signal,time.time(),authorization,reports_ready=reports_ready)
        notify.flush(coordinator.budget.connect)
        if args.once:return
        time.sleep(5)


if __name__=='__main__':
    main()

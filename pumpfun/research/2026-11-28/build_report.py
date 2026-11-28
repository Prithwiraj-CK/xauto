import json,math,csv,gzip
from pathlib import Path
p=Path(__file__).parent
rs=json.loads(gzip.decompress((p/'comparison_expanded.json.gz').read_bytes()))
payout7={e['username']:e for e in json.loads((p/'payouts.json').read_text())['entries']}
payoutall={e['username']:e for e in json.loads((p/'payouts_all.json').read_text())['entries']}
def score(s):
 n=s['calloutsWithMultiple'];a=s['twoXPercent']/100;z=1.96
 return (a+z*z/(2*n)-z*math.sqrt((a*(1-a)+z*z/(4*n))/n))/(1+z*z/n) if n else 0
rows=[]
for r in rs:
 if 'stats' not in r:continue
 s=r['stats'];w=s['weekly'];m=s['monthly'];a=s['allTime']
 row={'caller':r['name'],'profile':'https://pump.fun/profile/'+r['wallet'],'snapshot_utc':s['computedAt'],'week_n':w['calloutsWithMultiple'],'week_new':w.get('calloutsCreated'),'week_older_reactivated':w.get('calloutsTailedIn'),'week_hit2_pct':w['twoXPercent'],'month_n':m['calloutsWithMultiple'],'month_new':m.get('calloutsCreated'),'month_hit2_pct':m['twoXPercent'],'month_median_peak':m['medianMultiple'],'alltime_n':a['calloutsWithMultiple'],'alltime_hit2_pct':a['twoXPercent'],'week_follower_1h_pnl_usd':w.get('tailPnl1hUsd'),'week_follower_24h_pnl_usd':w.get('tailPnl24hUsd'),'week_follower_24h_callouts':w.get('tailCallouts24h'),'week_payout_usdc':payout7.get(r['name'],{}).get('totalPaidUsdc'),'alltime_payout_usdc':payoutall.get(r['name'],{}).get('totalPaidUsdc'),'ranking_score':min(score(w),score(m)) if w['calloutsWithMultiple']>=10 and m['calloutsWithMultiple']>=30 else None}
 rows.append(row)
rows.sort(key=lambda r:r['ranking_score'] if r['ranking_score'] is not None else -1,reverse=True)
with (p/'caller_comparison.csv').open('w') as f:
 wr=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");wr.writeheader();wr.writerows(rows)
(p/'ranked_summary.json').write_text(json.dumps(rows,indent=2))
print('Valid',len(rows),'eligible',sum(r['ranking_score'] is not None for r in rows),'top100 valid',sum(r['caller'] in payoutall for r in rows))
for r in rows[:12]:print(r['caller'],round(r['week_payout_usdc'] or 0),round(r['alltime_payout_usdc'] or 0))

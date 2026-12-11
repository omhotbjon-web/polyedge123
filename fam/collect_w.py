"""Catalogue of closed binary markets (vol>=$2k, ended since 2026-05-01) for family base-rate scanning."""
import json, time, urllib.request, pandas as pd, re
H={'User-Agent':'Mozilla/5.0'}
def J(u):
    for i in range(5):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=60))
        except Exception as e: time.sleep(3*(i+1))
import sys; A,B=sys.argv[1],sys.argv[2]
rows=[]; cur=None; n=0
while True:
    r=J(f'https://gamma-api.polymarket.com/markets/keyset?closed=true&limit=500&volume_num_min=2000&end_date_min={A}T00:00:00Z&end_date_max={B}T00:00:00Z'+(f'&after_cursor={cur}' if cur else '')) or {}
    for m in r.get('markets',[]):
        s=m.get('slug') or ''
        if 'updown' in s or 'up-or-down' in s: continue
        try: op=json.loads(m.get('outcomePrices') or '[]'); outs=json.loads(m.get('outcomes') or '[]')
        except Exception: continue
        if len(op)!=2 or op not in (['0','1'],['1','0']): continue
        ev=(m.get('events') or [{}])[0]
        rows.append(dict(id=m['id'],cid=m['conditionId'],slug=s,q=m.get('question'),outs=outs,y0=int(op[0]=='1'),vol=m.get('volumeNum'),
             created=m.get('createdAt'),start=m.get('startDate'),end=m.get('endDate'),closed=m.get('closedTime'),ev=ev.get('slug'),
             series=((ev.get('series') or [{}])[0] or {}).get('slug'),smt=m.get('sportsMarketType'),fee=(m.get('feeSchedule') or {}).get('rate'),
             tok=m.get('clobTokenIds'),neg=m.get('negRisk')))
    n+=1; cur=r.get('next_cursor')
    if n%20==0: print(n,len(rows),rows[-1]['end'] if rows else None,flush=True); pd.DataFrame(rows).to_pickle(f'/home/user/polyedge/data/fam_cat_{A}.pkl')
    if not cur or not r.get('markets'): break
pd.DataFrame(rows).to_pickle(f'/home/user/polyedge/data/fam_cat_{A}.pkl'); print('done',len(rows))

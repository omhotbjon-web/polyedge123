"""Re-fetch ALL markets (no volume filter) for selected families' events, to remove the vol>=$2k selection bias."""
import json, sys, time, urllib.request, pandas as pd
from concurrent.futures import ThreadPoolExecutor
H={'User-Agent':'Mozilla/5.0'}
def J(u):
    for i in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=60))
        except Exception: time.sleep(2*(i+1))
pat=sys.argv[1]; out=sys.argv[2]
N=pd.read_pickle('/home/user/polyedge/data/fam_tr.pkl'); evs=N[N.fam.str.contains(pat)][['ev','fam']].drop_duplicates('ev')
def ev(slug):
    d=J(f'https://gamma-api.polymarket.com/events?slug={slug}&closed=true') or []
    return d[0] if d else None
with ThreadPoolExecutor(8) as ex: E=list(ex.map(ev,evs.ev))
rows=[]
for (s,f),e in zip(evs.itertuples(index=False),E):
    if not e: continue
    for m in e.get('markets') or []:
        try: op=json.loads(m.get('outcomePrices') or '[]')
        except Exception: continue
        if op not in (['0','1'],['1','0']): continue
        rows.append(dict(id=m['id'],cid=m['conditionId'],q=m.get('question'),ev=s,fam=f,y0=int(op[0]=='1'),vol=m.get('volumeNum') or 0,end=m.get('endDate'),closed=m.get('closedTime'),fee=(m.get('feeSchedule') or {}).get('rate')))
D=pd.DataFrame(rows); print('markets',len(D),'events',D.ev.nunique(),flush=True)
def tr(c):
    out=[]; cur=None
    for k in range(25):
        d=J(f'https://data-api.polymarket.com/v2/trades?conditionId={c}&limit=1000'+(f'&cursor={cur}' if cur else '')) or {}
        out+=[(t['timestamp'],t['outcome_index'],t['side'],t['price'],t['size']) for t in d.get('data') or []]
        pg=d.get('pagination') or {}; cur=pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    return out
with ThreadPoolExecutor(16) as ex: D['trades']=list(ex.map(tr,D.cid))
D.to_pickle(out); print('saved',flush=True)

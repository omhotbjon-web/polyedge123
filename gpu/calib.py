import json, urllib.request, time, pandas as pd, numpy as np
def get(u):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'Mozilla/5.0'}), timeout=20))
        except Exception: time.sleep(1+i)
D=pd.read_pickle('data/gpu_markets.pkl'); C=D[D.closedm==True].copy()
rows=[]
for r in C.itertuples():
    op=json.loads(r.op or '[]'); tk=json.loads(r.tok or '[]')
    if len(op)!=2 or op[0] not in ('0','1'): continue
    end=int(pd.Timestamp(r.end).timestamp())
    h=(get(f'https://clob.polymarket.com/prices-history?market={tk[0]}&startTs={end-10*86400}&endTs={end}&fidelity=60') or {}).get('history',[])
    if not h: continue
    t=np.array([x['t'] for x in h]); p=np.array([x['p'] for x in h])
    for d in [9,7,5,3,2,1]:
        i=np.searchsorted(t, end-d*86400)-1
        if i>=0: rows.append(dict(ev=r.ev, q=r.q, d=d, p=p[i], y=int(op[0]=='1'), vol=r.vol, kind='hit' if 'hit' in r.ev else 'end'))
R=pd.DataFrame(rows); R.to_pickle('data/gpu_calib.pkl')
for (k,d),z in R.groupby(['kind','d']):
    z=z[(z.p>0.03)&(z.p<0.97)]
    if len(z)<5: continue
    print(f'{k} T-{d}d n={len(z):3d} mean p={z.p.mean():.3f} freq={z.y.mean():.3f} brier mkt={((z.p-z.y)**2).mean():.3f}  | p<.3: n={len(z[z.p<.3])} p={z[z.p<.3].p.mean():.3f} y={z[z.p<.3].y.mean():.3f} | p>.7: n={len(z[z.p>.7])} p={z[z.p>.7].p.mean():.3f} y={z[z.p>.7].y.mean():.3f}')

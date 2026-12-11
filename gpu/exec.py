import json, urllib.request, time, pandas as pd, numpy as np
from concurrent.futures import ThreadPoolExecutor
def get(u):
    for i in range(2):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'Mozilla/5.0'}), timeout=20))
        except Exception: time.sleep(1)
D=pd.read_pickle('data/gpu_markets.pkl'); C=D[(D.closedm==True)&~D.ev.str.contains('hit')].copy()
def one(r):
    op=json.loads(r.op or '[]')
    if len(op)!=2 or op[0] not in ('0','1'): return []
    end=int(pd.Timestamp(r.end).timestamp()); tr=[]; cur=None
    for _ in range(10):
        d=get(f'https://data-api.polymarket.com/v2/trades?conditionId={r.cid}&limit=1000'+(f'&cursor={cur}' if cur else '')) or {}
        tr+=[(t['timestamp'], t['outcome_index'], t['side'], t['price'], t['size']) for t in d.get('data') or []]
        pg=d.get('pagination') or {}; cur=pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    out=[]
    T=pd.DataFrame(tr,columns=['ts','oi','side','px','sz'])
    if T.empty: return []
    # taker-buy prices = what we could have paid: YES buy px (oi=0,BUY) or 1-px of NO sell etc.
    T['yes_ask']=np.where((T.oi==0)&(T.side=='BUY'),T.px,np.where((T.oi==1)&(T.side=='SELL'),1-T.px,np.nan))
    T['no_ask']=np.where((T.oi==1)&(T.side=='BUY'),T.px,np.where((T.oi==0)&(T.side=='SELL'),1-T.px,np.nan))
    for dd in [9,7,5,3,2,1]:
        t0=end-dd*86400; w=T[(T.ts>=t0)&(T.ts<t0+12*3600)]
        ya=w.yes_ask.dropna(); na=w.no_ask.dropna()
        out.append(dict(ev=r.ev,q=r.q,d=dd,y=int(op[0]=='1'),ya=ya.median() if len(ya) else np.nan,na=na.median() if len(na) else np.nan,n=len(w),usd=(w.px*w.sz).sum()))
    return out
with ThreadPoolExecutor(8) as ex: rows=[x for l in ex.map(one,C.itertuples()) for x in l]
R=pd.DataFrame(rows); R.to_pickle('data/gpu_exec.pkl')
for lab,z,px,win in [('YES fav ask>=0.7',R[R.ya>=0.7],'ya','y'),('NO on longshot (no_ask>=0.7)',R[R.na>=0.7],'na','n')]:
    for dd,g in z.groupby('d'):
        p=g[px]; yy=g.y if win=='y' else 1-g.y; ret=(yy/p-1)
        print(f'{lab:30s} T-{dd}d n={len(g):3d} ev={g.ev.nunique():2d} price={p.mean():.3f} win={yy.mean():.3f} ret={ret.mean()*100:+.1f}% usd/12h={g.usd.median():.0f}')

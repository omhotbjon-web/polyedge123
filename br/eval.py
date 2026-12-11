"""Bracket events across all tags: is NO on mid-range brackets (YES 0.05-0.70) profitable at neutral price +1c? Grouped by topic."""
import pandas as pd, numpy as np
D=pd.read_pickle('data/br.pkl'); D['ctt']=pd.to_datetime(D.ct,utc=True,format='mixed').map(lambda x: x.timestamp() if pd.notna(x) else np.nan)
D['ende']=pd.to_datetime(D.end,utc=True,format='mixed').map(lambda x: x.timestamp() if pd.notna(x) else np.nan)
def topic(r):
    s=(r.ev+' '+' '.join(t for t in r.tags if t)).lower()
    for k,ws in [('tweets',['tweets','truth-social','posts']),('weather',['temperature','weather','highest-temp','rain','snow']),('crypto',['bitcoin','ethereum','solana','crypto','xrp']),
                 ('econ',['cpi','gdp','jobs','unemployment','inflation','fed','payroll','rate']),('mention',['mention','say']),('box/music',['box-office','spotify','billboard','youtube','views','streams']),
                 ('sports',['nba','nfl','soccer','mlb','nhl','tennis','sports','points','goals'])]:
        if any(w in s for w in ws): return k
    return 'other'
D['topic']=D.apply(topic,axis=1)
print(D.groupby('topic').agg(mk=('cid','size'),ev=('ev','nunique'),vol=('vol','sum')).round(0))
rows=[]
for r in D.itertuples():
    T=r.ende   # anchor on endDate: closedTime is early for markets resolved early (look-ahead)
    if np.isnan(T) or not r.trades: continue
    for h in [24,6]:
        w=[t for t in r.trades if T-(h+3)*3600<=t[0]<T-h*3600]
        if len(w)<2: continue
        yp=[t[3] if t[1]==0 else 1-t[3] for t in w]
        rows.append(dict(topic=r.topic,ev=r.ev,h=h,y=r.y,p=float(np.median(yp)),fee=r.fee,n=r.n))
R=pd.DataFrame(rows); R.to_pickle('data/br_rows.pkl')
def ci(v,g,B=500):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}; s=[np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean() for _ in range(B)]
    return np.percentile(s,[2.5,97.5])
for (tp,h),z in R.groupby(['topic','h']):
    out=[]
    for lo,hi in [(0.02,0.05),(0.05,0.2),(0.2,0.45),(0.45,0.7),(0.7,0.95)]:
        b=z[(z.p>=lo)&(z.p<hi)]
        if len(b)<30 or b.ev.nunique()<8: continue
        q=1-b.p+0.01; ret=(np.where(b.y==0,1/q,0)-1-b.fee*(1-q)).astype(float); c=ci(ret,b.ev.values)
        out.append(f'   YES {lo:.2f}-{hi:.2f} n={len(b):5d} ev={b.ev.nunique():4d} yes-win={b.y.mean():.3f} vs px {b.p.mean():.3f}  NO ROI={ret.mean()*100:+6.1f}% [{c[0]*100:+.1f},{c[1]*100:+.1f}]')
    if out: print(f'\n## {tp} {h}h'); print('\n'.join(out))

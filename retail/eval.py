import pandas as pd, numpy as np
D=pd.read_pickle('data/retail.pkl'); D['ctt']=pd.to_datetime(D.ct,utc=True,format='mixed').map(lambda x: x.timestamp() if pd.notna(x) else np.nan)
rows=[]
for r in D.itertuples():
    if np.isnan(r.ctt) or not r.trades: continue
    for h in [48,24,6]:
        lo,hi=r.ctt-(h+6)*3600, r.ctt-h*3600
        w=[t for t in r.trades if lo<=t[0]<hi]
        ya=[t[3] if t[1]==0 else 1-t[3] for t in w if (t[1]==0 and t[2]=='BUY') or (t[1]==1 and t[2]=='SELL')]
        na=[t[3] if t[1]==1 else 1-t[3] for t in w if (t[1]==1 and t[2]=='BUY') or (t[1]==0 and t[2]=='SELL')]
        if not ya and not na: continue
        rows.append(dict(cat=r.cat,ev=r.ev,h=h,y=r.y,ya=np.median(ya) if ya else np.nan,na=np.median(na) if na else np.nan,fee=r.fee,usd=sum(t[3]*t[4] for t in w)))
R=pd.DataFrame(rows); R.to_pickle('data/retail_rows.pkl')
def ci(v,g,B=600):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}; s=[]
    for _ in range(B): s.append(np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean())
    return np.percentile(s,[2.5,97.5])
for cat,z0 in R.groupby('cat'):
    print(f'\n######## {cat}: markets {z0.ev.size} events {z0.ev.nunique()}')
    for h,z in z0.groupby('h'):
        out=[]
        for side,col,win in [('YES','ya',1),('NO','na',0)]:
            for lo,hi in [(0.02,0.1),(0.1,0.3),(0.3,0.7),(0.7,0.9),(0.9,0.98)]:
                b=z[(z[col]>=lo)&(z[col]<hi)]
                if len(b)<40 or b.ev.nunique()<10: continue
                ret=(np.where(b.y==win,1/b[col],0)-1-b.fee*(1-b[col])).astype(float); c=ci(ret,b.ev.values)
                out.append(f'    {side} px {lo:.2f}-{hi:.2f} n={len(b):5d} ev={b.ev.nunique():4d} px={b[col].mean():.3f} win={(b.y==win).mean():.3f} ROI={ret.mean()*100:+6.1f}% [{c[0]*100:+.1f},{c[1]*100:+.1f}]')
        if out: print(f'  -- {h}h before close'); print('\n'.join(out))

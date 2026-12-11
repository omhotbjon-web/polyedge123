import pandas as pd, numpy as np
D=pd.read_pickle('data/nflp.pkl'); D=D[D.op.isin(['["0", "1"]','["1", "0"]'])].copy()
D['y']=(D.op=='["1", "0"]').astype(int); D['g']=pd.to_datetime(D.gst,utc=True,format='mixed').map(lambda x: x.timestamp() if pd.notna(x) else np.nan)
print('markets',len(D),'vol',D.vol.sum().round(), 'outs', D.outs.value_counts().head(3).to_dict())
rows=[]
for r in D.itertuples():
    if np.isnan(r.g) or not r.trades: continue
    def ex(lo,hi):
        w=[t for t in r.trades if r.g+lo*60<=t[0]<r.g+hi*60]
        ya=[t[3] if t[1]==0 else 1-t[3] for t in w if (t[1]==0 and t[2]=='BUY') or (t[1]==1 and t[2]=='SELL')]
        na=[t[3] if t[1]==1 else 1-t[3] for t in w if (t[1]==1 and t[2]=='BUY') or (t[1]==0 and t[2]=='SELL')]
        allp=[t[3] if t[1]==0 else 1-t[3] for t in w]
        return (np.median(ya) if ya else np.nan, np.median(na) if na else np.nan, np.median(allp) if allp else np.nan)
    a=ex(-360,-180); b=ex(-90,-30); c=ex(-30,0); d=ex(0,15)
    rows.append(dict(ev=r.ev,q=r.q,y=r.y,fee=r.fee or 0,ya6=a[0],na6=a[1],p6=a[2],ya1=b[0],na1=b[1],p1=b[2],p0=c[2],pin=d[2]))
R=pd.DataFrame(rows); R.to_pickle('data/nflp_rows.pkl')
# DNP proxy: price at -6..-3h >=0.15 but in-game first 15 min / last 30 min <=0.02 and resolved No
R['dnp']=(R.p6>=0.15)&((R.p0<=0.02)|(R.pin<=0.02))&(R.y==0)
print('rows',len(R),'with p6',R.p6.notna().sum(),'DNP-proxy',R.dnp.sum())
def ci(v,g,B=600):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}; s=[]
    for _ in range(B): s.append(np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean())
    return np.percentile(s,[2.5,97.5])
for lab,col,win in [('YES(over) 6-3h','ya6',1),('NO(under) 6-3h','na6',0),('YES(over) 90-30m','ya1',1),('NO(under) 90-30m','na1',0)]:
    b=R[(R[col]>0.05)&(R[col]<0.95)]
    ret=(np.where(b.y==win,1/b[col],0)-1-b.fee*(1-b[col])).astype(float); c=ci(ret,b.ev.values)
    print(f'{lab:18s} n={len(b):5d} px={b[col].mean():.3f} win={(b.y==win).mean():.3f} ROI={ret.mean()*100:+.1f}% [{c[0]*100:+.1f},{c[1]*100:+.1f}]')
print('DNP share of over-markets with price at 6-3h:', (R.dnp & R.p6.notna()).sum()/R.p6.notna().sum())

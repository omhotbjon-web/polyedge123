import pandas as pd, numpy as np, sys
D=pd.read_pickle(sys.argv[1]); D['fee']=D.fee.fillna(0)
def T(s):
    try: return pd.Timestamp(str(s).replace('+00','+00:00') if str(s).endswith('+00') else s).timestamp()
    except Exception: return np.nan
rows=[]
for r in D.itertuples():
    tr=sorted(r.trades)
    if len(tr)<1: continue
    t0=tr[0][0]; te=T(r.end); tc=T(r.closed); stop=min(te, tc-3600 if tc==tc else np.inf)
    for a,b in [(0,1),(1,6),(6,24),(24,72)]:
        w=[t for t in tr if t0+a*3600<=t[0]<min(t0+b*3600,stop)]
        if not w: continue
        p=float(np.median([t[3] if t[1]==0 else 1-t[3] for t in w]))
        rows.append(dict(ev=r.ev,fam=r.fam,id=r.id,win=f'{a}-{b}h',p=p,y=r.y0,fee=r.fee,vol=r.vol,end=str(r.end)[:10],ntr=len(tr)))
R=pd.DataFrame(rows)
def ci(v,g,B=1000):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}
    s=[np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean() for _ in range(B)]; return np.percentile(s,[2.5,97.5])
print('markets with trades',R.id.nunique(),'of',len(D))
for w,z in R.groupby('win',sort=False):
    for lo,hi in [(0.02,0.1),(0.1,0.3),(0.3,0.7),(0.7,0.98)]:
        b=z[(z.p>=lo)&(z.p<hi)]
        if len(b)<30: continue
        py=b.p+0.01; pn=1-b.p+0.01
        ry=np.where(b.y==1,1/py,0)-1-b.fee*(1-py); rn=np.where(b.y==0,1/pn,0)-1-b.fee*(1-pn)
        cy=ci(ry,b.ev.values); med=sorted(b.end)[len(b)//2]; h=(b.end<med).values
        print(f'{w:6s} {lo}-{hi} n={len(b):4d} ev={b.ev.nunique():3d} yes {b.y.mean():.3f} px {b.p.mean():.3f} | YES {ry.mean()*100:+.0f}% [{cy[0]*100:+.0f},{cy[1]*100:+.0f}] H {ry[h].mean()*100:+.0f}/{ry[~h].mean()*100:+.0f} | NO {rn.mean()*100:+.1f}%')

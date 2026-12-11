import pandas as pd, numpy as np, re
D=pd.read_pickle('data/earn.pkl')
D['kind']=np.where(D.ev.str.contains('nongaap'),'nonGAAP',np.where(D.ev.str.contains('gaap'),'GAAP','other'))
D['ende']=pd.to_datetime(D.end,utc=True,format='mixed').map(lambda x:x.timestamp())
print(D.groupby('kind').agg(n=('y','size'),beat=('y','mean'),vol=('vol','median')).round(3))
def ci(v,g,B=600):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}; s=[np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean() for _ in range(B)]
    return np.percentile(s,[2.5,97.5])
rows=[]
for r in D.itertuples():
    for a,b in [(30,6),(54,30),(102,54)]:
        w=[t for t in r.trades if r.ende-a*3600<=t[0]<r.ende-b*3600]
        if len(w)<2: continue
        yp=[t[3] if t[1]==0 else 1-t[3] for t in w]
        rows.append(dict(ev=r.ev,kind=r.kind,win=f'{b}-{a}h',y=r.y,p=float(np.median(yp)),fee=r.fee,mon=pd.Timestamp(r.ende,unit='s').strftime('%Y-%m'),usd=sum(t[3]*t[4] for t in w)))
R=pd.DataFrame(rows); R.to_pickle('data/earn_rows.pkl')
for (k,w),z in R.groupby(['kind','win']):
    print(f'\n## {k} {w} before end: n={len(z)} beat={z.y.mean():.3f} mean px={z.p.mean():.3f}  median $ traded {z.usd.median():.0f}')
    for lo,hi in [(0.05,0.3),(0.3,0.5),(0.5,0.7),(0.7,0.85),(0.85,0.97)]:
        b=z[(z.p>=lo)&(z.p<hi)]
        if len(b)<25: continue
        qy=b.p+0.01; ry=(np.where(b.y==1,1/qy,0)-1-b.fee*(1-qy)).astype(float); cy=ci(ry,b.ev.values)
        qn=1-b.p+0.01; rn=(np.where(b.y==0,1/qn,0)-1-b.fee*(1-qn)).astype(float); cn=ci(rn,b.ev.values)
        print(f'   px {lo:.2f}-{hi:.2f} n={len(b):4d} px={b.p.mean():.3f} beat={b.y.mean():.3f}  YES {ry.mean()*100:+.1f}% [{cy[0]*100:+.1f},{cy[1]*100:+.1f}]  NO {rn.mean()*100:+.1f}% [{cn[0]*100:+.1f},{cn[1]*100:+.1f}]')

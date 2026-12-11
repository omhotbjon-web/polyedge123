import json, sys, numpy as np, pandas as pd
from scipy.stats import norm
sys.path.insert(0,'/home/user/polyedge'); from bt_core import Q
D=pd.read_pickle('/home/user/polyedge/data/wxf_daily.pkl'); K=pd.read_pickle('/home/user/polyedge/data/wx_mkts.pkl')
S=json.load(open('/home/user/polyedge/data/wx_stationinfo.json'))
TR={}
for l in open('/home/user/polyedge/data/wx_trades.jsonl'):
    r=json.loads(l)
    if r['tr']: TR[int(r['id'])]=Q(r['tr'])
K=K[K.id.astype(int).isin(TR)]
D=D[D.event.isin(K.event)].dropna(subset=['b2','s2'])
INFL=float(sys.argv[1]) if len(sys.argv)>1 else 1.0
rows=[]
for e in D.itertuples():
    tz=S[e.icao]['tz']; em=K[K.event==e.event]
    for L,tau in (('2',pd.Timestamp(e.date-pd.Timedelta(hours=12),tz=tz)),('1',pd.Timestamp(e.date+pd.Timedelta(hours=6),tz=tz))):
        if L=='1' and e.kind!='Highest': continue
        f=getattr(e,'f'+L)+getattr(e,'b'+L); sd=max(getattr(e,'s'+L),0.6)*INFL
        t=int(tau.timestamp())
        for m in em.itertuples():
            lo=-1e9 if m.lo<-500 else m.lo-0.5; hi=1e9 if m.hi>500 else m.hi+0.5
            p=norm.cdf(hi,f,sd)-norm.cdf(lo,f,sd)
            q=TR[int(m.id)]
            a0=q.ask(0,t+7200,7200); a1=q.ask(1,t+7200,7200); mid=q.mid0(t,6*3600)
            rows.append(dict(event=e.event,L=L,date=e.date,city=e.city,unit=e.unit,id=m.id,y=m.y,rate=m.rate,p=p,a0=a0,a1=a1,mid=mid,width=hi-lo))
R=pd.DataFrame(rows); R.to_pickle('/home/user/polyedge/data/wxf_bt.pkl'); print('rows',len(R),'events',R.event.nunique())
# outcome index 0 = YES (check)
def ci(v,g,B=1000):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}
    s=[np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean() for _ in range(B)]; return np.percentile(s,[2.5,97.5])
for L in ('2','1'):
    z=R[(R.L==L)].dropna(subset=['mid'])
    eps=1e-3; ll=lambda p: -np.mean(z.y*np.log(np.clip(p,eps,1-eps))+(1-z.y)*np.log(np.clip(1-p,eps,1-eps)))
    print(f'L{L} n={len(z)} logloss model {ll(z.p):.4f} market {ll(z.mid):.4f} blend {ll(0.5*z.p+0.5*z.mid):.4f} | Brier model {((z.p-z.y)**2).mean():.4f} mkt {((z.mid-z.y)**2).mean():.4f}')
    for thr in (0.05,0.10,0.15):
        y=R[(R.L==L)].dropna(subset=['a0']); y=y[(y.p-y.a0-y.rate*y.a0*(1-y.a0)>thr)&(y.a0>=0.02)&(y.a0<=0.95)]
        n=R[(R.L==L)].dropna(subset=['a1']); n=n[((1-n.p)-n.a1-n.rate*n.a1*(1-n.a1)>thr)&(n.a1>=0.05)&(n.a1<=0.97)]
        ry=(y.y/(y.a0*(1+y.rate*(1-y.a0)))-1).values; rn=((1-n.y)/(n.a1*(1+n.rate*(1-n.a1)))-1).values
        for lab,b,r in (('YES',y,ry),('NO',n,rn)):
            if len(b)<30: print(f'   thr {thr} {lab} n={len(b)}'); continue
            c=ci(r,b.event.values); h=b.date<pd.Timestamp('2026-11-15')
            print(f'   thr {thr} {lab} n={len(b):5d} ev={b.event.nunique():4d} avgpx {b.a0.mean() if lab=="YES" else b.a1.mean():.2f} ROI {r.mean()*100:+.1f}% [{c[0]*100:+.1f},{c[1]*100:+.1f}]  H1 {r[h.values].mean()*100:+.1f} H2 {r[~h.values].mean()*100:+.1f}')

import pandas as pd, numpy as np, sys
from datetime import datetime
N=pd.read_pickle('/home/user/polyedge/data/fam_tr.pkl')
def ts(s):
    if not s: return np.nan
    s=str(s).replace(' ','T').replace('Z','+00:00'); s=s.split('.')[0]+('+00:00' if '+' not in s[10:] else s[s.index('+',10):]) if '.' in s else s
    try: return datetime.fromisoformat(s if ('+' in s[10:] or s.endswith('00:00')) else s+'+00:00').timestamp()
    except Exception: return np.nan
rows=[]
for r in N.itertuples():
    tr=sorted(r.trades)
    if len(tr)<3 or not r.full: continue
    t0=tr[0][0]; tc=ts(r.closed); te=ts(r.end); stop=np.nanmin([tc-3600 if tc==tc else np.inf, te])
    for a,b in [(0,1),(1,6),(6,24),(24,72)]:
        w=[t for t in tr if t0+a*3600<=t[0]<min(t0+b*3600,stop)]
        if len(w)<2: continue
        p=float(np.median([t[3] if t[1]==0 else 1-t[3] for t in w]))
        rows.append(dict(fam=r.fam,ev=r.ev,id=r.id,win=f'{a}-{b}h',p=p,y=r.y0,fee=r.fee or 0,usd=sum(t[3]*t[4] for t in w),end=str(r.end)[:10],o0=str(r.outs[0])))
R=pd.DataFrame(rows); R.to_pickle('/home/user/polyedge/data/fam_rows.pkl')
def ci(v,g,B=500):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}
    s=[np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean() for _ in range(B)]; return np.percentile(s,[2.5,97.5])
out=[]
for (f,w),z in R.groupby(['fam','win']):
    z=z[(z.p>=0.04)&(z.p<=0.96)]
    if len(z)<25 or z.ev.nunique()<5: continue
    py=(z.p+0.01).clip(upper=0.99); pn=(1-z.p+0.01).clip(upper=0.99)
    ry=(np.where(z.y==1,1/py,0)-1-z.fee*(1-py)); rn=(np.where(z.y==0,1/pn,0)-1-z.fee*(1-pn))
    best,side=(ry,'YES') if ry.mean()>rn.mean() else (rn,'NO')
    c=ci(best,z.ev.values); med=sorted(z.end)[len(z)//2]; h=(z.end<med).values
    out.append(dict(fam=f,win=w,n=len(z),nev=z.ev.nunique(),yes=z.y.mean(),px=z.p.mean(),side=side,roi=best.mean(),lo=c[0],hi=c[1],h1=best[h].mean(),h2=best[~h].mean(),usd=z.usd.median()))
O=pd.DataFrame(out); O.to_pickle('/home/user/polyedge/data/fam_scan.pkl')
pd.set_option('display.width',250)
S=O[(O.lo>0)].sort_values('lo',ascending=False)
print('cells',len(O),'with CI>0:',len(S)); print(S.round(3).to_string())

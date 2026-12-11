"""'Dead bracket' check: once the tracker's live count (posts imported by t) exceeds a bracket's upper bound, NO is certain
(or YES certain for an open '+' bracket once count >= lo). How much YES/NO is still offered/traded after that point?"""
import pandas as pd, numpy as np, re
P=pd.read_pickle('data/xt_posts.pkl')
exec(open('xt/model_bt.py').read().split("M=pd.DataFrame(rows)")[0].split("rows=[]",1)[0])  # helpers HM/handle/rx
src=open('xt/model_bt.py').read()
exec(src.split("print('markets'")[0])   # builds M
TI={h:(P[h][1].t.values.astype("datetime64[s]").astype(np.int64),P[h][1].imp.values.astype("datetime64[s]").astype(np.int64)) for h in P}
M['s']=M.start.map(lambda x:x.timestamp()); M['e']=M.end.map(lambda x:x.timestamp())
out=[]
for r in M.itertuples():
    t,i=TI[r.h]; sel=(t>=r.s)&(t<r.e); vis=np.sort(np.maximum(t[sel],i[sel]))   # time each counted post became visible
    if r.hi<10**6:
        k=r.hi+1                       # count reaches hi+1 -> bracket dead (NO certain)
        if len(vis)<k: continue
        tdead=vis[k-1]; certain='NO'
    else:
        k=r.lo
        if len(vis)<k: continue
        tdead=vis[k-1]; certain='YES'
    if tdead>=r.e: continue
    w=[x for x in r.trades if tdead+120<=x[0]<r.e]          # trades from 2 min after the count was visible
    if not w: out.append(dict(ev=r.ev,acct=r.h,certain=certain,y=r.y,n=0,usd=0,edge_usd=0,minp=np.nan,hrs=(r.e-tdead)/3600)); continue
    # price paid for the certain side, by the buyer of that side
    cs=[]
    for ts_,oi,sd,p,sz in w:
        yes_px=p if oi==0 else 1-p
        px_c=(1-yes_px) if certain=='NO' else yes_px
        cs.append((px_c,sz))
    cs=np.array(cs); gain=((1-cs[:,0])*cs[:,1])
    out.append(dict(ev=r.ev,acct=r.h,certain=certain,y=r.y,n=len(w),usd=float((cs[:,0]*cs[:,1]).sum()),edge_usd=float(gain[cs[:,0]<=0.995].sum()),minp=cs[:,0].min(),hrs=(r.e-tdead)/3600))
R=pd.DataFrame(out); R.to_pickle('data/xt_dead.pkl')
print('dead brackets with trades after death:',(R.n>0).sum(),'of',len(R))
print('resolution consistent with certainty:', ((R.certain=='NO')&(R.y==0)|(R.certain=='YES')&(R.y==1)).mean().round(4))
z=R[R.n>0]
print('price paid for certain side: median of min', z.minp.median(), ' share of markets where certain side traded <=0.99:', (z.minp<=0.99).mean().round(3))
print('total $ of certain-side profit available at <=0.995 (sum over trades):', round(z.edge_usd.sum()), ' per month:', round(z.edge_usd.sum()/12))
print(z.groupby('acct').agg(mk=('ev','size'),edge=('edge_usd','sum'),hrs=('hrs','median')).round(1))
bad=R[~(((R.certain=='NO')&(R.y==0))|((R.certain=='YES')&(R.y==1)))]; print('violations',len(bad)); print(bad.head(10))

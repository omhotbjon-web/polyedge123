"""Backtest: tracker-based model for tweet-count brackets vs market (neutral trade price).
count so far (tracker posts up to tau) + remaining ~ empirical same-time-of-day windows of the past K days."""
import pandas as pd, numpy as np, re, sys
P=pd.read_pickle('data/xt_posts.pkl')
HM={'elon-musk':'elonmusk','donald-trump':'realDonaldTrump','zelenskyy':'ZelenskyyUa','white-house':'WhiteHouse','ted-cruz':'tedcruz','cz-binance':'cz_binance','andrew-tate':'Cobratate','nyc':'NYCMayor'}
def handle(ev):
    for k,v in HM.items():
        if ev.startswith(k): return v
D=pd.read_pickle('data/retail.pkl'); D=D[D.cat=='tweets-markets'].copy()
D['h']=D.ev.map(handle); D=D[D.h.isin(P.keys())]
MON='january|february|march|april|may|june|july|august|september|october|november|december'
rx=re.compile(rf'post (?:(\d[\d,]*)\s*-\s*(\d[\d,]*)|(?:less than|fewer than|<)\s*(\d[\d,]*)|(\d[\d,]*)\s*(?:\+|or more)).*?from ({MON}) (\d+) to ({MON}) (\d+),? (\d{{4}})',re.I)
rows=[]
for r in D.itertuples():
    m=rx.search(r.q)
    if not m or not r.trades: continue
    a,b,lt,ge,m1,d1,m2,d2,yr=m.groups()
    f=lambda s:int(s.replace(',',''))
    lo,hi=(f(a),f(b)) if a else ((0,f(lt)-1) if lt else (f(ge),10**6))
    end=pd.Timestamp(r.end)
    y2=int(yr); s0=pd.Timestamp(f'{m1} {d1} {y2}'); e0=pd.Timestamp(f'{m2} {d2} {y2}')
    if s0>e0: s0=s0-pd.DateOffset(years=1)
    start=end-(e0-s0)
    rows.append(dict(ev=r.ev,h=r.h,q=r.q,lo=lo,hi=hi,start=start,end=end,y=r.y,fee=r.fee,trades=r.trades))
M=pd.DataFrame(rows); print('markets',len(M),'events',M.ev.nunique(),flush=True)
# sanity: realised tracker count vs winning bracket
TS={h:np.sort(P[h][1].t.values.astype("datetime64[s]").astype(np.int64)) for h in P}
TI={h:(P[h][1].t.values.astype("datetime64[s]").astype(np.int64),P[h][1].imp.values.astype("datetime64[s]").astype(np.int64)) for h in P}
def cnt_live(h,a,b):
    t,i=TI[h]; return int(((t>=a)&(t<b)&(i<=b)).sum())
def cnt(h,a,b): t=TS[h]; return np.searchsorted(t,b)-np.searchsorted(t,a)
M['s']=M.start.map(lambda x:x.timestamp()); M['e']=M.end.map(lambda x:x.timestamp())
M['final']=[cnt(r.h,r.s,r.e) for r in M.itertuples()]
w=M[M.y==1]; ok=((w.final>=w.lo)&(w.final<=w.hi)); print('winner bracket consistent with tracker count:',ok.mean().round(3),'n',len(w))
print(w[~ok][['ev','lo','hi','final']].head(10))
K=int(sys.argv[1]) if len(sys.argv)>1 else 28
PW=float(sys.argv[2]) if len(sys.argv)>2 else 1.0
out=[]
for r in M.itertuples():
    tr=r.trades
    for hh in [48,24,12,6,3]:
        tau=r.e-hh*3600
        if tau<=r.s+3600: continue
        w=[t for t in tr if tau<=t[0]<tau+PW*3600]
        if len(w)<2: continue
        yp=[t[3] if t[1]==0 else 1-t[3] for t in w]; px=float(np.median(yp))
        c=cnt_live(r.h,r.s,tau)
        samp=np.array([cnt(r.h,tau-k*86400,tau-k*86400+hh*3600) for k in range(1,K+1)])
        if TS[r.h][0]>tau-K*86400: continue
        tot=c+samp
        # kernel-smooth: scale remaining by lognormal noise to widen
        rng=np.random.default_rng(int(tau)%2**31); sc=np.exp(rng.normal(0,0.25,(len(samp),40)))
        tot2=c+(samp[:,None]*sc).round()
        pm=((tot2>=r.lo)&(tot2<=r.hi)).mean()
        out.append(dict(ev=r.ev,acct=r.h,hh=hh,y=r.y,px=px,pm=pm,c=c,lo=r.lo,hi=r.hi,fee=r.fee,mon=r.end.strftime('%Y-%m')))
R=pd.DataFrame(out); R.to_pickle('data/xt_bt_rows.pkl'); print('rows',len(R),flush=True)
def ci(v,g,B=500):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}; s=[np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean() for _ in range(B)]
    return np.percentile(s,[2.5,97.5])
# calibration: Brier of model vs market
for hh,z in R.groupby('hh'):
    print(f'\n== {hh}h  n={len(z)} brier mkt={((z.px-z.y)**2).mean():.4f} model={((z.pm-z.y)**2).mean():.4f} blend={(((z.px+z.pm)/2-z.y)**2).mean():.4f}')
    for edge in [0.03,0.05,0.10,0.15]:
        res=[]
        for side in ['YES','NO']:
            if side=='YES': b=z[(z.pm-z.px>=edge)&(z.px>=0.02)&(z.px<=0.95)]; p=b.px+0.01; win=b.y==1
            else: b=z[(z.px-z.pm>=edge)&(z.px>=0.05)&(z.px<=0.98)]; p=1-b.px+0.01; win=b.y==0
            if len(b)<20: res.append(f'{side} n={len(b)}'); continue
            ret=(np.where(win,1/p,0)-1-b.fee*(1-p)).astype(float); c=ci(ret,b.ev.values)
            res.append(f'{side} n={len(b)} ev={b.ev.nunique()} px={p.mean():.2f} ROI={ret.mean()*100:+.1f}% [{c[0]*100:+.1f},{c[1]*100:+.1f}]')
        print(f'  edge>={edge:.2f}: '+' | '.join(res))

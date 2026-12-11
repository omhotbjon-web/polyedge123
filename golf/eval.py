import pandas as pd, numpy as np, re, json
D=pd.read_pickle('data/golf_markets.pkl'); T=pd.read_pickle('data/golf_trades.pkl')
D['kind']=D.title.str.extract(r'(Top \d+|First Round Leader|Winner)',expand=False)
D['tour']=D.ev.str.replace(r'-(top\d+|winner|first-round-leader)$','',regex=True)
D['ct']=pd.to_datetime(D.closed_t,utc=True,format='mixed')
W=D[D.kind=='Winner'].groupby('tour').ct.median()
F=D[D.kind=='First Round Leader'].groupby('tour').ct.median()
rows=[]
for r in D[D.cid.isin(T.keys())].itertuples():
    tr=T[r.cid]
    if r.tour in W.index and pd.notna(W[r.tour]): start=W[r.tour]-pd.Timedelta(days=3.75)
    elif pd.notna(r.ct): start=r.ct-pd.Timedelta(days=3.75 if r.kind!='First Round Leader' else 0.75)
    else: continue
    if r.kind=='First Round Leader' and r.tour in F.index and pd.notna(F[r.tour]): start=F[r.tour]-pd.Timedelta(hours=18)
    s=start.timestamp()
    pre=[t for t in tr if s-48*3600<=t[0]<s]
    # executable YES price = taker BUY YES (oi=0,BUY) or taker SELL NO (oi=1,SELL) at 1-p ; NO price likewise
    ya=[t[3] if t[1]==0 else 1-t[3] for t in pre if (t[1]==0 and t[2]=='BUY') or (t[1]==1 and t[2]=='SELL')]
    na=[t[3] if t[1]==1 else 1-t[3] for t in pre if (t[1]==1 and t[2]=='BUY') or (t[1]==0 and t[2]=='SELL')]
    allp=[t[3] if t[1]==0 else 1-t[3] for t in pre]
    op=json.loads(r.op); y=1 if op[0]=='1' else 0
    rows.append(dict(tour=r.tour,kind=r.kind,q=r.q,y=y,ya=np.median(ya) if ya else np.nan,na=np.median(na) if na else np.nan,
                     px=np.median(allp) if allp else np.nan,usd=sum(t[3]*t[4] for t in pre),fee=r.fee or 0))
R=pd.DataFrame(rows); R.to_pickle('data/golf_rows.pkl')
print(R.groupby('kind').agg(n=('y','size'),with_px=('px','count'),usd=('usd','sum')))
def ci(v,g,B=1000):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}; s=[]
    for _ in range(B): s.append(np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean())
    return np.percentile(s,[2.5,97.5])
for k in ['Top 5','Top 10','Top 20','First Round Leader','Winner']:
    z=R[(R.kind==k)&R.px.notna()]
    if len(z)<20: continue
    print(f'\n=== {k}: n={len(z)} tours={z.tour.nunique()}  mean price {z.px.mean():.3f} hit {z.y.mean():.3f}')
    for lo,hi in [(0,.05),(.05,.15),(.15,.3),(.3,.5),(.5,1)]:
        b=z[(z.px>=lo)&(z.px<hi)]
        if len(b)<10: continue
        print(f'  px {lo:.2f}-{hi:.2f} n={len(b):4d} price={b.px.mean():.3f} hit={b.y.mean():.3f} ratio={b.y.mean()/b.px.mean():.2f}')
    for side,col,win in [('YES','ya',1),('NO','na',0)]:
        b=z.dropna(subset=[col]); b=b[(b[col]>0.02)&(b[col]<0.98)]
        if len(b)<10: continue
        ret=np.where(b.y==win,1/b[col],0)-1-b.fee*(1-b[col]); lo_,hi_=ci(ret,b.tour.values)
        print(f'  buy {side} at exec price: n={len(b)} ROI={ret.mean()*100:+.1f}% [{lo_*100:+.1f},{hi_*100:+.1f}]')

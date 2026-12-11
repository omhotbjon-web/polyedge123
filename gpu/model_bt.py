import pandas as pd, numpy as np, re, json
O=pd.read_pickle('data/ornn_daily.pkl'); R=np.log(O).diff()
M=pd.read_pickle('data/gpu_markets.pkl'); E=pd.read_pickle('data/gpu_exec.pkl')
GM={'h100':'H100 SXM','h200':'H200','b200':'B200','b300':'B300','a100':'A100 SXM4','rtx-5090':'RTX 5090','rtx-6000':'RTX PRO 6000 WS'}
def bounds(it):
    v=[float(x) for x in re.findall(r'\$([\d.]+)',it)]
    if it.startswith('<'): return (-1,v[0])
    if it.endswith('+'): return (v[0],1e9)
    return (v[0],v[1])
def probs(g, t0, d, items, B=20000, blk=3, rng=np.random.default_rng(0)):
    v0=O.loc[t0,g]; r=R[g].dropna().values; n=len(r)
    steps=[]; 
    while sum(len(s) for s in steps)<d*B: 
        st=rng.integers(0,n-blk,size=B); steps.append(np.concatenate([r[s:s+blk] for s in st]))
    x=np.concatenate(steps)[:d*B].reshape(B,d).sum(1); vT=np.round(v0*np.exp(x),2)
    return {it:((vT>=lo)&(vT<hi)).mean() if lo>=0 else (vT<hi).mean() for it,(lo,hi) in ((it,bounds(it)) for it in items)}
rows=[]
for ev,z in M[(M.closedm==True)&M.ev.str.contains('end-of-(?:september|october|november)')].groupby('ev'):
    gk=next(k for k in GM if k in ev); g=GM[gk]
    if g not in O: continue
    endd=pd.Timestamp(re.search(r'for (\w+ \d+, \d{4})',z.desc.iloc[0]).group(1))
    E2=E[E.ev==ev]
    for d in [9,7,5,3,2,1]:
        t0=endd-pd.Timedelta(days=d+1)   # last settled value known d days before (value of previous day)
        if t0 not in O.index: continue
        P=probs(g,t0,d+1,list(z.item))
        for r in z.itertuples():
            e=E2[(E2.q==r.q)&(E2.d==d)]
            if e.empty: continue
            e=e.iloc[0]; rows.append(dict(ev=ev,g=g,item=r.item,d=d,pm=P[r.item],y=int(json.loads(r.op)[0]=='1'),ya=e.ya,na=e.na,actual=O.loc[endd,g] if endd in O.index else np.nan))
X=pd.DataFrame(rows); X.to_pickle('data/gpu_model_bt.pkl')
print('events',X.ev.nunique(),'rows',len(X))
ll=lambda p,y: -np.mean(y*np.log(np.clip(p,.01,.99))+(1-y)*np.log(1-np.clip(p,.01,.99)))
for d,z in X.groupby('d'):
    zz=z.dropna(subset=['ya']); print(f'T-{d}d model logloss {ll(z.pm,z.y):.3f} | rows w/ yes-ask n={len(zz)} model {ll(zz.pm,zz.y):.3f} market-ask {ll(zz.ya,zz.y):.3f}')
# betting: YES if pm - ya > th ; NO if (1-pm) - na > th
for th in [0.05,0.10,0.15]:
    b=[]
    for r in X.itertuples():
        if not np.isnan(r.ya) and r.pm-r.ya>th: b.append((r.ev,r.d,'YES',r.ya,r.y,r.pm))
        if not np.isnan(r.na) and (1-r.pm)-r.na>th: b.append((r.ev,r.d,'NO',r.na,1-r.y,1-r.pm))
    B=pd.DataFrame(b,columns=['ev','d','side','px','win','q'])
    if len(B)==0: continue
    B['ret']=B.win/B.px-1
    print(f'edge>{th}: n={len(B)} ev={B.ev.nunique()} ROI={B.ret.mean()*100:+.1f}% win={B.win.mean():.2f} px={B.px.mean():.2f} |', ' '.join(f"{s}:{g.ret.mean()*100:+.0f}%({len(g)})" for s,g in B.groupby('side')))

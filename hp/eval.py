import pandas as pd, numpy as np, sys
D=pd.read_pickle('data/hp_markets.pkl'); H={x['id']:x['hist'] for x in pd.read_pickle(sys.argv[1] if len(sys.argv)>1 else 'data/hp_hist.pkl')}
def cat(q):
    ql=q.lower()
    if any(k in ql for k in ['bitcoin','ethereum','solana','xrp','btc','eth ']): return 'crypto'
    if any(k in ql for k in ['election','win the','nominee','nomination','governor','senate','house','party','mayor','president','prime minister',' out ','out by','out as']): return 'politics'
    if any(k in ql for k in ['fed ','interest rate','bank of','cpi','inflation','gdp','unemployment','rates']): return 'econ'
    return 'other'
D['cat']=D.q.map(cat)
rows=[]
for r in D.itertuples():
    h=H.get(r.id) or []
    if len(h)<5: continue
    t=np.array([x['t'] for x in h]); p=np.array([x['p'] for x in h])
    end=pd.Timestamp(r.end).timestamp() if r.end else r.close.timestamp()
    c=r.close.timestamp()
    for d in [7,3,1,0.25]:
        T=end-d*86400
        if T>=c or T<t[0]: continue
        i=np.searchsorted(t,T)-1
        if i<0 or T-t[i]>6*3600: continue
        py=p[i]; fav='YES' if py>=0.5 else 'NO'; pf=max(py,1-py); yf=r.y if fav=='YES' else 1-r.y
        rows.append(dict(id=r.id, ev=r.ev, cat=r.cat, d=d, pf=pf, fav=fav, y=yf, fee=r.fee or 0, vol=r.vol, q=r.q, days_held=(c-T)/86400))
R=pd.DataFrame(rows); R.to_pickle('data/hp_rows.pkl')
bins=[0.8,0.9,0.95,0.97,0.98,0.99,0.995,0.999]
R['b']=pd.cut(R.pf,bins,right=False)
def ci(z,B=500):
    ev=z.ev.values; u=np.unique(ev); rng=np.random.default_rng(0); g={e:z.r.values[ev==e] for e in u}; s=[]
    for _ in range(B):
        k=rng.choice(u,len(u)); v=np.concatenate([g[e] for e in k]); s.append(v.mean())
    return np.percentile(s,[2.5,97.5])
R['r']=R.y/R.pf-1-R.fee*(1-R.pf)
for d in [7,3,1,0.25]:
    print(f'=== T-{d}d before scheduled end (mid price, no spread)')
    for b,z in R[R.d==d].groupby('b',observed=True):
        if len(z)<30: continue
        lo,hi=ci(z)
        print(f'  {str(b):16s} n={len(z):5d} ev={z.ev.nunique():4d} p={z.pf.mean():.4f} win={z.y.mean():.4f} ret={z.r.mean()*100:+.2f}% [{lo*100:+.2f},{hi*100:+.2f}] hold={z.days_held.mean():.1f}d  losses={int((z.y==0).sum())}')
print('\n=== by category, pf in [0.95,0.995), T-3d')
for k,z in R[(R.d==3)&R.pf.between(0.95,0.995)].groupby('cat'):
    lo,hi=ci(z); print(f'  {k:9s} n={len(z):5d} win={z.y.mean():.4f} p={z.pf.mean():.4f} ret={z.r.mean()*100:+.2f}% [{lo*100:+.2f},{hi*100:+.2f}]')

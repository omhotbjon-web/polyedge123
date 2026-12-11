"""Mention markets: does the previous outcome of the same (series, word) predict the next one better than the price?
Price = neutral median of trades in the first W hours after the market's first trade (pre-event in most series)."""
import pandas as pd, numpy as np, re, sys
W=float(sys.argv[1]) if len(sys.argv)>1 else 6
D=pd.read_pickle('data/retail.pkl'); M=D[(D.cat=='mention-markets')&(D.trades.map(len)>0)].copy()
M['series']=M.ev.str.replace(r'-(on-)?(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)-?\d.*$','',regex=True).str.replace(r'-\d+$','',regex=True)
M['word']=M.q.map(lambda s: (' '.join(re.findall(r'"([^"]+)"',s)).lower()+'|'+(re.search(r'(\d+)\+',s).group(1) if re.search(r'(\d+)\+',s) else '1')))
M['t0']=M.trades.map(lambda t:min(x[0] for x in t))
M['ctt']=pd.to_datetime(M.ct,utc=True,format='mixed').map(lambda x:x.timestamp() if pd.notna(x) else np.nan)
def px(r):
    lim=min(r.t0+W*3600, (r.ctt-600) if not np.isnan(r.ctt) else 1e12); w=[t for t in r.trades if t[0]<lim]
    return float(np.median([t[3] if t[1]==0 else 1-t[3] for t in w])) if len(w)>=2 else np.nan
M['p']=M.apply(px,axis=1)

M=M.sort_values('t0')
M['ev_t0']=M.groupby('ev').t0.transform('min')
prev={}; pv=[]; pn=[]
for r in M.itertuples():
    k=(r.series,r.word); h=prev.get(k,[])
    pv.append(h[-1][1] if h else np.nan); pn.append(np.mean([x[1] for x in h[-4:]]) if h else np.nan)
for r in M.itertuples(): pass
# need strictly-earlier events: rebuild by event order
M['prev']=np.nan; M['prev4']=np.nan
evs=M.groupby('ev').ev_t0.first().sort_values()
hist={}
for ev in evs.index:
    z=M[M.ev==ev]
    for i,r in z.iterrows():
        h=hist.get((r.series,r.word),[])
        if h: M.at[i,'prev']=h[-1]; M.at[i,'prev4']=np.mean(h[-4:])
    for i,r in z.iterrows(): hist.setdefault((r.series,r.word),[]).append(r.y)
M=M[M.p.between(0.03,0.97)]
print('markets',len(M),'with history',M.prev.notna().sum(),'events',M.ev.nunique())
def ci(v,g,B=500):
    rng=np.random.default_rng(0); u=np.unique(g); d={k:v[g==k] for k in u}; s=[np.concatenate([d[k] for k in rng.choice(u,len(u))]).mean() for _ in range(B)]
    return np.percentile(s,[2.5,97.5])
def roi(b,side):
    q=(b.p+0.01) if side=='YES' else (1-b.p+0.01); win=(b.y==1) if side=='YES' else (b.y==0)
    r=(np.where(win,1/q,0)-1-b.fee*(1-q)).astype(float); c=ci(r,b.ev.values); return f'{side} n={len(b):5d} ev={b.ev.nunique():4d} px={b.p.mean():.2f} hit={b.y.mean():.2f} ROI={r.mean()*100:+.1f}% [{c[0]*100:+.1f},{c[1]*100:+.1f}]'
print('ALL YES     ',roi(M,'YES')); print('ALL NO      ',roi(M,'NO'))
for lab,b in [('prev=YES',M[M.prev==1]),('prev=NO',M[M.prev==0]),('no history',M[M.prev.isna()])]:
    print(f'{lab:12s}',roi(b,'YES'),' | ',roi(b,'NO'))
print('-- prev=YES and price<0.6 (market doubts a repeat)'); b=M[(M.prev==1)&(M.p<0.6)]; print('   ',roi(b,'YES'))
print('-- prev4 all YES (>=2 obs)'); b=M[(M.prev4==1)]; print('   ',roi(b,'YES'))
print('-- prev=NO and price>0.4'); b=M[(M.prev==0)&(M.p>0.4)]; print('   ',roi(b,'NO'))
M.to_pickle('data/mention_persist.pkl')
print('\nby series (prev known), YES if prev=1 else NO:')
z=M[M.prev.notna()].copy(); q=np.where(z.prev==1,z.p+0.01,1-z.p+0.01); win=np.where(z.prev==1,z.y==1,z.y==0); z['r']=np.where(win,1/q,0)-1
print(z.groupby('series').r.agg(['size','mean']).query('size>=40').sort_values('size',ascending=False).round(3).head(15))
M.to_pickle('data/mention_persist.pkl')

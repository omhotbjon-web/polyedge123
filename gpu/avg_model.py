import pandas as pd, numpy as np, json, urllib.request, re
O=pd.read_pickle('data/ornn_daily.pkl'); R=np.log(O).diff()
GM={'h100':'H100 SXM','h200':'H200','b200':'B200','b300':'B300'}
rng=np.random.default_rng(1)
def get(u): return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=30))
for k,g in GM.items():
    e=get(f'https://gamma-api.polymarket.com/events?slug={k}-average-rental-price-in-december-2026')[0]
    dec=O[g][O.index>='2026-12-01']; known=list(dec.values); nrem=31-len(known)
    r=R[g].dropna().values; B=40000; blk=3
    st=rng.integers(0,len(r)-blk,size=(B,(nrem+blk-1)//blk))
    steps=np.concatenate([r[st+i][:,:,None] for i in range(blk)],axis=2).reshape(B,-1)[:,:nrem]
    path=known[-1]*np.exp(np.cumsum(steps,1)); avg=np.round((sum(known)+path.sum(1))/31,2)
    print(f'== {g}: known {len(known)} days, mean so far {np.mean(known):.3f}, last {known[-1]}; sim avg median {np.median(avg):.2f} [5%,95%] {np.percentile(avg,5):.2f}-{np.percentile(avg,95):.2f}')
    for m in sorted(e['markets'],key=lambda m: float(re.findall(r'[\d.]+',m['groupItemTitle'])[0])):
        K=float(re.findall(r'[\d.]+',m['groupItemTitle'])[0]); p=(avg>K).mean()
        bb,aa=float(m.get('bestBid') or 0),float(m.get('bestAsk') or 1)
        flag='  <-- YES' if p-aa>0.05 else ('  <-- NO' if (1-p)-(1-bb)>0.05 else '')
        print(f'  >{K:6.2f} model {p:.3f}  bid {bb:.3f} ask {aa:.3f} liq {float(m.get("liquidityNum") or 0):7.0f}{flag}')

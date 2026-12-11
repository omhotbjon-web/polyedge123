"""Fetch full trade histories for recurring non-sport families (n>=25 markets, >=5 events) for opening/base-rate scan."""
import json, re, time, urllib.request, pandas as pd
from concurrent.futures import ThreadPoolExecutor
H={'User-Agent':'Mozilla/5.0'}
def J(u):
    for i in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=60))
        except Exception: time.sleep(2*(i+1))
C=pd.read_pickle('/home/user/polyedge/data/fam_all.pkl'); N=C[C.smt.isna()].copy()
def fam(s):
    s=re.sub(r'\d{4}-\d{2}-\d{2}|\d{2}-\d{2}-\d{4}','D',s or ''); s=re.sub(r'(january|february|march|april|may|june|july|august|september|october|november|december)(-\d+)?','M',s)
    return re.sub(r'\d+(pt\d+)?','N',s)
N['fam']=N.series.fillna(N.ev.map(fam))
skip='weather|temperature|multi-strikes|hit-price|neg-risk-weekly|tweets|elon|bitcoin|ethereum|solana|xrp|crypto|box-office-openings|earnings-nongaap|truth-social'
g=N[~N.fam.str.contains(skip)].groupby('fam').agg(n=('id','size'),nev=('ev','nunique'))
keep=g[(g.n>=25)&(g.nev>=5)].index; N=N[N.fam.isin(keep)].reset_index(drop=True); print('families',len(keep),'markets',len(N),flush=True)
def tr(c):
    out=[]; cur=None; full=True
    for k in range(25):
        d=J(f'https://data-api.polymarket.com/v2/trades?conditionId={c}&limit=1000'+(f'&cursor={cur}' if cur else '')) or {}
        out+=[(t['timestamp'],t['outcome_index'],t['side'],t['price'],t['size']) for t in d.get('data') or []]
        pg=d.get('pagination') or {}; cur=pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    else: full=False
    return (out,full)
res=[]
with ThreadPoolExecutor(16) as ex:
    for i,r in enumerate(ex.map(tr,N.cid)):
        res.append(r)
        if i%1000==0: print(i,flush=True)
N['trades']=[r[0] for r in res]; N['full']=[r[1] for r in res]
N.to_pickle('/home/user/polyedge/data/fam_tr.pkl'); print('saved',len(N),flush=True)

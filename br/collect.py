"""Collect closed 2026 negRisk 'bracket' events (>=4 mutually exclusive numeric ranges) across ALL tags, then trades for each market."""
import json, urllib.request, time, re, pandas as pd, sys
from concurrent.futures import ThreadPoolExecutor
H={'User-Agent':'Mozilla/5.0'}
def J(u):
    for i in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=40))
        except Exception: time.sleep(2+i*2)
NUM=re.compile(r'\d')
RNG=re.compile(r'(\d[\d,\.]*\s*(-|–|to)\s*\d)|(<|>|≤|≥|\+|or more|or less|or fewer|less than|more than|under|over|above|below|between)',re.I)
rows=[]; cur=None; pages=0; seen=0
while True:
    r=J('https://gamma-api.polymarket.com/events/keyset?closed=true&limit=50&end_date_min=2026-01-01T00:00:00Z'+(f'&after_cursor={cur}' if cur else '')) or {}
    pages+=1
    for e in r.get('events',[]):
        seen+=1
        ms=e.get('markets',[])
        if len(ms)<4 or not e.get('negRisk'): continue
        g=[m.get('groupItemTitle') or '' for m in ms]
        if sum(1 for x in g if NUM.search(x) and RNG.search(x))<0.6*len(ms): continue
        tags=[t.get('slug') for t in e.get('tags') or []]
        for m in ms:
            op=m.get('outcomePrices')
            if op not in ('["0", "1"]','["1", "0"]'): continue
            rows.append(dict(ev=e['slug'],title=e['title'],tags=tags,g=m.get('groupItemTitle'),q=m['question'],ct=m.get('closedTime'),end=m.get('endDate'),n=len(ms),
                y=1 if op=='["1", "0"]' else 0,cid=m['conditionId'],vol=float(m.get('volumeNum') or 0),fee=(m.get('feeSchedule') or {}).get('rate') or 0))
    cur=r.get('next_cursor')
    if pages%50==0: print('pages',pages,'events',seen,'bracket mkts',len(rows),flush=True)
    if not cur or not r.get('events'): break
D=pd.DataFrame(rows); print('events',D.ev.nunique(),'markets',len(D),flush=True)
D.to_pickle('data/br_meta.pkl')
D=D[D.vol>=200].reset_index(drop=True); print('markets vol>=200:',len(D),'events',D.ev.nunique(),flush=True)
def tr(c):
    out=[]; cur=None
    for _ in range(6):
        d=J(f'https://data-api.polymarket.com/v2/trades?conditionId={c}&limit=1000'+(f'&cursor={cur}' if cur else '')) or {}
        out+=[(t['timestamp'],t['outcome_index'],t['side'],t['price'],t['size']) for t in d.get('data') or []]
        pg=d.get('pagination') or {}; cur=pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    return out
with ThreadPoolExecutor(16) as ex: D['trades']=list(ex.map(tr,D.cid))
D.to_pickle('data/br.pkl'); print('saved',len(D),flush=True)

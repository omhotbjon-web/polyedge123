"""Closed 2026 earnings 'beat' markets (tag earnings) + rules + trades."""
import json, urllib.request, time, pandas as pd
from concurrent.futures import ThreadPoolExecutor
H={'User-Agent':'Mozilla/5.0'}
def J(u):
    for i in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=40))
        except Exception: time.sleep(2+2*i)
rows=[]; cur=None; seen=set()
while True:
    r=J('https://gamma-api.polymarket.com/events/keyset?closed=true&limit=50&tag_slug=earnings&end_date_min=2025-07-01T00:00:00Z'+(f'&after_cursor={cur}' if cur else '')) or {}
    for e in r.get('events',[]):
        if e['id'] in seen: continue
        seen.add(e['id'])
        for m in e.get('markets',[]):
            op=m.get('outcomePrices')
            if op not in ('["0", "1"]','["1", "0"]'): continue
            rows.append(dict(ev=e['slug'],title=e['title'],q=m['question'],desc=m.get('description',''),end=m.get('endDate'),ct=m.get('closedTime'),
                y=1 if op=='["1", "0"]' else 0,cid=m['conditionId'],vol=float(m.get('volumeNum') or 0),fee=(m.get('feeSchedule') or {}).get('rate') or 0,n=len(e.get('markets',[]))))
    cur=r.get('next_cursor')
    if not cur or not r.get('events'): break
D=pd.DataFrame(rows); print('markets',len(D),'events',D.ev.nunique(),flush=True)
def tr(c):
    out=[]; cur=None
    for _ in range(5):
        d=J(f'https://data-api.polymarket.com/v2/trades?conditionId={c}&limit=1000'+(f'&cursor={cur}' if cur else '')) or {}
        out+=[(t['timestamp'],t['outcome_index'],t['side'],t['price'],t['size']) for t in d.get('data') or []]
        pg=d.get('pagination') or {}; cur=pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    return out
D=D[D.vol>=50].reset_index(drop=True)
with ThreadPoolExecutor(16) as ex: D['trades']=list(ex.map(tr,D.cid))
D.to_pickle('data/earn.pkl'); print('saved',len(D),flush=True)

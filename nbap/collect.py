import json, urllib.request, time, pandas as pd, re
from concurrent.futures import ThreadPoolExecutor
H={'User-Agent':'Mozilla/5.0'}
def J(u):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=30))
        except Exception as e: err=e; time.sleep(2)
    return None
rows=[]; cur=None; n=0
while True:
    r=J('https://gamma-api.polymarket.com/events/keyset?closed=true&limit=50&tag_slug=nba&end_date_min=2026-10-15T00:00:00Z'+(f'&after_cursor={cur}' if cur else '')) or {}
    for e in r.get('events',[]):
        n+=1
        for m in e.get('markets',[]):
            q=m['question']
            if re.search(r': (Points|Rebounds|Assists|Threes|3-Pointers|Steals|Blocks|Pts\+Reb\+Ast|PRA)[^:]*Over',q,re.I) or re.search(r': .*(Points|Rebounds|Assists) O/U',q):
                rows.append(dict(ev=e['slug'],q=q,gst=m.get('gameStartTime') or e.get('startTime'),op=m.get('outcomePrices'),outs=m.get('outcomes'),
                    tok=m.get('clobTokenIds'),cid=m['conditionId'],vol=float(m.get('volumeNum') or 0),fee=(m.get('feeSchedule') or {}).get('rate'),smt=m.get('sportsMarketType')))
    cur=r.get('next_cursor')
    if not cur or not r.get('events'): break
D=pd.DataFrame(rows); print(n,len(D)); print(D.q.head(5).tolist(), D.smt.value_counts().head())
def tr(c):
    out=[]; cur=None
    for _ in range(5):
        d=J(f'https://data-api.polymarket.com/v2/trades?conditionId={c}&limit=1000'+(f'&cursor={cur}' if cur else '')) or {}
        out+=[(t['timestamp'],t['outcome_index'],t['side'],t['price'],t['size']) for t in d.get('data') or []]
        pg=d.get('pagination') or {}; cur=pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    return out
with ThreadPoolExecutor(16) as ex: D['trades']=list(ex.map(tr,D.cid))
D.to_pickle('data/nbap.pkl'); print('saved', len(D), D.vol.sum())

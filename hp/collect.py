# Collect closed non-sport markets (Jun-Dec 2026), duration >= 5d, volume >= 20k
import json, urllib.request, time, pandas as pd, sys
def get(u):
    for i in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'Mozilla/5.0'}), timeout=30))
        except Exception as e: err=e; time.sleep(2+i*2)
    raise err
rows=[]; cur=None; n=0
base='https://gamma-api.polymarket.com/markets/keyset?closed=true&limit=500&volume_num_min=20000&end_date_min=2026-05-01T00:00:00Z&end_date_max=2026-12-08T00:00:00Z'
while True:
    r=get(base+(f'&after_cursor={cur}' if cur else ''))
    ms=r.get('markets',[])
    for m in ms:
        n+=1
        if m.get('sportsMarketType') or m.get('gameStartTime'): continue
        try:
            st=pd.Timestamp(m.get('startDate') or m.get('createdAt')); ct=pd.Timestamp(m.get('closedTime') or m.get('endDate'))
        except Exception: continue
        if (ct-st).days<5: continue
        op=json.loads(m.get('outcomePrices') or '[]'); tk=json.loads(m.get('clobTokenIds') or '[]')
        if len(op)!=2 or len(tk)!=2: continue
        y=float(op[0])
        if y not in (0.0,1.0): continue
        rows.append(dict(id=m['id'], q=m['question'], slug=m.get('slug'), cid=m.get('conditionId'), ev=m.get('eventSlug') or (m.get('events') or [{}])[0].get('slug'),
            start=st, close=ct, end=m.get('endDate'), vol=float(m.get('volumeNum') or 0), y=y, tok0=tk[0], tok1=tk[1], negrisk=m.get('negRisk'),
            fee=(m.get('feeSchedule') or {}).get('rate'), outcomes=m.get('outcomes'), uma=m.get('umaResolutionStatus')))
    cur=r.get('next_cursor')
    print(n, len(rows), flush=True)
    if not cur or not ms: break
D=pd.DataFrame(rows); D.to_pickle('data/hp_markets.pkl'); print(len(D))

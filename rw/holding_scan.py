import json, urllib.request, time, pandas as pd
def get(u):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'Mozilla/5.0'}), timeout=30))
        except Exception as e: err=e; time.sleep(2)
    raise err
rows=[]; cur=None
while True:
    u='https://gamma-api.polymarket.com/markets/keyset?closed=false&limit=500'+(f'&after_cursor={cur}' if cur else '')
    r=get(u); ms=r.get('markets', r if isinstance(r,list) else [])
    for m in ms:
        if m.get('holdingRewardsEnabled'):
            rows.append(dict(q=m.get('question'), slug=m.get('slug'), cid=m.get('conditionId'), end=m.get('endDate'), liq=float(m.get('liquidityNum') or 0),
                vol=float(m.get('volumeNum') or 0), bid=m.get('bestBid'), ask=m.get('bestAsk'), rmin=m.get('rewardsMinSize'), rspread=m.get('rewardsMaxSpread'),
                negrisk=m.get('negRisk'), tok=m.get('clobTokenIds')))
    cur=r.get('next_cursor') if isinstance(r,dict) else None
    if not cur or not ms: break
D=pd.DataFrame(rows); D.to_pickle('rw/holding_mk.pkl'); print(len(D)); print(D[['q','end','liq','vol','bid','ask','rmin','rspread']].sort_values('liq',ascending=False).head(40).to_string())

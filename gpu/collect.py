import json, urllib.request, time, pandas as pd
def get(u):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'Mozilla/5.0'}), timeout=30))
        except Exception as e: err=e; time.sleep(2)
    raise err
rows=[]
for closed in ['true','false']:
    cur=None
    while True:
        r=get(f'https://gamma-api.polymarket.com/events/keyset?closed={closed}&limit=50&tag_slug=ornn'+(f'&after_cursor={cur}' if cur else ''))
        for e in r.get('events',[]):
            for m in e.get('markets',[]):
                rows.append(dict(closed=closed=='true', ev=e['slug'], title=e['title'], q=m['question'], item=m.get('groupItemTitle'), end=m.get('endDate'), start=m.get('startDate'),
                   op=m.get('outcomePrices'), tok=m.get('clobTokenIds'), cid=m.get('conditionId'), vol=float(m.get('volumeNum') or 0), bid=m.get('bestBid'), ask=m.get('bestAsk'),
                   desc=e.get('description','')[:1500], closedm=m.get('closed')))
        cur=r.get('next_cursor')
        if not cur or not r.get('events'): break
D=pd.DataFrame(rows); D.to_pickle('data/gpu_markets.pkl'); print(len(D), D.groupby('closed').ev.nunique().to_dict())

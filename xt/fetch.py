"""Download all tracked posts for chosen handles from xtracker (Polymarket's resolution source for tweet-count markets)."""
import json, urllib.request, time, pandas as pd, sys
H={'User-Agent':'Mozilla/5.0'}
def J(u):
    for i in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=60))
        except Exception as e: err=e; time.sleep(3)
    print('fail',u,err,flush=True)
U=J('https://xtracker.polymarket.com/api/users')['data']
print([(u['handle'],u['platform'],u['_count']['posts']) for u in U if u['_count']['posts']>300])
out={}
for u in U:
    if u['_count']['posts']<300: continue
    h=u['handle']; rows=[]
    d=pd.Timestamp('2025-11-01',tz='UTC')
    while d<pd.Timestamp.now('UTC'):
        e=d+pd.Timedelta(days=7)
        r=J(f"https://xtracker.polymarket.com/api/users/{h}/posts?startDate={d.isoformat().replace('+00:00','Z')}&endDate={e.isoformat().replace('+00:00','Z')}") or {}
        rows+=[(p['platformId'],p['createdAt'],p.get('importedAt')) for p in r.get('data') or []]
        d=e
    D=pd.DataFrame(rows,columns=['pid','t','imp']).drop_duplicates('pid'); D['t']=pd.to_datetime(D.t,utc=True); D['imp']=pd.to_datetime(D.imp,utc=True)
    out[h]=(u,D); print(h,len(D),u['_count']['posts'],flush=True)
pd.to_pickle(out,'data/xt_posts.pkl')

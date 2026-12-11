"""Do newly created reward markets pay more per unit of competition? (reward 'sniping' of new markets)"""
import sys, json, pandas as pd, numpy as np
sys.path.insert(0,'/home/user/polyedge/wx'); from wxhttp import get
J=lambda x: json.loads(x) if isinstance(x,(str,bytes)) else x
rows=[]; cur=''
for i in range(600):
    r=J(get('https://clob.polymarket.com/rewards/markets/multi?limit=500'+('&next_cursor='+cur if cur else '')))
    for d in r.get('data',[]):
        rate=sum(c.get('rate_per_day',0) for c in d.get('rewards_config') or [])
        if rate<=0: continue
        rows.append(dict(slug=d.get('market_slug'),created=d.get('created_at'),comp=d.get('market_competitiveness'),rate=rate,
                         v=d.get('rewards_max_spread'),mn=d.get('rewards_min_size'),spread=d.get('spread'),v24=d.get('volume_24hr'),
                         p=(d.get('tokens') or [{}])[0].get('price')))
    cur=r.get('next_cursor') or ''
    if not cur or cur=='LTE=': break
M=pd.DataFrame(rows); M['age_h']=(pd.Timestamp.now(tz='UTC')-pd.to_datetime(M.created,utc=True,errors='coerce')).dt.total_seconds()/3600
M.to_pickle('/home/user/polyedge/rw/reward_age.pkl')
Y=pd.read_pickle('/home/user/polyedge/rw/reward_yield.pkl')[['slug','usd_day','cap','apr','Q0','Q1']]
M=M.merge(Y,on='slug',how='left')
M['agebin']=pd.cut(M.age_h,[0,6,24,72,24*7,24*30,1e6],labels=['<6h','6-24h','1-3d','3-7d','7-30d','>30d'])
print(M.groupby('agebin',observed=True).agg(n=('slug','size'),rate=('rate','median'),comp=('comp','median'),usd_day=('usd_day','median'),apr=('apr','median'),
      apr_mean=('apr','mean'),zero_comp=('comp',lambda s:(s<1).mean())).round(3).to_string())

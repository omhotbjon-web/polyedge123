import json, urllib.request, urllib.parse, pandas as pd, numpy as np
G=['H100 SXM','H200','B200','B300','A100 SXM4','RTX 5090','RTX PRO 6000 WS']
out={}
for g in G:
    d=json.load(urllib.request.urlopen(f'https://data.ornn.com/api/public-index/gpu/{urllib.parse.quote(g)}/index-history',timeout=30))
    s=pd.Series({pd.Timestamp(x['timestamp']).tz_convert('America/New_York').date():x['index_value'] for x in d['data']}); out[g]=s
D=pd.DataFrame(out); D.index=pd.to_datetime(D.index); D.to_pickle('data/ornn_daily.pkl')
r=np.log(D).diff()
print(D.tail(3).to_string()); print('days',len(D))
print('daily log-ret sd:', r.std().round(4).to_dict()); print('abs ret >5%:', (r.abs()>0.05).sum().to_dict())
print('autocorr:', {g: round(r[g].autocorr(),2) for g in G})

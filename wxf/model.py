"""Own-probability model for PM daily temperature brackets from Open-Meteo previous-runs forecasts (no look-ahead).
L2: forecast issued ~48h before each hour -> trade at local D-1 12:00 (+2h window of trades AFTER that time).
L1: forecast issued ~24h before -> trade at local D 06:00 (Highest only).
Error model per station: truth - forecast ~ Normal(bias, sd), bias/sd from that station's previous 45 days (ending 3 days before D)."""
import json, os, sys, numpy as np, pandas as pd
from math import erf, sqrt
sys.path.insert(0,'/home/user/polyedge'); from bt_core import Q
E=pd.read_pickle('/home/user/polyedge/data/wx_events.pkl'); K=pd.read_pickle('/home/user/polyedge/data/wx_mkts.pkl')
S=json.load(open('/home/user/polyedge/data/wx_stationinfo.json'))
E=E[E.val_routine.notna()].copy(); E['date']=pd.to_datetime(E.date)
F={}
for icao in E.icao.unique():
    f=f'/home/user/polyedge/data/wxf/{icao}.json'
    if not os.path.exists(f) or icao not in S: continue
    h=json.load(open(f))['hourly']; d=pd.DataFrame(h); d['time']=pd.to_datetime(d.time).dt.tz_localize('UTC').dt.tz_convert(S[icao]['tz'])
    d['date']=pd.to_datetime(d.time.dt.date)
    g=d.groupby('date').agg(n=('time','size'),mx1=('temperature_2m_previous_day1','max'),mn1=('temperature_2m_previous_day1','min'),
                            mx2=('temperature_2m_previous_day2','max'),mn2=('temperature_2m_previous_day2','min'))
    F[icao]=g[g.n>=22]
E=E[E.icao.isin(F)]
def conv(x,u): return x*9/5+32 if u=='F' else x
rows=[]
for e in E.itertuples():
    g=F[e.icao]
    if e.date not in g.index: continue
    r=g.loc[e.date]; hi=e.kind=='Highest'
    rows.append(dict(event=e.event,icao=e.icao,city=e.city,date=e.date,kind=e.kind,unit=e.unit,rule=e.rule,y=e.val_routine,
                     f1=conv(r.mx1 if hi else r.mn1,e.unit),f2=conv(r.mx2 if hi else r.mn2,e.unit),vol=e.vol))
D=pd.DataFrame(rows).sort_values('date'); D['e1']=D.y-D.f1; D['e2']=D.y-D.f2
# rolling per-station/kind error stats using only days <= D-3
for L in ('1','2'):
    b=[];s=[]
    for (ic,k),z in D.groupby(['icao','kind']):
        z=z.sort_values('date')
        for i,row in z.iterrows():
            h=z[(z.date<=row.date-pd.Timedelta(days=3))&(z.date>row.date-pd.Timedelta(days=48))]['e'+L]
            b.append((i,h.mean() if len(h)>=15 else np.nan)); s.append((i,h.std() if len(h)>=15 else np.nan))
    D['b'+L]=pd.Series(dict(b)); D['s'+L]=pd.Series(dict(s))
D.to_pickle('/home/user/polyedge/data/wxf_daily.pkl')
print('station-days',len(D),'stations',D.icao.nunique())
print(D.groupby('unit')[['e1','e2']].agg(['mean','std']).round(2))
print('sd of residual after rolling bias:',(D.e2-D.b2).std().round(2),(D.e1-D.b1).std().round(2),'| median rolling sd',D.s2.median().round(2),D.s1.median().round(2))

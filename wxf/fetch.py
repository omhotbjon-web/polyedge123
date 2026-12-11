"""Fetch Open-Meteo previous-runs (best_match) hourly temperature forecasts made ~24h and ~48h before each hour, per PM station."""
import json, os, time, urllib.request, pandas as pd
E=pd.read_pickle('/home/user/polyedge/data/wx_events.pkl'); S=json.load(open('/home/user/polyedge/data/wx_stationinfo.json'))
OUT='/home/user/polyedge/data/wxf'; os.makedirs(OUT,exist_ok=True)
for icao,z in E.groupby('icao'):
    f=f'{OUT}/{icao}.json'
    if os.path.exists(f) or icao not in S: continue
    s=S[icao]; d0=(pd.Timestamp(z.date.min())-pd.Timedelta(days=2)).date(); d1=(pd.Timestamp(z.date.max())+pd.Timedelta(days=1)).date()
    u=(f"https://previous-runs-api.open-meteo.com/v1/forecast?latitude={s['lat']}&longitude={s['lon']}&hourly=temperature_2m_previous_day1,temperature_2m_previous_day2"
       f"&start_date={d0}&end_date={d1}&timezone=UTC")
    try: d=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'research-client'}),timeout=90))
    except Exception as e: print(icao,'ERR',repr(e)[:150],flush=True); time.sleep(30); continue
    if d.get('error'): print(icao,'API',d.get('reason'),flush=True); break
    json.dump(d,open(f,'w')); print(icao,len(d['hourly']['time']),flush=True); time.sleep(15)

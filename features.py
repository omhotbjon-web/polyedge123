"""Build per-market sports feature table from resolved markets + price histories."""
import json, sys, bisect
import numpy as np, pandas as pd
from datetime import datetime
def ts(s):
    s = s.replace('Z', '+00:00').replace(' ', 'T')
    if '+' not in s[10:]: s += '+00:00'
    if '.' in s: s = s.split('.')[0] + s[s.index('+', 10):]
    return int(datetime.fromisoformat(s).timestamp())
HZ = {'h24': 24*3600, 'h6': 6*3600, 'h2': 2*3600, 'm30': 1800, 'm5': 300}
def price_at(t, p, tau, maxgap=3*3600):
    i = bisect.bisect_right(t, tau) - 1
    if i < 0 or tau - t[i] > maxgap: return np.nan
    return p[i]
def sport_of(series):
    s = (series or '').lower()
    for k, v in [('nba', 'NBA'), ('nfl', 'NFL'), ('cfb', 'CFB'), ('ncaa-cbb', 'CBB'), ('cbb', 'CBB'), ('nhl', 'NHL'), ('counter-strike', 'CS2'),
                 ('dota', 'DOTA2'), ('valorant', 'VAL'), ('lol', 'LOL'), ('league-of-legends', 'LOL'), ('atp', 'ATP'), ('wta', 'WTA'), ('itf', 'ITF'),
                 ('challenger', 'ATP'), ('mlb', 'MLB'), ('ufc', 'UFC'), ('cricket', 'CRICKET'), ('ipl', 'CRICKET'), ('euroleague', 'EUROLEAGUE')]:
        if k in s: return v
    return 'SOCCER' if s else 'OTHER'
def build(mfile, hfile):
    ms = {m['id']: m for m in json.load(open(mfile)) if m.get('gameStartTime')}
    rows = []
    for l in open(hfile):
        h = json.loads(l); m = ms.get(h['id'])
        if not m or not h['t']: continue
        try: g = ts(m['gameStartTime']); c = ts(m['closedTime'])
        except Exception: continue
        op = m['outcomePrices']
        if op not in ('["0", "1"]', '["1", "0"]'): continue
        y = 1 if op == '["1", "0"]' else 0
        t, p = h['t'], h['p']
        r = dict(id=m['id'], event=m.get('eventId'), eventTitle=m.get('eventTitle'), q=m['question'], series=m.get('seriesSlug'),
                 sport=sport_of(m.get('seriesSlug')), mtype=m.get('sportsMarketType') or 'other', line=m.get('line'),
                 outcomes=m.get('outcomes'), y=y, g=g, close=c, vol=m.get('volumeNum'),
                 fee=((m.get('feeSchedule') or {}).get('rate') or 0.0))
        for k, d in HZ.items(): r['p_' + k] = price_at(t, p, g - d)
        # in-play path summary (for overreaction strategy): store compact in-play series
        ip = [(tt, pp) for tt, pp in zip(t, p) if g <= tt <= c]
        r['n_inplay'] = len(ip)
        r['ip_t'] = [x[0] for x in ip]; r['ip_p'] = [x[1] for x in ip]
        pre = [(tt, pp) for tt, pp in zip(t, p) if g - 26*3600 <= tt < g]
        r['pre_t'] = [x[0] for x in pre]; r['pre_p'] = [x[1] for x in pre]
        rows.append(r)
    return pd.DataFrame(rows)
if __name__ == '__main__':
    df = build(sys.argv[1], sys.argv[2]); df.to_pickle(sys.argv[3])
    print(len(df)); print(df.groupby('sport').size().sort_values(ascending=False).head(20)); print(df.groupby('mtype').size().sort_values(ascending=False).head(15))
    print(df[['p_h24','p_h6','p_h2','p_m30','p_m5']].notna().mean())

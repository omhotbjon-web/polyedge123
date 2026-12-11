"""Calibration of crypto barrier markets ("What price will <coin> hit in/on ...?") on Polymarket.
For each resolved strike market: hourly price history (CLOB prices-history), price at checkpoints
(fraction of the event window elapsed), outcome. Tests: longshot YES overpricing -> buy NO; favourite underpricing."""
import sys, json, re, time, pickle, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge')
from wxhttp import get
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
OUT = '/home/user/polyedge/data/crypto_hit.pkl'
if sys.argv[1] == 'collect':
    E = []
    for tag in ('crypto', 'bitcoin', 'ethereum', 'solana', 'xrp'):
        cur = None
        for _ in range(60):
            d = J(get(f'https://gamma-api.polymarket.com/events/keyset?closed=true&limit=500&tag_slug={tag}' + (f'&after_cursor={cur}' if cur else '')))
            evs = d.get('events') or []
            if not evs: break
            E += [e for e in evs if re.match(r'What price will .* (hit|reach)', e.get('title') or '')]
            cur = d.get('next_cursor')
            if not cur: break
    E = list({e['id']: e for e in E}.values()); print('events', len(E), flush=True)
    ms = []
    for e in E:
        st = (e.get('startDate') or e.get('creationDate') or '')
        for m in e.get('markets') or []:
            try: y = json.loads(m['outcomePrices']); toks = json.loads(m['clobTokenIds'])
            except Exception: continue
            if y not in (['0', '1'], ['1', '0']): continue
            ms.append(dict(event=e['id'], etitle=e['title'], q=m.get('question'), gi=m.get('groupItemTitle'), tok=toks[0], y=1 if y[0] == '1' else 0,
                           start=m.get('startDate') or st, end=m.get('endDate') or e.get('endDate'), vol=float(m.get('volumeNum') or 0),
                           rate=((m.get('feeSchedule') or {}).get('rate') or 0.0)))
    print('markets', len(ms), flush=True)
    def hist(m):
        try:
            t0 = int(pd.Timestamp(m['start']).timestamp()); t1 = int(pd.Timestamp(m['end']).timestamp())
            import urllib.request
            u = f"https://clob.polymarket.com/prices-history?market={m['tok']}&startTs={t0}&endTs={t1}&fidelity=60"
            h = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'research-client'}), timeout=20).read()).get('history') or []
            m['h'] = [(x['t'], x['p']) for x in h]
        except Exception: m['h'] = []
        return m
    with ThreadPoolExecutor(12) as ex: ms = list(ex.map(hist, ms))
    print('hist done', flush=True)
    pickle.dump(ms, open(OUT, 'wb')); print('saved', sum(1 for m in ms if m['h']), flush=True); sys.exit()

from bt_core import evaluate, fee
def ts(s): return pd.Timestamp(s).timestamp()
ms = pickle.load(open(OUT, 'rb')); rows = []
for m in ms:
    h = m['h']
    if len(h) < 5 or not m['end'] or not m['start']: continue
    t0 = max(ts(m['start']), h[0][0]); t1 = ts(m['end'])
    if t1 - t0 < 6 * 3600: continue
    tt = np.array([x[0] for x in h]); pp = np.array([x[1] for x in h])
    coin = next((c for c in ('BITCOIN','BTC','ETHEREUM','ETH','SOLANA','SOL','XRP') if re.search(r'\b\$?'+c+r'\b', m['etitle'].upper())), 'OTHER')
    span = t1 - t0; kind = 'daily' if span < 2 * 86400 else ('weekly' if span < 10 * 86400 else ('monthly' if span < 40 * 86400 else 'long'))
    up = bool(re.search(r'↑|above|reach|\bhit\b', m['q'] or '')) and not re.search(r'↓|dip|below', m['q'] or '')
    for f in (0.1, 0.25, 0.5, 0.75, 0.9):
        t = t0 + f * span; i = np.searchsorted(tt, t) - 1
        if i < 0 or t - tt[i] > 6 * 3600: continue
        p = pp[i]
        if not (0.005 < p < 0.995): continue
        rows.append(dict(event=m['event'], q=m['q'], coin=coin, kind=kind, up=up, f=f, p=p, y=m['y'], rate=m['rate'], vol=m['vol'], end=m['end'][:10]))
D = pd.DataFrame(rows); D.to_pickle('/home/user/polyedge/data/crypto_hit_rows.pkl')
print('rows', len(D), 'markets', D.q.nunique(), 'events', D.event.nunique()); print(D.groupby(['kind']).event.nunique().to_dict(), D.coin.value_counts().head(6).to_dict())
D['bin'] = pd.cut(D.p, [0, .02, .05, .1, .2, .35, .5, .65, .8, .9, .95, 1])
print('\ncalibration (all checkpoints):'); print(D.groupby('bin', observed=True).agg(n=('y', 'size'), ev=('event', 'nunique'), price=('p', 'mean'), hit=('y', 'mean')).round(3).to_string())
HS = 0.01  # assume 1c half-spread on top of mid
def rep(lab, z, side):
    if len(z) < 40: return
    z = z.copy()
    if side == 'NO': z['price'] = 1 - z.p + HS; z['y'] = 1 - z.y
    else: z['price'] = z.p + HS
    z = z[z.price < 0.99]
    r = evaluate(z, nboot=1000)
    print(f"{lab:50s} {side:3s} n={r['n']:5d} ev={r['events']:4d} ROI {r['roi']:+.3f} [{r['roi_lo']:+.3f},{r['roi_hi']:+.3f}] hit {r['hit']:.3f} px {r['avg_px']:.3f}")
print('\nbets at f=0.25 and f=0.5 (one per market per checkpoint), cost = mid + 1c + fee:')
for f in (0.25, 0.5):
    Z = D[D.f == f]
    for lo, hi in ((0.02, 0.1), (0.1, 0.25), (0.25, 0.5)): rep(f'f={f} YES in [{lo},{hi}) -> buy NO', Z[(Z.p >= lo) & (Z.p < hi)], 'NO')
    for lo, hi in ((0.6, 0.8), (0.8, 0.95)): rep(f'f={f} YES in [{lo},{hi}) -> buy YES', Z[(Z.p >= lo) & (Z.p < hi)], 'YES')
    for k in ('daily', 'weekly', 'monthly', 'long'):
        rep(f'f={f} {k} YES<0.25 -> NO', Z[(Z.kind == k) & (Z.p < 0.25) & (Z.p >= 0.02)], 'NO')
    for u in (True, False):
        rep(f"f={f} {'upside' if u else 'downside'} YES<0.25 -> NO", Z[(Z.up == u) & (Z.p < 0.25) & (Z.p >= 0.02)], 'NO')
D['yr'] = D.end.str[:7]
Z = D[(D.f == 0.5) & (D.p < 0.25) & (D.p >= 0.02)]
print('\nby end-month, f=0.5 NO on YES<0.25:'); [rep(f'  {k}', g, 'NO') for k, g in Z.groupby(Z.end.str[:4])]

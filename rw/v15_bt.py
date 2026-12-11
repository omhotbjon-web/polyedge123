"""Reward v15: thorough backtest of every paper model. Daily windows over 42 days, every rule of every model, quote latency 0/2/5 minutes (stale quotes: the bot quotes from the mid it saw lat minutes ago while fills use the real price path and real trades). python3 rw/v15_bt.py -> rw/v15_rows.pkl, rw/v15_meta.json"""
import sys, json, time, math, os
from types import SimpleNamespace
sys.path.insert(0, '/home/user/polyedge/rw')
import replay as RP
import numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
import v14_rot as V
import v13_grid as G
T0 = G.T0; NOW = G.NOW; B = G.B


def _r(D, Du, ph=0, G=0.0, W=0, capm=3.0, both=False, stab=0.03, J=0.0, K=5, C=0, hmode=0):
    return dict(D=D, ph=ph, Du=Du, G=G, W=W, capm=capm, both=both, stab=stab, J=J, K=K, C=C, hmode=hmode)
RULES = {
    'old1': _r(.01, .01),
    'old1p6': _r(.01, .01, ph=6),
    'old2': _r(.02, .02),
    'old2p6': _r(.02, .02, ph=6),
    'v4': _r(.03, .03, ph=6, W=1),
    'v5': _r(.03, .01, G=2.0, W=1),
    'v5n': _r(.03, 0.0, G=2.0, W=1, hmode=1),
    'v12': _r(.04, .01, G=2.0, W=1),
    'v13': _r(.04, .01, G=2.0, W=1, capm=1.0, ph=24, J=.02, K=5, C=240),
    'v13mg': _r(.04, .01, G=2.0, W=1, J=.02, K=5, C=240),
    'v13cap': _r(.04, .01, G=2.0, W=1, capm=1.0, ph=24),
    'v13c1': _r(.04, .01, G=2.0, W=1, capm=1.0),
}
LATS = (0, 2, 5)


def shifted(A, lat):
    if lat == 0: return A
    S = dict(A)
    for k in ('ref', 'smid', 'sspr', 'wide', 'cur'):
        x = A[k]; y = np.empty_like(x)
        y[lat:] = x[:-lat]
        y[:lat] = False if k == 'wide' else np.nan
        S[k] = y
    return S


def run_days(r, A):
    rows = []; N = float(r.N); tick = float(r.tick or 0.01)
    rs = int(max(0, (r.rstart - T0) // 60)) if r.rstart else 0
    for d in range(42):
        a, b = d * 1440, min((d + 1) * 1440, A['M'])
        if b - a < 720 or np.isnan(A['cur'][a + 60:b]).mean() > 0.5: continue
        cw = A['cur'][a:b]
        rng = float(np.nanmax(cw) - np.nanmin(cw))
        me_true = A['smid'][b - 1] if A['wide'][b - 1] else A['cur'][b - 1]
        if np.isnan(me_true): continue
        for lat in LATS:
            As = shifted(A, lat)
            for rule, p in RULES.items():
                D = p['D']
                if D >= r.v: continue
                cash, i0, i1, fills, wsum, me, onm = G.kern(As['cur'], As['ref'], As['m2max'], As['m2min'], As['wide'], As['smid'], As['sspr'], As['tst'],
                                                            As['th0'], As['th1'], As['tsz'], a, b, rs, N, D, tick, p['ph'] * 60, p['both'], p['capm'], p['stab'], p['Du'],
                                                            As['gcum'], p['G'], As['hour'], p['hmode'], p['W'], p['J'], int(p['K']), int(p['C']))
                rows.append(dict(cid=r.cid, day=d, rule=rule, lat=lat, N=N, D=D, cap=N * (1 - 2 * D), cash=cash, i0=i0, i1=i1, me=float(me_true), spr=float(A['spr']),
                                 fills=fills, w=wsum, onm=onm, rng=rng, sc=N * ((r.v - D) / r.v) ** 2))
    return rows

if __name__ == '__main__':
    S = RP.SN[-1].drop_duplicates('cid').copy()
    end = pd.to_datetime(S.end, errors='coerce', utc=True)
    S['days_left'] = (end - pd.Timestamp.now(tz='UTC')).dt.total_seconds() / 86400
    C = S[(S.rate > 0) & (S.v >= 0.02) & (S.spr <= 0.08) & S.mid.between(0.10, 0.90) & (S.days_left > 5) & (S.mn <= 250)].copy()
    C['N'] = C.mn.clip(lower=20)
    C['sc1'] = C.N * ((C.v - 0.01) / C.v) ** 2
    C['pre'] = C.rate * C.sc1 / (np.minimum(C.Q0, C.Q1) + C.sc1) / (C.N * 0.98)
    C = C.sort_values('pre', ascending=False).head(300)

    def info(cid):
        try:
            d = (RP.J(RP.get(f'https://clob.polymarket.com/rewards/markets/{cid}')) or {}).get('data', [{}])[0]
            st = min((c.get('start_date') for c in d.get('rewards_config') or [] if c.get('start_date')), default=None)
            return cid, (d.get('market_competitiveness'), pd.Timestamp(st, tz='UTC').timestamp() if st else None)
        except Exception: return cid, (None, None)

    done = [0]
    def fetch(r):
        done[0] += 1
        if done[0] % 25 == 0: print('fetched', done[0], round(time.time() - t), 's', flush=True)
        try:
            h = RP.prices(r.t0, T0, NOW)
            tr = RP.trades(r.cid, max(T0, h[0]['t'])) if len(h) >= 200 else []
            return r.cid, (h, tr)
        except Exception as e: return r.cid, None

    t = time.time()
    print('start', len(C), flush=True)
    with ThreadPoolExecutor(8) as ex: INFO = dict(ex.map(info, C.cid))
    print('info done', round(time.time() - t), flush=True)
    with ThreadPoolExecutor(8) as ex: DATA = dict(ex.map(fetch, C.itertuples()))
    print(f'{len(C)} candidates, data in {time.time() - t:.0f}s', flush=True)
    rows = []; meta = {}; skipped = 0
    for r in C.itertuples():
        mc, rst = INFO.get(r.cid, (None, None)); d = DATA.get(r.cid)
        if mc is None or not d or len(d[0]) < 200: continue
        if len(d[1]) >= 39000:
            skipped += 1; continue
        rr = SimpleNamespace(cid=r.cid, N=r.N, tick=r.tick, v=float(r.v), rate=float(r.rate), mc=float(mc), rstart=rst, spr=r.spr)
        A = G.prep(rr, *d)
        rows += run_days(rr, A)
        meta[r.cid] = dict(q=r.q, slug=r.slug, rate=float(r.rate), v=float(r.v), mn=float(r.mn), mid=float(r.mid), mc=float(mc), days_left=float(r.days_left),
                           toks=[r.t0, r.t1], tick=float(r.tick or 0.01), wide_frac=float(A['wide'].mean()), rstart=rst)
    meta['_T0'] = T0
    R = pd.DataFrame(rows); R.to_pickle(B + 'v15_rows.pkl'); json.dump(meta, open(B + 'v15_meta.json', 'w'))
    print('skipped (>=39000 trades):', skipped, flush=True)
    print(f'{len(meta) - 1} markets simulated, {len(R)} rows in {time.time() - t:.0f}s', flush=True)

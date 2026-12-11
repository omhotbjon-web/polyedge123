"""Reward v14: daily-window replay of the v13 kernel (rules base and cap1) for market-rotation tests. python3 rw/v14_rot.py -> rw/v14_rows.pkl, rw/v14_meta.json"""
import sys, json, time, math, os
from types import SimpleNamespace
sys.path.insert(0, '/home/user/polyedge/rw')
import replay as RP
import numpy as np, pandas as pd
from numba import njit
from concurrent.futures import ThreadPoolExecutor
import v13_grid as G
T0 = G.T0; NOW = G.NOW; B = G.B
RULES = {k: G.RULES[k] for k in ('base', 'cap1')}


def run_days(r, A):
    rows = []; N = float(r.N); tick = float(r.tick or 0.01)
    rs = int(max(0, (r.rstart - T0) // 60)) if r.rstart else 0
    for d in range(42):
        a, b = d * 1440, min((d + 1) * 1440, A['M'])
        if b - a < 720 or np.isnan(A['cur'][a + 60:b]).mean() > 0.5: continue
        cw = A['cur'][a:b]
        feat = dict(vol=float(np.nanstd(np.diff(cw[::30]))), tvol=float(A['gcum'][b] - A['gcum'][a]), ntr=int(A['tst'][b] - A['tst'][a]),
                    midm=float(np.nanmean(cw)), sprm=float(np.nanmean(A['sspr'][a:b])), widef=float(A['wide'][a:b].mean()),
                    move=float(abs(np.nanmean(cw[-30:]) - np.nanmean(cw[:30]))), rng=float(np.nanmax(cw) - np.nanmin(cw)))
        for rule, p in RULES.items():
            D = p['D']
            if D >= r.v: continue
            sc = N * ((r.v - D) / r.v) ** 2; rd = r.rate * sc / (r.mc * r.rate + sc)
            cash, i0, i1, fills, wsum, me, onm = G.kern(A['cur'], A['ref'], A['m2max'], A['m2min'], A['wide'], A['smid'], A['sspr'], A['tst'],
                                                        A['th0'], A['th1'], A['tsz'], a, b, rs, N, D, tick, p['ph'] * 60, p['both'], p['capm'], p['stab'], p['Du'],
                                                        A['gcum'], p['G'], A['hour'], 0, p['W'], p['J'], int(p['K']), int(p['C']))
            days = (b - a) / 1440
            if np.isnan(me): continue
            inv_bid = cash + i0 * (me - A['spr'] / 2) + i1 * (1 - me - A['spr'] / 2)
            rows.append(dict(cid=r.cid, day=d, rule=rule, N=N, D=D, cap=N * (1 - 2 * D), capm=p['capm'], rew=rd * wsum / 1440, rd=rd, share=sc / (r.mc * r.rate + sc),
                             inv_bid=inv_bid, fills=fills, w=wsum, days=days, onfrac=onm / (b - a), **feat))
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
                           toks=[r.t0, r.t1], tick=float(r.tick or 0.01), wide_frac=float(A['wide'].mean()))
    R = pd.DataFrame(rows); R.to_pickle(B + 'v14_rows.pkl'); json.dump(meta, open(B + 'v14_meta.json', 'w'))
    print('skipped (>=39000 trades):', skipped, flush=True)
    print(f'{len(meta)} markets simulated, {len(R)} rows in {time.time() - t:.0f}s', flush=True)

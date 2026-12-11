"""Reward v16: trade-size guard. After a single taker trade of size >= TS x N hits the bids of one token, the bot cancels its bid on that token (reaction 1 s: trades with timestamp >= trigger + 1 s no longer fill it) and keeps that side off for TC minutes. Daily windows over 42 days, latency 0/2 min, base rules v12 and v13c1. python3 rw/v16_bt.py -> rw/v16_rows.pkl, rw/v16_meta.json"""
import sys, json, time, math, os
from types import SimpleNamespace
sys.path.insert(0, '/home/user/polyedge/rw')
import v15_bt as V15
import v13_grid as G
import replay as RP
import numpy as np, pandas as pd
from numba import njit
from concurrent.futures import ThreadPoolExecutor
T0 = G.T0; NOW = G.NOW; B = G.B


@njit(cache=True)
def kern16(cur, ref, m2max, m2min, wide, smid, sspr, tst, th0, th1, tsz, m0, m1, rstart, N, D, tick, pause_m, pause_both, cap_mult, stab, Du, gcum, G, hour, hmode, W, J, K, C, tts, TS, TC, RE):
    cap = cap_mult * N
    inv0 = 0.0; inv1 = 0.0; c0 = 0.0; c1 = 0.0; cash = 0.0; fills = 0; w = 0.0; p0 = -1; p1 = -1; on_min = 0
    mg_until = -1
    tg0 = -1; tg1 = -1; ntrig = 0
    for m in range(m0, m1):
        if J > 0 and m >= K:
            hi = -1.0; lo = 2.0; okm = True
            for j in range(m - K, m + 1):
                cj = cur[j]
                if np.isnan(cj): okm = False; break
                if cj > hi: hi = cj
                if cj < lo: lo = cj
            if okm and hi - lo >= J - 1e-9: mg_until = m + C
        if m < mg_until: continue
        if wide[m]:
            if W == 1:
                mid = ref[m]
                if np.isnan(mid) or np.isnan(smid[m]) or abs(smid[m] - mid) > stab: continue
            else:
                mid = smid[m]
        else:
            mid = ref[m]
            if np.isnan(mid): continue
            if abs(cur[m] - mid) > max(stab, sspr[m]): continue
        if G > 0 and m >= 10 and (gcum[m] - gcum[m - 10]) >= G * N: continue
        if hmode == 1 and 13 <= hour[m] <= 20: continue
        if hmode == 2 and (hour[m] >= 21 or hour[m] <= 5): continue
        on0 = m >= p0 and inv0 < cap; on1 = m >= p1 and inv1 < cap
        on0 = on0 and m >= tg0; on1 = on1 and m >= tg1
        if m >= rstart:
            if on0 and on1: w += 1.0
            elif (on0 or on1) and 0.1 <= mid <= 0.9: w += 1.0 / 3
        if on0 or on1: on_min += 1
        q0 = math.floor(round((mid - D) / tick, 6)) * tick; q1 = math.floor(round((1 - mid - D) / tick, 6)) * tick
        if inv0 > 1e-9: q1 = min(math.floor(round((1 - mid - Du) / tick, 6)) * tick, math.floor(round((1 - c0 / inv0 - tick) / tick, 6)) * tick)
        if inv1 > 1e-9: q0 = min(math.floor(round((mid - Du) / tick, 6)) * tick, math.floor(round((1 - c1 / inv1 - tick) / tick, 6)) * tick)
        f0 = 0.0; f1 = 0.0
        trig0 = -1.0; trig1 = -1.0
        for side in range(2):
            for k in range(tst[m], tst[m + 1]):
                if side == 0:
                    if th0[k] == np.inf: continue
                    blocked = trig0 >= 0 and tts[k] >= trig0 + RE
                    if (not blocked) and on0 and th0[k] < q0 and f0 < N:
                        q = min(min(N - f0, tsz[k]), cap - inv0)
                        if q > 0:
                            inv0 += q; cash -= q * q0; c0 += q * q0; f0 += q
                            fills += 1
                            if pause_m > 0:
                                if side == 0 or pause_both: p0 = m + 1 + pause_m
                                if side == 1 or pause_both: p1 = m + 1 + pause_m
                                if side == 0 or pause_both: on0 = False
                                if side == 1 or pause_both: on1 = False
                            pr = min(inv0, inv1)
                            if pr > 0:
                                c0 -= pr * c0 / inv0; c1 -= pr * c1 / inv1; inv0 -= pr; inv1 -= pr; cash += pr
                    if TS > 0 and tsz[k] >= TS * N and trig0 < 0:
                        trig0 = tts[k]; tg0 = m + 1 + TC; ntrig += 1
                else:
                    if th1[k] == np.inf: continue
                    blocked = trig1 >= 0 and tts[k] >= trig1 + RE
                    if (not blocked) and on1 and th1[k] < q1 and f1 < N:
                        q = min(min(N - f1, tsz[k]), cap - inv1)
                        if q > 0:
                            inv1 += q; cash -= q * q1; c1 += q * q1; f1 += q
                            fills += 1
                            if pause_m > 0:
                                if side == 0 or pause_both: p0 = m + 1 + pause_m
                                if side == 1 or pause_both: p1 = m + 1 + pause_m
                                if side == 0 or pause_both: on0 = False
                                if side == 1 or pause_both: on1 = False
                            pr = min(inv0, inv1)
                            if pr > 0:
                                c0 -= pr * c0 / inv0; c1 -= pr * c1 / inv1; inv0 -= pr; inv1 -= pr; cash += pr
                    if TS > 0 and tsz[k] >= TS * N and trig1 < 0:
                        trig1 = tts[k]; tg1 = m + 1 + TC; ntrig += 1
        if wide[m]: continue
        for side in range(2):
            if side == 0:
                if trig0 >= 0: continue
                if not (on0 and f0 < N and m2max[m] + sspr[m] / 2 <= q0 + 1e-9): continue
                q = min(N - f0, cap - inv0)
                if q <= 0: continue
                inv0 += q; cash -= q * q0; c0 += q * q0
            else:
                if trig1 >= 0: continue
                if not (on1 and f1 < N and (1 - m2min[m]) + sspr[m] / 2 <= q1 + 1e-9): continue
                q = min(N - f1, cap - inv1)
                if q <= 0: continue
                inv1 += q; cash -= q * q1; c1 += q * q1
            fills += 1
            if pause_m > 0:
                if side == 0 or pause_both: p0 = m + 1 + pause_m
                if side == 1 or pause_both: p1 = m + 1 + pause_m
                if side == 0 or pause_both: on0 = False
                if side == 1 or pause_both: on1 = False
            pr = min(inv0, inv1)
            if pr > 0:
                c0 -= pr * c0 / inv0; c1 -= pr * c1 / inv1; inv0 -= pr; inv1 -= pr; cash += pr
    me = smid[m1 - 1] if wide[m1 - 1] else cur[m1 - 1]
    return cash, inv0, inv1, fills, w, me, on_min, ntrig


def prep16(rr, h, tr):
    A = G.prep(rr, h, tr)
    ts = np.array(sorted(t['timestamp'] for t in tr if T0 < t['timestamp'] <= NOW), dtype=np.float64)
    if len(ts) != len(A['th0']): raise ValueError('trade misalignment %d vs %d' % (len(ts), len(A['th0'])))
    A['tts'] = ts
    return A


RULES = {}
for base in ('v12', 'v13c1'):
    RULES[base] = dict(V15.RULES[base], TS=0, TC=0)
    for TS in (1, 2, 3, 5, 10):
        for TC in (10, 60, 240):
            RULES[f'{base}g{TS}_{TC}'] = dict(V15.RULES[base], TS=TS, TC=TC)
LATS = (0, 2)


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
            As = V15.shifted(A, lat)
            for rule, p in RULES.items():
                D = p['D']
                if D >= r.v: continue
                cash, i0, i1, fills, wsum, me, onm, ntrig = kern16(As['cur'], As['ref'], As['m2max'], As['m2min'], As['wide'], As['smid'], As['sspr'], As['tst'],
                                                            As['th0'], As['th1'], As['tsz'], a, b, rs, N, D, tick, p['ph'] * 60, p['both'], p['capm'], p['stab'], p['Du'],
                                                            As['gcum'], p['G'], As['hour'], p['hmode'], p['W'], p['J'], int(p['K']), int(p['C']),
                                                            As['tts'], float(p['TS']), int(p['TC']), 1.0)
                rows.append(dict(cid=r.cid, day=d, rule=rule, lat=lat, N=N, D=D, cap=N * (1 - 2 * D), cash=cash, i0=i0, i1=i1, me=float(me_true), spr=float(A['spr']),
                                 fills=fills, w=wsum, onm=onm, rng=rng, sc=N * ((r.v - D) / r.v) ** 2, trig=ntrig))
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
    rows = []; meta = {}; skipped = 0; misal = 0
    for r in C.itertuples():
        mc, rst = INFO.get(r.cid, (None, None)); d = DATA.get(r.cid)
        if mc is None or not d or len(d[0]) < 200: continue
        if len(d[1]) >= 39000:
            skipped += 1; continue
        rr = SimpleNamespace(cid=r.cid, N=r.N, tick=r.tick, v=float(r.v), rate=float(r.rate), mc=float(mc), rstart=rst, spr=r.spr)
        try:
            A = prep16(rr, *d)
            rows += run_days(rr, A)
        except ValueError:
            misal += 1; print('misaligned, skipped', r.cid, flush=True); continue
        meta[r.cid] = dict(q=r.q, slug=r.slug, rate=float(r.rate), v=float(r.v), mn=float(r.mn), mid=float(r.mid), mc=float(mc), days_left=float(r.days_left),
                           toks=[r.t0, r.t1], tick=float(r.tick or 0.01), wide_frac=float(A['wide'].mean()), rstart=rst)
    meta['_T0'] = T0
    R = pd.DataFrame(rows); R.to_pickle(B + 'v16_rows.pkl'); json.dump(meta, open(B + 'v16_meta.json', 'w'))
    print('skipped (>=39000 trades):', skipped, flush=True)
    print('skipped (misaligned):', misal, flush=True)
    print(f'{len(meta) - 1} markets simulated, {len(R)} rows in {time.time() - t:.0f}s', flush=True)

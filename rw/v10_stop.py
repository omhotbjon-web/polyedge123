"""Reward v10: per-market stop-loss rules on top of the v5 quoting rule, judged out of sample.

Data: Polymarket's 1-minute price history + every real trade for ~350 current reward markets, last 14 days (data/replay cache).
Engine: a numba port of rw/replay.py's 'real247' bot (same quote / fill / cross / inventory rules as the live sim's ancestors):
  reference = median of the last hour's minute prices, stand aside while the price is more than max(stab, spread) away from it,
  tick-valid bids at ref - D on YES and on NO, never YES+NO cost above $1, filled by taker trades strictly through the bid
  (up to N per minute) and by the book crossing it for 2 minutes, inventory cap 3N per side, YES+NO merged to $1.
New quoting options: pause after a fill (filled side or both sides), tighter stability guard.
Reward per minute = daily rate x our score / (Polymarket competition x rate + our score) / 1440, x1 two-sided, x1/3 one-sided
(mid 0.10-0.90), only after the market's reward start date. Inventory valued at the end at the bid (mid - spread/2).
Rewards use TODAY's rate / competition for the whole window (no history exists) -> reward column is approximate.

Walk-forward: window A = days 1-7 (selection), window B = days 8-14 (evaluation, fresh start). Each selection rule picks markets
and a quoting variant from window A numbers only, fills a $1000 budget, and is scored on window B.
python3 rw/v10_stop.py -> rw/v10_rows.pkl, rw/v10_meta.json"""
import sys, json, time, math, os
from types import SimpleNamespace
sys.path.insert(0, '/home/user/polyedge/rw')
import replay as RP
import numpy as np, pandas as pd
from numba import njit
from concurrent.futures import ThreadPoolExecutor
B = RP.B + 'rw/'; NOW = RP.NOW; DAYS = 14; T0 = NOW - DAYS * 86400; TM = T0 + 7 * 86400


@njit(cache=True)
def kern(cur, ref, m2max, m2min, wide, smid, sspr, tst, th0, th1, tsz, m0, m1, rstart, N, D, tick, pause_m, pause_both, cap_mult, stab, Du, gcum, G, hour, hmode, W, SLm, SL):
    cap = cap_mult * N
    inv0 = 0.0; inv1 = 0.0; c0 = 0.0; c1 = 0.0; cash = 0.0; fills = 0; w = 0.0; p0 = -1; p1 = -1; on_min = 0
    stopped = False; base = 0.0
    for m in range(m0, m1):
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
        if SLm > 0:
            val = cash + inv0 * mid + inv1 * (1 - mid) - base
            if SLm == 1 and val < -SL * N: stopped = True
            if SLm == 2 and val < -SL * N and (inv0 > 1e-9 or inv1 > 1e-9):
                cash += inv0 * (mid - sspr[m] / 2) + inv1 * (1 - mid - sspr[m] / 2)
                inv0 = 0.0; inv1 = 0.0; c0 = 0.0; c1 = 0.0; base = cash
                p0 = m + 360; p1 = m + 360
        if stopped: continue
        if G > 0 and m >= 10 and (gcum[m] - gcum[m - 10]) >= G * N: continue
        if hmode == 1 and 13 <= hour[m] <= 20: continue
        if hmode == 2 and (hour[m] >= 21 or hour[m] <= 5): continue
        on0 = m >= p0 and inv0 < cap; on1 = m >= p1 and inv1 < cap
        if m >= rstart:
            if on0 and on1: w += 1.0
            elif (on0 or on1) and 0.1 <= mid <= 0.9: w += 1.0 / 3
        if on0 or on1: on_min += 1
        q0 = math.floor(round((mid - D) / tick, 6)) * tick; q1 = math.floor(round((1 - mid - D) / tick, 6)) * tick
        if inv0 > 1e-9: q1 = min(math.floor(round((1 - mid - Du) / tick, 6)) * tick, math.floor(round((1 - c0 / inv0 - tick) / tick, 6)) * tick)
        if inv1 > 1e-9: q0 = min(math.floor(round((mid - Du) / tick, 6)) * tick, math.floor(round((1 - c1 / inv1 - tick) / tick, 6)) * tick)
        f0 = 0.0; f1 = 0.0
        for side in range(2):
            for k in range(tst[m], tst[m + 1]):
                if side == 0:
                    if not (on0 and th0[k] < q0 and f0 < N): continue
                    q = min(min(N - f0, tsz[k]), cap - inv0)
                    if q <= 0: continue
                    inv0 += q; cash -= q * q0; c0 += q * q0; f0 += q
                else:
                    if not (on1 and th1[k] < q1 and f1 < N): continue
                    q = min(min(N - f1, tsz[k]), cap - inv1)
                    if q <= 0: continue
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
        if wide[m]: continue
        for side in range(2):
            if side == 0:
                if not (on0 and f0 < N and m2max[m] + sspr[m] / 2 <= q0 + 1e-9): continue
                q = min(N - f0, cap - inv0)
                if q <= 0: continue
                inv0 += q; cash -= q * q0; c0 += q * q0
            else:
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
    return cash, inv0, inv1, fills, w, me, on_min


def prep(r, h, tr):
    """minute arrays for one market over [T0, NOW)."""
    g = np.arange(T0, NOW, 60, dtype=np.int64); M = len(g)
    ht = np.array([x['t'] for x in h], dtype=np.int64); hp = np.array([x['p'] for x in h], dtype=float)
    cur = hp[np.maximum(0, np.searchsorted(ht, g, 'right') - 1)]
    cur[g < ht[0] - 3600] = np.nan
    ref = pd.Series(cur).rolling(60, min_periods=60).median().values
    nxt1 = np.append(cur[1:], cur[-1]); nxt2 = np.append(cur[2:], [cur[-1], cur[-1]])
    m2max = np.maximum(nxt1, nxt2); m2min = np.minimum(nxt1, nxt2)
    spr = float(RP.SPR.get(r.cid, r.spr)); sn = RP.SNAPS.get(r.cid)
    smid = np.full(M, np.nan); sspr = np.full(M, spr)
    if sn is not None and len(sn[0]):
        i = np.searchsorted(sn[0], g, 'right') - 1; ok = i >= 0
        smid[ok] = sn[1][i[ok]]; sspr[ok] = sn[2][i[ok]]
    wide = (sspr > 0.10) & ~np.isnan(smid)
    tts = np.array([t['timestamp'] for t in tr], dtype=np.int64)
    sel = (tts > T0) & (tts <= NOW); trs = [t for t, s in zip(tr, sel) if s]; tts = tts[sel]
    mi = np.ceil((tts - T0) / 60).astype(np.int64) - 1
    th0 = np.full(len(trs), np.inf); th1 = np.full(len(trs), np.inf); tsz = np.array([t['size'] for t in trs], dtype=float)
    for k, t in enumerate(trs):
        j, p, s = t['outcome_index'], t['price'], t['side']
        if (s == 'SELL' and j == 0): th0[k] = p
        if (s == 'BUY' and j == 1): th0[k] = 1 - p
        if (s == 'SELL' and j == 1): th1[k] = p
        if (s == 'BUY' and j == 0): th1[k] = 1 - p
    o = np.argsort(mi, kind='stable'); mi, th0, th1, tsz = mi[o], th0[o], th1[o], tsz[o]
    ok_ = (mi >= 0) & (mi < M); vm = np.zeros(M); np.add.at(vm, mi[ok_], tsz[ok_])
    gcum = np.concatenate([[0.0], np.cumsum(vm)]); hour = ((g // 3600) % 24).astype(np.int64)
    tst = np.searchsorted(mi, np.arange(M + 1), 'left').astype(np.int64)
    vol = np.nanstd(np.diff(cur[::30])) if np.isfinite(cur).sum() > 100 else np.nan
    return dict(cur=cur, ref=ref, m2max=m2max, m2min=m2min, wide=wide, smid=smid, sspr=sspr, tst=tst, th0=th0, th1=th1, tsz=tsz, M=M, spr=spr, gcum=gcum, hour=hour)


VARS = [(0, 0.0), (1, 0.1), (1, 0.2), (1, 0.4), (2, 0.1), (2, 0.2), (2, 0.4)]


def run_market(r, A):
    rows = []; N0 = float(r.N); tick = float(r.tick or 0.01)
    rs = int(max(0, (r.rstart - T0) // 60)) if r.rstart else 0
    half = (TM - T0) // 60
    W = 1; capm = 3.0
    for SLm, SL in VARS:
        D = round(0.03, 6)
        if D >= r.v: continue
        N = N0; Du = min(0.01, D)
        sc = N * ((r.v - D) / r.v) ** 2; rd = r.rate * sc / (r.mc * r.rate + sc)
        for win, (a, b) in (('A', (0, half)), ('B', (half, A['M']))):
            if np.isnan(A['cur'][a + 60:b]).mean() > 0.5: continue
            cash, i0, i1, fills, w, me, onm = kern(A['cur'], A['ref'], A['m2max'], A['m2min'], A['wide'], A['smid'], A['sspr'], A['tst'],
                                                   A['th0'], A['th1'], A['tsz'], a, b, rs, N, D, tick, 0, False, capm, 0.03, Du, A['gcum'], 2.0, A['hour'], 0, W, SLm, SL)
            days = (b - a) / 1440
            inv_bid = cash + i0 * (me - A['spr'] / 2) + i1 * (1 - me - A['spr'] / 2)
            inv_mid = cash + i0 * me + i1 * (1 - me)
            rows.append(dict(cid=r.cid, win=win, SLm=SLm, SL=SL, D=D, N=N, cap=N * (1 - 2 * D), rew=rd * w / 1440, rd=rd,
                             inv_bid=inv_bid, inv_mid=inv_mid, fills=fills, w=w, days=days, onfrac=onm / (b - a)))
    return rows


if __name__ == '__main__':
    S = RP.SN[-1].drop_duplicates('cid').copy()
    end = pd.to_datetime(S.end, errors='coerce', utc=True)
    S['days_left'] = (end - pd.Timestamp.now(tz='UTC')).dt.total_seconds() / 86400
    C = S[(S.rate > 0) & (S.v >= 0.02) & (S.spr <= 0.08) & S.mid.between(0.10, 0.90) & (S.days_left > 5) & (S.mn <= 250)].copy()
    C['N'] = C.mn.clip(lower=20)
    C['sc1'] = C.N * ((C.v - 0.01) / C.v) ** 2
    C['pre'] = C.rate * C.sc1 / (np.minimum(C.Q0, C.Q1) + C.sc1) / (C.N * 0.98)
    C = C.sort_values('pre', ascending=False).head(420)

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
    rows = []; meta = {}
    for r in C.itertuples():
        mc, rst = INFO.get(r.cid, (None, None)); d = DATA.get(r.cid)
        if mc is None or not d or len(d[0]) < 200 or len(d[1]) >= 39000: continue
        rr = SimpleNamespace(cid=r.cid, N=r.N, tick=r.tick, v=float(r.v), rate=float(r.rate), mc=float(mc), rstart=rst, spr=r.spr)
        A = prep(rr, *d)
        rows += run_market(rr, A)
        meta[r.cid] = dict(q=r.q, slug=r.slug, rate=float(r.rate), v=float(r.v), mn=float(r.mn), mid=float(r.mid), mc=float(mc), days_left=float(r.days_left),
                           vol=float(np.nanstd(np.diff(A['cur'][: (TM - T0) // 60][::30]))), toks=[r.t0, r.t1], tick=float(r.tick or 0.01), wide_frac=float(A['wide'].mean()))
    R = pd.DataFrame(rows); R.to_pickle(B + 'v10_rows.pkl'); json.dump(meta, open(B + 'v10_meta.json', 'w'))
    print(f'{len(meta)} markets simulated, {len(R)} rows in {time.time() - t:.0f}s', flush=True)

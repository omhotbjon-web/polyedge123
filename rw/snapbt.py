"""Snapshot backtest of the dynamic reward strategy with a STRICT fill model.

Uses the 30-min full-universe snapshots in data/rw_snap. Between snapshot i and i+1 we quote the allocation from snapshot i
(tick-valid bids at mid-D on both tokens). Reward accrues from snapshot-i competition. Fill rule (book-cross): if at
snapshot i+1 the real book offers YES at or below our YES bid (ba <= my0) or NO at or below our NO bid
(1-bb <= my1, mirrored book), someone was willing to trade through our price -> we are filled N at our price.
Optional --mid: also fill when the mid moves past our quote. Inventory is sold at best bid when a market leaves the
allocation or the pool; at the end it is marked at best bid. Side paused PAUSE_H after a fill, inventory cap 3N.
python3 rw/snapbt.py [budget ...]
"""
import sys, glob, math, numpy as np, pandas as pd
sys.path.insert(0, '/home/user/polyedge/rw')
from opt import allocate

D = 0.01; PAUSE_H = 6; MAXGAP_H = 0.5


def tickfloor(x, tk): return math.floor(round(x / tk, 6)) * tk


def run(budget, snaps, mode='cross', fixed=True, hist=1, verbose=False, mark='bid', exit='bid', static=None, **kw):
    pos = {}          # slug -> dict(N, inv0, inv1, cash, rew, p0, p1)
    closed = dict(rew=0.0, pnl=0.0, n=0)
    rew_t = 0.0; fills = 0; hours = 0.0
    for i in range(len(snaps) - 1):
        S, S2 = snaps[i], snaps[i + 1]
        t, t2 = S.ts.iloc[0], S2.ts.iloc[0]
        dt_h = min((t2 - t) / 3600, MAXGAP_H); hours += dt_h
        now = pd.Timestamp(t, unit='s', tz='UTC')
        if static is not None: want = {k: n for k, n in static.items() if k in set(S.slug)}
        else:
            al = allocate(snaps[max(0, i - hist + 1):i + 1], budget, D=D, cap_frac=0.1, fixed_size=fixed, now=now, **kw)
            want = dict(zip(al.slug, al.N)) if len(al) else {}
        X = S.drop_duplicates('slug').set_index('slug'); X2 = S2.drop_duplicates('slug').set_index('slug')
        # leave markets not wanted
        for slug in list(pos):
            if slug not in want:
                x = pos.pop(slug); r = X.loc[slug] if slug in X.index else None
                if r is None: bb0 = bb1 = 0
                elif exit == 'mid' or mark == 'mid' and exit == 'hold': bb0 = r.mid; bb1 = 1 - r.mid
                else: bb0 = r.bb; bb1 = 1 - r.ba
                closed['pnl'] += x['cash'] + x['inv0'] * bb0 + x['inv1'] * bb1; closed['rew'] += x['rew']; closed['n'] += 1
        for slug, N in want.items():
            if slug not in pos: pos[slug] = dict(N=N, inv0=0.0, inv1=0.0, cash=0.0, rew=0.0, p0=0, p1=0)
            else: pos[slug]['N'] = N
        for slug, x in pos.items():
            r = X.loc[slug]; N = x['N']; tk = float(r.tick or 0.01); v = r.v
            my0 = tickfloor(r.mid - D, tk); my1 = tickfloor(1 - r.mid - D, tk)
            d0 = r.mid - my0; d1 = (1 - r.mid) - my1
            on0 = t >= x['p0']; on1 = t >= x['p1']
            m0 = N * ((v - d0) / v) ** 2 if (d0 < v and N >= r.mn) else 0
            m1 = N * ((v - d1) / v) ** 2 if (d1 < v and N >= r.mn) else 0
            if on0 and on1 and m0 > 0 and m1 > 0: sh = min(m0 / (r.Q0 + m0), m1 / (r.Q1 + m1))
            elif 0.1 <= r.mid <= 0.9 and ((on0 and m0) or (on1 and m1)):
                sh = max(m0 / (r.Q0 + m0) if on0 and m0 else 0, m1 / (r.Q1 + m1) if on1 and m1 else 0) / 3
            else: sh = 0
            rr = r.rate * sh * dt_h / 24; x['rew'] += rr; rew_t += rr
            # fills at next snapshot
            if slug in X2.index:
                n2 = X2.loc[slug]
                hit0 = n2.ba <= my0 + 1e-9 or (mode == 'mid' and n2.mid <= my0)
                hit1 = (1 - n2.bb) <= my1 + 1e-9 or (mode == 'mid' and (1 - n2.mid) <= my1)
                if on0 and hit0 and x['inv0'] < 3 * N: x['inv0'] += N; x['cash'] -= N * my0; x['p0'] = t2 + PAUSE_H * 3600; fills += 1
                if on1 and hit1 and x['inv1'] < 3 * N: x['inv1'] += N; x['cash'] -= N * my1; x['p1'] = t2 + PAUSE_H * 3600; fills += 1
                pr = min(x['inv0'], x['inv1']); x['inv0'] -= pr; x['inv1'] -= pr; x['cash'] += pr
    XL = snaps[-1].drop_duplicates('slug').set_index('slug'); inv = 0.0
    for slug, x in pos.items():
        r = XL.loc[slug] if slug in XL.index else None
        if r is None: inv += x['cash']; continue
        p0, p1 = (r.mid, 1 - r.mid) if mark == 'mid' else (r.bb, 1 - r.ba)
        inv += x['cash'] + x['inv0'] * p0 + x['inv1'] * p1
    invt = inv + closed['pnl']
    return dict(budget=budget, mode=mode, hours=round(hours, 1), reward=round(rew_t, 2), inv=round(invt, 2), net=round(rew_t + invt, 2),
                fills=fills, rew_per_day=round(rew_t / hours * 24, 2), net_per_day=round((rew_t + invt) / hours * 24, 2), open=len(pos), left=closed['n'])


if __name__ == '__main__':
    fs = sorted(glob.glob('/home/user/polyedge/data/rw_snap/*.pkl'))
    snaps = [pd.read_pickle(f) for f in fs]
    print(f'{len(snaps)} snapshots {fs[0][-16:-4]} .. {fs[-1][-16:-4]}')
    for b in [float(x) for x in sys.argv[1:]] or [200, 1000]:
        for kw in (dict(mode='cross'), dict(mode='cross', mark='mid', exit='mid'), dict(mode='cross', mark='mid', exit='mid', hist=12)):
            print(kw, run(b, snaps, **kw))

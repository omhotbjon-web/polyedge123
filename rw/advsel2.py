"""Per-market reward vs adverse-selection cost on the snapshot history, for several quote distances D, and a
split-half test: pick markets on first-half stats (reward/$ and mid volatility), evaluate on the second half.
Fill model = book-cross at the next snapshot (see advsel.py); fills marked at the last mid of the window."""
import glob, math, numpy as np, pandas as pd, sys
sys.path.insert(0, '/home/user/polyedge/rw')
from opt import eligible

fs = sorted(glob.glob('/home/user/polyedge/data/rw_snap/*.pkl'))
snaps = [pd.read_pickle(f).drop_duplicates('cid') for f in fs]
ts = [S.ts.iloc[0] for S in snaps]
E = [eligible(S, now=pd.Timestamp(t, unit='s', tz='UTC')).set_index('cid') for S, t in zip(snaps, ts)]
NX = [S.set_index('cid') for S in snaps]


def sim(D, lo, hi, pick=None, pause_h=6):
    """per-market reward, adverse P&L (marked at last mid in window), capital-hours; snapshots lo..hi."""
    out = {}
    last_mid = {}
    for j in range(lo, hi + 1):
        for cid, m in NX[j].mid.items(): last_mid[cid] = m
    for i in range(lo, hi):
        dt = min((ts[i + 1] - ts[i]) / 3600, 0.5)
        S, S2 = E[i], NX[i + 1]
        for cid, r in S.iterrows():
            if pick is not None and cid not in pick: continue
            tk = float(r.tick or 0.01); N = max(r.mn, 20)
            my0 = math.floor(round((r.mid - D) / tk, 6)) * tk; my1 = math.floor(round((1 - r.mid - D) / tk, 6)) * tk
            d0 = r.mid - my0; d1 = 1 - r.mid - my1
            if max(d0, d1) >= r.v: continue
            o = out.setdefault(cid, dict(rew=0.0, adv=0.0, caph=0.0, fills=0, mids=[], p0=-1, p1=-1))
            on0 = ts[i] >= o['p0']; on1 = ts[i] >= o['p1']
            m0 = N * ((r.v - d0) / r.v) ** 2; m1 = N * ((r.v - d1) / r.v) ** 2
            if on0 and on1: sh = min(m0 / (r.Q0 + m0), m1 / (r.Q1 + m1))
            elif on0 or on1: sh = max(m0 / (r.Q0 + m0) if on0 else 0, m1 / (r.Q1 + m1) if on1 else 0) / 3
            else: sh = 0
            o['rew'] += r.rate * sh * dt / 24; o['caph'] += N * (my0 + my1) * dt; o['mids'].append(r.mid)
            if cid in S2.index:
                n2 = S2.loc[cid]; lm = last_mid.get(cid, n2.mid)
                if on0 and n2.ba <= my0 + 1e-9: o['adv'] += N * (lm - my0); o['fills'] += 1; o['p0'] = ts[i + 1] + pause_h * 3600
                if on1 and (1 - n2.bb) <= my1 + 1e-9: o['adv'] += N * ((1 - lm) - my1); o['fills'] += 1; o['p1'] = ts[i + 1] + pause_h * 3600
    df = pd.DataFrame({k: {kk: vv for kk, vv in v.items() if kk not in ('mids', 'p0', 'p1')} | dict(vol=float(np.std(np.diff(v['mids']))) if len(v['mids']) > 2 else np.nan) for k, v in out.items()}).T
    for c in ('rew', 'adv', 'caph', 'fills', 'vol'): df[c] = df[c].astype(float)
    return df


def summ(df, lab):
    capd = df.caph.sum() / 24
    return dict(set=lab, mkts=len(df), fills=int(df.fills.sum()), rew=round(df.rew.sum(), 1), adv=round(df.adv.sum(), 1),
                net=round(df.rew.sum() + df.adv.sum(), 1), rew_pct_day=round(100 * df.rew.sum() / capd, 2) if capd else 0,
                net_pct_day=round(100 * (df.rew.sum() + df.adv.sum()) / capd, 2) if capd else 0)


n = len(snaps); h = n // 2
pd.set_option('display.width', 220)
res = []
for D in (0.01, 0.02, 0.03):
    A = sim(D, 0, h)                       # first half: stats for selection
    B = sim(D, h, n - 1)                   # second half: evaluation (all markets)
    res.append(summ(B, f'D={D} all markets (2nd half)'))
    A['rpc'] = A.rew / (A.caph / 24)
    for lab, sel in [('top rew/$ (1st half)', A[A.rpc >= A.rpc.quantile(0.8)].index),
                     ('low vol + top rew/$', A[(A.rpc >= A.rpc.quantile(0.6)) & (A.vol <= A.vol.quantile(0.5)) & (A.fills == 0)].index),
                     ('zero fills 1st half', A[A.fills == 0].index)]:
        Bs = sim(D, h, n - 1, pick=set(sel))
        res.append(summ(Bs, f'D={D} {lab}'))
print(pd.DataFrame(res).to_string())

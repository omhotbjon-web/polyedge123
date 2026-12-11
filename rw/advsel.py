"""Adverse selection of reward quotes, measured on the 30-min universe snapshots.
For every eligible market and snapshot i: virtual tick-valid bids at mid-D on YES and NO. A fill happens if snapshot i+1
shows a real offer at/through our bid (book-cross). For each fill: P&L per share marked at the mid h hours later
(h = 0.5, 3, 6, 12, last seen), and the reward that a minimum-size two-sided quote would have earned per day.
Bucketed by the book spread at snapshot i (tight books: our quote joins real liquidity; wide books: our quote IS the book)."""
import glob, math, numpy as np, pandas as pd, sys
sys.path.insert(0, '/home/user/polyedge/rw')
from opt import eligible

D = 0.01
fs = sorted(glob.glob('/home/user/polyedge/data/rw_snap/*.pkl'))
snaps = [pd.read_pickle(f).drop_duplicates('cid') for f in fs]
ts = [S.ts.iloc[0] for S in snaps]
mids = pd.concat([S.set_index('cid').mid.rename(i) for i, S in enumerate(snaps)], axis=1)   # cid x snapshot
rows = []
for i in range(len(snaps) - 1):
    S = eligible(snaps[i], now=pd.Timestamp(ts[i], unit='s', tz='UTC')).set_index('cid')
    S2 = snaps[i + 1].set_index('cid')
    for cid, r in S.iterrows():
        if cid not in S2.index: continue
        tk = float(r.tick or 0.01); n2 = S2.loc[cid]
        my0 = math.floor(round((r.mid - D) / tk, 6)) * tk; my1 = math.floor(round((1 - r.mid - D) / tk, 6)) * tk
        N = max(r.mn, 20); d0 = r.mid - my0; d1 = 1 - r.mid - my1
        m0 = N * ((r.v - d0) / r.v) ** 2 if d0 < r.v else 0; m1 = N * ((r.v - d1) / r.v) ** 2 if d1 < r.v else 0
        rew_day = r.rate * min(m0 / (r.Q0 + m0), m1 / (r.Q1 + m1)) if m0 and m1 else 0
        bucket = 'tight' if r.spr <= 0.03 else ('mid' if r.spr <= 0.05 else 'wide')
        base = dict(cid=cid, i=i, spr=r.spr, bucket=bucket, Qmax=max(r.Q0, r.Q1), N=N, rew_day=rew_day, cap=N * (my0 + my1))
        for side, hit, px in ((0, n2.ba <= my0 + 1e-9, my0), (1, (1 - n2.bb) <= my1 + 1e-9, my1)):
            if not hit: continue
            out = dict(base, side=side, px=px)
            for h in (0.5, 3, 6, 12, 99):
                j = i + 1
                while j < len(snaps) - 1 and ts[j] - ts[i] < h * 3600: j += 1
                m = mids.at[cid, j] if not np.isnan(mids.at[cid, j]) else np.nan
                if np.isnan(m):   # last seen mid
                    col = mids.loc[cid, :j].dropna(); m = col.iloc[-1] if len(col) else np.nan
                val = m if side == 0 else 1 - m
                out[f'pnl_{h}'] = val - px
            rows.append(out)
F = pd.DataFrame(rows)
# quote-hours and reward per bucket (all eligible market-snapshots, not only fills)
Q = []
for i in range(len(snaps) - 1):
    S = eligible(snaps[i], now=pd.Timestamp(ts[i], unit='s', tz='UTC'))
    dt = min((ts[i + 1] - ts[i]) / 3600, 0.5)
    for r in S.itertuples():
        tk = float(r.tick or 0.01); N = max(r.mn, 20)
        my0 = math.floor(round((r.mid - D) / tk, 6)) * tk; my1 = math.floor(round((1 - r.mid - D) / tk, 6)) * tk
        d0 = r.mid - my0; d1 = 1 - r.mid - my1
        m0 = N * ((r.v - d0) / r.v) ** 2 if d0 < r.v else 0; m1 = N * ((r.v - d1) / r.v) ** 2 if d1 < r.v else 0
        rw = r.rate * min(m0 / (r.Q0 + m0), m1 / (r.Q1 + m1)) if m0 and m1 else 0
        Q.append(dict(bucket='tight' if r.spr <= 0.03 else ('mid' if r.spr <= 0.05 else 'wide'), hours=dt, rew=rw * dt / 24, cap_h=N * (my0 + my1) * dt))
Q = pd.DataFrame(Q).groupby('bucket').sum()
F['usd_0.5'] = F['pnl_0.5'] * F.N; F['usd_12'] = F['pnl_12'] * F.N; F['usd_end'] = F['pnl_99'] * F.N
g = F.groupby('bucket').agg(fills=('cid', 'size'), pnl05=('pnl_0.5', 'mean'), pnl3=('pnl_3', 'mean'), pnl6=('pnl_6', 'mean'), pnl12=('pnl_12', 'mean'),
                            pnl_end=('pnl_99', 'mean'), usd_end=('usd_end', 'sum'), usd05=('usd_0.5', 'sum'))
g = g.join(Q)
g['rew_per_$day'] = g.rew / (g.cap_h / 24)
g['adv_per_$day_end'] = g.usd_end / (g.cap_h / 24)
pd.set_option('display.width', 220)
print(f'{len(F)} cross fills over {len(snaps)} snapshots')
print(g.round(4).to_string())
F.to_pickle('/home/user/polyedge/rw/advsel_fills.pkl')

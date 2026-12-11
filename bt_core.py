"""Backtest core: executable quotes from taker trades, fees, evaluation with event-clustered bootstrap."""
import json, bisect
import numpy as np, pandas as pd
from datetime import datetime

def ts(s):
    s = s.replace('Z', '+00:00').replace(' ', 'T')
    if '+' not in s[10:]: s += '+00:00'
    if '.' in s: s = s.split('.')[0] + s[s.index('+', 10):]
    return int(datetime.fromisoformat(s).timestamp())

def quote_events(tr):
    """trades (ts, outcome_idx, side(+1 BUY/-1 SELL), price, size) -> list of (ts, ask0, ask1, size) observations.
    taker BUY o at x => ask_o = x ; taker SELL o at x => bid_o = x => ask_{1-o} = 1-x"""
    out = []
    for t, o, s, x, sz in tr:
        if o not in (0, 1): continue
        k = o if s == 1 else 1 - o
        px = x if s == 1 else 1 - x
        out.append((t, k, px, sz))
    return out

class Q:
    """Fast lookup of last executable ask for each side before time tau."""
    def __init__(self, tr):
        qe = quote_events(tr)
        self.t = [[], []]; self.p = [[], []]; self.sz = [[], []]
        for t, k, px, sz in qe:
            self.t[k].append(t); self.p[k].append(px); self.sz[k].append(sz)
        self.all_t = [x[0] for x in tr]; self.all_p = [(x[3] if x[1] == 0 else 1 - x[3]) for x in tr]  # price in outcome-0 terms
    def ask(self, k, tau, window):
        i = bisect.bisect_right(self.t[k], tau) - 1
        if i < 0 or tau - self.t[k][i] > window: return np.nan
        return self.p[k][i]
    def mid0(self, tau, window, n=10):
        """robust consensus prob of outcome 0: median of last n trade prices (outcome-0 terms) within window"""
        i = bisect.bisect_right(self.all_t, tau)
        j = max(0, i - n)
        xs = [self.all_p[a] for a in range(j, i) if tau - self.all_t[a] <= window]
        return float(np.median(xs)) if xs else np.nan
    def n_trades(self, t0, t1):
        return bisect.bisect_right(self.all_t, t1) - bisect.bisect_right(self.all_t, t0)

def fee(p, rate): return rate * p * (1 - p)

def pnl_per_share(y, price, rate):
    """buy 1 share at price (taker): profit"""
    return y - price - fee(price, rate)

def evaluate(b, label='', stake_col=None, nboot=2000, seed=0):
    """b: DataFrame with columns event, price, y, rate, (stake). ROI = profit / cost. Event-clustered bootstrap."""
    if len(b) == 0:
        return dict(label=label, n=0)
    b = b.copy()
    b['cost'] = b.price + fee(b.price, b.rate)
    if stake_col is None: b['shares'] = 1.0 / b['cost']          # $1 per bet
    else: b['shares'] = b[stake_col] / b['cost']
    b['profit'] = b.shares * (b.y - b.cost)
    b['staked'] = b.shares * b.cost
    g = b.groupby('event').agg(profit=('profit', 'sum'), staked=('staked', 'sum'))
    rng = np.random.default_rng(seed); E = len(g)
    idx = rng.integers(0, E, size=(nboot, E))
    P = g.profit.values[idx].sum(1); S = g.staked.values[idx].sum(1)
    roi = P / S
    return dict(label=label, n=len(b), events=E, staked=round(b.staked.sum(), 1), profit=round(b.profit.sum(), 2),
                roi=round(b.profit.sum() / b.staked.sum(), 4), roi_lo=round(np.percentile(roi, 2.5), 4), roi_hi=round(np.percentile(roi, 97.5), 4),
                p_pos=round((roi > 0).mean(), 3), hit=round(b.y.mean(), 3), avg_px=round(b.price.mean(), 3))

"""Reward allocation optimizer.
Expected reward of quoting N shares on both sides at distance D from mid in market i:
    r_i(N) = rate_i * mean_t[ s(N) / (Qmax_i,t + s(N)) ],  s(N) = N*((v-D)/v)^2,   Qmax = max(Q0,Q1) (conservative two-sided share)
averaged over the snapshots given (time-averaged competition; single snapshots mean-revert strongly).
Capital per market ~ N*(1-2D) (bids on both tokens). Greedy water-filling in steps of mn/2 shares (first step = min size),
marginal reward per $ ranked globally; per-market expected reward capped at CAP_FRAC of the total; filters on mid, spread, days to end."""
import numpy as np, pandas as pd

def eligible(S, now=None, min_days=7, mid_lo=0.15, mid_hi=0.85, max_spr=0.05, min_rate=1.0):
    now = now or pd.Timestamp.now(tz='UTC')
    end = pd.to_datetime(S.end, errors='coerce', utc=True)
    return S[S.mid.between(mid_lo, mid_hi) & (S.spr <= max_spr) & (S.rate >= min_rate) & (S.v > 0.015) & (end > now + pd.Timedelta(days=min_days))]

def allocate(snaps, budget, D=0.01, cap_frac=0.2, max_mult=10, fixed_size=False, now=None, max_cap_frac=0.25, **kw):
    """snaps: list of DataFrames (latest last) with slug, rate, v, mn, mid, spr, Q0, Q1, end. Returns DataFrame slug,N,cap,exp_day."""
    last = eligible(snaps[-1], now=now, **kw).drop_duplicates('slug').set_index('slug')
    Qs = {}
    for S in snaps:
        for r in S[S.slug.isin(last.index)].itertuples(): Qs.setdefault(r.slug, []).append(max(r.Q0, r.Q1))
    cand = []
    for slug, r in last.iterrows():
        if D >= r.v: continue
        q = np.array(Qs.get(slug, [max(r.Q0, r.Q1)])); tk = float(getattr(r, 'tick', 0.01) or 0.01) if 'tick' in last.columns else 0.01
        d0 = r.mid - np.floor(round((r.mid - D) / tk, 6)) * tk; d1 = (1 - r.mid) - np.floor(round((1 - r.mid - D) / tk, 6)) * tk
        dd = max(d0, d1)
        if dd >= r.v: continue
        f = ((r.v - dd) / r.v) ** 2   # tick-valid quote distance (half-tick mids cost score)
        cand.append((slug, r.rate, f, q, r.mn, r.mid))
    exp = lambda c, N: c[1] * float(np.mean(N * c[2] / (c[3] + N * c[2]))) if N > 0 else 0.0
    N = {c[0]: 0.0 for c in cand}; spent = 0.0; C = {c[0]: c for c in cand}
    def step(c):
        n0 = N[c[0]]; n1 = max(c[4], 20) if n0 == 0 else n0 + max(c[4], 20) / 2
        if n1 > max_mult * max(c[4], 20) or (fixed_size and n0 > 0): return None
        dcap = (n1 - n0) * (1 - 2 * D); dr = exp(c, n1) - exp(c, n0)
        return dr / dcap, n1, dcap, dr
    import heapq
    h = []
    for c in cand:
        s = step(c)
        if s: heapq.heappush(h, (-s[0], c[0], s))
    tot = 0.0
    while h:
        _, slug, (g, n1, dcap, dr) = heapq.heappop(h)
        if spent + dcap > budget: continue
        if max_cap_frac and (n1 * (1 - 2 * D)) > max_cap_frac * budget: continue   # breadth: no market may take > 25% of capital
        c = C[slug]
        if cap_frac and tot > 0 and exp(c, n1) > cap_frac * (tot + dr) and N[slug] > 0: continue
        N[slug] = n1; spent += dcap; tot += dr
        s = step(c)
        if s: heapq.heappush(h, (-s[0], slug, s))
    out = [dict(slug=s, N=n, cap=n * (1 - 2 * D), exp_day=exp(C[s], n), mid=C[s][5], mn=C[s][4]) for s, n in N.items() if n > 0]
    return pd.DataFrame(out).sort_values('exp_day', ascending=False) if out else pd.DataFrame(columns=['slug', 'N', 'cap', 'exp_day'])

def evaluate(alloc, S, D=0.01):
    """Expected reward/day of allocation under snapshot S (markets missing from S = pool ended = 0)."""
    S = S.drop_duplicates('slug').set_index('slug'); tot = 0.0
    for r in alloc.itertuples():
        if r.slug not in S.index: continue
        x = S.loc[r.slug]
        if D >= x.v: continue
        s = r.N * ((x.v - D) / x.v) ** 2; tot += x.rate * s / (max(x.Q0, x.Q1) + s)
    return tot

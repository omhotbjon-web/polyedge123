"""Reward paper v3 (per-poll logic now in rw/mm.py, shared with the fixed old tests; reward share uses Polymarket's own competition figure): realistic fill model + market selection against adverse selection.
Differences from reward_paper_dyn.py:
 * Fills: a resting bid is filled (q = min(N, size)) when a taker trade prints strictly through it (as before) OR when the book
   crosses it (best ask of that token <= our standing bid at the next poll). The bid that is checked is the one we actually
   posted at the previous poll, not one recomputed from the new mid.
 * Inventory is marked at mid AND at best bid (the report's 'inv' = bid mark, conservative); leaving a market sells at best bid.
 * Re-allocation every 2h with retention: markets still passing the filter are kept (less churn, fewer forced exits).
 * Selection filter (portfolios 'sel', 'sel2'): over the last 16 snapshots (~8h) the market had no book-cross of a min-size quote
   at mid-D and its mid volatility (std of snapshot-to-snapshot changes) is at or below the median of eligible markets.
   Split-half backtest (rw/advsel2.py, strict cross fills): unfiltered -0.6 %/day of capital, filtered +0.5 %/day (small sample).
 * Sane-bot quoting (same rules as the minute replay rw/replay.py): reference = median mid of the last hour, no quotes while the
   book is unstable, post-only, never bids so that YES + NO inventory would cost more than $1.
Portfolios ($1000 each): all = unfiltered D=0.01 (control: dyn with honest fills), sel = filtered D=0.01, sel2 = filtered D=0.02."""
import sys, os, json, time, glob, math
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge'); sys.path.insert(0, '/home/user/polyedge/rw')
from wxhttp import get
import paper_trader as P
import numpy as np, pandas as pd
from opt import allocate, eligible
import mm as MM  # shared honest simulation (same as the fixed old tests)
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
ST = '/home/user/polyedge/rw/reward_v3_state.json'; SNAP = '/home/user/polyedge/data/rw_snap'
PAUSE_H = 6; REALLOC_MIN = 120; K = 16
PF = {'all': dict(D=0.01, filt=False, budget=1000), 'sel': dict(D=0.01, filt=True, budget=1000), 'sel2': dict(D=0.02, filt=True, budget=1000)}


def load():
    if os.path.exists(ST): return json.load(open(ST))
    return {'start': time.time(), 'obs_min': 0, 'pf': {k: {'mk': {}, 'closed_reward': 0.0, 'closed_pnl': 0.0, 'n_closed': 0} for k in PF}, 'last_alloc': 0}


def quote(mid, tk, D):
    return math.floor(round((mid - D) / tk, 6)) * tk, math.floor(round((1 - mid - D) / tk, 6)) * tk


def calm_set(snaps, D):
    """cids with no book-cross of a quote at mid-D over the window and mid volatility <= median of eligible markets."""
    X = [S.drop_duplicates('cid').set_index('cid') for S in snaps]
    last = eligible(snaps[-1]).drop_duplicates('cid').set_index('cid')
    vol, crossed = {}, set()
    for cid in last.index:
        mids = []
        for a, b in zip(X[:-1], X[1:]):
            if cid not in a.index or cid not in b.index: continue
            r, n = a.loc[cid], b.loc[cid]; tk = float(r.tick or 0.01)
            my0, my1 = quote(r.mid, tk, D)
            if n.ba <= my0 + 1e-9 or (1 - n.bb) <= my1 + 1e-9: crossed.add(cid)
            mids.append(r.mid)
        if cid in X[-1].index: mids.append(X[-1].loc[cid].mid)
        vol[cid] = float(np.std(np.diff(mids))) if len(mids) > 3 else np.nan
    v = pd.Series(vol).dropna()
    return set(v[v <= v.median()].index) - crossed


def realloc(st):
    fs = sorted(glob.glob(SNAP + '/*.pkl'))[-K:]
    if not fs: return
    snaps = [pd.read_pickle(f) for f in fs]
    S = snaps[-1]
    if time.time() - S.ts.iloc[0] > 3 * 3600: return
    info = S.drop_duplicates('slug').set_index('slug'); elig = set(eligible(S).slug)
    for k, cfg in PF.items():
        pf = st['pf'][k]; D = cfg['D']
        ok = calm_set(snaps, D) if cfg['filt'] else None
        allowed = elig if ok is None else set(S[S.cid.isin(ok)].slug) & elig
        for slug in list(pf['mk']):                      # keep markets still allowed; exit others at best bid
            if slug not in allowed:
                x = pf['mk'].pop(slug)
                pnl = x['cash'] + x['inv0'] * x.get('bb0', 0) + x['inv1'] * x.get('bb1', 0)
                pf['closed_reward'] += x['reward']; pf['closed_pnl'] += pnl; pf['n_closed'] += 1
        used = sum(x['cap'] for x in pf['mk'].values())
        free = cfg['budget'] - used
        if free < 20: continue
        Sx = S[S.slug.isin(allowed - set(pf['mk']))]
        hist = [h[h.slug.isin(Sx.slug)] for h in snaps[:-1]] + [Sx]
        al = allocate(hist, free, D=D, cap_frac=0.1, fixed_size=True)
        for r in al.itertuples():
            m = info.loc[r.slug]
            pf['mk'][r.slug] = dict(cid=m.cid, toks=[m.t0, m.t1], tick=float(m.tick), N=float(r.N), cap=float(r.cap), exp_day=float(r.exp_day),
                                    last_ts=int(time.time()), reward=0.0, inv0=0.0, inv1=0.0, cash=0.0, fills=0, xfills=0, samples=0,
                                    p0=0, p1=0, q0=None, q1=None, mid=float(m.mid))
    st['last_alloc'] = time.time()


def rwinfo():
    R = {}; cur = ''
    for _ in range(400):
        r = J(get('https://clob.polymarket.com/rewards/markets/current?next_cursor=' + cur)) or {}
        for d in r.get('data', []): R[d['condition_id'].lower()] = d
        cur = r.get('next_cursor') or ''
        if not cur or cur == 'LTE=': break
    return R


def lv(b, side): return [(float(a['price']), float(a['size'])) for a in b.get(side, [])]


def step(st, R, dt_min):
    t_now = time.time()
    xs = [(k, s, x) for k, pf in st['pf'].items() for s, x in pf['mk'].items()]
    toks = sorted({t for _, _, x in xs for t in x['toks']}); BK = {}
    for i in range(0, len(toks), 100):
        for b in P.get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]]) or []: BK[b['asset_id']] = b
    TR = {}
    for cid in {x['cid'] for _, _, x in xs}:
        try: TR[cid] = (J(get(f"https://data-api.polymarket.com/v2/trades?conditionId={cid}&limit=500")) or {}).get('data') or []
        except Exception: TR[cid] = []
    for k, slug, x in xs:
        MM.tick_market(x, x['cid'], BK.get(x['toks'][0]), BK.get(x['toks'][1]), TR.get(x['cid'], []), t_now, x['N'], PF[k]['D'], PAUSE_H,
                       R.get(x['cid'].lower()), dt_min)


def report(st):
    hrs = (time.time() - st['start']) / 3600; out = []
    for k, pf in st['pf'].items():
        xs = pf['mk'].values()
        r = pf['closed_reward'] + sum(x['reward'] for x in xs)
        mb = pf['closed_pnl'] + sum(x['cash'] + x['inv0'] * x.get('bb0', 0) + x['inv1'] * x.get('bb1', 0) for x in xs)
        mm = pf['closed_pnl'] + sum(x['cash'] + x['inv0'] * x.get('mid', 0) + x['inv1'] * (1 - x.get('mid', 0)) for x in xs)
        cap = sum(x['cap'] for x in xs); ex = sum(x['exp_day'] for x in xs)
        out.append(f"{k}: {len(pf['mk'])} mkts cap ${cap:.0f} exp ${ex:.1f}/d rewards ${r:.2f} inv ${mb:+.2f} fills {sum(x['fills'] for x in xs)} net ${r + mb:+.2f}"
                   f" (mid-mark net ${r + mm:+.2f}, cross {sum(x['xfills'] for x in xs)}) closed {pf['n_closed']}")
    return f"{time.strftime('%m-%d %H:%M')} | v3 hrs {hrs:.1f} obs {st['obs_min'] / 60:.1f}h | " + ' | '.join(out)


if __name__ == '__main__':
    st = load(); R = rwinfo(); n = 0
    while True:
        now = time.time()
        try:
            if now - st.get('last_alloc', 0) > REALLOC_MIN * 60: realloc(st)
            dtm = min(10, (now - st.get('last_tick', now - 300)) / 60)
            step(st, R, dtm); st['obs_min'] += dtm; st['last_tick'] = now; n += 1
            json.dump(st, open(ST, 'w')); print(report(st), flush=True)
            if n % 12 == 0: R = rwinfo()
        except Exception as e: print('err', repr(e), flush=True)
        time.sleep(300)

"""Dynamic reward portfolio (forward paper test).
Every 30 min: newest full-universe snapshot (rw/snap.py -> data/rw_snap) -> allocation by rw/opt.py (min size per market = breadth,
ranked by expected reward per $ at CURRENT competition, per-market cap 10% of expected total), budgets $200 and $1000.
Every 5 min: live books of active markets -> reward share (PM score with tick-valid quote prices, floor(mid-D) on tick grid),
fills from real taker trades trading through our bid, 6h pause on a side after a fill. Markets dropped at re-allocation:
inventory sold at best bid (realized). Same reward/fill accounting as rw/reward_paper_combo.py otherwise."""
import sys, os, json, time, glob, math
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge'); sys.path.insert(0, '/home/user/polyedge/rw')
from wxhttp import get
import paper_trader as P
import pandas as pd
from opt import allocate
import mm as MM  # honest fills + sane-bot quoting + PM competition (fixed Dec 10)
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
ST = '/home/user/polyedge/rw/reward_dyn_state.json'; SNAP = '/home/user/polyedge/data/rw_snap'
D = 0.01; PAUSE_H = 6; BUDGETS = (200, 1000); REALLOC_MIN = 30

def load():
    if os.path.exists(ST): return json.load(open(ST))
    return {'start': time.time(), 'obs_min': 0, 'pf': {str(b): {'mk': {}, 'closed_reward': 0.0, 'closed_pnl': 0.0, 'n_closed': 0} for b in BUDGETS}, 'last_alloc': 0, 'snapfile': ''}

def realloc(st):
    fs = sorted(glob.glob(SNAP + '/*.pkl'))
    if not fs: return
    S = pd.read_pickle(fs[-1])
    if time.time() - S.ts.iloc[0] > 3 * 3600: return            # stale snapshot
    info = S.drop_duplicates('slug').set_index('slug')
    for b in BUDGETS:
        pf = st['pf'][str(b)]
        al = allocate([S], b, D=D, cap_frac=0.1, fixed_size=True)
        want = {r.slug: r for r in al.itertuples()}
        for slug in list(pf['mk']):
            if slug not in want:                                   # leave market: sell inventory at best bid
                x = pf['mk'].pop(slug)
                pnl = x['cash'] + x['inv0'] * x.get('bb0', 0) + x['inv1'] * x.get('bb1', 0)
                pf['closed_reward'] += x['reward']; pf['closed_pnl'] += pnl; pf['n_closed'] += 1
        for slug, r in want.items():
            if slug in pf['mk']: pf['mk'][slug].update(N=float(r.N), cap=float(r.cap), exp_day=float(r.exp_day)); continue
            m = info.loc[slug]
            pf['mk'][slug] = dict(cid=m.cid, toks=[m.t0, m.t1], tick=float(m.tick), N=float(r.N), cap=float(r.cap), exp_day=float(r.exp_day),
                                  last_ts=int(time.time()), reward=0.0, inv0=0.0, inv1=0.0, cash=0.0, fills=0, samples=0, share_sum=0.0, p0=0, p1=0)
    st['last_alloc'] = time.time(); st['snapfile'] = os.path.basename(fs[-1])

def rwinfo():
    R = {}; cur = ''
    for _ in range(400):
        r = J(get('https://clob.polymarket.com/rewards/markets/current?next_cursor=' + cur)) or {}
        for d in r.get('data', []): R[d['condition_id'].lower()] = d
        cur = r.get('next_cursor') or ''
        if not cur or cur == 'LTE=': break
    return R

def step(st, R, dt_min):
    t_now = time.time()
    xs = {s: x for pf in st['pf'].values() for s, x in pf['mk'].items()}
    toks = sorted({t for x in xs.values() for t in x['toks']}); BK = {}
    for i in range(0, len(toks), 100):
        for b in P.get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]]) or []: BK[b['asset_id']] = b
    TR = {}
    for cid in {x['cid'] for x in xs.values()}:
        try: TR[cid] = (J(get(f"https://data-api.polymarket.com/v2/trades?conditionId={cid}&limit=500")) or {}).get('data') or []
        except Exception: TR[cid] = []
    for pf in st['pf'].values():
        for slug, x in pf['mk'].items():
            MM.tick_market(x, x['cid'], BK.get(x['toks'][0]), BK.get(x['toks'][1]), TR.get(x['cid'], []), t_now, x['N'], D, PAUSE_H, R.get(x['cid'].lower()), dt_min)

def report(st):
    hrs = (time.time() - st['start']) / 3600; out = []
    for b, pf in st['pf'].items():
        xs = pf['mk'].values()
        r = pf['closed_reward'] + sum(x['reward'] for x in xs)
        m = pf['closed_pnl'] + sum(x['cash'] + x['inv0'] * x.get('bb0', 0) + x['inv1'] * x.get('bb1', 0) for x in xs)
        cap = sum(x['cap'] for x in xs); ex = sum(x['exp_day'] for x in xs)
        out.append(f"${b}: {len(pf['mk'])} mkts cap ${cap:.0f} exp ${ex:.1f}/d rewards ${r:.2f} inv ${m:+.2f} fills {sum(x['fills'] for x in xs)} net ${r + m:+.2f} closed {pf['n_closed']}")
    return f"{time.strftime('%m-%d %H:%M')} | dyn hrs {hrs:.1f} obs {st['obs_min'] / 60:.1f}h | " + ' | '.join(out)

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

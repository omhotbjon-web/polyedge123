"""Replay of the reward paper tests on Polymarket's own minute data: what would they really have earned?

Data per market: CLOB /prices-history at 1-minute fidelity (YES price; NO = 1-YES) and every real trade (data-api v2 /trades).
Three fill models, same markets / sizes / offsets / pause rules / inventory caps as each paper test:
  A  'paper'   replica of the old paper code: at each logged poll the quote is computed from the CURRENT mid and all trades since the
               previous poll (also those during container sleep) are checked against it. This judges past trades against a quote that
               already knows where the price went: if the price fell, the new quote is lower and the losing fill is never booked.
               Used only to check that the replay reproduces the logged paper numbers.
  B  'real'    a bot that re-quotes every minute (tick-valid bid at mid-D on both tokens) while the paper test was running
               (observed time only, like the paper's rewards). The bid standing during minute m is the one set from the mid at the
               start of m (reference = median price of the last hour; no quotes while the price is more than max(3c, spread) away from it,
               i.e. while one side of the book is pulled; never bids so high that YES + NO inventory would cost more than $1).
               Filled (up to N per side per minute) by taker trades strictly through it, and by the book crossing it
               (ask = price + half the market's typical spread <= our bid for 2 consecutive minutes).
  C  'real247' same as B, but quoting around the clock (what an always-on bot would do); reward scaled up to the same per-minute rate.
Rewards: the paper's own reward per market (competition measured from the real books), rescaled by the fraction of time the replay
had the market quoted two-sided (1) or one-sided (1/3) relative to model A. Inventory marked at the end at mid and at bid (mid - spread/2).
python3 rw/replay.py   -> rw/replay_result.json + table"""
import sys, os, re, json, glob, math, time, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge/rw')
from wxhttp import get
from opt import allocate
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
B = '/home/user/polyedge/'; CACHE = B + 'data/replay/'; os.makedirs(CACHE + 'ph', exist_ok=True); os.makedirs(CACHE + 'tr', exist_ok=True)
NOW = int(time.time())

# ---------------- data ----------------
def prices(tok, t0, t1, bs=300):
    f = f'{CACHE}ph/{tok[-20:]}_{bs}.json'
    if os.path.exists(f):
        c = json.load(open(f))
        if c['t0'] <= t0 and c['t1'] >= t1 - 900: return c['h']
    rows = []
    a = t0 - 3600
    while a < t1:
        b = min(a + 14 * 86400, t1)
        base = f'https://data-api.polymarket.com/v2/prices-history?token_id={tok}&start={a}&end={b}&bucket_seconds={bs}'
        url = base
        for _ in range(50):
            r = J(get(url)) or {}
            rows += r.get('data') or []
            cur = (r.get('pagination') or {}).get('next_cursor')
            if cur is None: break
            url = base + '&cursor=' + str(cur)
        a = b
    d = {}
    for x in rows: d[int(x['timestamp'])] = {'t': int(x['timestamp']), 'p': float(x['price'])}
    h = [d[k] for k in sorted(d)]
    json.dump({'t0': t0, 't1': t1, 'h': h}, open(f, 'w')); return h


def trades(cid, t0):
    f = f'{CACHE}tr/{cid[:20]}.json'
    old = json.load(open(f)) if os.path.exists(f) else []
    have = max((t['timestamp'] for t in old), default=0); oldest = min((t['timestamp'] for t in old), default=1e18)
    if oldest > t0: have = 0                       # cache does not reach back to t0: page all the way back
    new = []; cur = None
    for _ in range(80):
        u = f'https://data-api.polymarket.com/v2/trades?conditionId={cid}&limit=500' + (f'&cursor={cur}' if cur else '')
        r = J(get(u)) or {}; d = r.get('data') or []; new += d
        pg = r.get('pagination') or {}; cur = pg.get('next_cursor')
        if not d or not pg.get('has_more') or not cur or min(t['timestamp'] for t in d) < max(t0, have): break
    seen = set(); out = []
    for t in old + new:
        k = (t.get('transaction_hash', t.get('h')), t['outcome_index'], t['side'], t['size'], t['price'], t['timestamp'])
        if k in seen: continue
        seen.add(k); out.append({kk: t[kk] for kk in ('side', 'outcome_index', 'price', 'size', 'timestamp')} | {'h': t.get('transaction_hash', t.get('h'))})
    out.sort(key=lambda t: t['timestamp']); json.dump(out, open(f, 'w')); return out


def poll_times(log, start):
    """absolute times of the paper's polls since its (last) start, from 'HH:MM ... hrs X' log lines."""
    rx = re.compile(r'^(?:\d\d-\d\d )?(\d\d):(\d\d)\b.*?hrs ([\d.]+)')
    rows = []
    for ln in open(B + log, errors='ignore'):
        m = rx.match(ln)
        if m: rows.append((int(m.group(1)), int(m.group(2)), float(m.group(3))))
    k = 0
    for i in range(1, len(rows)):
        if rows[i][2] + 0.05 < rows[i - 1][2]: k = i          # reset -> keep only the last run
    out = []
    for hh, mm, hrs in rows[k:]:
        ap = start + hrs * 3600; d0 = dt.datetime.fromtimestamp(ap, dt.timezone.utc)
        best = min((d0.replace(hour=hh, minute=mm, second=0) + dt.timedelta(days=dd) for dd in (-1, 0, 1)), key=lambda d: abs(d.timestamp() - ap))
        out.append(best.timestamp())
    return np.array(sorted(set(out)))


# ---------------- simulation ----------------
def tickfloor(x, tk): return math.floor(round(x / tk, 6)) * tk


def sim(h, tr, polls, t0, t1, N, D, tick, spr, pause_h, cap_mult, mode, paper_round=False, snap=None):
    """returns dict(cash, inv0, inv1, fills, w (reward-weighted minutes), mid_end).
    snap = (ts, mid, spr) arrays of the 30-min book snapshots for this market. Polymarket's price history shows the midpoint only
    while the spread is <= 10c (otherwise the last trade), so when the latest snapshot has a wider spread the bot uses the
    snapshot midpoint and only trade-through fills count (no book-cross detection from the history)."""
    ht = np.array([x['t'] for x in h]); hp = np.array([x['p'] for x in h])
    midat = lambda t: float(hp[max(0, np.searchsorted(ht, t, 'right') - 1)]) if len(ht) else np.nan
    if snap is not None and len(snap[0]):
        st_, sm_, ss_ = snap
        snapat = lambda t: (float(sm_[max(0, np.searchsorted(st_, t, 'right') - 1)]), float(ss_[max(0, np.searchsorted(st_, t, 'right') - 1)]))
    else: snapat = lambda t: (np.nan, spr)
    cap = cap_mult * N; x = dict(cash=0.0, inv0=0.0, inv1=0.0, fills=0, w=0.0, p0=0.0, p1=0.0, c0=0.0, c1=0.0)
    trs = [t for t in tr if t0 < t['timestamp'] <= t1]; tts = np.array([t['timestamp'] for t in trs])

    def fill(side, px, ts, q):
        k = 'inv0' if side == 0 else 'inv1'
        q = min(q, cap - x[k])
        if q <= 0: return 0
        x[k] += q; x['cash'] -= q * px; x['fills'] += 1; x['c0' if side == 0 else 'c1'] += q * px
        if pause_h: x['p0' if side == 0 else 'p1'] = ts + pause_h * 3600
        pr = min(x['inv0'], x['inv1'])
        if pr > 0:
            x['c0'] -= pr * x['c0'] / x['inv0']; x['c1'] -= pr * x['c1'] / x['inv1']
            x['inv0'] -= pr; x['inv1'] -= pr; x['cash'] += pr
        return q

    def weight(mid, on0, on1):
        if on0 and on1: return 1.0
        if (on0 or on1) and 0.1 <= mid <= 0.9: return 1 / 3
        return 0.0

    if mode == 'paper':
        pts = polls[(polls > t0) & (polls <= t1)]; last = t0; prev = None
        for tp in pts:
            mid = midat(tp)
            if np.isnan(mid): continue
            q0, q1 = ((round(mid - D, 3), round(1 - mid - D, 3)) if paper_round else (tickfloor(mid - D, tick), tickfloor(1 - mid - D, tick)))
            on0 = tp >= x['p0']; on1 = tp >= x['p1']
            for t in trs[np.searchsorted(tts, last, 'right'):np.searchsorted(tts, tp, 'right')]:
                j, p, s = t['outcome_index'], t['price'], t['size']
                if t['side'] == 'SELL':
                    if on0 and j == 0 and p < q0 and x['inv0'] < cap: fill(0, q0, t['timestamp'], min(N, s))
                    if on1 and j == 1 and p < q1 and x['inv1'] < cap: fill(1, q1, t['timestamp'], min(N, s))
                else:
                    if on1 and j == 0 and (1 - p) < q1 and x['inv1'] < cap: fill(1, q1, t['timestamp'], min(N, s))
                    if on0 and j == 1 and (1 - p) < q0 and x['inv0'] < cap: fill(0, q0, t['timestamp'], min(N, s))
            last = tp
            on0 = tp >= x['p0']; on1 = tp >= x['p1']
            gap = (tp - prev) / 60 if prev else 5; prev = tp
            x['w'] += min(10, gap) * weight(mid, on0, on1)
    else:
        if mode == 'real':      # observed minutes: (poll - min(gap,10min), poll]
            iv = []; prev = None
            for tp in polls:
                g = min(600, tp - prev) if prev else 300; prev = tp
                if tp > t0 and tp - g < t1: iv.append((max(t0, tp - g), min(t1, tp)))
            grid = np.unique(np.concatenate([np.arange(a, b, 60) for a, b in iv])) if iv else np.array([])
        else: grid = np.arange(t0, t1, 60)
        for tm in grid:
            smid, sspr = snapat(tm); wide = sspr > 0.10 and not np.isnan(smid)
            if wide: mid = smid
            else:
                mid = float(np.median([midat(tm - 60 * k) for k in range(60)]))    # robust reference: median of the last hour
                if np.isnan(mid): continue
                if abs(midat(tm) - mid) > max(0.03, sspr): continue                # book unstable (one side pulled): stand aside
            on0 = tm >= x['p0'] and x['inv0'] < cap; on1 = tm >= x['p1'] and x['inv1'] < cap
            x['w'] += weight(mid, on0, on1)
            q0 = tickfloor(mid - D, tick); q1 = tickfloor(1 - mid - D, tick); f0 = f1 = 0.0
            # inventory-aware: never bid so high that YES + NO would cost more than $1 (no locked-in merge loss)
            if x['inv0'] > 1e-9: q1 = min(q1, tickfloor(1 - x['c0'] / x['inv0'] - tick, tick))
            if x['inv1'] > 1e-9: q0 = min(q0, tickfloor(1 - x['c1'] / x['inv1'] - tick, tick))
            for t in trs[np.searchsorted(tts, tm, 'right'):np.searchsorted(tts, tm + 60, 'right')]:
                j, p, s = t['outcome_index'], t['price'], t['size']
                hit0 = (t['side'] == 'SELL' and j == 0 and p < q0) or (t['side'] == 'BUY' and j == 1 and (1 - p) < q0)
                hit1 = (t['side'] == 'SELL' and j == 1 and p < q1) or (t['side'] == 'BUY' and j == 0 and (1 - p) < q1)
                if on0 and hit0 and f0 < N: f0 += fill(0, q0, t['timestamp'], min(N - f0, s)); on0 = on0 and not pause_h
                if on1 and hit1 and f1 < N: f1 += fill(1, q1, t['timestamp'], min(N - f1, s)); on1 = on1 and not pause_h
            if wide: continue
            m2 = max(midat(tm + 60), midat(tm + 120)); m2b = min(midat(tm + 60), midat(tm + 120))   # cross must persist 2 minutes
            if on0 and f0 < N and m2 + sspr / 2 <= q0 + 1e-9: fill(0, q0, tm + 60, N - f0)
            if on1 and f1 < N and (1 - m2b) + sspr / 2 <= q1 + 1e-9: fill(1, q1, tm + 60, N - f1)
    sm, ss = snapat(t1)
    x['mid_end'] = sm if (ss > 0.10 and not np.isnan(sm)) else midat(t1)
    return x


def value(x, spr, at='mid'):
    m = x['mid_end']; a = m - spr / 2 if at == 'bid' else m; b = (1 - m) - spr / 2 if at == 'bid' else 1 - m
    return x['cash'] + x['inv0'] * a + x['inv1'] * b


# ---------------- tests ----------------
snapfs = sorted(glob.glob(B + 'data/rw_snap/*.pkl')); SN = [pd.read_pickle(f) for f in snapfs]
ALLS = pd.concat(SN); SPR = ALLS.groupby('cid').spr.median().to_dict(); TICK = ALLS.groupby('cid').tick.last().to_dict()
SNAPS = {c: (g.ts.values.astype(float), g.mid.values.astype(float), g.spr.values.astype(float)) for c, g in ALLS.drop_duplicates(['cid', 'ts']).sort_values('ts').groupby('cid')}


def fixed_test(name, stf, log, pause_h, subset=None, ns=False):
    st = json.load(open(B + stf)); polls = poll_times(log, st['start']); t0 = int(st['start']); t1 = int(polls[-1])
    rows = []
    for cid, x in st['mk'].items():
        if subset and not x.get(subset): continue
        N = x.get('N', 100); D = x.get('D', 0.02); tick = float(TICK.get(cid, 0.01) or 0.01); spr = float(SPR.get(cid, 0.02))
        h = prices(x['toks'][0], t0, t1); tr = trades(cid, t0)
        r = {}
        for mode in ('paper', 'real', 'real247'):
            r[mode] = sim(h, tr, polls, t0, t1, N, D, tick, spr, pause_h, 3, mode, paper_round=True, snap=SNAPS.get(cid))
        rows.append(dict(market=x.get('q') or x.get('slug'), paper_rew=x['reward'], paper_inv=x['cash'] + x['inv0'] * x.get('bb0', 0) + x['inv1'] * x.get('bb1', 0),
                         paper_fills=x['fills'], spr=spr, **{f"{'A' if m == 'paper' else m}_{k}": v for m in r for k, v in (('inv_mid', value(r[m], spr)), ('inv_bid', value(r[m], spr, 'bid')), ('fills', r[m]['fills']), ('w', r[m]['w']))}))
    return summarize(name, pd.DataFrame(rows), polls, t0, t1)


def summarize(name, df, polls, t0, t1):
    wA = df.A_w.replace(0, np.nan)
    df['rew_real'] = (df.paper_rew * df.real_w / wA).fillna(0); df['rew_247'] = (df.paper_rew * df.real247_w / wA).fillna(0)
    g = np.diff(polls[(polls > t0) & (polls <= t1)]); obs_d = (np.minimum(g, 600).sum() + 300) / 86400; wall_d = (t1 - t0) / 86400
    out = dict(test=name, wall_days=round(wall_d, 2), obs_days=round(obs_d, 2), markets=len(df),
               paper_reward=round(df.paper_rew.sum(), 2), paper_inv=round(df.paper_inv.sum(), 2), paper_net=round(df.paper_rew.sum() + df.paper_inv.sum(), 2), paper_fills=int(df.paper_fills.sum()),
               replicaA_inv_bid=round(df.A_inv_bid.sum(), 2), replicaA_fills=int(df.A_fills.sum()),
               real_reward=round(df.rew_real.sum(), 2), real_inv_bid=round(df.real_inv_bid.sum(), 2), real_inv_mid=round(df.real_inv_mid.sum(), 2), real_fills=int(df.real_fills.sum()),
               real_net_bid=round(df.rew_real.sum() + df.real_inv_bid.sum(), 2), real_net_mid=round(df.rew_real.sum() + df.real_inv_mid.sum(), 2),
               b247_reward_day=round(df.rew_247.sum() / wall_d, 2), b247_inv_mid_day=round(df.real247_inv_mid.sum() / wall_d, 2), b247_fills=int(df.real247_fills.sum()),
               b247_net_mid_day=round((df.rew_247.sum() + df.real247_inv_mid.sum()) / wall_d, 2))
    df = df.assign(real_net=df.rew_real + df.real_inv_mid).sort_values('real_net')
    out['worst'] = df.head(5)[['market', 'paper_rew', 'paper_inv', 'rew_real', 'real_inv_mid', 'real_fills']].round(2).to_dict('records')
    out['best'] = df.tail(5)[['market', 'paper_rew', 'paper_inv', 'rew_real', 'real_inv_mid', 'real_fills']].round(2).to_dict('records')
    return out


def dyn_test(b):
    """dyn: allocation reconstructed from the snapshots exactly as rw/reward_paper_dyn.py does (newest snapshot every 30 min)."""
    st = json.load(open(B + 'rw/reward_dyn_state.json')); pf = st['pf'][b]; polls = poll_times('rw/reward_paper_dyn.log', st['start'])
    t0 = int(st['start']); t1 = int(polls[-1])
    sn = [S for S in SN if t0 - 1800 <= S.ts.iloc[0] <= t1]
    hold = {}   # cid -> list of (a, b, N, tok, tick)
    for i, S in enumerate(sn):
        a = max(t0, int(S.ts.iloc[0])); e = int(sn[i + 1].ts.iloc[0]) if i + 1 < len(sn) else t1
        al = allocate([S], float(b), D=0.01, cap_frac=0.1, fixed_size=True, now=pd.Timestamp(a, unit='s', tz='UTC'))
        info = S.drop_duplicates('slug').set_index('slug')
        for r in al.itertuples():
            m = info.loc[r.slug]; L = hold.setdefault(m.cid, [])
            if L and L[-1][1] == a and L[-1][2] == r.N: L[-1] = (L[-1][0], e, r.N, m.t0, float(m.tick or 0.01), r.exp_day)
            else: L.append((a, e, r.N, m.t0, float(m.tick or 0.01), r.exp_day))
    rows = []
    for cid, L in hold.items():
        tr = trades(cid, t0); spr = float(SPR.get(cid, 0.02))
        h = prices(L[0][3], min(a for a, *_ in L), max(e for _, e, *_ in L))
        acc = {m: dict(inv_mid=0.0, inv_bid=0.0, fills=0, w=0.0) for m in ('paper', 'real', 'real247')}; ex = 0.0
        for a, e, N, tok, tick, exp_day in L:
            for mode in acc:
                x = sim(h, tr, polls, a, e, N, 0.01, tick, spr, 6, 3, mode, snap=SNAPS.get(cid))
                acc[mode]['inv_mid'] += value(x, spr, 'bid' if e < t1 else 'mid')       # leaving = sold at bid
                acc[mode]['inv_bid'] += value(x, spr, 'bid'); acc[mode]['fills'] += x['fills']; acc[mode]['w'] += x['w'] * exp_day
            ex += exp_day
        rows.append(dict(market=cid, **{f"{'A' if m == 'paper' else m}_{k}": v for m in acc for k, v in acc[m].items()}))
    df = pd.DataFrame(rows)
    paper_rew = float(re.findall(r'\$' + b + r': .*?rewards \$([\d.]+) inv \$([+-]?[\d.]+) fills (\d+)', open(B + 'rw/reward_paper_dyn.log').read())[-1][0])
    paper_inv = float(re.findall(r'\$' + b + r': .*?rewards \$([\d.]+) inv \$([+-]?[\d.]+) fills (\d+)', open(B + 'rw/reward_paper_dyn.log').read())[-1][1])
    k = df.A_w.sum(); df['paper_rew'] = paper_rew * df.A_w / k if k else 0
    df['paper_inv'] = 0.0; df['paper_fills'] = 0
    df['market'] = df.market.map(ALLS.drop_duplicates('cid').set_index('cid').q)
    out = summarize(f'dyn ${b}', df, polls, t0, t1); out['paper_inv'] = paper_inv; out['paper_net'] = round(paper_rew + paper_inv, 2)
    return out


if __name__ == '__main__':
    R = []
    for args in [('combo $1000', 'rw/reward_combo_state.json', 'rw/reward_paper_combo.log', 0, None),
                 ('combo $200', 'rw/reward_combo_state.json', 'rw/reward_paper_combo.log', 0, 'in200'),
                 ('pause $1000', 'rw/reward_combo_pause_state.json', 'rw/reward_paper_combo_pause.log', 6, None),
                 ('pause $200', 'rw/reward_combo_pause_state.json', 'rw/reward_paper_combo_pause.log', 6, 'in200'),
                 ('young $1000', 'rw/reward_young_state.json', 'rw/reward_paper_young.log', 0, None),
                 ('young $200', 'rw/reward_young_state.json', 'rw/reward_paper_young.log', 0, 'in200'),
                 ('ns $4000', 'rw/reward_paper_ns_state.json', 'rw/reward_paper_ns.log', 0, None)]:
        r = fixed_test(*args, ns=args[0].startswith('ns')); R.append(r); print({k: v for k, v in r.items() if k not in ('worst', 'best')}, flush=True)
    for b in ('200', '1000'):
        r = dyn_test(b); R.append(r); print({k: v for k, v in r.items() if k not in ('worst', 'best')}, flush=True)
    json.dump(dict(at=NOW, tests=R), open(B + 'rw/replay_result.json', 'w'), indent=1, default=float)

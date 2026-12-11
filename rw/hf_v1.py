"""High-fidelity reward paper simulator (Dec 10): as close to a real live bot as public REST data allows.

Every ~15 s (while the container is awake; asleep = bot offline, orders cancelled, no rewards):
  * full order books of all quoted tokens (POST /books) and all new trades in those markets (data-api v2 /trades, many
    conditionIds per request).
  * QUEUE POSITION per resting bid: when we post at price q, the shares already resting at q are ahead of us (0 if q improves
    the best bid). Trades exactly at q consume the queue ahead first and then fill us; size that leaves the level without
    trades (cancellations) is taken pro-rata from the queue ahead; trades strictly through q fill us; a resting ask at or below
    q means every bid at q is gone, us included (full fill). Re-posting at a new price loses queue position; an unchanged
    target keeps the order (and its place).
  * Quotes: sane-bot rules of rw/mm.py (median mid of the last ~hour, stand aside while the book is unstable, post-only,
    no YES+NO cost above $1), computed from Polymarket's size-cutoff-adjusted midpoint (levels smaller than the reward min size
    are ignored when finding the mid, as the reward program does).
  * Reward per interval: rate x share x dt, share = our score / (Polymarket's own competition figure + our score), our score
    from the distance to the adjusted midpoint; one-sided /3 inside 0.10-0.90, nothing outside unless two-sided.
  * Fills paid at our price (maker, no fee); YES+NO merged to $1; inventory cap 3N per side; optional pause after a fill.
  * Marks at mid and at best bid; resolved markets at the resolution price.
Not modelled (cannot be from public data): other bots reacting to our orders, our real queue among same-price orders posted
in the same second, API latency below the 15 s poll (a real bot re-quotes in ~1 s: this sim is a bit pessimistic on fast moves).
Portfolios: a twin of every reward paper test (ns, combo, pause, young, dyn200, dyn1000, v3all, v3sel, v3sel2) with the same
markets, sizes, offsets and pause rule; dyn / v3 re-allocations are mirrored (dropped markets sold at the bid)."""
import sys, os, json, time, math
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge'); sys.path.insert(0, '/home/user/polyedge/rw')
from wxhttp import get
import paper_trader as P
import mm as MM
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
B = '/home/user/polyedge/rw/'; ST = B + 'hf_state.json'; POLL = 15; MAXDT = 60
# twin portfolios: (source state file, path to its market dict, pause hours, default D). The twin mirrors the source test's
# markets, sizes and offsets; when the source drops a market (dyn / v3 re-allocation) the twin sells its inventory at the bid.
PF = {'ns': ('reward_paper_ns_state.json', None, 0, 0.02), 'combo': ('reward_combo_state.json', None, 0, 0.02),
      'pause': ('reward_combo_state.json', None, 6, 0.02), 'young': ('reward_young_state.json', None, 0, 0.02),
      'dyn200': ('reward_dyn_state.json', '200', 6, 0.01), 'dyn1000': ('reward_dyn_state.json', '1000', 6, 0.01),
      'v3all': ('reward_v3_state.json', 'all', 6, 0.01), 'v3sel': ('reward_v3_state.json', 'sel', 6, 0.01),
      'v3sel2': ('reward_v3_state.json', 'sel2', 6, 0.02)}


def new_mk(x, cid, D):
    return dict(q=x.get('q') or x.get('slug'), toks=x['toks'], N=x.get('N', 100), D=x.get('D', D), in200=x.get('in200'),
                cap=x.get('cap', x.get('N', 100) * (1 - 2 * x.get('D', D))), reward=0.0, inv0=0.0, inv1=0.0, cash=0.0, c0=0.0, c1=0.0,
                fills=0, qfills=0, xfills=0, p0=0, p1=0, s0=None, s1=None, mh=[], last_ts=int(time.time()))


def source(k):
    f, sub, pause, D = PF[k]
    try: st = json.load(open(B + f))
    except Exception: return None
    if sub is None: return {cid: x for cid, x in st['mk'].items()}
    mk = st['pf'][sub]['mk']
    return {x['cid']: dict(x, q=x.get('q') or slug, slug=slug) for slug, x in mk.items()}


def sync(st):
    """mirror the source tests' market sets (every few minutes)."""
    for k, (f, sub, pause, D) in PF.items():
        src = source(k)
        if src is None: continue
        pf = st['pf'].setdefault(k, {'pause': pause, 'mk': {}, 'closed_reward': 0.0, 'closed_pnl': 0.0, 'n_closed': 0})
        pf.setdefault('closed_reward', 0.0); pf.setdefault('closed_pnl', 0.0); pf.setdefault('n_closed', 0)
        for cid in list(pf['mk']):
            if cid not in src:
                x = pf['mk'].pop(cid)
                pf['closed_pnl'] += x['cash'] + x['inv0'] * x.get('bb0', 0) + x['inv1'] * x.get('bb1', 0)
                pf['closed_reward'] += x['reward']; pf['n_closed'] += 1
        for cid, x in src.items():
            if cid not in pf['mk']: pf['mk'][cid] = new_mk(x, cid, D)
            else: pf['mk'][cid]['N'] = x.get('N', pf['mk'][cid]['N']); pf['mk'][cid]['cap'] = x.get('cap', pf['mk'][cid]['cap'])


def load():
    st = json.load(open(ST)) if os.path.exists(ST) else {'start': time.time(), 'obs_s': 0.0, 'pf': {}}
    st.setdefault('pf_start', {})
    for k in PF:
        if k not in st['pf']: st['pf_start'][k] = time.time()
        else: st['pf_start'].setdefault(k, st['start'])
    sync(st); return st


def lv(b, side): return sorted(((float(a['price']), float(a['size'])) for a in (b or {}).get(side, [])), reverse=(side == 'bids'))


def adj_mid(bids, asks, mn):
    """Polymarket reward midpoint: ignore price levels until the cumulative size reaches the min size."""
    def first(L):
        c = 0
        for p, s in L:
            c += s
            if c >= mn: return p
        return L[-1][0] if L else None
    bb, ba = first(bids), first(asks)
    return (bb + ba) / 2 if bb is not None and ba is not None else None


def rwinfo():
    R = {}; cur = ''
    for _ in range(400):
        r = J(get('https://clob.polymarket.com/rewards/markets/current?next_cursor=' + cur)) or {}
        for d in r.get('data', []): R[d['condition_id'].lower()] = d
        cur = r.get('next_cursor') or ''
        if not cur or cur == 'LTE=': break
    return R


def fetch(st):
    toks = sorted({t for pf in st['pf'].values() for x in pf['mk'].values() for t in x['toks']}); BK = {}
    for i in range(0, len(toks), 100):
        for b in P.get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]]) or []: BK[b['asset_id']] = b
    cids = sorted({c for pf in st['pf'].values() for c in pf['mk']}); TR = {c: [] for c in cids}
    for i in range(0, len(cids), 15):
        try: d = (J(get('https://data-api.polymarket.com/v2/trades?limit=500&conditionId=' + ','.join(cids[i:i + 15]))) or {}).get('data') or []
        except Exception: d = []
        for t in d:
            if t['condition_id'] in TR: TR[t['condition_id']].append(t)
    return BK, TR


def side_step(x, k, book_bids, book_asks, trades, t_now, N, cap, pause_h):
    """process one side k (0 = YES bid, 1 = NO bid) against the order standing since the last poll."""
    s = x['s%d' % k]
    if not s: return
    q = s['px']; left = N - s.get('filled', 0)

    def fill(qty, kind, ts):
        nonlocal left
        inv = 'inv%d' % k; qty = min(qty, left, cap - x[inv])
        if qty <= 1e-9: return
        x[inv] += qty; x['cash'] -= qty * q; x['c%d' % k] += qty * q; x['fills'] += 1; x[kind] += 1 if kind != 'fills' else 0
        left -= qty; s['filled'] = s.get('filled', 0) + qty
        if pause_h: x['p%d' % k] = ts + pause_h * 3600

    traded_at_q = 0.0
    for t in trades:                       # trades hitting bids of this token: SELL token k, or BUY of the other token (mirrored)
        hit = (t['side'] == 'SELL' and t['outcome_index'] == k) or (t['side'] == 'BUY' and t['outcome_index'] != k)
        if not hit or left <= 1e-9: continue
        px = t['price'] if t['side'] == 'SELL' else 1 - t['price']
        if px < q - 1e-9: fill(t['size'], 'fills', t['timestamp'])                  # through our price: we are filled
        elif abs(px - q) < 1e-9:                                                      # at our price: queue ahead first
            traded_at_q += t['size']; use = min(s['ahead'], t['size']); s['ahead'] -= use
            if t['size'] - use > 1e-9: fill(t['size'] - use, 'qfills', t['timestamp'])
    # cancellations at our level since last poll come pro-rata out of the queue ahead
    now_lvl = sum(z for p, z in book_bids if abs(p - q) < 1e-9)
    gone = max(0.0, s.get('lvl', now_lvl) - traded_at_q - now_lvl)
    if gone > 0 and s.get('lvl', 0) > 0: s['ahead'] = max(0.0, s['ahead'] - gone * s['ahead'] / s['lvl'])
    s['lvl'] = now_lvl
    if book_asks and book_asks[0][0] <= q + 1e-9 and left > 1e-9: fill(left, 'xfills', t_now)   # resting ask at/below us
    if left <= 1e-9 or (pause_h and s.get('filled', 0) > 0): x['s%d' % k] = None


def step(st, R, dt):
    t_now = time.time(); BK, TR = fetch(st)
    for k_pf, pf in st['pf'].items():
        pause_h = pf['pause']
        for cid, x in pf['mk'].items():
            if x.get('resolved'): continue
            N = x['N']; D = x['D']; cap = 3 * N
            b0, b1 = BK.get(x['toks'][0]), BK.get(x['toks'][1])
            bids0, asks0, bids1, asks1 = lv(b0, 'bids'), lv(b0, 'asks'), lv(b1, 'bids'), lv(b1, 'asks')
            tr = sorted((t for t in TR.get(cid, []) if t['timestamp'] > x['last_ts']), key=lambda t: t['timestamp'])
            if tr: x['last_ts'] = max(t['timestamp'] for t in tr)
            side_step(x, 0, bids0, asks0, tr, t_now, N, cap, pause_h)
            side_step(x, 1, bids1, asks1, tr, t_now, N, cap, pause_h)
            pr = min(x['inv0'], x['inv1'])
            if pr > 1e-9:
                x['c0'] *= 1 - pr / x['inv0']; x['c1'] *= 1 - pr / x['inv1']; x['inv0'] -= pr; x['inv1'] -= pr; x['cash'] += pr
            if not bids0 or not asks0:
                x['s0'] = x['s1'] = None; x['nobook'] = x.get('nobook', 0) + 1
                if x['nobook'] >= 20: MM.check_resolved(x, cid); x['nobook'] = 0
                continue
            rw = R.get(cid.lower()); mn = rw['rewards_min_size'] if rw else 0; v = rw['rewards_max_spread'] / 100 if rw else 0
            tk = float((b0 or {}).get('tick_size') or 0.01)
            bb, ba = bids0[0][0], asks0[0][0]; spr = ba - bb; mid = (bb + ba) / 2
            am = adj_mid(bids0, asks0, mn) if rw else None; am = am if am is not None else mid
            x['mid'] = mid; x['bb0'] = bb; x['bb1'] = bids1[0][0] if bids1 else 0
            # reward for the interval just observed, earned by the orders that were standing during it
            if rw and N >= mn:
                rate = rw['total_daily_rate']
                m = []
                for k, ref_mid in ((0, am), (1, 1 - am)):
                    s = x['s%d' % k]; d = ref_mid - s['px'] if s else None
                    m.append(N * ((v - d) / v) ** 2 if s and 0 <= d < v else 0.0)
                if m[0] > 0 and m[1] > 0: me = min(m)
                elif 0.1 <= am <= 0.9: me = max(m) / 3
                else: me = 0.0
                mc = MM.pm_comp(cid)
                if mc is None:
                    sc = lambda L, r: sum(z * ((v - abs(p_ - r)) / v) ** 2 for p_, z in L if abs(p_ - r) < v)
                    Q = min(sc(bids0, am), sc(bids1, 1 - am))
                else: Q = mc * rate
                x['reward'] += rate * (me / (Q + me) if me > 0 else 0.0) * dt / 86400
            if t_now - x.get('mh_t', 0) >= 300: x['mh'] = (x['mh'] + [am])[-12:]; x['mh_t'] = t_now     # one sample per 5 min, ~1h
            mh = sorted(x['mh'] or [am]); ref = mh[len(mh) // 2] if spr <= 0.10 else am
            on0 = t_now >= x['p0'] and x['inv0'] < cap; on1 = t_now >= x['p1'] and x['inv1'] < cap
            if spr <= 0.10 and abs(am - ref) > max(0.03, spr): on0 = on1 = False
            q0 = min(MM.tf(ref - D, tk), round(ba - tk, 6)); q1 = MM.tf(1 - ref - D, tk)
            if asks1: q1 = min(q1, round(asks1[0][0] - tk, 6))
            if x['inv0'] > 1e-9: q1 = min(q1, MM.tf(1 - x['c0'] / x['inv0'] - tk, tk))
            if x['inv1'] > 1e-9: q0 = min(q0, MM.tf(1 - x['c1'] / x['inv1'] - tk, tk))
            for k, on, qq, bids in ((0, on0, q0, bids0), (1, on1, q1, bids1)):
                s = x['s%d' % k]
                if not on or qq <= 0: x['s%d' % k] = None; continue
                if s and abs(s['px'] - qq) < 1e-9: continue                         # same price: keep order and queue place
                lvl = sum(z for p, z in bids if abs(p - qq) < 1e-9)
                x['s%d' % k] = dict(px=qq, ahead=lvl, lvl=lvl, t=t_now, filled=0.0)


def report(st):
    hrs = (time.time() - st['start']) / 3600; out = []
    for k, pf in st['pf'].items():
        for lab, f in (('', lambda x: True), (' $200', lambda x: x.get('in200'))):
            xs = [x for x in pf['mk'].values() if f(x)]
            if not xs: continue
            cl = (pf.get('closed_reward', 0), pf.get('closed_pnl', 0)) if not lab else (0, 0)
            r = cl[0] + sum(x['reward'] for x in xs)
            mb = cl[1] + sum(x['cash'] + x['inv0'] * x.get('bb0', 0) + x['inv1'] * x.get('bb1', 0) for x in xs)
            mm = cl[1] + sum(x['cash'] + x['inv0'] * x.get('mid', 0) + x['inv1'] * (1 - x.get('mid', 0)) for x in xs)
            h = (time.time() - st['pf_start'].get(k, st['start'])) / 3600
            out.append(f"{k}{lab}: {len(xs)} mkts cap ${sum(x['cap'] for x in xs):.0f} rewards ${r:.2f} inv ${mb:+.2f} fills {sum(x['fills'] for x in xs)} net ${r + mb:+.2f}"
                       f" (mid-mark net ${r + mm:+.2f}, queue fills {sum(x['qfills'] for x in xs)}, cross {sum(x['xfills'] for x in xs)}, since {h:.1f}h)")
    return f"{time.strftime('%m-%d %H:%M')} | hf hrs {hrs:.1f} obs {st['obs_s'] / 3600:.1f}h | " + ' | '.join(out)


if __name__ == '__main__':
    st = load(); R = rwinfo(); n = 0; last_print = 0
    while True:
        t = time.time()
        try:
            dt = min(MAXDT, t - st.get('last_tick', t - POLL))
            if t - st.get('last_tick', 0) > 120:                           # woke up after sleep: orders were offline, start fresh
                for pf in st['pf'].values():
                    for x in pf['mk'].values(): x['s0'] = x['s1'] = None; x['last_ts'] = int(t)
                dt = 0
            step(st, R, dt); st['obs_s'] += dt; st['last_tick'] = t; n += 1
            if t - last_print >= 300: json.dump(st, open(ST, 'w')); print(report(st), flush=True); last_print = t
            if n % 240 == 0: R = rwinfo()
            if n % 20 == 0: sync(st)
        except Exception as e: print('err', repr(e), flush=True)
        time.sleep(max(1, POLL - (time.time() - t)))

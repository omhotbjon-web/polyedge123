"""Shared, honest per-poll market-making simulation for the reward paper tests (fixed Dec 10).

Replaces the old per-poll logic, which computed the quote from the CURRENT mid and then checked all trades since the previous
poll against it (look-ahead: losing fills were never booked), kept stale marks on resolved markets, and used only our own
book-based competition estimate.

Per poll and market:
 1. Fills against the bids we actually posted at the previous poll (x['q0'], x['q1']; None = not quoting):
    taker trades strictly through the bid since the last poll, and book cross (best ask of that token <= our bid now).
    At most N shares per side per poll (our resting size), inventory cap 3N per side, optional pause after a fill.
 2. YES+NO merged to $1 with cost basis kept.
 3. New quote by sane-bot rules (same as rw/replay.py): reference = median mid of the last hour of polls (current mid when the
    spread is > 10c), no quotes while the book is unstable, tick-valid, post-only (below the ask), never bid so that YES+NO
    inventory would cost more than $1.
 4. Reward share with Polymarket's own competition figure (market_competitiveness x daily rate = competitors' Q_min score,
    checked against our book estimate: rank corr 0.94) when available, else our book estimate min(Q0, Q1).
 5. Markets whose book disappears are checked on gamma; resolved markets are marked at the resolution price.
"""
import math, time, json
from wxhttp import get

J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
_MC = {}


def pm_comp(cid):
    """Polymarket's market_competitiveness for this market, refreshed hourly (None if unavailable)."""
    c = _MC.get(cid)
    if c and time.time() - c[0] < 3600: return c[1]
    try: mc = (J(get(f'https://clob.polymarket.com/rewards/markets/{cid}')) or {}).get('data', [{}])[0].get('market_competitiveness')
    except Exception: mc = c[1] if c else None
    _MC[cid] = (time.time(), mc); return mc


def tf(x, tk): return math.floor(round(x / tk, 6)) * tk


def lv(b, side): return [(float(a['price']), float(a['size'])) for a in (b or {}).get(side, [])]


def check_resolved(x, cid):
    try:
        m = (J(get(f'https://gamma-api.polymarket.com/markets?condition_ids={cid}')) or [None])[0]
        if m and (m.get('closed') or m.get('umaResolutionStatus') == 'resolved'):
            p = float(J(m.get('outcomePrices'))[0]); x['resolved'] = True; x['mid'] = p; x['bb0'] = p; x['bb1'] = 1 - p
    except Exception: pass


def tick_market(x, cid, b0, b1, trades, t_now, N, D, pause_h, rw, dt_min):
    """one poll of one market; mutates x; returns reward added."""
    for k, v in (('q0', None), ('q1', None), ('c0', 0.0), ('c1', 0.0), ('p0', 0), ('p1', 0), ('xfills', 0), ('mh', [])): x.setdefault(k, v)
    if x.get('resolved'): x['q0'] = x['q1'] = None; return 0.0
    bids0, asks0, bids1, asks1 = lv(b0, 'bids'), lv(b0, 'asks'), lv(b1, 'bids'), lv(b1, 'asks')
    tk = float((b0 or {}).get('tick_size') or x.get('tick') or 0.01); x['tick'] = tk
    cap = 3 * N

    def fill(side, px, ts, q, cross=False):
        k = 'inv0' if side == 0 else 'inv1'
        q = min(q, cap - x[k])
        if q <= 1e-9: return 0.0
        x[k] += q; x['cash'] -= q * px; x['c' + k[-1]] += q * px; x['fills'] += 1; x['xfills'] += cross
        if pause_h: x['p' + k[-1]] = ts + pause_h * 3600
        return q

    # 1) fills against the standing quotes
    f0 = f1 = 0.0
    for t in sorted(trades, key=lambda t: t['timestamp']):
        if t['timestamp'] <= x['last_ts']: continue
        j, p, s = t['outcome_index'], t['price'], t['size']
        hit0 = (t['side'] == 'SELL' and j == 0) or (t['side'] == 'BUY' and j == 1)
        px = p if t['side'] == 'SELL' else 1 - p
        if hit0 and x['q0'] is not None and px < x['q0'] and f0 < N:
            f0 += fill(0, x['q0'], t['timestamp'], min(N - f0, s))
            if pause_h: x['q0'] = None
        if not hit0 and x['q1'] is not None and px < x['q1'] and f1 < N:
            f1 += fill(1, x['q1'], t['timestamp'], min(N - f1, s))
            if pause_h: x['q1'] = None
    if trades: x['last_ts'] = max(x['last_ts'], max(t['timestamp'] for t in trades))
    if asks0 and x['q0'] is not None and min(asks0)[0] <= x['q0'] + 1e-9 and f0 < N: fill(0, x['q0'], t_now, N - f0, True)
    if asks1 and x['q1'] is not None and min(asks1)[0] <= x['q1'] + 1e-9 and f1 < N: fill(1, x['q1'], t_now, N - f1, True)
    # 2) merge
    pr = min(x['inv0'], x['inv1'])
    if pr > 1e-9:
        x['c0'] *= 1 - pr / x['inv0']; x['c1'] *= 1 - pr / x['inv1']; x['inv0'] -= pr; x['inv1'] -= pr; x['cash'] += pr
    if not bids0 or not asks0:                      # no book: cancel quotes, check for resolution
        x['q0'] = x['q1'] = None; x['nobook'] = x.get('nobook', 0) + 1
        if x['nobook'] >= 3: check_resolved(x, cid)
        return 0.0
    x['nobook'] = 0
    # 3) new quote
    bb, ba = max(bids0)[0], min(asks0)[0]; mid = (bb + ba) / 2; spr = ba - bb
    x['mid'] = mid; x['bb0'] = bb; x['bb1'] = max(bids1)[0] if bids1 else 0
    x['mh'] = (x['mh'] + [mid])[-12:]; mh = sorted(x['mh']); ref = mh[len(mh) // 2] if spr <= 0.10 else mid
    on0 = t_now >= x['p0'] and x['inv0'] < cap; on1 = t_now >= x['p1'] and x['inv1'] < cap
    if spr <= 0.10 and abs(mid - ref) > max(0.03, spr): on0 = on1 = False
    q0 = min(tf(ref - D, tk), round(ba - tk, 6)); q1 = tf(1 - ref - D, tk)
    if asks1: q1 = min(q1, round(min(asks1)[0] - tk, 6))
    if x['inv0'] > 1e-9: q1 = min(q1, tf(1 - x['c0'] / x['inv0'] - tk, tk))
    if x['inv1'] > 1e-9: q0 = min(q0, tf(1 - x['c1'] / x['inv1'] - tk, tk))
    x['q0'] = q0 if on0 and q0 > 0 else None; x['q1'] = q1 if on1 and q1 > 0 else None
    # 4) reward
    if not rw: return 0.0
    v = rw['rewards_max_spread'] / 100; mn = rw['rewards_min_size']; rate = rw['total_daily_rate']
    if N < mn: return 0.0
    m0 = N * ((v - (mid - x['q0'])) / v) ** 2 if x['q0'] is not None and 0 <= mid - x['q0'] < v else 0.0
    m1 = N * ((v - ((1 - mid) - x['q1'])) / v) ** 2 if x['q1'] is not None and 0 <= (1 - mid) - x['q1'] < v else 0.0
    mc = pm_comp(cid)
    if mc is not None: Q = mc * rate; x['qsrc'] = 'pm'
    else:
        sc = lambda L, r: sum(z * ((v - abs(p_ - r)) / v) ** 2 for p_, z in L if abs(p_ - r) < v)
        Q = min(sc(bids0, mid), sc(bids1, 1 - mid)); x['qsrc'] = 'book'
    if m0 > 0 and m1 > 0: me = min(m0, m1)
    elif 0.1 <= mid <= 0.9: me = max(m0, m1) / 3
    else: me = 0.0
    share = me / (Q + me) if me > 0 else 0.0
    r = rate * share * dt_min / 1440
    x['reward'] += r; x['samples'] = x.get('samples', 0) + 1; x['share_sum'] = x.get('share_sum', 0) + share
    return r

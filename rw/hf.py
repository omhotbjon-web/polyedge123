"""High-fidelity reward paper simulator (v2, Dec 10 evening): the ONLY engine behind the reward results on the dashboard.

Every ~15 s while the container is awake (asleep = bot offline: orders cancelled, no rewards, no fills):
  * full order books of every quoted token (POST /books, not cached) and every new taker trade in those markets
    (data-api v2 /trades, 15 conditionIds per request). The data-api answer is cached by its CDN for up to 5 minutes per URL,
    so every request carries the current time in its query: answers are then ~3-5 s old instead of up to 300 s.
  * Trades are matched to the order that was actually resting at the trade's timestamp (each side keeps an order history),
    so a trade that shows up a few seconds late still hits the right order. Trades are de-duplicated by transaction.
    The side of a trade comes from its token id (outcome_index is sometimes 999).
  * QUEUE POSITION per resting bid: when we post at price q, the shares already resting at q are ahead of us (0 if q improves
    the best bid). Trades exactly at q consume the queue ahead first and then fill us; size that leaves the level without
    trades (cancellations) is taken pro-rata from the queue ahead; a single-level trade below q went through us (full fill up
    to its size). One taker order that swept several levels is reported as ONE row at its volume-weighted price, so for such
    rows we walk the book we saw just before the trade: levels above q are consumed first, then the queue ahead, then us.
    A resting ask at or below q means a seller arrived who would have hit us: filled up to the size of those asks.
  * Quotes: sane-bot rules (median adjusted mid of the last ~hour, stand aside while the book is unstable, post-only, never
    YES+NO cost above $1), computed from Polymarket's size-cutoff-adjusted midpoint.
  * Reward per interval: rate x our Q_min / (competitors' Q + our Q_min) x dt (docs: per-minute samples, normalised per sample,
    summed over the UTC day), competitors' Q = max(Polymarket's competitiveness x rate, max(book Q_one, Q_two)/3), with Polymarket's
    formula: per side score = remaining size x ((v - distance)/v)^2 (only orders >= min size, within max spread of the adjusted
    midpoint); Q_min = max(min(Q_yes, Q_no), max(Q_yes, Q_no)/3) when the midpoint is in 0.10-0.90, else min(Q_yes, Q_no).
    The size used is the average of what rested at the start and at the end of the interval (partial fills shrink it).
  * Fills paid at our price (maker: no fee); YES+NO merged to $1; inventory cap 3N per side; optional pause after a fill.
  * VALUE = rewards + cash + what the inventory sells for RIGHT NOW: walking the real bid book level by level, minus the taker
    fee of fee-enabled markets; resolved markets at the resolution price. No mid-price marks.
  * Options per portfolio (5th PF element): Du = distance of the opposite-side bid while holding inventory (unwind), G = stand aside while the last 10 min traded >= G x N shares, hmode 1 = no quotes 13-20 UTC, 2 = none 21-05 UTC, wide = 1: also when the spread is above 10c quote around the median mid of the last hour and stand aside while the adjusted mid is more than 3c from it (added Dec 10 ~22:10 UTC). capm = cap multiplier (max inventory per side = capm x N, default 3); mg/mgw/mgc = fast move guard: if the adjusted mid ranged >= mg within the last mgw seconds, quote nothing in that market for mgc seconds (added Dec 11). v14rot*: market set re-picked daily by rw/select_v14.py (rotation; dropped markets sold at the bid). tg/tgc = trade-size guard: a single taker trade of >= tg x N shares hitting one token's bids cancels our bid on that token (trades >= 1 s later no longer fill it) and keeps that side off for tgc seconds (added Dec 11 ~13:30 UTC; portfolios v16, v16g1 = v14rot1 markets + cap 1 + guard 10xN / 1xN, 10 min). v17 (Dec 11 evening) = v16 rule on markets from select_v14 with a 3 c per filled share adverse-cost penalty in the selection score.
  * Peak capital = most money tied up at once (collateral of resting bids + cost of inventory held).
Not modelled (cannot be from public data): other bots reacting to our orders, queue order among same-price orders posted in
the same second, latency below the 15 s poll (a real bot re-quotes in ~1 s: this sim is slightly pessimistic on fast moves).
Portfolios: a twin of every reward test (markets, sizes, offsets, pause rule and re-allocations of the selector scripts);
markets a selector drops are sold at the bid (book walk, fee)."""
import sys, os, json, time, math
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge'); sys.path.insert(0, '/home/user/polyedge/rw')
from wxhttp import get
import paper_trader as P
import mm as MM
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
B = '/home/user/polyedge/rw/'; ST = B + 'hf_state.json'; POLL = 15; MAXDT = 60; HIST_S = 900; EPS = 1e-6
PF = {'v4safe': ('reward_v4safe_state.json', None, 6, 0.03, {'wide': 1}),
      'v5safe': ('reward_v5safe_state.json', None, 0, 0.03, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1}),
      'v12': ('reward_v12_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1}),
      'v12safe': ('reward_v12safe_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1}),
      'v13': ('reward_v12_state.json', None, 24, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1, 'mg': 0.02, 'mgw': 300, 'mgc': 14400}),
      'v13safe': ('reward_v12safe_state.json', None, 24, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1, 'mg': 0.02, 'mgw': 300, 'mgc': 14400}),
      'v13mg': ('reward_v12_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'mg': 0.02, 'mgw': 300, 'mgc': 14400}),
      'v13cap': ('reward_v12_state.json', None, 24, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1}),
      'v13c1': ('reward_v12_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1}),
      'v14rot1': ('reward_v14rot1_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1}),
      'v16': ('reward_v14rot1_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1, 'tg': 10, 'tgc': 600}),
      'v16g1': ('reward_v14rot1_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1, 'tg': 1, 'tgc': 600}),
      'v17': ('reward_v17_state.json', None, 0, 0.04, {'Du': 0.01, 'G': 2.0, 'hmode': 0, 'wide': 1, 'capm': 1, 'tg': 10, 'tgc': 600})}
TG_REACT = 1                                  # trade-size guard: reaction delay (s)
FEE = {}


def r6(p): return round(float(p), 6)


def new_mk(x, cid, D):
    return dict(q=x.get('q') or x.get('slug'), toks=x['toks'], N=x.get('N', 100), D=x.get('D', D), in200=x.get('in200'),
                cap=x.get('cap', x.get('N', 100) * (1 - 2 * x.get('D', D))), reward=0.0, inv0=0.0, inv1=0.0, cash=0.0, c0=0.0, c1=0.0,
                fills=0, qfills=0, xfills=0, wfills=0, p0=0, p1=0, o0=[], o1=[], seen={}, mh=[], pb0=[], pb1=[], b0=[], b1=[])


def source(k):
    f, sub, pause, D = PF[k][:4]
    try: st = json.load(open(B + f))
    except Exception: return None
    if sub is None: return {cid: x for cid, x in st['mk'].items()}
    mk = st['pf'][sub]['mk']
    return {x['cid']: dict(x, q=x.get('q') or slug, slug=slug) for slug, x in mk.items()}


def fee_rates(cids):
    need = [c for c in cids if c not in FEE]
    for i in range(0, len(need), 40):
        try:
            for m in J(get('https://gamma-api.polymarket.com/markets?limit=100&' + '&'.join('condition_ids=' + c for c in need[i:i + 40]))) or []:
                FEE[m['conditionId']] = float((m.get('feeSchedule') or {}).get('rate') or 0.0)
        except Exception: pass
    for c in need: FEE.setdefault(c, 0.0)


def liq(levels, qty, fee):
    """cash from selling qty shares into the bid levels right now (taker), fee per share = rate x p x (1-p)."""
    if qty <= EPS: return 0.0
    got = 0.0; left = qty; last = 0.0
    for p, s in levels:
        u = min(left, s); got += u * (p - fee * p * (1 - p)); left -= u; last = p
        if left <= EPS: break
    return got + max(0.0, left) * (last - fee * last * (1 - last))       # beyond the visible depth: at the worst visible bid


def value(x):
    if x.get('resolved'): return x['cash'] + x['inv0'] * x['mid'] + x['inv1'] * (1 - x['mid'])
    f = x.get('fee', 0.0)
    return x['cash'] + liq(x.get('b0', []), x['inv0'], f) + liq(x.get('b1', []), x['inv1'], f)


def sync(st):
    """mirror the selector scripts' market sets (every few minutes); dropped markets are sold at the bid."""
    for k, ent in PF.items():
        f, sub, pause, D = ent[:4]
        src = source(k)
        if src is None: continue
        pf = st['pf'].setdefault(k, {'pause': pause, 'mk': {}, 'closed_reward': 0.0, 'closed_pnl': 0.0, 'n_closed': 0, 'peak': 0.0})
        pf['opts'] = PF[k][4] if len(PF[k]) > 4 else {}
        for cid in list(pf['mk']):
            if cid not in src:
                x = pf['mk'].pop(cid)
                pf['closed_pnl'] += value(x); pf['closed_reward'] += x['reward']; pf['n_closed'] += 1
        for cid, x in src.items():
            if cid not in pf['mk']: pf['mk'][cid] = new_mk(x, cid, D)
            else: pf['mk'][cid]['N'] = x.get('N', pf['mk'][cid]['N']); pf['mk'][cid]['cap'] = x.get('cap', pf['mk'][cid]['cap'])
    allc = {c for pf in st['pf'].values() for c in pf['mk']}; fee_rates(sorted(allc))
    for pf in st['pf'].values():
        for c, x in pf['mk'].items(): x['fee'] = FEE.get(c, 0.0)


def load():
    st = json.load(open(ST)) if os.path.exists(ST) else {'start': time.time(), 'obs_s': 0.0, 'pf': {}, 'pf_start': {}}
    st['pf'] = {k: v for k, v in st['pf'].items() if k in PF}  # retired portfolios (not in PF) are no longer simulated; old state archived in archive/cut_20261211/
    for k in PF:
        if k not in st['pf']: st['pf_start'][k] = time.time()
    sync(st); return st


def lv(b, side): return sorted(((r6(a['price']), float(a['size'])) for a in (b or {}).get(side, [])), reverse=(side == 'bids'))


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


class FetchError(Exception): pass


def fetch(st):
    toks = sorted({t for pf in st['pf'].values() for x in pf['mk'].values() if not x.get('resolved') for t in x['toks']}); BK = {}
    for i in range(0, len(toks), 100):
        r = P.get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]])
        if r is None: raise FetchError('books')
        for b in r: BK[b['asset_id']] = b
    cids = sorted({c for pf in st['pf'].values() for c, x in pf['mk'].items() if not x.get('resolved')}); TR = {c: [] for c in cids}
    now = int(time.time())
    for i in range(0, len(cids), 15):
        chunk = ','.join(cids[i:i + 15])
        cur = None
        for _ in range(3):                            # 'start' = now keeps the CDN from serving an answer up to 5 min old
            u = f'https://data-api.polymarket.com/v2/trades?limit=500&start={now}&conditionId={chunk}' + (f'&cursor={cur}' if cur else '')
            try: r = J(get(u, tries=2)) or {}
            except Exception as e: raise FetchError('trades ' + repr(e)[:200])
            d = r.get('data') or []
            for t in d:
                if t['condition_id'] in TR: TR[t['condition_id']].append(t)
            pg = r.get('pagination') or {}; cur = pg.get('next_cursor')
            if not d or not pg.get('has_more') or not cur or min(t['timestamp'] for t in d) < now - HIST_S: break
    return BK, TR


def live(x, k):
    L = x['o%d' % k]
    return L[-1] if L and L[-1]['t1'] is None else None


def order_at(x, k, ts):
    for o in reversed(x['o%d' % k]):
        if int(o['t0']) <= ts and (o['t1'] is None or ts < o['t1']): return o
    return None


def fill(x, k, o, qty, kind, ts, cap, pause_h):
    qty = min(qty, o['N'] - o['filled'], cap - x['inv%d' % k])
    if qty <= EPS: return
    q = o['px']; x['inv%d' % k] += qty; x['cash'] -= qty * q; x['c%d' % k] += qty * q; x['fills'] += 1
    if kind: x[kind] += 1
    o['filled'] += qty
    if pause_h: x['p%d' % k] = max(x['p%d' % k], ts + pause_h * 3600)


def apply_trade(x, k, t, px, cap, pause_h):
    """taker trade that hits bids of token k at (volume-weighted) price px."""
    o = order_at(x, k, t['timestamp'])
    if not o or o['N'] - o['filled'] <= EPS: return
    q = o['px']; z = float(t['size']); tk = x.get('tick', 0.01)
    on_tick = abs(px / tk - round(px / tk)) < 1e-4
    if on_tick and px < q - EPS: fill(x, k, o, z, None, t['timestamp'], cap, pause_h)                # single level below us: through
    elif on_tick and abs(px - q) < EPS:                                                                # at our level: queue first
        use = min(o['ahead'], z); o['ahead'] -= use; o['traded'] = o.get('traded', 0) + z
        if z - use > EPS: fill(x, k, o, z - use, 'qfills', t['timestamp'], cap, pause_h)
    elif not on_tick:                                                                                  # multi-level sweep: walk the book
        above = sum(s for p, s in x.get('pb%d' % k, []) if p > q + EPS)
        rem = z - above
        if rem > EPS:
            use = min(o['ahead'], rem); o['ahead'] -= use; rem -= use; o['traded'] = o.get('traded', 0) + use
            if rem > EPS: fill(x, k, o, rem, 'wfills', t['timestamp'], cap, pause_h)


def step(st, R, dt):
    t_now = time.time(); BK, TR = fetch(st)
    for k_pf, pf in st['pf'].items():
        pause_h = pf['pause']; coll = 0.0
        opts = pf.get('opts', {})
        for cid, x in pf['mk'].items():
            if x.get('resolved'): continue
            N = x['N']; D = x['D']; cap = opts.get('capm', 3) * N
            b0, b1 = BK.get(x['toks'][0]), BK.get(x['toks'][1])
            bids0, asks0, bids1, asks1 = lv(b0, 'bids'), lv(b0, 'asks'), lv(b1, 'bids'), lv(b1, 'asks')
            x['tick'] = float((b0 or {}).get('tick_size') or x.get('tick') or 0.01)
            size_before = [(live(x, k)['N'] - live(x, k)['filled']) if live(x, k) else 0.0 for k in (0, 1)]

            def close_live(k):
                o = live(x, k)
                if o: o['t1'] = t_now
            # 1. new trades, each matched to the order that was resting at its timestamp
            for t in sorted(TR.get(cid, []), key=lambda t: t['timestamp']):
                key = f"{t['transaction_hash']}|{t['token_id']}|{t['size']}|{t['price']}|{t['side']}"
                if key in x['seen']: continue
                x['seen'][key] = t['timestamp']
                if t['token_id'] not in x['toks']: continue
                x.setdefault('tv', []).append((t['timestamp'], float(t['size'])))
                ti = x['toks'].index(t['token_id']); p = r6(t['price'])
                k = ti if t['side'] == 'SELL' else 1 - ti
                tgt = x.get('tgt%d' % k, -1); ts_ = int(t['timestamp'])
                blocked = tgt >= 0 and ts_ >= tgt + TG_REACT and ts_ < x.get('tgu%d' % k, 0)
                if not blocked:
                    if t['side'] == 'SELL': apply_trade(x, ti, t, p, cap, pause_h)          # seller of token ti hits token-ti bids
                    else: apply_trade(x, 1 - ti, t, r6(1 - p), cap, pause_h)              # buyer of ti = seller of the other token
                tg = opts.get('tg', 0.0)
                if tg > 0 and float(t['size']) >= tg * N and not (tgt >= 0 and ts_ < x.get('tgu%d' % k, 0)):
                    x['tgt%d' % k] = ts_; x['tgu%d' % k] = ts_ + opts.get('tgc', 600); x['ntrig'] = x.get('ntrig', 0) + 1
            x['tv'] = [(a, b) for a, b in x.get('tv', []) if a > t_now - 600]
            x['seen'] = {kk: v for kk, v in x['seen'].items() if v > t_now - 2 * HIST_S}
            # 2. live orders: cancellations at our level since last poll come pro-rata out of the queue ahead; book cross
            for k, bids, asks in ((0, bids0, asks0), (1, bids1, asks1)):
                if t_now < x.get('tgu%d' % k, 0): close_live(k); continue
                o = live(x, k)
                if not o: continue
                now_lvl = sum(z for p, z in bids if abs(p - o['px']) < EPS)
                gone = max(0.0, o['lvl'] - o.get('traded', 0) - now_lvl)
                if gone > 0 and o['lvl'] > 0: o['ahead'] = max(0.0, o['ahead'] - gone * o['ahead'] / o['lvl'])
                o['lvl'] = now_lvl; o['traded'] = 0
                cross = sum(z for p, z in asks if p <= o['px'] + EPS)
                if cross > EPS: fill(x, k, o, cross, 'xfills', t_now, cap, pause_h)
            pr = min(x['inv0'], x['inv1'])
            if pr > EPS:
                x['c0'] *= 1 - pr / x['inv0']; x['c1'] *= 1 - pr / x['inv1']; x['inv0'] -= pr; x['inv1'] -= pr; x['cash'] += pr
            if bids0: x['pb0'], x['b0'] = bids0[:30], bids0[:40]
            if bids1: x['pb1'], x['b1'] = bids1[:30], bids1[:40]
            if not bids0 or not asks0:
                close_live(0); close_live(1); x['nobook'] = x.get('nobook', 0) + 1
                if x['nobook'] >= 20: MM.check_resolved(x, cid); x['nobook'] = 0
                continue
            x['nobook'] = 0
            rw = R.get(cid.lower()); mn = rw['rewards_min_size'] if rw else 0; v = rw['rewards_max_spread'] / 100 if rw else 0
            tk = x['tick']; bb, ba = bids0[0][0], asks0[0][0]; spr = ba - bb; mid = (bb + ba) / 2
            am = adj_mid(bids0, asks0, mn) if rw else None; am = am if am is not None else mid
            x['mid'] = mid
            # 3. reward for the interval just observed, earned by the orders that rested during it
            if rw and dt > 0 and v > 0:
                rate = rw['total_daily_rate']; m = []
                for k, ref_mid in ((0, am), (1, 1 - am)):
                    o = x['o%d' % k][-1] if x['o%d' % k] else None
                    after = (o['N'] - o['filled']) if o and o['t1'] is None else 0.0
                    sz = (size_before[k] + after) / 2 if size_before[k] > 0 else 0.0
                    d = ref_mid - o['px'] if o else None
                    m.append(sz * ((v - d) / v) ** 2 if o and sz >= mn and 0 <= d < v else 0.0)
                me = max(min(m), max(m) / 3) if 0.1 <= am <= 0.9 else min(m)
                if me > 0:
                    # competitors' score: Polymarket's competitiveness figure (undocumented, hourly), but never less than
                    # what the live book proves: every maker scores >= max(Q_one, Q_two)/3 (docs, eq. 4), so the sum over
                    # makers is >= max(book Q_one, book Q_two)/3 when the midpoint is in 0.10-0.90.
                    sc = lambda L, r: sum(z * ((v - (r - p_)) / v) ** 2 for p_, z in L if 0 <= r - p_ < v)
                    B1, B2 = sc(bids0, am), sc(bids1, 1 - am)
                    lb = max(B1, B2) / 3 if 0.1 <= am <= 0.9 else 0.0
                    mc = MM.pm_comp(cid)
                    Q = max(mc * rate, lb) if mc is not None else max(min(B1, B2), lb)
                    x['reward'] += rate * me / (Q + me) * dt / 86400
            # 4. new quotes (sane-bot rules)
            if t_now - x.get('mh_t', 0) >= 300: x['mh'] = (x['mh'] + [am])[-12:]; x['mh_t'] = t_now
            mh = sorted(x['mh'] or [am]); wide = opts.get('wide', 0)
            ref = mh[len(mh) // 2] if (spr <= 0.10 or wide) else am
            on0 = t_now >= x['p0'] and x['inv0'] < cap; on1 = t_now >= x['p1'] and x['inv1'] < cap
            if t_now < x.get('tgu0', 0): on0 = False
            if t_now < x.get('tgu1', 0): on1 = False
            if spr <= 0.10 and abs(am - ref) > max(0.03, spr): on0 = on1 = False
            if wide and spr > 0.10 and abs(am - ref) > 0.03: on0 = on1 = False
            mg = opts.get('mg', 0.0)
            if mg > 0:
                H_ = x.setdefault('amh', []); H_.append((t_now, am))
                H_[:] = [(a_, b_) for a_, b_ in H_ if a_ >= t_now - opts.get('mgw', 300)]
                if max(b_ for a_, b_ in H_) - min(b_ for a_, b_ in H_) >= mg - 1e-9: x['mg_until'] = t_now + opts.get('mgc', 14400)
                if t_now < x.get('mg_until', 0): on0 = on1 = False
            G = opts.get('G', 0.0)
            if G > 0 and sum(z for ts_, z in x.get('tv', []) if ts_ > t_now - 600) >= G * N: on0 = on1 = False
            hm = opts.get('hmode', 0); hh = time.gmtime(t_now).tm_hour
            if (hm == 1 and 13 <= hh <= 20) or (hm == 2 and (hh >= 21 or hh <= 5)): on0 = on1 = False
            Du = opts.get('Du', D)
            q0 = MM.tf(ref - D, tk); q1 = MM.tf(1 - ref - D, tk)
            if x['inv0'] > EPS: q1 = min(MM.tf(1 - ref - Du, tk), MM.tf(1 - x['c0'] / x['inv0'] - tk, tk))
            if x['inv1'] > EPS: q0 = min(MM.tf(ref - Du, tk), MM.tf(1 - x['c1'] / x['inv1'] - tk, tk))
            q0 = min(q0, round(ba - tk, 6))
            if asks1: q1 = min(q1, round(asks1[0][0] - tk, 6))
            for k, on, qq, bids in ((0, on0, r6(q0), bids0), (1, on1, r6(q1), bids1)):
                o = live(x, k)
                if o and (o['N'] - o['filled'] <= EPS or (pause_h and o['filled'] > 0)): close_live(k); o = None
                if not on or qq <= 0: close_live(k); continue
                if o and abs(o['px'] - qq) < EPS: coll += (o['N'] - o['filled']) * qq; continue    # unchanged: keep queue place
                close_live(k)
                lvl = sum(z for p, z in bids if abs(p - qq) < EPS)
                x['o%d' % k].append(dict(px=qq, N=N, ahead=lvl, lvl=lvl, t0=t_now, t1=None, filled=0.0)); coll += N * qq
            for k in (0, 1): x['o%d' % k] = [o for o in x['o%d' % k] if o['t1'] is None or o['t1'] > t_now - HIST_S]
            coll += x['c0'] + x['c1']
        pf['peak'] = max(pf.get('peak', 0.0), coll)


def summary(st, k, only200=False):
    pf = st['pf'][k]; xs = [x for x in pf['mk'].values() if (x.get('in200') or not only200)]
    cl = (0, 0, 0) if only200 else (pf.get('closed_reward', 0), pf.get('closed_pnl', 0), pf.get('n_closed', 0))
    r = cl[0] + sum(x['reward'] for x in xs); inv = cl[1] + sum(value(x) for x in xs)
    return dict(n=len(xs), cap=sum(x['cap'] for x in xs), reward=r, inv=inv, net=r + inv, fills=sum(x['fills'] for x in xs),
                qfills=sum(x['qfills'] for x in xs), wfills=sum(x.get('wfills', 0) for x in xs), xfills=sum(x['xfills'] for x in xs),
                peak=pf.get('peak', 0.0), closed=cl[2], hours=(time.time() - st['pf_start'].get(k, st['start'])) / 3600)


def report(st):
    out = []
    for k in st['pf']:
        for lab, o2 in (('', False), (' $200', True)):
            if o2 and not any(x.get('in200') for x in st['pf'][k]['mk'].values()): continue
            s = summary(st, k, o2)
            out.append(f"{k}{lab}: {s['n']} mkts cap ${s['cap']:.0f} rewards ${s['reward']:.2f} inv ${s['inv']:+.2f} fills {s['fills']} net ${s['net']:+.2f}"
                       f" (queue fills {s['qfills']}, sweep {s['wfills']}, cross {s['xfills']}, peak cap ${s['peak']:.0f}, since {s['hours']:.1f}h)")
    return f"{time.strftime('%m-%d %H:%M')} | hf hrs {(time.time() - st['start']) / 3600:.1f} obs {st['obs_s'] / 3600:.1f}h | " + ' | '.join(out)


if __name__ == '__main__':
    st = load(); R = rwinfo(); n = 0; last_print = 0
    while True:
        t = time.time()
        try:
            dt = min(MAXDT, t - st.get('last_tick', t - POLL))
            if t - st.get('last_tick', 0) > 120:                           # woke up after sleep: orders were offline, start fresh
                for pf in st['pf'].values():
                    for x in pf['mk'].values():
                        for k in (0, 1):
                            o = live(x, k)
                            if o: o['t1'] = st.get('last_tick', t)
                dt = 0
            step(st, R, dt); st['obs_s'] += dt; st['last_tick'] = t; n += 1
            if t - last_print >= 300: json.dump(st, open(ST + '.tmp', 'w')); os.replace(ST + '.tmp', ST); print(report(st), flush=True); last_print = t
            if n % 240 == 0: R = rwinfo()
            if n % 20 == 0: sync(st)
        except FetchError as e: print('fetch failed, poll skipped:', e, flush=True)
        except Exception as e:
            import traceback; print('err', repr(e), traceback.format_exc()[-600:], flush=True)
        time.sleep(max(1, POLL - (time.time() - t)))

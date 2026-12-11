"""Live paper trader for Polymarket sports strategies. One run = discover games starting soon, read real order books,
generate signals per strategy at the decision window, log paper fills at the real best ask (size-capped by depth), settle closed ones.
Ledger: paper/ledger.jsonl (append-only), paper/settled.json"""
import json, os, sys, time, math, random, gzip, urllib.request, re
from datetime import datetime, timezone, timedelta
import numpy as np
from scipy.stats import norm
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from soccer_model import fit as dc_fit, grid, p_over, p_btts, p_cover
from features import sport_of
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'paper'); os.makedirs(D, exist_ok=True)
LEDGER = os.path.join(D, 'ledger.jsonl'); CFG = json.load(open(os.path.join(D, 'config.json')))
STAKE = CFG.get('stake', 10.0)
WIN_LO, WIN_HI = CFG.get('decision_window_min', [20, 45])   # minutes before start
def get(url, data=None):
    for a in range(5):
        try:
            req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                         headers={'Accept-Encoding': 'gzip', 'User-Agent': 'research-client', 'Content-Type': 'application/json'})
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read(); b = gzip.decompress(b) if r.headers.get('Content-Encoding') == 'gzip' else b
                return json.loads(b)
        except Exception as e:
            time.sleep(2 * (a + 1))
    return None
def ts(s):
    s = s.replace('Z', '+00:00').replace(' ', 'T')
    if '+' not in s[10:]: s += '+00:00'
    if '.' in s: s = s.split('.')[0] + s[s.index('+', 10):]
    return datetime.fromisoformat(s).timestamp()
def fee(p, r): return r * p * (1 - p)
TYPES = ['moneyline', 'child_moneyline', 'spreads', 'totals', 'both_teams_to_score', 'soccer_team_totals', 'first_half_totals', 'map_handicap']
def discover(now):
    t0 = datetime.fromtimestamp(now - 3600, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    t1 = datetime.fromtimestamp(now + 3 * 3600, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    base = ("https://gamma-api.polymarket.com/markets/keyset?closed=false&limit=500" + ''.join('&sports_market_types=' + t for t in TYPES)
            + f"&end_date_min={t0}&end_date_max={t1}")
    out, cur = [], None
    for _ in range(40):
        d = get(base + (f'&after_cursor={cur}' if cur else ''))
        if not d: break
        for m in d.get('markets') or []:
            ev = (m.get('events') or [{}])[0]
            if not m.get('gameStartTime') or not m.get('acceptingOrders'): continue
            m['_event'] = ev.get('id'); m['_eventTitle'] = ev.get('title'); m['_series'] = ev.get('seriesSlug')
            out.append(m)
        cur = d.get('next_cursor')
        if not cur: break
    return out
def books(ms):
    toks = []
    for m in ms: toks += json.loads(m['clobTokenIds'])
    bk = {}
    for i in range(0, len(toks), 100):
        r = get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]]) or []
        for b in r: bk[b['asset_id']] = b
    for m in ms:
        t0, t1 = json.loads(m['clobTokenIds'])[:2]
        def best(b, side):
            lv = (b or {}).get(side) or []
            if not lv: return None, 0.0
            x = min(lv, key=lambda z: float(z['price'])) if side == 'asks' else max(lv, key=lambda z: float(z['price']))
            return float(x['price']), float(x['size'])
        a0, s0 = best(bk.get(t0), 'asks'); a1, s1 = best(bk.get(t1), 'asks')
        lad = lambda b: sorted((float(z['price']), float(z['size'])) for z in ((b or {}).get('asks') or []))
        m['_asks0'], m['_asks1'] = lad(bk.get(t0)), lad(bk.get(t1)); m['_tok'] = [t0, t1]
        b0, _ = best(bk.get(t0), 'bids')
        m['_a0'], m['_a0sz'], m['_a1'], m['_a1sz'] = a0, s0, a1, s1
        m['_mid'] = (a0 + b0) / 2 if (a0 is not None and b0 is not None and a0 - b0 <= 0.04) else None
    return ms
def rate(m): return ((m.get('feeSchedule') or {}).get('rate') or 0.0) if m.get('feesEnabled', True) else 0.0
def vwap(levels, dollars, r):
    """walk the ask ladder until `dollars` (incl. taker fee) are spent -> (avg price, shares, fully_filled)"""
    spent = sh = 0.0
    for p, z in levels:
        c = p + fee(p, r); take = min(z, (dollars - spent) / c)
        spent += take * c; sh += take
        if spent >= dollars - 1e-9: break
    return ((spent / sh) - 0.0 if sh else None), sh, spent >= dollars - 1e-6
def sig(strategy, m, side, q, note=''):
    best_a = m['_a0'] if side == 0 else m['_a1']
    if best_a is None or not (0.03 < best_a < 0.97): return None
    lv = m.get('_asks0' if side == 0 else '_asks1') or [(best_a, m['_a0sz'] if side == 0 else m['_a1sz'])]
    avg_cost, sh, full = vwap(lv, STAKE, rate(m))
    if not sh: return None
    a = avg_cost - fee(avg_cost, rate(m))            # approx avg price paid per share (before fee)
    sz = sum(z for _, z in lv)
    ev = q - a - fee(a, rate(m))
    return dict(strategy=strategy, id=m['id'], q_text=m['question'], outcome=json.loads(m['outcomes'])[side], side=side, ask=a, depth=sz,
                q=round(float(q), 4), ev=round(float(ev), 4), rate=rate(m), g=m['gameStartTime'], event=m['_event'], sport=sport_of(m['_series']),
                mtype=m.get('sportsMarketType'), note=note, best_ask=best_a, vwap_full=bool(full), token=(m.get('_tok') or [None, None])[side],
                mid=m.get('_mid'), cid=m.get('conditionId'), mins_to_start=round((ts(m['gameStartTime']) - time.time()) / 60, 1))
# ---------------- strategies ----------------
def strat_s1(ms):
    c = CFG['s1']; out = []
    for m in ms:
        if m.get('sportsMarketType') not in ('moneyline', 'child_moneyline'): continue
        sp = sport_of(m['_series'])
        for side in (0, 1):
            a = m['_a0'] if side == 0 else m['_a1']
            if a is None or not (0.03 < a < 0.97): continue
            lp = math.log(a / (1 - a)); z = c['intercept'] + c['coef'][0] * lp
            if sp in c['sports']:
                i = c['sports'].index(sp); n = len(c['sports'])
                z += c['coef'][1 + i] + c['coef'][1 + n + i] * lp
            q = 1 / (1 + math.exp(-z)); s = sig('S1_calibration', m, side, q)
            if s and s['ev'] > c['theta']: out.append(s)
    return out
def ladder_axis(evms):
    ml = [m for m in evms if m.get('sportsMarketType') == 'moneyline']
    if len(ml) != 1: return None, []
    A = json.loads(ml[0]['outcomes'])[0]; pts = {'SPR': [], 'TOT': []}
    for m in evms:
        t = m.get('sportsMarketType'); L = m.get('line'); mid = m['_mid']
        if t == 'moneyline': pts['SPR'].append((0.0, mid, m, False))
        elif t == 'spreads' and L is not None:
            o0 = json.loads(m['outcomes'])[0]
            if o0 == A: pts['SPR'].append((-L, mid, m, False))
            else: pts['SPR'].append((L, None if mid is None else 1 - mid, m, True))
        elif t == 'totals' and L is not None: pts['TOT'].append((L, mid, m, False))
    return A, pts
def strat_s2(ms):
    c = CFG['s2']; out = []
    evs = {}
    for m in ms:
        if sport_of(m['_series']) in c['sports']: evs.setdefault(m['_event'], []).append(m)
    for ev, evms in evs.items():
        A, pts = ladder_axis(evms)
        if A is None: continue
        for kind, P in pts.items():
            if kind not in c['kinds']: continue
            good = [(x, p, mm) for x, p, mm, fl in P if p is not None and 0.05 < p < 0.95]
            for x, p, mm, fl in P:
                oth = [(xx, pp) for xx, pp, m2 in good if m2['id'] != mm['id']]
                if len(oth) < 3: continue
                xs = np.array([o[0] for o in oth]); ps = np.clip([o[1] for o in oth], .02, .98)
                if np.ptp(xs) == 0 or not (xs.min() - 3 <= x <= xs.max() + 3): continue
                b, a = np.polyfit(xs, norm.ppf(ps), 1, w=ps * (1 - ps))
                if b >= 0: continue
                qS = norm.cdf(a + b * x); q0 = 1 - qS if fl else qS
                for side, q in ((0, q0), (1, 1 - q0)):
                    s = sig('S2_ladder_' + kind, mm, side, q, note=f'nfit={len(oth)}')
                    if s and s['ev'] > c['theta'] and 0.05 < s['ask'] < 0.95: out.append(s)
    return out
def strat_s3(ms):
    c = CFG['s3']; out = []
    byb = {}
    for m in ms:
        if sport_of(m['_series']) != 'SOCCER': continue
        b = re.sub(r' - (More Markets|Exact Score)$', '', m['_eventTitle'] or ''); byb.setdefault(b, []).append(m)
    for b, g in byb.items():
        teams = b.split(' vs. ')
        if len(teams) != 2: continue
        H, A = teams
        def mid_of(f):
            x = [m for m in g if m.get('sportsMarketType') == 'moneyline' and f(m['question'])]
            return x[0]['_mid'] if x else None
        ph, pa, pdr = mid_of(lambda q: q.startswith(f'Will {H} win')), mid_of(lambda q: q.startswith(f'Will {A} win')), mid_of(lambda q: 'draw' in q)
        o = [m['_mid'] for m in g if m.get('sportsMarketType') == 'totals' and m.get('line') == 2.5]
        if None in (ph, pa, pdr) or not o or o[0] is None: continue
        lh, la, err = dc_fit(ph, pdr, pa, o[0], c['rho'])
        for m in g:
            t, L = m.get('sportsMarketType'), m.get('line')
            if t not in c['types']: continue
            P = grid(lh, la, c['rho'])
            if t == 'both_teams_to_score': q0 = p_btts(P)
            elif t == 'totals' and L != 2.5: q0 = p_over(P, L)
            elif t == 'first_half_totals': q0 = p_over(grid(lh * c['share'], la * c['share'], c['rho']), L)
            elif t == 'soccer_team_totals':
                team = m['question'].split(': ', 1)[1].rsplit(' O/U', 1)[0]; q0 = p_over(P, L, 'home' if team == H else 'away')
            elif t == 'spreads': q0 = p_cover(P, -L, home=(json.loads(m['outcomes'])[0] == H))
            else: continue
            for side, q in ((0, q0), (1, 1 - q0)):
                s = sig('S3_soccer_DC', m, side, q, note=f'lh={lh:.2f} la={la:.2f}')
                if s and s['ev'] > c['theta']: out.append(s)
    return out
def strat_s4(ms):
    """Backtest Jun-Dec 2026: main-line spread underdogs (CBB/NBA/soccer) and soccer main-line Unders beat the price (~+4-5% ROI, thin markets)."""
    out = []; best = {}
    for m in ms:
        t = m.get('sportsMarketType'); sp = sport_of(m['_series'])
        if m['_mid'] is None: continue
        if sp == 'SOCCER' and (m.get('line') is None or abs(m.get('line')) > 5): continue   # drop mislabeled basketball etc.
        if (t == 'spreads' and sp in ('CBB', 'NBA', 'SOCCER')) or (t == 'totals' and sp == 'SOCCER'):
            k = (m['_event'], t); d = abs(m['_mid'] - 0.5)
            if k not in best or d < best[k][0]: best[k] = (d, m)
    for (ev, t), (d, m) in best.items():
        if d > 0.15: continue
        a = m['_a1']
        if a is None: continue
        s = sig('S4_dog_spread_soccer_under', m, 1, a + 0.035, note=f'main line {m.get("line")}')
        if s and 0.2 < s['ask'] < 0.85: out.append(s)
    return out
def strat_s4b(ms):
    """S4 improved (2026-12-08, Jun-Dec backtest +9.7% [+5.5,+14.0], positive in both halves):
    same main-line dog/Under selection, but (a) soccer totals only line 2.5, (b) skip if ask > side-mid + 0.02,
    (c) MAKER entry: virtual bid at side-mid when first seen (T-80..T-20); filled if real trades hit it before T-20,
    otherwise fall back to the taker ask at T-20. Fill/fallback resolved after the game from real trades."""
    out = []; best = {}
    for m in ms:
        t = m.get('sportsMarketType'); sp = sport_of(m['_series'])
        if m['_mid'] is None: continue
        if sp == 'SOCCER' and (m.get('line') is None or abs(m.get('line')) > 5): continue
        if (t == 'spreads' and sp in ('CBB', 'NBA', 'SOCCER')) or (t == 'totals' and sp == 'SOCCER' and float(m.get('line') or 0) == 2.5):
            k = (m['_event'], t); d = abs(m['_mid'] - 0.5)
            if k not in best or d < best[k][0]: best[k] = (d, m)
    for (ev, t), (d, m) in best.items():
        if d > 0.15 or m['_a1'] is None: continue
        mid1 = 1 - m['_mid']
        if m['_a1'] - mid1 > 0.02: continue
        s = sig('S4b_maker_dog', m, 1, mid1 + 0.05, note=f'main line {m.get("line")}; maker bid {mid1:.3f}')
        if s and 0.2 < s['ask'] < 0.85:
            s['maker_bid'] = round(mid1, 3); s['post_ts'] = time.time(); out.append(s)
    return out
def strat_s5(ms):
    """Backtest: the 'popular' side (Overs, -handicap favourites) is overpriced in thin derivative markets.
    Buy main-line Under in soccer team totals / first-half totals, and the +handicap side in esports map handicaps."""
    out = []; best = {}
    for m in ms:
        t = m.get('sportsMarketType')
        if t not in ('soccer_team_totals', 'first_half_totals') or m['_mid'] is None: continue   # map_handicap dropped: failed OOS (jul-nov, n~2100)
        key = (m['_event'], t, m['question'].split(' O/U')[0] if t == 'soccer_team_totals' else '')
        d = abs(m['_mid'] - 0.5)
        if key not in best or d < best[key][0]: best[key] = (d, m)
    for key, (d, m) in best.items():
        if d > 0.15: continue
        s = sig('S5_fade_popular_props', m, 1, (m['_a1'] or 0) + 0.04, note=f"{m.get('sportsMarketType')} line {m.get('line')}")
        if s and 0.2 < s['ask'] < 0.85: out.append(s)
    return out
def strat_control(ms):
    out = []
    for m in ms:
        if m.get('sportsMarketType') != 'moneyline': continue
        r = random.Random(m['id']).random()
        if r < CFG['control']['frac']:
            side = 0 if r < CFG['control']['frac'] / 2 else 1
            s = sig('S0_control_random', m, side, 0.0)
            if s: out.append(s)
    return out
# ---------------- ledger ----------------
def load_ledger():
    return [json.loads(l) for l in open(LEDGER)] if os.path.exists(LEDGER) else []
def run_once():
    now = time.time(); led = load_ledger(); have = {(x['strategy'], x['id']) for x in led}
    ms = discover(now)
    win = [m for m in ms if WIN_LO * 60 <= ts(m['gameStartTime']) - now <= WIN_HI * 60]
    evs = {m['_event'] for m in win}
    cand = books([m for m in ms if m['_event'] in evs or any(m['_eventTitle'] and w['_eventTitle'] and m['_eventTitle'].startswith(w['_eventTitle'].split(' - ')[0]) for w in win)]) if win else []
    sigs = []
    for f in (strat_s1, strat_s2, strat_s3, strat_s4, strat_s4b, strat_s5, strat_control):
        try: sigs += f(cand)
        except Exception as e: print('strategy error', f.__name__, e)
    new = []
    for s in sorted(sigs, key=lambda z: -z['ev']):
        if (s['strategy'], s['id']) in have: continue
        if ts(s['g']) - now < WIN_LO * 60: continue
        have.add((s['strategy'], s['id']))
        cost = s['ask'] + fee(s['ask'], s['rate']); shares = STAKE / cost
        s.update(ts=datetime.now(timezone.utc).isoformat(timespec='seconds'), stake=STAKE, shares=round(shares, 3),
                 fill_ok=bool(s['depth'] >= shares), settled=False)
        new.append(s)
    with open(LEDGER, 'a') as fo:
        for s in new: fo.write(json.dumps(s) + '\n')
    print(datetime.now(timezone.utc).strftime('%H:%M:%S'), 'markets', len(ms), 'in-window', len(win), 'new paper trades', len(new),
          {k: sum(1 for s in new if s['strategy'] == k) for k in sorted({s['strategy'] for s in new})}, flush=True)
    return new
def settle():
    led = load_ledger(); res_path = os.path.join(D, 'settled.json'); clv_path = os.path.join(D, 'clv.json')
    res = json.load(open(res_path)) if os.path.exists(res_path) else {}
    clv = json.load(open(clv_path)) if os.path.exists(clv_path) else {}
    now = time.time()
    for x in led:
        g = ts(x['g'])
        if g > now - 120: continue
        need_res = x['id'] not in res and g < now - 1800
        ck = f"{x['id']}:{x['side']}"; need_clv = ck not in clv
        if not (need_res or need_clv): continue
        m = get(f'https://gamma-api.polymarket.com/markets/{x["id"]}') if (need_res or not x.get('token')) else None
        if need_res and m and m.get('closed'):
            op = json.loads(m.get('outcomePrices') or '[]')
            if len(op) == 2 and set(op) <= {'0', '1', '0.5'}: res[x['id']] = [float(v) for v in op]
        if need_clv:
            tok = x.get('token') or (json.loads(m['clobTokenIds'])[x['side']] if m else None)
            if tok:
                h = get(f'https://clob.polymarket.com/prices-history?market={tok}&startTs={int(g) - 3600}&endTs={int(g)}&fidelity=1') or {}
                pts = [p for p in h.get('history', []) if p['t'] <= g]
                if pts: clv[ck] = pts[-1]['p']
    fl_path = os.path.join(D, 'maker_fills.json'); fl = json.load(open(fl_path)) if os.path.exists(fl_path) else {}
    for x in led:
        if 'maker_bid' not in x or x['id'] in fl or ts(x['g']) > now - 300 or not x.get('cid'): continue
        tr = []; cur = None
        for _ in range(10):
            d = get(f"https://data-api.polymarket.com/v2/trades?conditionId={x['cid']}&limit=1000" + (f"&cursor={cur}" if cur else '')) or {}
            tr += [(t['timestamp'], t['outcome_index'], 1 if t['side'] == 'BUY' else -1, t['price']) for t in d.get('data') or []]
            pg = d.get('pagination') or {}; cur = pg.get('next_cursor')
            if not pg.get('has_more') or not cur: break
        tr.sort(); g = ts(x['g']); bid = x['maker_bid']; j = x['side']
        hit = any(x['post_ts'] <= t <= g - 1200 and ((o == j and sd == -1 and p <= bid) or (o == 1 - j and sd == 1 and p >= 1 - bid)) for t, o, sd, p in tr)
        if hit: fl[x['id']] = dict(filled=True, price=bid, rate=0.0)
        else:
            asks = [p if sd == 1 else 1 - p for t, o, sd, p in tr if t <= g - 1200 and ((o == j and sd == 1) or (o == 1 - j and sd == -1))]
            fl[x['id']] = dict(filled=False, price=asks[-1] if asks else x['ask'], rate=x['rate'])
    json.dump(fl, open(fl_path, 'w'))
    json.dump(res, open(res_path, 'w')); json.dump(clv, open(clv_path, 'w'))
    return res, clv
def report():
    led = load_ledger(); res, clv = settle(); agg = {}
    fl_path = os.path.join(D, 'maker_fills.json'); fills = json.load(open(fl_path)) if os.path.exists(fl_path) else {}
    for x in led:
        a = agg.setdefault(x['strategy'], dict(n=0, open=0, staked=0.0, pnl=0.0, exp_ev=0.0, clv=[], mins=[]))
        a['n'] += 1; a['exp_ev'] += x['ev'] * x['shares']
        if x.get('mins_to_start') is not None: a['mins'].append(x['mins_to_start'])
        c = clv.get(f"{x['id']}:{x['side']}")
        if c is not None: a['clv'].append(c / (x['ask'] + fee(x['ask'], x['rate'])) - 1)
        sh = x['shares']
        if 'maker_bid' in x:
            f = fills.get(x['id'])
            if f is None: a['open'] += 1; continue
            sh = x['stake'] / (f['price'] + fee(f['price'], f['rate'])); a.setdefault('fill', []).append(f['filled'])
        if x['id'] in res:
            pay = res[x['id']][x['side']] * sh; a['staked'] += x['stake']; a['pnl'] += pay - x['stake']
        else: a['open'] += 1
    for k, a in sorted(agg.items()):
        if a.get('fill'): print(f"  ({k}: maker fill rate {np.mean(a['fill']):.2f} on {len(a['fill'])} resolved)")
        roi = a['pnl'] / a['staked'] if a['staked'] else float('nan')
        cv = (f"CLV {np.mean(a['clv']):+.3f} (n={len(a['clv'])}, se {np.std(a['clv']) / max(1, len(a['clv'])) ** 0.5:.3f})" if a['clv'] else 'CLV n/a')
        print(f"{k:26s} bets={a['n']:4d} open={a['open']:4d} staked=${a['staked']:8.2f} pnl=${a['pnl']:8.2f} roi={roi:+.3f} | {cv} | model_EV=${a['exp_ev']:6.2f}")
    return agg
if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'once'
    if cmd == 'once': run_once()
    elif cmd == 'report': report()
    elif cmd == 'loop':
        every = int(sys.argv[2]) if len(sys.argv) > 2 else 600
        while True:
            try: run_once()
            except Exception as e: print('run error', e, flush=True)
            time.sleep(every)

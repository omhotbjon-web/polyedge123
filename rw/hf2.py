"""hf2: same simulator as rw/hf.py (same step(), quoting, reward and valuation code), but fed in real time.
- Books and trades come from Polymarket's public market WebSocket instead of 15 s REST polling.
- Steps every 2 s, so the simulated bot reacts like a real bot (~2 s).
- Every trade is matched with a book walk (apply_trade_ws).
- REST book resync every 5 min; data-api backstop every 60 s for trades the socket missed.
- Own state rw/hf2_state.json, log rw/hf2.log.
- Portfolios: combo, pause, young, v4, v5, v5safe, v12, v12safe, v13, v13safe, v13mg, v13cap, v13c1, v14rot, v14rot1, v14rotsafe, v16, v16g1.
"""
import sys, os, json, time, threading, random
sys.path[:0] = ['/home/user/polyedge/wx', '/home/user/polyedge', '/home/user/polyedge/rw']
import hf as H
import websocket

H.ST = H.B + 'hf2_state.json'
H.PF = {k: H.PF[k] for k in ('v5safe', 'v12', 'v12safe', 'v13', 'v13safe', 'v13mg', 'v13cap', 'v13c1', 'v14rot1', 'v16', 'v16g1', 'v17')}
POLL = 2
MAXDT = 10
H.POLL = POLL
H.MAXDT = MAXDT

LOCK = threading.Lock()
BOOK = {}
OK = {}
TICK = {}
TRQ = []
SEEN = {}
SUBS = set()
CONNS = []
BACKSTOP = 0
LAST_RESYNC = 0
LAST_BACK = 0


def run_conn(assets):
    while True:
        try:
            ws = websocket.create_connection('wss://ws-subscriptions-clob.polymarket.com/ws/market', timeout=10)
            ws.send(json.dumps({'assets_ids': assets, 'type': 'market'}))
            last_ping = time.time()
            while True:
                if time.time() - last_ping >= 9:
                    ws.send('PING'); last_ping = time.time()
                try: m = ws.recv()
                except websocket.WebSocketTimeoutException: continue
                if not m or m == 'PONG': continue
                d = json.loads(m)
                for e in (d if isinstance(d, list) else [d]):
                    if not isinstance(e, dict): continue
                    et = e.get('event_type')
                    if et == 'book':
                        a = e['asset_id']
                        bk = {'bids': {float(l['price']): float(l['size']) for l in e.get('bids', [])},
                              'asks': {float(l['price']): float(l['size']) for l in e.get('asks', [])}}
                        with LOCK: BOOK[a] = bk; OK[a] = True
                    elif et == 'price_change':
                        for pc in e.get('price_changes', []):
                            side = 'bids' if pc['side'] == 'BUY' else 'asks'
                            p = float(pc['price']); s = float(pc['size'])
                            with LOCK:
                                b = BOOK.get(pc['asset_id'])
                                if b is None: continue
                                if s <= 0: b[side].pop(p, None)
                                else: b[side][p] = s
                    elif et == 'tick_size_change':
                        TICK[e['asset_id']] = float(e['new_tick_size'])
                    elif et == 'last_trade_price':
                        row = {'condition_id': e['market'], 'token_id': e['asset_id'], 'price': float(e['price']),
                               'size': float(e['size']), 'side': e['side'], 'timestamp': int(e['timestamp']) / 1000.0,
                               'transaction_hash': e.get('transaction_hash', '')}
                        key = (row['transaction_hash'], row['token_id'], round(row['size'], 4), row['side'])
                        with LOCK:
                            if key not in SEEN: SEEN[key] = time.time(); TRQ.append(row)
        except Exception as e:
            with LOCK:
                for a in assets: OK[a] = False
            print('ws reconnect', repr(e)[:120], flush=True)
            time.sleep(3)


def ensure_subs(toks):
    new = [t for t in toks if t not in SUBS]
    for i in range(0, len(new), 200):
        chunk = new[i:i + 200]
        th = threading.Thread(target=run_conn, args=(chunk,), daemon=True); th.start()
        CONNS.append(th); SUBS.update(chunk)


def rest_resync(toks, force=False):
    global LAST_RESYNC
    if not force and time.time() - LAST_RESYNC < 300: return
    LAST_RESYNC = time.time()
    for i in range(0, len(toks), 100):
        r = H.P.get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]])
        if r is None: continue
        for b in r:
            bk = {'bids': {float(l['price']): float(l['size']) for l in b.get('bids', [])},
                  'asks': {float(l['price']): float(l['size']) for l in b.get('asks', [])}}
            with LOCK:
                BOOK[b['asset_id']] = bk; OK[b['asset_id']] = True
                TICK[b['asset_id']] = float(b.get('tick_size') or 0.01)


def api_backstop(cids):
    global LAST_BACK, BACKSTOP
    if time.time() - LAST_BACK < 60: return
    LAST_BACK = time.time()
    try:
        now = int(time.time()); cs = set(cids)
        for i in range(0, len(cids), 15):
            chunk = ','.join(cids[i:i + 15]); cur = None
            for _ in range(3):
                u = f'https://data-api.polymarket.com/v2/trades?limit=500&start={now}&conditionId={chunk}' + (f'&cursor={cur}' if cur else '')
                r = H.J(H.get(u, tries=2)) or {}
                d = r.get('data') or []
                for t in d:
                    if t['condition_id'] not in cs: continue
                    key = (t['transaction_hash'], t['token_id'], round(float(t['size']), 4), t['side'])
                    with LOCK:
                        if key not in SEEN:
                            SEEN[key] = time.time(); TRQ.append(t); BACKSTOP += 1
                pg = r.get('pagination') or {}; cur = pg.get('next_cursor')
                if not d or not pg.get('has_more') or not cur or min(t['timestamp'] for t in d) < now - H.HIST_S: break
        with LOCK:
            old = time.time() - 2 * H.HIST_S
            for k in [k for k, v in SEEN.items() if v < old]: del SEEN[k]
    except Exception as e:
        print('backstop err', repr(e)[:200], flush=True)


def tokset(st):
    return sorted({t for pf in st['pf'].values() for x in pf['mk'].values() if not x.get('resolved') for t in x['toks']})


def ws_fetch(st):
    toks = tokset(st)
    cids = sorted({c for pf in st['pf'].values() for c, x in pf['mk'].items() if not x.get('resolved')})
    ensure_subs(toks); rest_resync(toks); api_backstop(cids)
    BK = {}
    with LOCK:
        for tok in toks:
            if OK.get(tok):
                b = BOOK[tok]
                BK[tok] = {'asset_id': tok,
                           'bids': [{'price': p, 'size': s} for p, s in sorted(b['bids'].items(), reverse=True)],
                           'asks': [{'price': p, 'size': s} for p, s in sorted(b['asks'].items())],
                           'tick_size': TICK.get(tok, 0.01)}
        rows = TRQ[:]; TRQ.clear()
    TR = {c: [] for c in cids}
    for t in rows:
        if t['condition_id'] in TR: TR[t['condition_id']].append(t)
    return BK, TR


def apply_trade_ws(x, k, t, px, cap, pause_h):
    o = H.order_at(x, k, t['timestamp'])
    if not o or o['N'] - o['filled'] <= H.EPS: return
    q = o['px']; z = float(t['size'])
    if px > q + H.EPS: return
    above = sum(s for p, s in x.get('pb%d' % k, []) if p > q + H.EPS)
    rem = z - above
    if rem <= H.EPS: return
    o['traded'] = o.get('traded', 0) + rem
    use = min(o['ahead'], rem); o['ahead'] -= use; rem -= use
    if rem > H.EPS: H.fill(x, k, o, rem, 'qfills' if abs(px - q) < H.EPS else None, t['timestamp'], cap, pause_h)


H.fetch = ws_fetch
H.apply_trade = apply_trade_ws

if __name__ == '__main__':
    st = H.load(); R = H.rwinfo(); n = 0; last_print = 0
    ensure_subs(tokset(st)); rest_resync(tokset(st), force=True)
    while True:
        t = time.time()
        try:
            dt = min(MAXDT, t - st.get('last_tick', t - POLL))
            if t - st.get('last_tick', 0) > 120:
                for pf in st['pf'].values():
                    for x in pf['mk'].values():
                        for k in (0, 1):
                            o = H.live(x, k)
                            if o: o['t1'] = st.get('last_tick', t)
                dt = 0
            H.step(st, R, dt); st['obs_s'] += dt; st['last_tick'] = t; n += 1
            if t - last_print >= 300:
                json.dump(st, open(H.ST + '.tmp', 'w')); os.replace(H.ST + '.tmp', H.ST)
                toks = tokset(st)
                with LOCK: n_ok = sum(1 for tk in toks if OK.get(tk))
                print(H.report(st).replace('| hf hrs', '| hf2 hrs') + f" | ws books ok {n_ok}/{len(toks)} backstop trades {BACKSTOP}", flush=True)
                last_print = t
            if n % 1800 == 0: R = H.rwinfo()
            if n % 150 == 0: H.sync(st)
        except H.FetchError as e: print('fetch failed, poll skipped:', e, flush=True)
        except Exception as e:
            import traceback; print('err', repr(e), traceback.format_exc()[-600:], flush=True)
        time.sleep(max(1, POLL - (time.time() - t)))

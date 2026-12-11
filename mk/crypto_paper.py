"""Forward paper test: crypto barrier markets ("What price will BTC/ETH/SOL/XRP hit ...") vs first-passage model.
Every 15 min: open barrier events -> real order books; spot + 30d realised vol from Binance public mirror (hourly klines);
model P(touch) = 2*(1-Phi(|ln(K/S)|/(sigma*sqrt(tau)))). Paper-buy at the real best ask (+fee) when edge > EDGE.
Main hypothesis (backtest): NO when model << market. YES side logged separately (noisy in backtest). One entry per market.
State: mk/crypto_paper_state.json ; log: mk/crypto_paper.log"""
import sys, json, re, time, os, urllib.request, numpy as np
from scipy.stats import norm
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge')
from wxhttp import get
import paper_trader as P
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
ST = '/home/user/polyedge/mk/crypto_paper_state.json'; EDGE = 0.05; STAKE = 10.0
SYM = {'BITCOIN': 'BTCUSDT', 'BTC': 'BTCUSDT', 'ETHEREUM': 'ETHUSDT', 'ETH': 'ETHUSDT', 'SOLANA': 'SOLUSDT', 'SOL': 'SOLUSDT', 'XRP': 'XRPUSDT'}
RNG = np.random.default_rng()
def spot_vol(sym):
    rows = []; end = None
    for _ in range(3):
        u = f'https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1h&limit=1000' + (f'&endTime={end}' if end else '')
        d = json.loads(urllib.request.urlopen(u, timeout=30).read()); rows = d + rows; end = d[0][0] - 1
    d = rows[:-1]                                                     # drop the still-open candle
    c = np.array([float(x[4]) for x in d]); hi = np.array([float(x[2]) for x in d]); lo = np.array([float(x[3]) for x in d])
    r = np.diff(np.log(c)); hx = np.log(hi[1:] / c[:-1]); lx = np.log(lo[1:] / c[:-1])
    last = json.loads(urllib.request.urlopen(f'https://data-api.binance.vision/api/v3/ticker/price?symbol={sym}', timeout=30).read())
    return float(last['price']), float(np.std(r[-720:])), (r[-2160:], hx[-2160:], lx[-2160:])
def boot(B3, tau, B=3000):
    R, HX, LX = B3; n = len(R); tau = max(1, int(round(tau))); nb = int(np.ceil(tau / 24))
    st = RNG.integers(0, n - 24, size=(B, nb)); idx = (st[:, :, None] + np.arange(24)[None, None, :]).reshape(B, -1)[:, :tau]
    r = R[idx] - R.mean(); cum = np.cumsum(r, axis=1); prevc = np.concatenate([np.zeros((B, 1)), cum[:, :-1]], axis=1)
    return cum[:, -1], (prevc + HX[idx]).max(axis=1), (prevc + LX[idx]).min(axis=1)
def strike(q):
    m = re.search(r'\$\s?([\d,]+(?:\.\d+)?)\s*([kKmM]?)', q or '')
    if not m: return None
    return float(m.group(1).replace(',', '')) * {'k': 1e3, 'K': 1e3, 'm': 1e6, 'M': 1e6}.get(m.group(2), 1)
def events():
    out = []
    for tag in ('crypto', 'bitcoin', 'ethereum', 'solana', 'xrp'):
        try: d = J(get(f'https://gamma-api.polymarket.com/events?closed=false&active=true&limit=200&tag_slug={tag}'))
        except Exception: continue
        out += [e for e in d if re.match(r'What price will .* (hit|reach)', e.get('title') or '') or re.search(r'above ___ on', e.get('title') or '')]
    return list({e['id']: e for e in out}.values())
def step(st):
    now = time.time(); SV = {}
    for e in events():
        coin = next((c for c in SYM if re.search(r'\b\$?' + c + r'\b', e['title'].upper())), None)
        if not coin: continue
        sym = SYM[coin]
        if sym not in SV: SV[sym] = spot_vol(sym)
        S, sig, B3 = SV[sym]; kind = 'above' if 'above' in e['title'] else 'hit'
        ms = [m for m in e.get('markets') or [] if m.get('active') and not m.get('closed') and m.get('clobTokenIds')]
        toks = []
        for m in ms: toks += json.loads(m['clobTokenIds'])[:2]
        BK = {}
        for i in range(0, len(toks), 100):
            for b in P.get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]]) or []: BK[b['asset_id']] = b
        for m in ms:
            k = strike(m.get('question')); end = m.get('endDate') or e.get('endDate')
            if not k or not end: continue
            t1 = time.mktime(time.strptime(end[:19], '%Y-%m-%dT%H:%M:%S')) - time.timezone
            tau = (t1 - now) / 3600
            if tau < 2: continue
            down = bool(re.search(r'dip|below|↓|fall|drop', m['question'], re.I))
            x = np.log(k / S); term, mx, mn = boot(B3, tau)
            if kind == 'above': pm = float((term > x).mean())
            else:
                if (not down and S >= k) or (down and S <= k): continue
                pm = float((mn <= x).mean() if down else (mx >= x).mean())
            t0, t1k = json.loads(m['clobTokenIds'])[:2]; rate = ((m.get('feeSchedule') or {}).get('rate') or 0.0)
            def best(tok):   # best ask with enough size for the stake; else next levels (avg fill price)
                lv = sorted((float(x['price']), float(x['size'])) for x in (BK.get(tok) or {}).get('asks', []))
                need = STAKE; cost = 0.0; sh = 0.0
                for p_, z in lv:
                    take = min(z, need / p_); sh += take; cost += take * p_; need -= take * p_
                    if need <= 1e-9: return cost / sh
                return np.nan
            a_yes = best(t0); a_no = best(t1k)
            cid = m['conditionId']
            if cid in st['pos']: continue
            for side, ask, q in (('NO', a_no, 1 - pm), ('YES', a_yes, pm)):
                if not (0.03 < ask < 0.97): continue
                cost = ask + rate * ask * (1 - ask)
                if q - cost > EDGE:
                    st['pos'][cid] = dict(q=m['question'], side=side, kind=kind, mdl='boot', ask=ask, cost=cost, model=round(q, 4), mkt_yes=a_yes, sym=sym, S=S, sig=sig,
                                          tau_h=round(tau, 1), t=now, end=end, slug=m.get('slug'), res=None)
                    print(time.strftime('%H:%M'), 'ENTER', kind, side, f'{ask:.3f}', 'model', f'{q:.3f}', m['question'][:70], flush=True)
                    break
    # settle
    for cid, x in st['pos'].items():
        if x['res'] is not None: continue
        try:
            m = J(get(f"https://gamma-api.polymarket.com/markets?slug={x['slug']}&closed=true"))[0]
            if m.get('closed'):
                y = json.loads(m['outcomePrices'])
                if y in (['0', '1'], ['1', '0']): yes = 1 if y[0] == '1' else 0; x['res'] = yes if x['side'] == 'YES' else 1 - yes
        except Exception: pass
def report(st):
    out = []
    for kind in ('hit', 'above'):
        for side in ('NO', 'YES'):
            xs = [x for x in st['pos'].values() if x['side'] == side and x.get('kind', 'hit') == kind]; done = [x for x in xs if x['res'] is not None]
            if not xs: continue
            pnl = sum(STAKE / x['cost'] * x['res'] - STAKE for x in done); ev = sum(STAKE / x['cost'] * x['model'] - STAKE for x in xs)
            out.append(f"{kind} {side}: {len(xs)} bets, {len(done)} settled, pnl ${pnl:+.2f}, model EV ${ev:+.2f}")
    return time.strftime('%H:%M') + ' | ' + ' | '.join(out)
if __name__ == '__main__':
    st = json.load(open(ST)) if os.path.exists(ST) else {'start': time.time(), 'pos': {}}
    while True:
        try: step(st); json.dump(st, open(ST, 'w')); print(report(st), flush=True)
        except Exception as e: print('err', repr(e), flush=True)
        time.sleep(900)

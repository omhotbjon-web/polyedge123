"""Crypto terminal ladders ("<Coin> above ___ on <date>?") and barrier markets: market vs two models.
 model N : driftless lognormal, sigma = trailing 30d hourly realised vol
 model B : block bootstrap of the last 90 days of hourly (return, high-excursion, low-excursion), 24h blocks
           -> captures fat tails, skew, vol clustering; barrier uses intrahour highs/lows like the resolution source.
All model inputs use only klines closed before the market observation time.
usage: crypto_above.py collect | eval"""
import sys, json, re, pickle, time, urllib.request, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from scipy.stats import norm
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge')
from wxhttp import get
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
OUT = '/home/user/polyedge/data/crypto_above.pkl'
SYM = {'BITCOIN': 'BTCUSDT', 'BTC': 'BTCUSDT', 'ETHEREUM': 'ETHUSDT', 'ETH': 'ETHUSDT', 'SOLANA': 'SOLUSDT', 'SOL': 'SOLUSDT', 'XRP': 'XRPUSDT'}
def coin_of(t): return next((c for c in SYM if re.search(r'\b\$?' + c + r'\b', (t or '').upper())), None)
if sys.argv[1] == 'collect':
    E = {}
    for tag in ('crypto', 'bitcoin', 'ethereum', 'solana', 'xrp', 'crypto-prices'):
        cur = None
        for _ in range(80):
            try: d = J(get(f'https://gamma-api.polymarket.com/events/keyset?closed=true&limit=500&tag_slug={tag}' + (f'&after_cursor={cur}' if cur else '')))
            except Exception: break
            evs = d.get('events') or []
            if not evs: break
            for e in evs:
                t = e.get('title') or ''
                if coin_of(t) and (re.search(r'above ___ on', t) or re.match(r'What price will .* (hit|reach)', t)): E[e['id']] = e
            cur = d.get('next_cursor')
            if not cur: break
    print('events', len(E), flush=True)
    ms = []
    for e in E.values():
        kind = 'above' if 'above' in e['title'] else 'hit'
        for m in e.get('markets') or []:
            try: y = json.loads(m['outcomePrices']); toks = json.loads(m['clobTokenIds'])
            except Exception: continue
            if y not in (['0', '1'], ['1', '0']): continue
            ms.append(dict(event=e['id'], etitle=e['title'], kind=kind, q=m.get('question'), gi=m.get('groupItemTitle'), tok=toks[0], y=1 if y[0] == '1' else 0,
                           start=m.get('startDate') or e.get('startDate'), end=m.get('endDate') or e.get('endDate'), rate=((m.get('feeSchedule') or {}).get('rate') or 0.0)))
    print('markets', len(ms), flush=True)
    def hist(m):
        for a in range(3):
            try:
                t0 = int(pd.Timestamp(m['start']).timestamp()); t1 = int(pd.Timestamp(m['end']).timestamp())
                u = f"https://clob.polymarket.com/prices-history?market={m['tok']}&startTs={t0}&endTs={t1}&fidelity=60"
                m['h'] = [(x['t'], x['p']) for x in json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'research-client'}), timeout=20).read()).get('history') or []]
                return m
            except Exception: time.sleep(1 + a)
        m['h'] = []; return m
    with ThreadPoolExecutor(8) as ex: ms = list(ex.map(hist, ms))
    pickle.dump(ms, open(OUT, 'wb')); print('saved, with history:', sum(1 for m in ms if m['h']), flush=True); sys.exit()

from bt_core import evaluate
K = {}
for s in set(SYM.values()):
    d = pd.read_pickle(f'/home/user/polyedge/data/klines_{s}.pkl').sort_values('t').reset_index(drop=True)
    d['r'] = np.log(d.close).diff(); prev = d.close.shift(1)
    d['hx'] = np.log(d.high / prev); d['lx'] = np.log(d.low / prev); d['vol'] = d.r.rolling(720, min_periods=168).std()
    K[s] = d
RNG = np.random.default_rng(0)
def boot(d, j, tau, B=2000):
    """block-bootstrap paths of tau hours from the 90 days before kline j: returns (terminal log-ret, path max, path min)"""
    lo = max(1, j - 24 * 90); R = d.r.values[lo:j + 1]; HX = d.hx.values[lo:j + 1]; LX = d.lx.values[lo:j + 1]
    n = len(R); nb = int(np.ceil(tau / 24))
    st = RNG.integers(0, n - 24, size=(B, nb))
    idx = (st[:, :, None] + np.arange(24)[None, None, :]).reshape(B, -1)[:, :tau]
    r = R[idx]; r = r - r.mean()                                      # remove sample drift (driftless, like model N)
    cum = np.cumsum(r, axis=1); prevc = np.concatenate([np.zeros((B, 1)), cum[:, :-1]], axis=1)
    return cum[:, -1], (prevc + HX[idx]).max(axis=1), (prevc + LX[idx]).min(axis=1)
def strike(q):
    m = re.search(r'\$\s?([\d,]+(?:\.\d+)?)\s*([kKmM]?)', q or '')
    return float(m.group(1).replace(',', '')) * {'k': 1e3, 'K': 1e3, 'm': 1e6, 'M': 1e6}.get(m.group(2), 1) if m else None
ms = pickle.load(open(OUT, 'rb')); rows = []
for m in ms:
    h = m.get('h') or []; c = coin_of(m['etitle'])
    if len(h) < 3 or not c: continue
    d = K[SYM[c]]; k = strike(m['q'] or m.get('gi'))
    if not k: continue
    t0 = pd.Timestamp(m['start']).timestamp(); t1 = pd.Timestamp(m['end']).timestamp()
    tt = np.array([x[0] for x in h]); pp = np.array([x[1] for x in h])
    down = bool(re.search(r'dip|below|↓|fall|drop', m['q'] or '', re.I))
    for lab, t in (('T-48h', t1 - 48 * 3600), ('T-24h', t1 - 24 * 3600), ('T-6h', t1 - 6 * 3600)) if m['kind'] == 'above' else \
                  (('f25', t0 + 0.25 * (t1 - t0)), ('f50', t0 + 0.5 * (t1 - t0)), ('f75', t0 + 0.75 * (t1 - t0))):
        if t < t0: continue
        i = np.searchsorted(tt, t) - 1
        if i < 0 or t - tt[i] > 3 * 3600: continue
        p = pp[i]; t = tt[i]
        if not (0.02 < p < 0.98): continue
        j = np.searchsorted(d.t.values, t - 3600, side='right') - 1
        if j < 24 * 30: continue
        S = d.close.iloc[j]; sig = d.vol.iloc[j]; tau = int(round((t1 - (d.t.iloc[j] + 3600)) / 3600))
        if tau < 1 or sig != sig: continue
        x = np.log(k / S)
        if m['kind'] == 'above':
            pn = 1 - norm.cdf(x / (sig * np.sqrt(tau)))
            term, _, _ = boot(d, j, tau); pb = (term > x).mean()
        else:
            j0 = np.searchsorted(d.t.values, t0)
            if (not down and d.high.iloc[j0:j + 1].max() >= k) or (down and d.low.iloc[j0:j + 1].min() <= k): continue
            pn = min(0.999, 2 * (1 - norm.cdf(abs(x) / (sig * np.sqrt(tau)))))
            _, mx, mn = boot(d, j, tau); pb = (mn <= x).mean() if down else (mx >= x).mean()
        rows.append(dict(event=m['event'], kind=m['kind'], q=m['q'], sym=SYM[c], chk=lab, p=p, pn=pn, pb=pb, y=m['y'], rate=m['rate'], tau=tau, end=str(m['end'])[:10]))
D = pd.DataFrame(rows); D.to_pickle('/home/user/polyedge/data/crypto_above_rows.pkl')
ll = lambda p, y: -(y * np.log(np.clip(p, 1e-3, 1 - 1e-3)) + (1 - y) * np.log(np.clip(1 - p, 1e-3, 1 - 1e-3)))
for kind, Z in D.groupby('kind'):
    print(f"\n===== {kind}: rows {len(Z)} markets {Z.q.nunique()} events {Z.event.nunique()} days {Z.end.nunique()}  {Z.end.min()}..{Z.end.max()}")
    print(f"logloss market {ll(Z.p, Z.y).mean():.4f} | N {ll(Z.pn, Z.y).mean():.4f} | B {ll(Z.pb, Z.y).mean():.4f} | blend mkt+B {ll((Z.p + Z.pb) / 2, Z.y).mean():.4f}")
HS = 0.01
def rep(lab, z):
    if len(z) < 30: return
    r = evaluate(z, nboot=1000)
    print(f"{lab:55s} n={r['n']:5d} ev={r['events']:4d} ROI {r['roi']:+.3f} [{r['roi_lo']:+.3f},{r['roi_hi']:+.3f}] hit {r['hit']:.3f} px {r['avg_px']:.3f}")
def bets(Z, col, thr):
    g = Z[col] - Z.p
    a = Z[g > thr].assign(price=lambda x: x.p + HS)
    b = Z[g < -thr].assign(price=lambda x: 1 - x.p + HS, y=lambda x: 1 - x.y)
    return a, b
for kind, Z in D.groupby('kind'):
    print(f'\n== {kind} bets (cost = mid + 1c):')
    for col in ('pn', 'pb'):
        for thr in (0.03, 0.05, 0.10):
            a, b = bets(Z, col, thr)
            rep(f'{kind} {col} gap>{thr} YES', a); rep(f'{kind} {col} gap<-{thr} NO', b); rep(f'{kind} {col} |gap|>{thr} both', pd.concat([a, b]))
    a, b = bets(Z, 'pb', 0.05); c = pd.concat([a, b])
    half = c.end.sort_values().iloc[len(c) // 2] if len(c) else ''
    rep(f'{kind} pb |gap|>0.05 first half', c[c.end < half]); rep(f'{kind} pb |gap|>0.05 second half', c[c.end >= half])
    for k2, g in c.groupby('sym'): rep(f'{kind} pb |gap|>0.05 {k2}', g)
    for k2, g in c.groupby('chk'): rep(f'{kind} pb |gap|>0.05 {k2}', g)

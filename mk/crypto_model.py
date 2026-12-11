"""Barrier ("hit"/"dip to") crypto markets: Polymarket price vs a first-passage model from spot + realised vol.
P(touch K before T) = 2*(1-Phi(|ln(K/S)|/(sigma*sqrt(tau))))  (driftless GBM, reflection principle).
sigma = trailing 30-day hourly realised vol (vol-of-vol ignored). Barrier already touched before t -> row dropped.
Question: does the model add information beyond the market price, and can we bet on the gap after costs?"""
import sys, re, pickle, numpy as np, pandas as pd
from scipy.stats import norm
sys.path.insert(0, '/home/user/polyedge'); from bt_core import evaluate
ms = pickle.load(open('/home/user/polyedge/data/crypto_hit.pkl', 'rb'))
SYM = {'BITCOIN': 'BTCUSDT', 'BTC': 'BTCUSDT', 'ETHEREUM': 'ETHUSDT', 'ETH': 'ETHUSDT', 'SOLANA': 'SOLUSDT', 'SOL': 'SOLUSDT', 'XRP': 'XRPUSDT'}
K = {s: pd.read_pickle(f'/home/user/polyedge/data/klines_{s}.pkl').sort_values('t').reset_index(drop=True) for s in set(SYM.values())}
for s, d in K.items():
    r = np.log(d.close).diff(); d['vol'] = r.rolling(24 * 30, min_periods=24 * 7).std()
def strike(q):
    m = re.search(r'\$\s?([\d,]+(?:\.\d+)?)\s*([kKmM]?)', q or '')
    if not m: return None
    v = float(m.group(1).replace(',', '')); v *= {'k': 1e3, 'K': 1e3, 'm': 1e6, 'M': 1e6}.get(m.group(2), 1)
    return v
rows = []
for m in ms:
    h = m.get('h') or []
    if len(h) < 5: continue
    coin = next((c for c in ('BITCOIN','BTC','ETHEREUM','ETH','SOLANA','SOL','XRP') if re.search(r'\b\$?'+c+r'\b', m['etitle'].upper())), 'OTHER'); sym = SYM.get(coin)
    if not sym: continue
    q = m['q'] or ''; k = strike(q)
    if not k: continue
    down = bool(re.search(r'dip|below|↓|fall|drop', q, re.I))
    t0 = pd.Timestamp(m['start']).timestamp(); t1 = pd.Timestamp(m['end']).timestamp()
    t0 = max(t0, h[0][0]); span = t1 - t0
    if span < 6 * 3600: continue
    d = K[sym]; tt = np.array([x[0] for x in h]); pp = np.array([x[1] for x in h])
    for f in (0.25, 0.5, 0.75):
        t = t0 + f * span; i = np.searchsorted(tt, t) - 1
        if i < 0 or t - tt[i] > 3 * 3600: continue
        p = pp[i]; t = tt[i]                                   # evaluate AT the market observation time
        if not (0.01 < p < 0.99): continue
        j = np.searchsorted(d.t.values, t - 3600, side='right') - 1   # last kline fully closed before t
        j0 = np.searchsorted(d.t.values, t0)
        if j < 1 or j0 > j: continue
        S = d.close.iloc[j]; sig = d.vol.iloc[j]
        if not sig == sig: continue
        hi = d.high.iloc[j0:j + 1].max(); lo = d.low.iloc[j0:j + 1].min()
        if (not down and hi >= k) or (down and lo <= k): continue          # already touched: not a forecast
        tau = (t1 - (d.t.iloc[j] + 3600)) / 3600; z = abs(np.log(k / S)) / (sig * np.sqrt(tau))
        pm = min(0.999, 2 * (1 - norm.cdf(z)))
        rows.append(dict(event=m['event'], q=q, sym=sym, down=down, f=f, p=p, pm=max(pm, 1e-4), y=m['y'], rate=m['rate'], tau_h=tau, z=z, end=m['end'][:10]))
D = pd.DataFrame(rows); D.to_pickle('/home/user/polyedge/data/crypto_model_rows.pkl')
print('rows', len(D), 'markets', D.q.nunique(), 'events', D.event.nunique(), D.sym.value_counts().to_dict())
ll = lambda p, y: -(y * np.log(np.clip(p, 1e-4, 1 - 1e-4)) + (1 - y) * np.log(np.clip(1 - p, 1e-4, 1 - 1e-4)))
print(f"logloss market {ll(D.p, D.y).mean():.4f}  model {ll(D.pm, D.y).mean():.4f}  50/50 blend {ll((D.p + D.pm) / 2, D.y).mean():.4f}")
D['gap'] = D.pm - D.p
D['gb'] = pd.cut(D.gap, [-1, -0.15, -0.07, -0.03, 0.03, 0.07, 0.15, 1])
print(D.groupby('gb', observed=True).agg(n=('y', 'size'), ev=('event', 'nunique'), mkt=('p', 'mean'), model=('pm', 'mean'), hit=('y', 'mean')).round(3).to_string())
HS = 0.01
def rep(lab, z):
    if len(z) < 30: return
    r = evaluate(z, nboot=1000)
    print(f"{lab:48s} n={r['n']:4d} ev={r['events']:3d} ROI {r['roi']:+.3f} [{r['roi_lo']:+.3f},{r['roi_hi']:+.3f}] hit {r['hit']:.3f} px {r['avg_px']:.3f}")
for thr in (0.03, 0.07, 0.15):
    a = D[D.gap > thr].assign(price=lambda x: x.p + HS, y=lambda x: x.y)               # model says YES underpriced
    b = D[D.gap < -thr].assign(price=lambda x: 1 - x.p + HS, y=lambda x: 1 - x.y)      # model says YES overpriced -> NO
    rep(f'gap>{thr}: buy YES', a); rep(f'gap<-{thr}: buy NO', b); rep(f'|gap|>{thr}: both', pd.concat([a, b]))
    for yr, g in pd.concat([a, b]).groupby(lambda i: pd.concat([a, b]).loc[i, 'end'][:4] if False else None): pass
D['half'] = np.where(D.end < D.end.sort_values().iloc[len(D)//2], 'first', 'second')
c = pd.concat([D[D.gap > 0.07].assign(price=lambda x: x.p + HS), D[D.gap < -0.07].assign(price=lambda x: 1 - x.p + HS, y=lambda x: 1 - x.y)])
for k, g in c.groupby('half'): rep(f'  |gap|>0.07 {k} half of period', g)
for k, g in c.groupby('f'): rep(f'  |gap|>0.07 checkpoint f={k}', g)
for k, g in c.groupby('sym'): rep(f'  |gap|>0.07 {k}', g)

import json, time, itertools, sys
import numpy as np, pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import HistGradientBoostingRegressor
T0 = time.time()
RULE = 'v13c1g10_10'
META = json.load(open('rw/v16_meta.json')); META.pop('_T0', None)
ROWS = pd.read_pickle('rw/v16_rows.pkl')
ROWS = ROWS[(ROWS.rule == RULE) & ROWS.cid.isin(list(META.keys()))].copy()
_bad = {c for c in ROWS.cid.unique() if not (META[c]['mc'] > 0 and META[c]['rate'] > 0)}
NEXCL = len(_bad)
ROWS = ROWS[~ROWS.cid.isin(_bad)].copy()
BUDGET = 1000.0
DAYS = list(range(14, 42))
H1 = list(range(14, 28)); H2 = list(range(28, 42))
SC = {'S1': dict(lat=2, h=0.01, cm=1.5), 'S2': dict(lat=5, h=0.02, cm=2.0)}
LOG = []
def out(s=''):
    print(s); LOG.append(s)
notes = []
if not (ROWS.lat == 5).any():
    SC['S2']['lat'] = 2
    notes.append('NOTE: no rows for lat=5; S2 uses lat=2 with h=0.02, cm=2.0')
FEATS = ['p7_rew','p7_inv','p7_net','p7_rng','p7_fills','p7_invmin','p7_rngmax','p7_bad','p_all_inv',
         'dlc','pme','apme','lrate','spr']

def build(sc, X=0.0):
    d = ROWS[ROWS.lat == sc['lat']].sort_values(['cid','day']).reset_index(drop=True).copy()
    rate = d.cid.map(lambda c: META[c]['rate']).astype(float)
    mc = d.cid.map(lambda c: META[c]['mc']).astype(float)
    rd = rate*d.sc/(sc['cm']*mc*rate + d.sc)
    d['rew'] = rd*d.w/1440.0
    h = sc['h']
    d['inv'] = d.cash + d.i0*(d.me - d.spr/2 - h) + d.i1*(1 - d.me - d.spr/2 - h)
    d['nfs'] = d.fills*d.N
    d['_inv0'] = d.inv/d.cap
    d['inv'] = d.inv - X*d.nfs
    d['net'] = d.rew + d.inv
    d['y_net'] = d.net/d.cap; d['y_inv'] = d.inv/d.cap
    d['_rew'] = d.rew/d.cap; d['_inv'] = d.inv/d.cap; d['_net'] = d.net/d.cap
    d['_bad'] = (d.inv < -0.03*d.cap).astype(float)
    g = d.groupby('cid')
    def roll(col, fn):
        s = g[col].shift(1)
        r = s.groupby(d.cid).rolling(7, min_periods=3)
        return getattr(r, fn)().reset_index(level=0, drop=True)
    d['p7_rew'] = roll('_rew','mean'); d['p7_inv'] = roll('_inv','mean'); d['p7_inv0'] = roll('_inv0','mean'); d['p7_net'] = roll('_net','mean')
    d['p7_rng'] = roll('rng','mean'); d['p7_fills'] = roll('fills','mean')
    d['p7_invmin'] = roll('_inv','min'); d['p7_rngmax'] = roll('rng','max'); d['p7_bad'] = roll('_bad','mean')
    s = g['_inv'].shift(1)
    d['p_all_inv'] = s.groupby(d.cid).expanding(min_periods=3).mean().reset_index(level=0, drop=True)
    d['dl'] = d.cid.map(lambda c: META[c]['days_left']) + (41 - d.day)
    d['dlc'] = d.dl.clip(0, 120)
    d['pme'] = g['me'].shift(1)
    d['apme'] = (d.pme - 0.5).abs()
    d['lrate'] = np.log(rate)
    d['spr_cur'] = d.spr
    d['spr'] = g['spr_cur'].shift(1)
    d = d.replace([np.inf, -np.inf], np.nan)
    d = d.dropna(subset=FEATS + ['y_net','y_inv']).reset_index(drop=True)
    return d

def pick(dd, score):
    idx = np.where(score > 0)[0]
    idx = idx[np.argsort(-score[idx], kind='stable')]
    cap = dd['cap'].values; tot = 0.0; sel = []
    for i in idx:
        if tot + cap[i] <= BUDGET:
            tot += cap[i]; sel.append(i)
    return sel

def day_res(dd, sel):
    if not sel: return dict(pnl=0., rew=0., inv=0., nfs=0., n=0)
    x = dd.iloc[sel]
    return dict(pnl=x.net.sum(), rew=x.rew.sum(), inv=x.inv.sum(), nfs=x.nfs.sum(), n=len(sel))

REC = None
def run(E, DD, scorefn):
    res = {}
    for day in DAYS:
        dd = DD.get(day)
        if dd is None or len(dd) == 0:
            res[day] = dict(pnl=0., rew=0., inv=0., nfs=0., n=0); continue
        sc = scorefn(day, dd)
        sel = pick(dd, sc) if sc is not None else []
        if REC is not None and sel: REC.append(dd.iloc[sel])
        res[day] = day_res(dd, sel)
    return res

def mean_pct(res, days): return 100*np.mean([res[d]['pnl'] for d in days])/BUDGET

def stats(res):
    pn = np.array([100*res[d]['pnl']/BUDGET for d in DAYS])
    rng = np.random.RandomState(0); n = len(pn); b = 5; nb = int(np.ceil(n/b))
    bm = []
    for _ in range(2000):
        st = rng.randint(0, n-b+1, nb)
        bm.append(np.concatenate([pn[s:s+b] for s in st])[:n].mean())
    lo, hi = np.percentile(bm, [5, 95])
    wk = [pn[i*7:(i+1)*7].mean() for i in range(4)]
    sinv = sum(res[d]['inv'] for d in DAYS); snfs = sum(res[d]['nfs'] for d in DAYS)
    return dict(h1=mean_pct(res,H1), h2=mean_pct(res,H2), all=pn.mean(), lo5=lo, hi95=hi,
                posw=int(sum(w > 0 for w in wk)), worst=pn.min(),
                rew=100*np.mean([res[d]['rew'] for d in DAYS])/BUDGET,
                inv=100*np.mean([res[d]['inv'] for d in DAYS])/BUDGET,
                n=np.mean([res[d]['n'] for d in DAYS]), fsh=snfs/len(DAYS),
                cps=(-100*sinv/snfs if snfs > 0 else None))

def fit_pred(E, DD, day, mk, target, cache=None):
    tr = E[E.day < day]
    if len(tr) < 300: return None
    sc = StandardScaler().fit(tr[FEATS].values)
    m = mk(); m.fit(sc.transform(tr[FEATS].values), tr[target].clip(-0.2, 0.2).values)
    return lambda dd: m.predict(sc.transform(dd[FEATS].values))

def ridge_policy(E, DD, A, target, addrew):
    def f(day, dd):
        p = fit_pred(E, DD, day, lambda: Ridge(alpha=A), target)
        if p is None: return None
        return (dd.p7_rew.values if addrew else 0) + p(dd)
    return f

def hgb_policy(E, DD, target, addrew):
    def f(day, dd):
        p = fit_pred(E, DD, day, lambda: HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=200,
                     min_samples_leaf=50, l2_regularization=1.0, random_state=0), target)
        if p is None: return None
        return (dd.p7_rew.values if addrew else 0) + p(dd)
    return f

def p0score(dd): return dd.p7_rew.values + np.minimum(0, dd.p7_inv.values)
def p1fn(dl, sp, im, rm):
    def f(day, dd):
        s = p0score(dd).copy()
        bad = (dd.dl.values < dl) | (dd.spr.values > sp) | (dd.p7_invmin.values < im) | (dd.p7_rngmax.values > rm)
        s[bad] = -1
        return s
    return f


rnd_ = None
def rnd(o):
    if isinstance(o, dict): return {k: rnd(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [rnd(v) for v in o]
    if isinstance(o, (float, np.floating)): return round(float(o), 4)
    if isinstance(o, np.integer): return int(o)
    return o
cols = ['policy','params','h1','h2','all','lo5','hi95','posw','worst','rew','inv','n','fsh','c/share']
def fmt(name, par, s):
    f = lambda x, p=3: 'None' if x is None else f"{x:.{p}f}"
    return ' | '.join([name, par, f(s['h1']), f(s['h2']), f(s['all']), f(s['lo5']), f(s['hi95']), str(s['posw']),
                       f(s['worst']), f(s['rew']), f(s['inv']), f(s['n'],1), f(s['fsh'],1), f(s['cps'],2)])
hdr = (f"v17 selection walk-forward: rule={RULE}, budget={BUDGET:.0f}, eval days 14..41 (h1 14-27, h2 28-41), daily rebalance, "
       f"S1={SC['S1']} only; extra adverse cost X in (0.0,0.02,0.04) $/share applied to inv (features, targets, results); "
       f"P1/P6 skipped; P4/P5 refit every day. features: no META mid/wide/mc (leak); uses previous-day mid. "
       f"cids excluded for mc<=0 or rate<=0: {NEXCL}")
out(hdr)
RES = {'header': hdr, 'excluded_cids': NEXCL, 'X': {}}
for X in [0.0, 0.02, 0.04]:
    E = build(SC['S1'], X); DD = {d: g.reset_index(drop=True) for d, g in E.groupby('day')}
    def choose_alpha(target, addrew):
        best = None
        for A in [1, 10, 100]:
            v = mean_pct(run(E, DD, ridge_policy(E, DD, A, target, addrew)), H1)
            if best is None or v > best[0]: best = (v, A)
        return best[1]
    A2 = choose_alpha('y_net', False); A3 = choose_alpha('y_inv', True)
    pol = [
     ('P0 mix7', 'p7_rew+min(0,p7_invX)', lambda: run(E, DD, lambda d, dd: p0score(dd))),
     ('P0u mix7_naive', 'p7_rew+min(0,p7_inv unadjusted)', lambda: run(E, DD, lambda d, dd: dd.p7_rew.values + np.minimum(0, dd.p7_inv0.values))),
     ('P2 ridge_net', f"A={A2}", lambda: run(E, DD, ridge_policy(E, DD, A2, 'y_net', False))),
     ('P3 ridge_inv+rew', f"A={A3}", lambda: run(E, DD, ridge_policy(E, DD, A3, 'y_inv', True))),
     ('P4 hgb_net', 'depth3 lr.05 it200', lambda: run(E, DD, hgb_policy(E, DD, 'y_net', False))),
     ('P5 hgb_inv+rew', 'depth3 lr.05 it200', lambda: run(E, DD, hgb_policy(E, DD, 'y_inv', True))),
    ]
    out(); out(f"S1, extra adverse cost X = {X} $/share"); out(' | '.join(cols))
    RES['X'][str(X)] = {}
    for name, par, fn in pol:
        s = stats(fn()); out(fmt(name, par, s)); RES['X'][str(X)][name] = dict(params=par, **s)
rt = time.time() - T0
out(); out(f"runtime: {rt:.1f}s"); RES['runtime_s'] = rt
open('rw/v17_eval.log', 'w').write('\n'.join(LOG) + '\n')
json.dump(rnd(RES), open('rw/v17_result.json', 'w'), indent=1)

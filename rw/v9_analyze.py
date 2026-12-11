import json, pandas as pd, numpy as np
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 50)
B = '/home/user/polyedge/rw/'
R = pd.read_pickle(B + 'v9_rows.pkl'); meta = json.load(open(B + 'v9_meta.json'))
R['vk'] = R.Dm.astype(str) + '|' + R.Nm.astype(str) + '|' + R.capm.astype(str) + '|' + R.W.astype(str)
R['tot'] = R.rew + R.inv_bid
# (a)
rows = []
for vk, g in R.groupby('vk'):
    o = dict(vk=vk)
    for w in 'AB':
        x = g[g.win == w]
        if not len(x): o.update({f'net{w}': np.nan, f'inv{w}': np.nan, f'rew{w}': np.nan, f'fills{w}': 0}); continue
        cap = x.cap.sum(); d = x.days.iloc[0]
        o[f'net{w}'] = 100 * x.tot.sum() / cap / d; o[f'inv{w}'] = 100 * x.inv_bid.sum() / cap / d
        o[f'rew{w}'] = 100 * x.rew.sum() / cap / d; o[f'fills{w}'] = int(x.fills.sum())
    rows.append(o)
U = pd.DataFrame(rows); U['minAB'] = U[['netA', 'netB']].min(axis=1)
U = U.sort_values('minAB', ascending=False)
cols = ['vk', 'netA', 'netB', 'invA', 'invB', 'rewA', 'rewB', 'fillsA', 'fillsB', 'minAB']
U = U[cols]

def pick(df):
    used = 0; ids = []
    for r in df.itertuples():
        if used + r.cap <= 1000: used += r.cap; ids.append(r.cid)
    return ids
def ev(x):
    if not len(x): return None
    used = x.cap.sum(); d = x.days.iloc[0]
    return dict(net_pct=100 * x.tot.sum() / used / d, rew_pct=100 * x.rew.sum() / used / d, inv_pct=100 * x.inv_bid.sum() / used / d,
                fills=int(x.fills.sum()), n=len(x), worst=float(x.tot.min()), pos_share=float((x.tot > 0).mean()))
def sh(r):
    m = meta[r.cid]; sc = r.N * ((m['v'] - r.D) / m['v']) ** 2
    return sc / (m['mc'] * m['rate'] + sc)
def select(vk, g, allowed=None):
    A_ = g[g.win == 'A'].copy(); Bw = g[g.win == 'B'].set_index('cid')
    if allowed is not None: A_ = A_[A_.cid.isin(allowed)]
    if not len(A_) or not len(Bw): return None
    A_['score'] = (A_.rew + np.minimum(0, A_.inv_bid)) / A_.cap / A_.days
    A_ = A_[A_.score > 0].sort_values('score', ascending=False)
    A_['share'] = [sh(r) for r in A_.itertuples()]
    ids = [c for c in pick(A_) if c in Bw.index]
    e = ev(Bw.loc[ids]) if ids else None
    if e is None: return None
    ids2 = [c for c in pick(A_[A_.share <= 0.5]) if c in Bw.index]
    e2 = ev(Bw.loc[ids2]) if ids2 else None
    e['vk'] = vk; e['net_safe'] = e2['net_pct'] if e2 else np.nan; e['n_safe'] = e2['n'] if e2 else 0
    return e
# (b)
out = []
for vk, g in R.groupby('vk'):
    e = select(vk, g)
    if e: out.append(e)
S = pd.DataFrame(out)[['vk', 'net_pct', 'rew_pct', 'inv_pct', 'fills', 'n', 'worst', 'pos_share', 'net_safe', 'n_safe']].sort_values('net_pct', ascending=False)
print('== (a) universe top 25'); print(U.head(25).to_string(index=False))
print('== (b) selected top 25'); print(S.head(25).to_string(index=False))
bl = ['a0.03|1|3.0|1', 'a0.01|1|3.0|1']
print('== (c) baseline'); print(U[U.vk.isin(bl)].to_string(index=False)); print(S[S.vk.isin(bl)].to_string(index=False))
# (d) per-market best variant
RA = R[R.win == 'A'].copy(); RB = R[R.win == 'B'].set_index(['cid', 'vk'])
RA['score'] = (RA.rew + np.minimum(0, RA.inv_bid)) / RA.cap / RA.days
RA['share'] = [sh(r) for r in RA.itertuples()]
def permarket(df):
    best = df.loc[df.groupby('cid').score.idxmax()]
    best = best[best.score > 0].sort_values('score', ascending=False)
    ids = pick(best); rows_ = []
    for r in best[best.cid.isin(ids)].itertuples():
        if (r.cid, r.vk) in RB.index: rows_.append(RB.loc[(r.cid, r.vk)])
    return ev(pd.DataFrame(rows_)) if rows_ else None
d_all = permarket(RA); d_safe = permarket(RA[RA.share <= 0.5])
print('== (d) per-market best variant'); print('all :', d_all); print('safe:', d_safe)
# (e) vol filter
vols = [m['vol'] for m in meta.values() if m['vol'] == m['vol']]
med = float(np.median(vols)); lowvol = {c for c, m in meta.items() if m['vol'] <= med}
top1 = S.vk.iloc[0]
vf = {}
for vk in bl + [top1]:
    e = select(vk, R[R.vk == vk], allowed=lowvol)
    vf[vk] = e; print('== (e) vol filter', vk, 'median vol', med, 'net_pct', e['net_pct'] if e else None)
json.dump(dict(universe=U.to_dict('records'), selected=S.to_dict('records'),
               baseline=dict(universe=U[U.vk.isin(bl)].to_dict('records'), selected=S[S.vk.isin(bl)].to_dict('records')),
               permarket=dict(all=d_all, safe=d_safe), volfilter=vf),
          open(B + 'v9_result.json', 'w'), default=float)

# (f) per-market window B, baseline a0.02|1|3.0|1
X = R[(R.win == 'B') & (R.vk == 'a0.02|1|3.0|1')].copy()
X['q'] = X.cid.map(lambda c: meta[c]['q'][:60]); X['mid'] = X.cid.map(lambda c: meta[c]['mid']); X['s'] = X.rew + X.inv_bid
X = X.sort_values('s', ascending=False)[['cid', 'q', 'mid', 'rew', 'inv_bid', 'fills', 's']]
print('== (f) per-market window B a0.02|1|3.0|1: top 10'); print(X.head(10).to_string(index=False))
print('== bottom 10'); print(X.tail(10).to_string(index=False))

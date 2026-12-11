import json, pandas as pd, numpy as np
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 50)
B = '/home/user/polyedge/rw/'
R = pd.read_pickle(B + 'v6_rows.pkl'); meta = json.load(open(B + 'v6_meta.json'))
R['vk'] = R.D.astype(str) + '|' + R.Du.astype(str) + '|' + R.G.astype(str) + '|' + R.L.astype(str) + '|' + R.hmode.astype(str)
R['tot'] = R.rew + R.inv_bid
# (a)
rows = []
for vk, g in R.groupby('vk'):
    o = dict(vk=vk)
    for w in 'AB':
        x = g[g.win == w]
        if not len(x): o.update({f'net{w}': np.nan, f'inv{w}': np.nan, f'rew{w}': np.nan, f'fills{w}': 0, f'med{w}': np.nan}); continue
        cap = x.cap.sum(); d = x.days.iloc[0]
        o[f'net{w}'] = 100 * x.tot.sum() / cap / d; o[f'inv{w}'] = 100 * x.inv_bid.sum() / cap / d
        o[f'rew{w}'] = 100 * x.rew.sum() / cap / d; o[f'fills{w}'] = int(x.fills.sum())
        o[f'med{w}'] = float((100 * x.tot / x.cap / x.days).median())
    rows.append(o)
U = pd.DataFrame(rows); U['minAB'] = U[['netA', 'netB']].min(axis=1)
U = U.sort_values('minAB', ascending=False)
cols = ['vk', 'netA', 'netB', 'invA', 'invB', 'rewA', 'rewB', 'fillsA', 'fillsB', 'medA', 'medB', 'minAB']
U = U[cols]
# (b)
def share(cid, D):
    m = meta[cid]; sc = m['mn'] * 0 if False else None
    return None
out = []
for vk, g in R.groupby('vk'):
    A_ = g[g.win == 'A'].copy(); Bw = g[g.win == 'B'].set_index('cid')
    if not len(A_) or not len(Bw): continue
    A_['score'] = (A_.rew + np.minimum(0, A_.inv_bid)) / A_.cap / A_.days
    A_ = A_[A_.score > 0].sort_values('score', ascending=False)
    D = float(vk.split('|')[0])
    def pick(df):
        used = 0; ids = []
        for r in df.itertuples():
            if used + r.cap <= 1000: used += r.cap; ids.append(r.cid)
        return ids
    def ev(ids):
        ids = [c for c in ids if c in Bw.index]
        if not ids: return None
        x = Bw.loc[ids]; used = x.cap.sum(); d = x.days.iloc[0]
        return dict(net_pct=100 * x.tot.sum() / used / d, rew_pct=100 * x.rew.sum() / used / d, inv_pct=100 * x.inv_bid.sum() / used / d,
                    fills=int(x.fills.sum()), n=len(ids), worst=float(x.tot.min()), pos_share=float((x.tot > 0).mean()))
    ids = pick(A_); e = ev(ids)
    if e is None: continue
    def sh(r):
        m = meta[r.cid]; sc = r.N * ((m['v'] - D) / m['v']) ** 2
        return sc / (m['mc'] * m['rate'] + sc)
    A_['share'] = [sh(r) for r in A_.itertuples()]
    ids2 = pick(A_[A_.share <= 0.5]); e2 = ev(ids2)
    e['vk'] = vk; e['net_safe'] = e2['net_pct'] if e2 else np.nan; e['n_safe'] = e2['n'] if e2 else 0
    out.append(e)
S = pd.DataFrame(out)[['vk', 'net_pct', 'rew_pct', 'inv_pct', 'fills', 'n', 'worst', 'pos_share', 'net_safe', 'n_safe']].sort_values('net_pct', ascending=False)
print('== (a) universe top 25'); print(U.head(25).to_string(index=False))
print('== (b) selected top 25'); print(S.head(25).to_string(index=False))
bl = ['0.03|0.01|2.0|10|0', '0.03|0.01|2.0|10|1']
print('== (c) baseline'); print(U[U.vk.isin(bl)].to_string(index=False)); print(S[S.vk.isin(bl)].to_string(index=False))
json.dump(dict(universe=U.to_dict('records'), selected=S.to_dict('records'),
               baseline=dict(universe=U[U.vk.isin(bl)].to_dict('records'), selected=S[S.vk.isin(bl)].to_dict('records'))),
          open(B + 'v6_result.json', 'w'), default=float)

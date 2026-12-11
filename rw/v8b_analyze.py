import json
import numpy as np, pandas as pd
B = '/home/user/polyedge/rw/'
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 50)
R = pd.read_pickle(B + 'v8_rows.pkl')
R['tot'] = R.rew + R.inv_bid
R['score'] = (R.rew + np.minimum(0, R.inv_bid)) / R.cap / R.days
R['rewp'] = 100 * R.rew / R.cap / R.days
R['invp'] = 100 * R.inv_bid / R.cap / R.days


def pick(df, budget=1000, key='score'):
    used = 0.0; ids = []
    for r in df[df[key] > 0].sort_values(key, ascending=False).itertuples():
        if used + r.cap <= budget:
            used += r.cap; ids.append(r.cid)
    return ids


def ev(rows):
    if len(rows) == 0: return dict(net_pct=np.nan, rew_pct=np.nan, inv_pct=np.nan, n=0, fills=0, pos_share=np.nan, worst=np.nan)
    d = rows.days.mean(); c = rows.cap.sum()
    return dict(net_pct=100 * rows.tot.sum() / c / d, rew_pct=100 * rows.rew.sum() / c / d, inv_pct=100 * rows.inv_bid.sum() / c / d,
                n=len(rows), fills=int(rows.fills.sum()), pos_share=float((rows.tot > 0).mean()), worst=float(rows.tot.min()))


variants = {
    'base': lambda S: S,
    'spr<=0.03': lambda S: S[S.sprm <= 0.03],
    'spr<=0.04': lambda S: S[S.sprm <= 0.04],
    'spr<=0.05': lambda S: S[S.sprm <= 0.05],
    'spr<=0.06': lambda S: S[S.sprm <= 0.06],
    'spr<=0.02': lambda S: S[S.sprm <= 0.02],
    'spr<=0.015': lambda S: S[S.sprm <= 0.015],
    'spr<=0.02,on>=0.5': lambda S: S[(S.sprm <= 0.02) & (S.onfrac >= 0.5)],
    'inv>=0': lambda S: S[S.inv_bid >= 0],
    'spr<=0.02,inv>=0': lambda S: S[(S.sprm <= 0.02) & (S.inv_bid >= 0)],
}
out = {}
for rule in ('v5', 'v4'):
    Rr = R[R.rule == rule]; rows = []
    for name, f in variants.items():
        d = {'variant': name}; nets = []; invs = []; rews = []; worsts = []; caps = []
        for k in (2, 3, 4):
            S = Rr[Rr.wk == k]; N1 = Rr[Rr.wk == k + 1]
            sel = N1[N1.cid.isin(pick(f(S)))]; e = ev(sel); d[f'cap_{k}'] = sel.cap.sum(); caps.append(sel.cap.sum())
            d[f'net_{k}'] = e['net_pct']; d[f'inv_{k}'] = e['inv_pct']; d[f'n_{k}'] = e['n']
            nets.append(e['net_pct']); invs.append(e['inv_pct']); rews.append(e['rew_pct']); worsts.append(e['worst'])
        d['mean_net'] = np.nanmean(nets); d['mean_inv'] = np.nanmean(invs); d['mean_rew'] = np.nanmean(rews); d['mean_cap'] = np.mean(caps); d['worst'] = np.nanmin(worsts)
        rows.append(d)
    T = pd.DataFrame(rows).set_index('variant')
    print(f'\n===== {rule} =====\n' + T.round(2).to_string())
    out[rule] = T.reset_index().to_dict('records')
s = R[(R.rule == 'v5') & (R.wk == 5)].sprm
print('\nsprm distribution, v5 wk 5'); print(s.describe().round(4).to_string())
q = s.quantile([0.25, 0.5, 0.75, 0.9]); print(q.round(4).to_string())
out['sprm_wk5'] = dict(describe=s.describe().to_dict(), q=q.to_dict())
json.dump(out, open(B + 'v8b_result.json', 'w'), default=float)

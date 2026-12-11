"""Analyze v8_rows.pkl: weekly walk-forward of v5 / v4 rules."""
import json, sys
sys.path.insert(0, '/home/user/polyedge/rw')
import numpy as np, pandas as pd
B = '/home/user/polyedge/rw/'
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 50)
R = pd.read_pickle(B + 'v8_rows.pkl')
R['tot'] = R.rew + R.inv_bid
R['score'] = (R.rew + np.minimum(0, R.inv_bid)) / R.cap / R.days
R['netp'] = 100 * R.tot / R.cap / R.days
R['rew_pct'] = 100 * R.rew / R.cap / R.days
R['inv_pct'] = 100 * R.inv_bid / R.cap / R.days


def pick(df, budget=1000):
    used = 0.0; ids = []
    for r in df[df.score > 0].sort_values('score', ascending=False).itertuples():
        if used + r.cap <= budget: used += r.cap; ids.append(r.cid)
    return ids


def ev(rows):
    if len(rows) == 0: return dict(net_pct=np.nan, rew_pct=np.nan, inv_pct=np.nan, n=0, fills=0, pos_share=np.nan, worst=np.nan)
    d = rows.days.mean(); c = rows.cap.sum()
    return dict(net_pct=100 * rows.tot.sum() / c / d, rew_pct=100 * rows.rew.sum() / c / d, inv_pct=100 * rows.inv_bid.sum() / c / d,
                n=len(rows), fills=int(rows.fills.sum()), pos_share=float((rows.tot > 0).mean()), worst=float(rows.tot.min()))


out = {}
for rule in ('v5', 'v4'):
    Rr = R[R.rule == rule]; res = {}
    print(f'\n===== {rule} =====')
    t1 = pd.DataFrame([dict(wk=w, **ev(Rr[Rr.wk == w])) for w in sorted(Rr.wk.unique())])[['wk', 'n', 'net_pct', 'rew_pct', 'inv_pct', 'fills']]
    print('(1) per-week universe'); print(t1.round(3).to_string(index=False)); res['weekly'] = t1.to_dict('records')
    folds = []
    for k in range(5):
        S = Rr[Rr.wk == k]; N1 = Rr[Rr.wk == k + 1]
        ids = pick(S); e = ev(N1[N1.cid.isin(ids)])
        ids2 = pick(S[S.share <= 0.5]); e2 = ev(N1[N1.cid.isin(ids2)])
        row = dict(fold=k, sel_net=e['net_pct'], sel_rew=e['rew_pct'], sel_inv=e['inv_pct'], sel_n=e['n'], sel_pos=e['pos_share'],
                   safe_net=e2['net_pct'], safe_n=e2['n'], two_net=np.nan, two_n=0, uni_net=ev(N1)['net_pct'])
        if k >= 1:
            P = Rr[Rr.wk == k - 1][['cid', 'score']].rename(columns={'score': 's_prev'})
            T = S.merge(P, on='cid'); T['score'] = (T.score + T.s_prev) / 2
            ids3 = pick(T); e3 = ev(N1[N1.cid.isin(ids3)])
            row['two_net'] = e3['net_pct']; row['two_n'] = e3['n']
        folds.append(row)
    t2 = pd.DataFrame(folds)
    print('(2) rolling selection'); print(t2.round(3).to_string(index=False))
    print('mean over folds:'); print(t2.drop(columns='fold').mean().round(3).to_string())
    res['folds'] = t2.to_dict('records'); res['folds_mean'] = t2.drop(columns='fold').mean().to_dict()
    pairs = []
    for k in range(5):
        a = Rr[Rr.wk == k].set_index('cid'); b = Rr[Rr.wk == k + 1].set_index('cid'); ix = a.index.intersection(b.index)
        a = a.loc[ix]; b = b.loc[ix]
        pairs.append(pd.DataFrame(dict(score=a.score, rew_pct=a.rew_pct, inv_pct=a.inv_pct, vol=a.vol, tvolN=a.tvol / a.N, ntr=a.ntr, share=a.share,
                                       dmid=(a.midm - 0.5).abs(), sprm=a.sprm, onfrac=a.onfrac, fills=a.fills, t_netp=b.netp, t_inv=b.inv_pct, p_netp=a.netp, p_inv=a.inv_pct)))
    Pp = pd.concat(pairs)
    feats = ['score', 'rew_pct', 'inv_pct', 'vol', 'tvolN', 'ntr', 'share', 'dmid', 'sprm', 'onfrac', 'fills']
    cr = pd.DataFrame({'vs_netp': [Pp[f].corr(Pp.t_netp, method='spearman') for f in feats], 'vs_inv': [Pp[f].corr(Pp.t_inv, method='spearman') for f in feats]}, index=feats)
    cr = cr.reindex(cr.vs_netp.abs().sort_values(ascending=False).index)
    print(f'(3) feature Spearman vs next-week targets, n pairs = {len(Pp)}'); print(cr.round(3).to_string())
    res['features'] = cr.to_dict('index'); res['n_pairs'] = len(Pp)
    pers = dict(netp=Pp.p_netp.corr(Pp.t_netp, method='spearman'), inv_pct=Pp.p_inv.corr(Pp.t_inv, method='spearman'))
    print('(4) persistence', {k: round(v, 3) for k, v in pers.items()}); res['persistence'] = pers
    out[rule] = res
json.dump(out, open(B + 'v8_result.json', 'w'), default=float)

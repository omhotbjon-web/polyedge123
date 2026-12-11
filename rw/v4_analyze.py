"""Walk-forward evaluation of reward selection rules on rw/v4_rows.pkl (see rw/v4_research.py).
Every rule sees window A (days 1-7) only, fills a $1000 budget (max 10% per market), and is scored on window B (days 8-14)."""
import json, sys
import numpy as np, pandas as pd
def VK(s): d, p, b, st = s.split('|'); return float(d), float(p), bool(int(b)), float(st)
B = '/home/user/polyedge/rw/'
R = pd.read_pickle(B + 'v4_rows.pkl'); META = json.load(open(B + 'v4_meta.json'))
R['vk'] = [f'{d}|{p}|{int(b)}|{s}' for d, p, b, s in zip(R.D, R.ph, R.pb, R.stab)]
A = R[R.win == 'A'].set_index(['cid', 'vk']); Bw = R[R.win == 'B'].set_index(['cid', 'vk'])
both = A.index.intersection(Bw.index); A = A.loc[both]; Bw = Bw.loc[both]
A['score'] = (A.rew + A.inv_bid.clip(upper=0)) / A.cap / A.days
A['scoreN'] = (A.rew + A.inv_bid) / A.cap / A.days
A['rdc'] = A.rd / A.cap
BUD = 1000; MAXF = 0.10


def evaluate(picks, name):
    """picks: list of (cid, vk) in priority order"""
    used = 0; got = []
    for cid, vk in picks:
        cap = A.loc[(cid, vk)].cap
        if used + cap > BUD: continue
        used += cap; got.append((cid, vk))
    if not got: return dict(rule=name, n=0)
    b = Bw.loc[got]; days = b.days.iloc[0]
    return dict(rule=name, n=len(got), cap=round(used), rew_pct=round(100 * b.rew.sum() / used / days, 3),
                inv_pct=round(100 * b.inv_bid.sum() / used / days, 3), net_pct=round(100 * (b.rew.sum() + b.inv_bid.sum()) / used / days, 3),
                net_mid_pct=round(100 * (b.rew.sum() + b.inv_mid.sum()) / used / days, 3), fills=int(b.fills.sum()),
                worst=round(float((b.rew + b.inv_bid).min()), 2), pos_share=round(float(((b.rew + b.inv_bid) > 0).mean()), 2))


def best_per_market(df, col, filt=None):
    d = df if filt is None else df[filt(df)]
    i = d.groupby(level='cid')[col].idxmax()
    best = d.loc[i.values]
    return best.sort_values(col, ascending=False)


out = []
base = next(v for v in R.vk.unique() if VK(v) == (0.02, 0.0, False, 0.03))
a0 = A.xs(base, level='vk', drop_level=False)
out.append(evaluate(list(a0.sort_values('rdc', ascending=False).index), 'naiv: hoyest belonning/$ (D2c, ingen pause)'))
c = best_per_market(A, 'score', lambda d: (d.index.get_level_values('vk').map(lambda v: VK(v)[1] == 0 and VK(v)[3] == 0.03)))
out.append(evaluate([i for i in c.index if c.loc[i].score > 0], 'combo-regel: beste D, score>0 (ingen pause)'))
c = best_per_market(A, 'score')
out.append(evaluate([i for i in c.index if c.loc[i].score > 0], 'combo + fri variant per marked (D/pause/stab), score>0'))
c = best_per_market(A, 'scoreN')
out.append(evaluate([i for i in c.index if c.loc[i].scoreN > 0], 'netto i vindu A>0, fri variant'))
# one global variant chosen on window A aggregate (top-60 markets by its own score)
agg = []
for vk, g in A.groupby(level='vk'):
    g = g.sort_values('score', ascending=False); g = g[g.score > 0]
    cum = g.cap.cumsum(); g = g[cum <= BUD]
    if len(g): agg.append((vk, (g.rew.sum() + g.inv_bid.sum()) / g.cap.sum() / g.days.iloc[0]))
agg.sort(key=lambda x: -x[1]); gv = agg[0][0]
g = A.xs(gv, level='vk', drop_level=False).sort_values('score', ascending=False)
out.append(evaluate([i for i in g.index if g.loc[i].score > 0], f'en global variant valgt i A: D={VK(gv)[0]} pause={VK(gv)[1]}h begge={VK(gv)[2]} stab={VK(gv)[3]}'))
# calm filter + no fills in A
vol = pd.Series({k: v['vol'] for k, v in META.items()}); vmed = vol.median()
c = best_per_market(A, 'score', lambda d: d.index.get_level_values('cid').map(lambda x: vol.get(x, 9) <= vmed))
out.append(evaluate([i for i in c.index if c.loc[i].score > 0], 'combo + fri variant + rolige markeder (vol <= median)'))
c = best_per_market(A, 'score', lambda d: d.fills == 0)
out.append(evaluate([i for i in c.index if c.loc[i].score > 0], 'fri variant, bare markeder/varianter uten fills i A'))
# share guard: our share of the pool <= 50 %
def share(cid, vk):
    m = META[cid]; N = A.loc[(cid, vk)].N; sc = N * ((m['v'] - VK(vk)[0]) / m['v']) ** 2; return sc / (m['mc'] * m['rate'] + sc)
c = best_per_market(A, 'score'); c = c[[share(*i) <= 0.5 for i in c.index]]
out.append(evaluate([i for i in c.index if c.loc[i].score > 0], 'fri variant + andel av potten <= 50%'))
# per-variant table (all markets with score>0 under that variant)
pv = []
for vk, g in A.groupby(level='vk'):
    g = g.sort_values('score', ascending=False)
    e = evaluate([i for i in g.index if g.loc[i].score > 0], str(vk)); e['A_pct'] = round(100 * dict(agg).get(vk, np.nan), 3); pv.append(e)
# oracle (upper bound, uses window B!)
Bw['sB'] = (Bw.rew + Bw.inv_bid) / Bw.cap / Bw.days
o = Bw.loc[Bw.groupby(level='cid').sB.idxmax().values].sort_values('sB', ascending=False)
picks = [i for i in o.index if o.loc[i].sB > 0]
out.append(evaluate(picks, 'ORAKEL (ser fasit i B - bare referanse)'))
T = pd.DataFrame(out); P = pd.DataFrame(pv).sort_values('net_pct', ascending=False)
pd.set_option('display.width', 250)
print(T.to_string(index=False)); print(); print('per variant (alle markeder med score>0 i A):'); print(P.to_string(index=False))
json.dump(dict(rules=out, variants=pv), open(B + 'v4_result.json', 'w'), default=str, indent=1)

"""Reward v14 analysis: walk-forward market rotation policies + predictability."""
import json, numpy as np, pandas as pd
from scipy.stats import spearmanr
B = '/home/user/polyedge/rw/'
ALL = pd.read_pickle(B + 'v14_rows.pkl')
BUDGET = 1000.0
DAYS = list(range(7, 42))
WEEKS = [(7, 13), (14, 20), (21, 27), (28, 34), (35, 41)]
OUT = {}


def analyze(rule):
    R = ALL[ALL.rule == rule].copy(); R['net'] = R.rew + R.inv_bid
    net = {}; rew = {}; inv = {}; rng = {}; fills = {}; move = {}; cap = {}; cdays = {}
    for r in R.sort_values(['cid', 'day']).itertuples():
        k = (r.cid, r.day)
        net[k] = r.net; rew[k] = r.rew; inv[k] = r.inv_bid; rng[k] = r.rng; fills[k] = r.fills; move[k] = r.move
        cap.setdefault(r.cid, r.cap); cdays.setdefault(r.cid, set()).add(r.day)
    cids = sorted(cap)

    def window(c, d, L):
        return [x for x in range(d - L, d) if x in cdays[c]]

    def score(c, d, sc, L):
        w = window(c, d, L)
        if len(w) < max(1, L // 2): return None
        mr = np.mean([rew[(c, x)] for x in w]); mi = np.mean([inv[(c, x)] for x in w]); mn = np.mean([net[(c, x)] for x in w])
        if sc == 'rew': return mr / cap[c]
        if sc == 'net': return mn / cap[c]
        return (mr + min(0, mi)) / cap[c]

    def greedy(cands, held_used=0.0):
        out = []; used = held_used
        for c in cands:
            if used + cap[c] <= BUDGET: out.append(c); used += cap[c]
        return out

    def select(d, sc, L, exclude=set()):
        sl = []
        for c in cids:
            if c in exclude: continue
            s = score(c, d, sc, L)
            if s is not None and s > 0: sl.append((-s, c))
        return greedy([c for _, c in sorted(sl)])

    def evalday(S, d):
        pn = pr = pi = 0.0; n = 0
        for c in S:
            if (c, d) in net:
                pn += net[(c, d)]; pr += rew[(c, d)]; pi += inv[(c, d)]; n += 1
        return 100 * pn / BUDGET, 100 * pr / BUDGET, 100 * pi / BUDGET, n

    res = {}
    def record(name, sets, turns):
        ev = [evalday(sets[d], d) for d in DAYS]
        pct = np.array([e[0] for e in ev])
        res[name] = dict(mean=float(pct.mean()), weeks=[float(pct[a - 7:b - 7 + 1].mean()) for a, b in WEEKS], worst=float(pct.min()),
                         p05=float(np.percentile(pct, 5)), rew=float(np.mean([e[1] for e in ev])), inv=float(np.mean([e[2] for e in ev])),
                         n=float(np.mean([e[3] for e in ev])), turn=float(np.mean([turns[d] for d in DAYS])))

    def from_selects(fn):
        sets = {}; turns = {}; prev = None
        for d in DAYS:
            S = fn(d, prev)
            sets[d] = S; turns[d] = 0 if (prev is None or d == 7) else len(set(S) - set(prev)); prev = S
        return sets, turns

    for sc, nm in (('mix', 'static_mix7'), ('rew', 'static_rew7')):
        S0 = select(7, sc, 7)
        record(nm, *from_selects(lambda d, prev, S0=S0: S0))
    for sc in ('rew', 'net', 'mix'):
        def wk(d, prev, sc=sc): return select(d, sc, 7) if (d in (7, 14, 21, 28, 35) or prev is None) else prev
        record(f'weekly_{sc}7', *from_selects(wk))
        for L in (3, 7, 14):
            record(f'daily_{sc}{L}', *from_selects(lambda d, prev, sc=sc, L=L: select(d, sc, L)))

    def drop_policy(k, sc):
        held = {}; ban = {}; sets = {}; turns = {}
        for c in select(7, sc, 7): held[c] = 7
        sets[7] = list(held); turns[7] = 0
        for d in range(8, 42):
            for c in list(held):
                ds = [x for x in range(held[c], d) if (c, x) in net]
                cum = sum(net[(c, x)] for x in ds)
                if len(ds) >= 2 and cum < k * cap[c]:
                    del held[c]; ban[c] = d + 7
            banned = {c for c, u in ban.items() if d < u}
            used = sum(cap[c] for c in held); t = 0
            for c in select(d, sc, 7, exclude=set(held) | banned):
                if used + cap[c] <= BUDGET: held[c] = d; used += cap[c]; t += 1
            sets[d] = list(held); turns[d] = t
        return sets, turns
    for k in (0.0, -0.01, -0.03):
        record(f'drop_{k}', *drop_policy(k, 'mix'))
        record(f'droprew_{k}', *drop_policy(k, 'rew'))

    def orc(d, prev):
        sl = sorted((-net[(c, d)] / cap[c], c) for c in cids if (c, d) in net and net[(c, d)] > 0)
        return greedy([c for _, c in sl])
    record('oracle', *from_selects(orc))

    names = sorted([n for n in res if n != 'oracle'], key=lambda n: -res[n]['mean']) + ['oracle']
    print(f'=== rule {rule} ===')
    print(f"{'policy':<16}{'mean':>8}{'w1':>8}{'w2':>8}{'w3':>8}{'w4':>8}{'w5':>8}{'worst':>8}{'p05':>8}{'rew':>8}{'inv':>8}{'n':>8}{'turn':>8}")
    for n in names:
        x = res[n]
        print(f"{n:<16}{x['mean']:8.3f}" + ''.join(f'{w:8.3f}' for w in x['weeks']) + f"{x['worst']:8.3f}{x['p05']:8.3f}{x['rew']:8.3f}{x['inv']:8.3f}{x['n']:8.3f}{x['turn']:8.3f}")
    OUT[rule] = res

    print('--- predictability ---')
    recs = []
    for c in cids:
        for d in DAYS:
            if (c, d) not in net: continue
            cp = cap[c]
            f = dict(rew7=score(c, d, 'rew', 7), net7=score(c, d, 'net', 7), net3=score(c, d, 'net', 3))
            w = window(c, d, 7)
            f['inv7'] = np.mean([inv[(c, x)] for x in w]) / cp if len(w) >= max(1, 7 // 2) else None
            p = (c, d - 1); ok = p in net
            f['inv1'] = inv[p] / cp if ok else None
            f['rng1'] = rng[p] if ok else None; f['fills1'] = fills[p] if ok else None; f['move1'] = move[p] if ok else None
            f.update(t_net=net[(c, d)] / cp, t_rew=rew[(c, d)] / cp, t_inv=inv[(c, d)] / cp)
            recs.append(f)
    P = pd.DataFrame(recs).astype(float)
    feats = ['rew7', 'inv7', 'net7', 'net3', 'inv1', 'rng1', 'fills1', 'move1']
    for ft in feats:
        line = f'{ft:<8}'
        for tg in ('t_net', 't_rew', 't_inv'):
            m = P[[ft, tg]].dropna()
            rho = spearmanr(m[ft], m[tg], nan_policy='omit')[0] if len(m) > 2 else float('nan')
            line += f' {tg}: rho={rho:7.3f} n={len(m):5d} |'
        print(line)
    for ft in ('inv1', 'net7'):
        print(f'quintiles of {ft}')
        m = P[[ft, 't_inv', 't_net']].dropna()
        q = pd.qcut(m[ft], 5, duplicates='drop')
        g = m.groupby(q, observed=True).agg(inv=('t_inv', 'mean'), net=('t_net', 'mean'), cnt=('t_net', 'size'))
        print(g.to_string(float_format=lambda v: f'{v:.5f}'))


for rule in ('base', 'cap1'):
    analyze(rule)
json.dump(OUT, open(B + 'v14_result.json', 'w'))

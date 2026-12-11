"""Reward v15 eval: walk-forward model portfolios under 3 scenarios, bootstrap CI, verdict."""
import json, math, numpy as np, pandas as pd
B = '/home/user/polyedge/rw/'
ALL = pd.read_pickle(B + 'v15_rows.pkl'); META = json.load(open(B + 'v15_meta.json'))
G_T0 = META['_T0']
BUDGET = 1000.0
DAYS = list(range(7, 42))
WEEKS = [(7, 13), (14, 20), (21, 27), (28, 34), (35, 41)]
SC = {'S0 snill': dict(lat=0, h=0.0, cm=1.0), 'S1 realistisk': dict(lat=2, h=0.01, cm=1.5), 'S2 hard': dict(lat=5, h=0.02, cm=2.0)}
MODELS = {
    'ns': ('old2', 'naive', 1, []), 'combo': ('old1', 'mix14', 7, []), 'pause': ('old1p6', 'mix14', 7, []),
    'young': ('old1', 'naive', 1, ['young']), 'dyn': ('old1p6', 'naive', 1, []), 'v3all': ('old1p6', 'naive', 1, []),
    'v3sel': ('old1p6', 'naive', 1, ['calm']), 'v3sel2': ('old2p6', 'naive', 1, ['calm']),
    'v4': ('v4', 'mix7', 7, []), 'v4safe': ('v4', 'mix7', 7, ['safe']),
    'v5': ('v5', 'mix7', 7, []), 'v5safe': ('v5', 'mix7', 7, ['safe']), 'v5night': ('v5n', 'mix7', 7, []),
    'v12': ('v12', 'mix7', 7, []), 'v12safe': ('v12', 'mix7', 7, ['safe']),
    'v13': ('v13', 'mix7', 7, []), 'v13safe': ('v13', 'mix7', 7, ['safe']),
    'v13mg': ('v13mg', 'mix7', 7, []), 'v13cap': ('v13cap', 'mix7', 7, []), 'v13c1': ('v13c1', 'mix7', 7, []),
    'v14rot': ('v12', 'mix7', 1, []), 'v14rot1': ('v13c1', 'mix7', 1, []), 'v14rotsafe': ('v12', 'mix7', 1, ['safe']),
}


def rstart_day(cid):
    rs = META[cid].get('rstart')
    return 0 if rs is None else math.floor((rs - G_T0) / 86400)


RSD = {c: rstart_day(c) for c in META if c != '_T0'}
D = {}  # (scen, rule, lat) -> dict(cid,day)->(rew,inv,net,cap,rng,sc)
for scn, s in SC.items():
    R = ALL[ALL.lat == s['lat']]
    for rule, g in R.groupby('rule'):
        out = {}
        for r in g.itertuples():
            m = META[r.cid]; rate = m['rate']; mc = m['mc']
            rd = rate * r.sc / (s['cm'] * mc * rate + r.sc)
            rew = rd * r.w / 1440
            inv = r.cash + r.i0 * (r.me - r.spr / 2 - s['h']) + r.i1 * (1 - r.me - r.spr / 2 - s['h'])
            out[(r.cid, r.day)] = (rew, inv, rew + inv, r.cap, r.rng, r.sc, r.fills * r.N)
        D[(scn, rule)] = out


def run_model(scn, rule, pol, R, filt):
    d_ = D.get((scn, rule), {})
    cids = sorted({c for c, _ in d_})
    rows_of = {}
    for (c, d) in d_: rows_of.setdefault(c, set()).add(d)
    cap = {c: next(v[3] for (cc, _), v in d_.items() if cc == c) for c in cids} if False else {}
    for (c, d), v in d_.items(): cap.setdefault(c, v[3])

    def ok_filter(c, d, scores_rng):
        if 'young' in filt and not (d - 14 <= RSD[c] <= d): return False
        if 'safe' in filt:
            sc = next(v[5] for (cc, dd), v in ((k, d_[k]) for k in [(c, x) for x in rows_of[c]][:1]))
            m = META[c]
            if sc / (m['mc'] * m['rate'] + sc) > 0.5: return False
        if 'calm' in filt:
            if c not in scores_rng or scores_rng[c] > scores_rng['_med']: return False
        return True

    held = []; res = []
    for d in DAYS:
        if (d - 7) % R == 0:
            rngs = {}
            for c in cids:
                xs = [d_[(c, x)][4] for x in range(d - 7, d) if (c, x) in d_]
                if len(xs) >= 3: rngs[c] = float(np.mean(xs))
            rngs['_med'] = float(np.median([v for k, v in rngs.items()])) if rngs else 0.0
            sl = []
            for c in cids:
                if pol == 'naive':
                    if not (RSD[c] <= d and (c, d - 1) in d_): continue
                    sc = d_[(c, d - 1)][5]; m = META[c]
                    s = m['rate'] * sc / (SC[scn]['cm'] * m['mc'] * m['rate'] + sc) / cap[c]
                else:
                    L = int(pol[3:])
                    w = [x for x in range(d - L, d) if (c, x) in d_]
                    if len(w) < max(1, L // 2): continue
                    mr = np.mean([d_[(c, x)][0] for x in w]); mi = np.mean([d_[(c, x)][1] for x in w])
                    s = (mr + min(0, mi)) / cap[c]
                if s <= 0 or not ok_filter(c, d, rngs): continue
                sl.append((-s, c))
            held = []; used = 0.0
            for _, c in sorted(sl):
                if used + cap[c] <= BUDGET: held.append(c); used += cap[c]
        pn = pr = pi = fs = 0.0; n = 0
        for c in held:
            v = d_.get((c, d))
            if v: pr += v[0]; pi += v[1]; pn += v[2]; fs += v[6]; n += 1
        res.append((100 * pn / BUDGET, 100 * pr / BUDGET, 100 * pi / BUDGET, n, fs))
    return res


def boot(x, bl=5, nb=2000):
    rs = np.random.RandomState(0); n = len(x); nbl = math.ceil(n / bl); ms = np.empty(nb)
    for i in range(nb):
        st = rs.randint(0, n, nbl)
        idx = ((st[:, None] + np.arange(bl)[None, :]) % n).ravel()[:n]
        ms[i] = x[idx].mean()
    return float(np.percentile(ms, 5)), float(np.percentile(ms, 95))


OUT = {}
for scn, s in SC.items():
    OUT[scn] = {}
    for name, (rule, pol, R, filt) in MODELS.items():
        ev = run_model(scn, rule, pol, R, filt)
        pct = np.array([e[0] for e in ev]); lo, hi = boot(pct)
        wk = [float(pct[a - 7:b - 7 + 1].mean()) for a, b in WEEKS]
        OUT[scn][name] = dict(rule=rule, mean=float(pct.mean()), lo5=lo, hi95=hi, weeks=wk, pos_weeks=int(sum(w > 0 for w in wk)), worst=float(pct.min()),
                              rew=float(np.mean([e[1] for e in ev])), inv=float(np.mean([e[2] for e in ev])), n=float(np.mean([e[3] for e in ev])))
        fsh = float(np.mean([e[4] for e in ev])); OUT[scn][name]['fsh'] = fsh
        OUT[scn][name]['be'] = (OUT[scn][name]['mean'] * BUDGET / 100) / fsh if fsh > 0 else None
VER = {}
for name in MODELS:
    s1 = OUT['S1 realistisk'][name]; s2 = OUT['S2 hard'][name]
    VER[name] = 'ULØNNSOM' if s1['mean'] <= 0 else ('USIKKER' if (s1['lo5'] <= 0 or s2['mean'] <= 0) else 'LØNNSOM')
OUT['verdict'] = VER
json.dump(OUT, open(B + 'v15_result.json', 'w'), ensure_ascii=False)

for scn in SC:
    print(f'\n=== {scn} ===')
    print(f"{'model':11s}{'rule':8s}{'mean':>7s}{'lo5':>7s}{'hi95':>7s}" + ''.join(f'{"w"+str(i+1):>7s}' for i in range(5)) + f"{'pos':>4s}{'worst':>8s}{'rew':>7s}{'inv':>7s}{'n':>6s}")
    for name, o in sorted(OUT[scn].items(), key=lambda kv: -kv[1]['mean']):
        print(f"{name:11s}{o['rule']:8s}{o['mean']:7.3f}{o['lo5']:7.3f}{o['hi95']:7.3f}" + ''.join(f'{w:7.3f}' for w in o['weeks']) + f"{o['pos_weeks']:4d}{o['worst']:8.3f}{o['rew']:7.3f}{o['inv']:7.3f}{o['n']:6.1f}")
print('\n=== VERDIKT ===')
print(f"{'model':11s}{'S0':>8s}{'S1':>8s}{'S1lo5':>8s}{'S2':>8s}  verdict")
for name in sorted(MODELS, key=lambda k: -OUT['S1 realistisk'][k]['mean']):
    print(f"{name:11s}{OUT['S0 snill'][name]['mean']:8.3f}{OUT['S1 realistisk'][name]['mean']:8.3f}{OUT['S1 realistisk'][name]['lo5']:8.3f}{OUT['S2 hard'][name]['mean']:8.3f}  {VER[name]}")

print('\n=== TÅLEGRENSE (S1) ===')
print(f"{'model':11s}{'S1 mean':>9s}{'fsh':>10s}{'be':>10s}")
for name in sorted(MODELS, key=lambda k: (OUT['S1 realistisk'][k]['be'] is None, -(OUT['S1 realistisk'][k]['be'] or 0))):
    o = OUT['S1 realistisk'][name]
    print(f"{name:11s}{o['mean']:9.3f}{o['fsh']:10.1f}" + (f"{o['be']:10.4f}" if o['be'] is not None else f"{'None':>10s}"))

"""Reward v16 eval: walk-forward model portfolios under 3 scenarios, bootstrap CI, verdict."""
import json, math, numpy as np, pandas as pd
B = '/home/user/polyedge/rw/'
ALL = pd.read_pickle(B + 'v16_rows.pkl'); META = json.load(open(B + 'v16_meta.json'))
G_T0 = META['_T0']
BUDGET = 1000.0
DAYS = list(range(7, 42))
WEEKS = [(7, 13), (14, 20), (21, 27), (28, 34), (35, 41)]
SC = {'S0 snill': dict(lat=0, h=0.0, cm=1.0), 'S1 realistisk': dict(lat=2, h=0.01, cm=1.5)}
MODELS = {}
for _r in sorted(ALL.rule.unique()):
    MODELS[f'{_r}|w'] = (_r, 'mix7', 7, [])
    MODELS[f'{_r}|d'] = (_r, 'mix7', 1, [])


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
            out[(r.cid, r.day)] = (rew, inv, rew + inv, r.cap, r.rng, r.sc, r.fills * r.N, r.trig)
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
        pn = pr = pi = fs = tg = 0.0; n = 0
        for c in held:
            v = d_.get((c, d))
            if v: pr += v[0]; pi += v[1]; pn += v[2]; fs += v[6]; tg += v[7]; n += 1
        res.append((100 * pn / BUDGET, 100 * pr / BUDGET, 100 * pi / BUDGET, n, fs, tg))
    return res


def boot(x, bl=5, nb=2000):
    rs = np.random.RandomState(0); n = len(x); nbl = math.ceil(n / bl); ms = np.empty(nb)
    for i in range(nb):
        st = rs.randint(0, n, nbl)
        idx = ((st[:, None] + np.arange(bl)[None, :]) % n).ravel()[:n]
        ms[i] = x[idx].mean()
    return float(np.percentile(ms, 5)), float(np.percentile(ms, 95))


def boot(x, bl=5, nb=2000):
    rs = np.random.RandomState(0); n = len(x); nbl = math.ceil(n / bl); ms = np.empty(nb)
    for i in range(nb):
        st = rs.randint(0, n, nbl)
        idx = ((st[:, None] + np.arange(bl)[None, :]) % n).ravel()[:n]
        ms[i] = x[idx].mean()
    return float(np.percentile(ms, 5)), float(np.percentile(ms, 95))


S0, S1 = 'S0 snill', 'S1 realistisk'
OUT = {}
for scn, s in SC.items():
    OUT[scn] = {}
    for name, (rule, pol, R, filt) in MODELS.items():
        ev = run_model(scn, rule, pol, R, filt)
        pct = np.array([e[0] for e in ev])
        lo, hi = boot(pct) if scn == S1 else (None, None)
        wk = [float(pct[a - 7:b - 7 + 1].mean()) for a, b in WEEKS]
        o = dict(rule=rule, mean=float(pct.mean()), lo5=lo, hi95=hi, weeks=wk, pos_weeks=int(sum(w > 0 for w in wk)), worst=float(pct.min()),
                 rew=float(np.mean([e[1] for e in ev])), inv=float(np.mean([e[2] for e in ev])), n=float(np.mean([e[3] for e in ev])),
                 h1=float(pct[0:18].mean()), h2=float(pct[18:].mean()), trig=float(np.mean([e[5] for e in ev])))
        fsh = float(np.mean([e[4] for e in ev])); o['fsh'] = fsh
        o['be'] = (o['mean'] * BUDGET / 100) / fsh if fsh > 0 else None
        OUT[scn][name] = o
VER = {}
for name in MODELS:
    s1 = OUT[S1][name]
    VER[name] = 'ULØNNSOM' if s1['mean'] <= 0 else ('USIKKER' if (s1['lo5'] <= 0 or s1['h1'] <= 0 or s1['h2'] <= 0) else 'LØNNSOM')
OUT['verdict'] = VER
json.dump(OUT, open(B + 'v16_result.json', 'w'), ensure_ascii=False)


def fb(x, f='%7.3f'):
    return f'{"-":>7s}' if x is None else f % x


print('\n=== ALLE MODELLER (sortert etter S1 mean) ===')
print(f"{'model':18s}{'S0':>7s}{'S1':>7s}{'lo5':>7s}{'h1':>7s}{'h2':>7s}{'rew':>7s}{'inv':>7s}{'pw':>4s}{'worst':>8s}{'fsh':>9s}{'be':>9s}{'trig':>8s}  verdict")
for name in sorted(MODELS, key=lambda k: -OUT[S1][k]['mean']):
    o = OUT[S1][name]
    print(f"{name:18s}{OUT[S0][name]['mean']:7.3f}{o['mean']:7.3f}{fb(o['lo5'])}{o['h1']:7.3f}{o['h2']:7.3f}{o['rew']:7.3f}{o['inv']:7.3f}{o['pos_weeks']:4d}{o['worst']:8.3f}{o['fsh']:9.1f}"
          + (f"{o['be']:9.4f}" if o['be'] is not None else f"{'None':>9s}") + f"{o['trig']:8.1f}  {VER[name]}")

print('\n=== GUARD vs BASE (S1) ===')
for base in ('v12', 'v13c1'):
    for pol in ('w', 'd'):
        bn = f'{base}|{pol}'; bo = OUT[S1][bn]
        print(f"\n-- base {bn}: mean {bo['mean']:.3f} h1 {bo['h1']:.3f} h2 {bo['h2']:.3f} inv {bo['inv']:.3f}")
        print(f"{'model':18s}{'mean':>7s}{'dmean':>8s}{'dh1':>8s}{'dh2':>8s}{'dinv':>8s}{'trig':>8s}")
        gs = [k for k in MODELS if k.endswith('|' + pol) and k.startswith(base + 'g')]
        for k in sorted(gs, key=lambda k: -OUT[S1][k]['mean']):
            o = OUT[S1][k]
            print(f"{k:18s}{o['mean']:7.3f}{o['mean']-bo['mean']:8.3f}{o['h1']-bo['h1']:8.3f}{o['h2']-bo['h2']:8.3f}{o['inv']-bo['inv']:8.3f}{o['trig']:8.1f}")

print('\n=== BEST GUARD CHOSEN ON FIRST HALF ===')
for base in ('v12', 'v13c1'):
    for pol in ('w', 'd'):
        gs = [k for k in MODELS if k.endswith('|' + pol) and k.startswith(base + 'g')]
        k = max(gs, key=lambda k: OUT[S1][k]['h1']); o = OUT[S1][k]; bo = OUT[S1][f'{base}|{pol}']
        print(f"{base}|{pol}: best={k} h1 {o['h1']:.3f} -> h2 {o['h2']:.3f} (base h1 {bo['h1']:.3f}, base h2 {bo['h2']:.3f}) delta h2 {o['h2']-bo['h2']:.3f}")

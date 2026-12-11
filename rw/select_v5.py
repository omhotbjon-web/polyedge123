import json, os, time
import numpy as np, pandas as pd
B = '/home/user/polyedge/rw/'
df = pd.read_pickle(B + 'v5_rows.pkl')
meta = json.load(open(B + 'v5_meta.json'))
W = df[(df.win == 'B') & np.isclose(df.D, 0.03) & (df.ph == 0) & np.isclose(df.G, 2.0)].copy()
def prep(R):
    R = R.copy()
    R['score'] = (R.rew + np.minimum(0, R.inv_bid)) / R.cap / R.days
    return R[R.score > 0].sort_values('score', ascending=False)
R = prep(W[np.isclose(W.Du, 0.01) & (W.hmode == 0)])
RN = prep(W[np.isclose(W.Du, 0.0) & (W.hmode == 1)])

def share(r):
    m = meta[r.cid]
    sc = r.N * ((m['v'] - 0.03) / m['v']) ** 2
    return sc / (m['mc'] * m['rate'] + sc)
R['share'] = R.apply(share, axis=1)
RN['share'] = RN.apply(share, axis=1)

def select(rows):
    used = 0.0; c200 = 0.0; out = []
    for r in rows.itertuples():
        if used + r.cap <= 1000:
            used += r.cap
            in200 = c200 + r.cap <= 200
            if in200:
                c200 += r.cap
            out.append((r, in200))
    return out, used, c200

res = {}
for name, rows in (('v5', R), ('v5safe', R[R.share <= 0.5]), ('v5night', RN)):
    sel, used, c200 = select(rows)
    mk = {}
    lst = []
    for r, in200 in sel:
        m = meta[r.cid]
        mk[r.cid] = {'slug': m['slug'], 'q': m['q'], 'toks': m['toks'], 'N': float(r.N), 'D': 0.03, 'cap': float(r.cap), 'in200': bool(in200)}
        lst.append({'q': m['q'], 'N': float(r.N), 'cap': float(r.cap), 'score_pct': float(100 * r.score),
                    'rew_day': float(r.rew / r.days), 'inv_bid': float(r.inv_bid), 'share': float(r.share), 'in200': bool(in200)})
    p = B + 'reward_%s_state.json' % name
    json.dump({'start': time.time(), 'mk': mk}, open(p + '.tmp', 'w'))
    os.replace(p + '.tmp', p)
    res[name] = lst
    print(name, 'count', len(lst), 'total cap', round(used, 1), 'cap in200', round(c200, 1))
    for x in lst[:15]:
        print('  ', x['q'][:60], x['N'], x['cap'], round(x['score_pct'], 2), round(x['share'], 2))
json.dump({'at': time.time(), **res}, open(B + 'select_v5.json', 'w'))

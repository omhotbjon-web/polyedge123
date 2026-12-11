"""Analyze v13_rows.pkl: grid robustness, competition sensitivity, rolling selection, categories."""
import json, sys
sys.path.insert(0, '/home/user/polyedge/rw')
import numpy as np, pandas as pd
B = '/home/user/polyedge/rw/'
pd.set_option('display.width', 250); pd.set_option('display.max_columns', 50)
R = pd.read_pickle(B + 'v13_rows.pkl'); meta = json.load(open(B + 'v13_meta.json'))
R = R[R.wk.between(1, 5)].copy()
R['tot'] = R.rew + R.inv_bid
LIVE = 'base'


def netp(df, rewcol='rew'): return 100 * (df[rewcol] + df.inv_bid).sum() / df.cap.sum() / df.days.mean() if len(df) else np.nan
def invp(df): return 100 * df.inv_bid.sum() / df.cap.sum() / df.days.mean() if len(df) else np.nan
def rewp(df, rewcol='rew'): return 100 * df[rewcol].sum() / df.cap.sum() / df.days.mean() if len(df) else np.nan


out = {}
rules = list(R.rule.unique())
# (a)
print('===== (a) grid robustness (wk1..5 universe) =====')
rows = []
for ru in rules:
    d = R[R.rule == ru]; per = [netp(d[d.wk == w]) for w in range(1, 6)]
    rows.append(dict(rule=ru, mean=np.nanmean(per), min=np.nanmin(per), invp=np.nanmean([invp(d[d.wk == w]) for w in range(1, 6)]),
                     rewp=np.nanmean([rewp(d[d.wk == w]) for w in range(1, 6)]), **{f'wk{w}': p for w, p in zip(range(1, 6), per)}))
A = pd.DataFrame(rows).sort_values('mean', ascending=False).reset_index(drop=True); A['rank'] = A.index + 1
print(A.round(3).to_string(index=False))
for ru in (LIVE,):
    if ru in set(A.rule): print(f'rank of {ru}:', int(A[A.rule == ru]['rank'].iloc[0]), 'of', len(A))
wkrank = {}
for w in range(1, 6):
    s = pd.Series({ru: netp(R[(R.rule == ru) & (R.wk == w)]) for ru in rules}).sort_values(ascending=False)
    wkrank[w] = int(list(s.index).index(LIVE) + 1) if LIVE in s.index else None
print(f'per-week rank of {LIVE}:', wkrank)
out['a'] = dict(table=A.to_dict('records'), wkrank=wkrank)

# (b)
print('\n===== (b) competition sensitivity =====')
s = R.share; rate = np.where(s > 0, R.rd / s.where(s > 0, 1), 0.0)
out['b'] = {}
for k in (0.5, 1, 2, 4):
    R[f'rew_{k}'] = np.where(s > 0, rate * s / (k * (1 - s) + s) * R.w / 1440, 0.0)
    rr = []
    for ru in rules:
        d = R[R.rule == ru]
        rr.append(dict(rule=ru, mean_netp=np.nanmean([netp(d[d.wk == w], f'rew_{k}') for w in range(1, 6)])))
    T = pd.DataFrame(rr).sort_values('mean_netp', ascending=False).reset_index(drop=True); T['rank'] = T.index + 1
    print(f'-- k={k}: top 5'); print(T.head(5).round(3).to_string(index=False))
    for ru in (LIVE,):
        x = T[T.rule == ru]
        if len(x): print(f'   {ru}: rank {int(x["rank"].iloc[0])} value {x.mean_netp.iloc[0]:.3f}')
    out['b'][str(k)] = T.to_dict('records')
print('mean invp per rule (k independent):')
iv = A[['rule', 'invp']].sort_values('invp', ascending=False); print(iv.round(3).to_string(index=False))
out['b']['invp'] = iv.to_dict('records')


# (c)
def pick(df, scorecol, budget=1000):
    used = 0.0; ids = []
    for r in df[df[scorecol] > 0].sort_values(scorecol, ascending=False).itertuples():
        if used + r.cap <= budget: used += r.cap; ids.append(r.cid)
    return ids


def fold_eval(Rr, kf, k, excl=None):
    rc = f'rew_{k}'; S = Rr[Rr.wk == kf].copy()
    if excl is not None: S = S[~S.cid.isin(excl)]
    S['sc'] = (S[rc] + np.minimum(0, S.inv_bid)) / S.cap / S.days
    ids = pick(S, 'sc'); N1 = Rr[(Rr.wk == kf + 1) & Rr.cid.isin(ids)]
    return dict(fold=kf, netp=netp(N1, rc), invp=invp(N1), rewp=rewp(N1, rc), n=len(N1))


print(f'\n===== (c) rolling selection {LIVE} =====')
RL = R[R.rule == LIVE]; out['c'] = {}
for k in (1, 2, 4):
    T = pd.DataFrame([fold_eval(RL, kf, k) for kf in range(1, 5)])
    print(f'-- k={k}'); print(T.round(3).to_string(index=False)); print('mean:', T.drop(columns='fold').mean().round(3).to_dict())
    out['c'][str(k)] = dict(folds=T.to_dict('records'), mean=T.drop(columns='fold').mean().to_dict())

# (d)
CATS = [('sports', [' vs', 'win the', 'nba', 'nfl', 'nhl', 'mlb', 'premier league', 'champions league', 'ufc', 'grand prix', 'super bowl', 'mvp', 'yards', 'points', 'touchdown', 'world cup', 'open']),
        ('geopolitics', ['war', 'iran', 'israel', 'russia', 'ukraine', 'ceasefire', 'strike', 'target', 'military', 'china', 'taiwan', 'hezbollah', 'gaza', 'invade']),
        ('politics', ['election', 'president', 'trump', 'senate', 'governor', 'prime minister', 'party', 'vote', 'nominee', 'minister', 'mayor', 'congress']),
        ('crypto', ['bitcoin', 'btc', 'eth', 'solana', 'crypto', 'token', 'fdv', 'airdrop', 'launch']),
        ('ai_tech', [' ai', 'openai', 'gpt', 'nvidia', 'anthropic', 'model', 'apple', 'google', 'tesla', 'gemini', 'arena']),
        ('macro', ['fed', 'rate', 'cpi', 'inflation', 'gdp', 'bank', 'unemployment', 'recession', 'tariff']),
        ('entertainment', ['box office', 'movie', 'album', 'oscar', 'grammy', 'spotify', 'netflix', 'song'])]


def cat(q):
    q = (q or '').lower()
    for c, kws in CATS:
        if any(kw in q for kw in kws): return c
    return 'other'


RL = RL.copy(); RL['cat'] = RL.cid.map(lambda c: cat(meta.get(c, {}).get('q')))
print(f'\n===== (d) categories for {LIVE}, wk1..5 =====')
rows = []
for c, d in RL.groupby('cat'):
    d3 = d[d.wk <= 3]; d45 = d[d.wk >= 4]
    rows.append(dict(cat=c, mkt_weeks=len(d), markets=d.cid.nunique(), netp=netp(d), rewp=rewp(d), invp=invp(d),
                     inv_per_fill=d.inv_bid.sum() / max(d.fills.sum(), 1), neg_share=float((d.inv_bid < 0).mean()),
                     invp_wk1_3=invp(d3), invp_wk4_5=invp(d45), n13=len(d3), n45=len(d45)))
CT = pd.DataFrame(rows).sort_values('netp', ascending=False); print(CT.round(3).to_string(index=False))
out['d'] = dict(table=CT.to_dict('records'))
bad = [c for c, d in RL.groupby('cat') if invp(d[d.wk <= 3]) < -2]
print('excluded categories (invp wk1..3 < -2):', bad)
excl = set(RL[RL.cat.isin(bad)].cid)
wf = []
for kf in (3, 4):
    a = fold_eval(RL, kf, 1); b = fold_eval(RL, kf, 1, excl)
    wf.append(dict(fold=kf, base_netp=a['netp'], base_invp=a['invp'], base_n=a['n'], excl_netp=b['netp'], excl_invp=b['invp'], excl_n=b['n']))
W = pd.DataFrame(wf); print('walk-forward category filter (k=1):'); print(W.round(3).to_string(index=False))
print('mean:', W.drop(columns='fold').mean().round(3).to_dict())
out['d']['excluded'] = bad; out['d']['wf'] = wf
# (t)
print('\n===== (t) tail risk per rule, weeks 1..5 =====')
rows = []
for ru in rules:
    d = R[R.rule == ru]
    rows.append(dict(rule=ru, n=len(d), mean_fills=d.fills.mean(), p05=np.nanpercentile(d.inv_bid, 5), worst=d.inv_bid.min(),
                     sum_neg=d.inv_bid[d.inv_bid < 0].sum(), sum_rew=(d.rew * d.days).sum(), sum_inv=d.inv_bid.sum()))
TT = pd.DataFrame(rows); TT['_s'] = TT.sum_rew + TT.sum_inv
TT = TT.sort_values('_s', ascending=False).drop(columns='_s').reset_index(drop=True)
print(TT.round(2).to_string(index=False))
out['t'] = TT.round(2).to_dict('records')
json.dump(out, open(B + 'v13_result.json', 'w'), default=float)

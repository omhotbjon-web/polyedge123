"""Combined reward-farming portfolio (sport futures + non-sport), walk-forward.
Candidates: all live reward markets (rw/reward_yield.pkl) with tight book, mid 0.12-0.88, >3 days to end.
For each: 60 days of real taker trades. Simulate 2-sided quotes at mid -/+ D (min size), fills only on trade-through.
Window A (day -60..-30): choose markets + D by net = est. rewards - inventory loss (per $ capital).
Window B (day -30..0): evaluate the chosen portfolio out-of-sample.
Rewards: today's estimated share (competitor depth now) scaled to D; the unverifiable part, flagged in output."""
import sys, json, time, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '/home/user/polyedge/wx'); from wxhttp import get
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
NOW = time.time(); T0 = NOW - 60 * 86400; TM = NOW - 30 * 86400
D = pd.read_pickle('/home/user/polyedge/rw/reward_yield.pkl')
C = D[(D.spr <= 0.06) & D.mid.between(0.12, 0.88) & (D.v >= 0.02)].copy()
C = C[pd.to_datetime(C.end, errors='coerce', utc=True) > pd.Timestamp.now(tz='UTC') + pd.Timedelta(days=10)]
C = C.sort_values('usd_day', ascending=False).head(int(sys.argv[1]) if len(sys.argv) > 1 else 150)
print('candidates', len(C), flush=True)

def cid_of(slug):
    try: return J(get(f'https://gamma-api.polymarket.com/markets?slug={slug}'))[0]['conditionId']
    except Exception: return None
def trades(cid):
    tr = []; cur = None
    for _ in range(25):
        d = J(get(f"https://data-api.polymarket.com/v2/trades?conditionId={cid}&limit=1000" + (f"&cursor={cur}" if cur else ''))) or {}
        for t in d.get('data') or []:
            if t['timestamp'] >= T0 - 3 * 86400: tr.append((t['timestamp'], t['outcome_index'], t['side'], t['price'], t['size']))
        pg = d.get('pagination') or {}; cur = pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
        if (d.get('data') or [{}])[-1].get('timestamp', NOW) < T0 - 3 * 86400: break
    return sorted(tr)

def sim(tr, Doff, N, t_lo, t_hi):
    inv0 = inv1 = cash = 0.0; fills = 0; hist = []
    for t, k, s, p, z in tr:
        p0 = p if k == 0 else 1 - p
        if t_lo <= t < t_hi and len(hist) >= 5:
            xs = [q for tt, q in hist[-10:] if t - tt < 86400]
            if xs:
                mid = float(np.median(xs))
                if 0.05 < mid < 0.95:
                    b0 = mid - Doff; b1 = 1 - mid - Doff
                    sell0 = (k == 0 and s == 'SELL') or (k == 1 and s == 'BUY')
                    if sell0 and p0 < b0 and inv0 < 3 * N: q = min(N, z); inv0 += q; cash -= q * b0; fills += 1
                    if (not sell0) and p0 > 1 - b1 and inv1 < 3 * N: q = min(N, z); inv1 += q; cash -= q * b1; fills += 1
                    pr = min(inv0, inv1); inv0 -= pr; inv1 -= pr; cash += pr
        hist.append((t, p0))
    last = [q for tt, q in hist if tt < t_hi][-10:]
    last = float(np.median(last)) if last else 0.5
    return fills, cash + inv0 * last + inv1 * (1 - last)

def work(r):
    cid = cid_of(r.slug)
    if not cid: return None
    tr = trades(cid)
    N = max(r.mn, 20); cap = N * (r.mid - 0.01) + N * (1 - r.mid - 0.01)
    # today's reward estimate at D=0.01 for N=max(mn,100) -> per-share-of-score; rescale to N and D (small-share regime: linear in score)
    N0 = max(r.mn, 100); s0 = ((r.v - 0.01) / r.v) ** 2
    out = dict(q=r.q, slug=r.slug, v=r.v, mn=r.mn, mid=r.mid, N=N, cap=cap, rate=r.rate, ntr=len(tr))
    for Doff in (0.01, 0.02, 0.03, 0.04):
        if Doff >= r.v: continue
        rew_day = r.usd_day * (N / N0) * (((r.v - Doff) / r.v) ** 2 / s0)
        for lab, lo, hi in (('A', T0, TM), ('B', TM, NOW)):
            f, pnl = sim(tr, Doff, N, lo, hi)
            out[f'{lab}_fills_{Doff}'] = f; out[f'{lab}_inv_{Doff}'] = pnl
        out[f'rew_{Doff}'] = rew_day * 30
    return out

with ThreadPoolExecutor(8) as ex: R = [x for x in ex.map(work, C.itertuples()) if x]
R = pd.DataFrame(R); R.to_pickle('/home/user/polyedge/rw/reward_wf.pkl')
print('simulated', len(R), flush=True)
Ds = (0.01, 0.02, 0.03, 0.04)
def best(row, lab):
    v = {d: row.get(f'rew_{d}', np.nan) + row.get(f'{lab}_inv_{d}', np.nan) for d in Ds if f'rew_{d}' in row and row[f'rew_{d}'] == row[f'rew_{d}']}
    return max(v.items(), key=lambda kv: kv[1]) if v else (np.nan, np.nan)
R[['dA', 'netA']] = R.apply(lambda r: pd.Series(best(r, 'A')), axis=1)
R['netA_per_cap'] = R.netA / R.cap
R['netB'] = R.apply(lambda r: r[f'rew_{r.dA}'] + r[f'B_inv_{r.dA}'] if r.dA == r.dA else np.nan, axis=1)
R['invB'] = R.apply(lambda r: r[f'B_inv_{r.dA}'] if r.dA == r.dA else np.nan, axis=1)
R['rewB'] = R.apply(lambda r: r[f'rew_{r.dA}'] if r.dA == r.dA else np.nan, axis=1)
R['sport'] = R.q.str.contains(open('/home/user/polyedge/rw/reward_paper.py').read().split("SPORT=r'")[1].split("'\n")[0], regex=True)
# naive (no selection, D=0.02 everywhere) vs walk-forward selection
nv = R.dropna(subset=['rew_0.02'])
print(f"\nNO selection, D=0.02, all {len(nv)} mkts, window B (30d): rewards ${nv['rew_0.02'].sum():.0f}  inventory ${nv['B_inv_0.02'].sum():+.0f}  capital ${nv.cap.sum():.0f}")
for budget in (200, 1000, 4000):
    S = R[R.netA_per_cap > 0].sort_values('netA_per_cap', ascending=False)
    S = S[S.cap.cumsum() <= budget]
    if len(S) == 0: continue
    print(f"\nBudget ${budget}: {len(S)} markets chosen on window A (sport {int(S.sport.sum())}, non-sport {int((~S.sport).sum())}), capital ${S.cap.sum():.0f}")
    print(f"  window A (in-sample):  net ${S.netA.sum():+.0f} / 30d")
    print(f"  window B (out-of-sample): rewards(est) ${S.rewB.sum():.0f}  inventory ${S.invB.sum():+.0f}  net ${S.netB.sum():+.0f} / 30d  = ${S.netB.sum()/30:+.2f}/day, {S.netB.sum()/S.cap.sum()*100:+.1f}% per month on capital")
    print(f"  if real rewards are only 50% of estimate: net ${0.5*S.rewB.sum()+S.invB.sum():+.0f} / 30d")
    if budget == 200: print(S[['q', 'dA', 'N', 'cap', 'netA', 'rewB', 'invB', 'netB']].round(2).to_string())

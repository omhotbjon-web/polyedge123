"""Quoting-rule variants for reward farming on the combined portfolio (rw/reward_combo_state.json markets), 60 days of real trades.
Fill = taker trade through our level. Reward accrues per hour: full rate if quoting both sides, 1/3 if one side
(PM Qmin = max(min(Q1,Q2), max(Q1,Q2)/3) inside 0.10-0.90), 0 if none. Reward $/h from rw/reward_wf.pkl estimate at the chosen D.
 V0 baseline: always both sides
 V1 inventory-aware: while holding net inventory on side k, stop bidding side k (only quote the flattening side)
 V2 fill-pause: after a fill on side k, pull side k for P hours (informed flow tends to continue)
 V3 = V1 + V2
Reports windows A (day -60..-30) and B (day -30..0)."""
import sys, json, time, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '/home/user/polyedge/wx'); from wxhttp import get
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
NOW = time.time(); T0 = NOW - 60 * 86400; TM = NOW - 30 * 86400
st = json.load(open('/home/user/polyedge/rw/reward_combo_state.json'))['mk']
W = pd.read_pickle('/home/user/polyedge/rw/reward_wf.pkl').set_index('slug')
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
def sim(tr, D, N, rew_h, lo, hi, inv_aware, pause_h):
    inv0 = inv1 = cash = 0.0; fills = 0; hist = []; paused = [0.0, 0.0]; rew = 0.0; last_t = lo
    def sides_on(t):
        on0 = t >= paused[0] and not (inv_aware and inv0 > 0); on1 = t >= paused[1] and not (inv_aware and inv1 > 0)
        return on0, on1
    for t, k, s, p, z in tr + [(hi, -1, '', 0, 0)]:
        if t < lo: hist.append((t, p if k == 0 else 1 - p)); continue
        if t > hi: t = hi
        # accrue reward for [last_t, t) with the quoting state at last_t
        on0, on1 = sides_on(last_t); dt = (t - last_t) / 3600
        rew += rew_h * dt * (1.0 if (on0 and on1) else (1 / 3 if (on0 or on1) else 0.0)); last_t = t
        if k < 0: break
        p0 = p if k == 0 else 1 - p
        xs = [q for tt, q in hist[-10:] if t - tt < 86400]
        if len(hist) >= 5 and xs:
            mid = float(np.median(xs))
            if 0.05 < mid < 0.95:
                on0, on1 = sides_on(t); b0 = mid - D; b1 = 1 - mid - D
                sell0 = (k == 0 and s == 'SELL') or (k == 1 and s == 'BUY')
                if on0 and sell0 and p0 < b0 and inv0 < 3 * N: q = min(N, z); inv0 += q; cash -= q * b0; fills += 1; paused[0] = t + pause_h * 3600
                if on1 and (not sell0) and p0 > 1 - b1 and inv1 < 3 * N: q = min(N, z); inv1 += q; cash -= q * b1; fills += 1; paused[1] = t + pause_h * 3600
                pr = min(inv0, inv1); inv0 -= pr; inv1 -= pr; cash += pr
        hist.append((t, p0))
    last = [q for tt, q in hist if tt < hi][-10:]; last = float(np.median(last)) if last else 0.5
    return rew, cash + inv0 * max(last-0.015,0) + inv1 * max(1 - last-0.015,0), fills   # exit at mid-1.5c
def work(item):
    cid, x = item
    if x['slug'] not in W.index: return None
    w = W.loc[x['slug']]; rew_h = w[f"rew_{x['D']}"] / (30 * 24)
    tr = trades(cid); out = dict(q=x['q'][:50], cap=x['cap'], in200=x['in200'])
    for name, ia, ph in (('V0', False, 0), ('V1', True, 0), ('V2_6h', False, 6), ('V2_24h', False, 24), ('V3_6h', True, 6)):
        for lab, lo, hi in (('A', T0, TM), ('B', TM, NOW)):
            r, inv, f = sim(tr, x['D'], x['N'], rew_h, lo, hi, ia, ph)
            out[f'{name}_{lab}_rew'] = r; out[f'{name}_{lab}_inv'] = inv; out[f'{name}_{lab}_f'] = f
    return out
with ThreadPoolExecutor(8) as ex: R = [r for r in ex.map(work, st.items()) if r]
R = pd.DataFrame(R); R.to_pickle('/home/user/polyedge/rw/reward_variants_exit.pkl')
print('markets', len(R), 'capital', round(R.cap.sum()))
for name in ('V0', 'V1', 'V2_6h', 'V2_24h', 'V3_6h'):
    s = ' | '.join(f"{lab}: rew ${R[f'{name}_{lab}_rew'].sum():6.0f} inv ${R[f'{name}_{lab}_inv'].sum():+6.0f} net ${R[f'{name}_{lab}_rew'].sum() + R[f'{name}_{lab}_inv'].sum():+6.0f} (half-rew net ${0.5 * R[f'{name}_{lab}_rew'].sum() + R[f'{name}_{lab}_inv'].sum():+6.0f}) fills {R[f'{name}_{lab}_f'].sum():4.0f}" for lab in ('A', 'B'))
    print(f'{name:7s} {s}')

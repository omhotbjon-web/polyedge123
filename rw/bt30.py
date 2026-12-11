"""30-day backtest of the reward test portfolios with the fixed rules (rw/mm.py / rw/replay.py sane bot, always-on, 1-minute replay).

Markets, sizes N and offsets D = the ones each test holds (combo, pause = combo markets with 6h pause, young, ns).
Fills and inventory: exact replay on Polymarket's 1-minute price history and every real trade (see rw/replay.py, mode real247).
Rewards (approximate, the weak part): we have no history of reward rates or competition before Dec 9, so each market's CURRENT
daily rate, max spread, min size and Polymarket's CURRENT competition figure are assumed for the whole window, starting at the
current reward config's start date (no reward before it). Rates and competition change over time, so the reward column is a
rough guide; the inventory column is the reliable one.
Selection bias: the markets were picked on Dec 8 (combo by a walk-forward backtest on the same kind of data), so an in-sample
flavour remains.  python3 rw/bt30.py [days]"""
import sys, json, time, math
sys.path.insert(0, '/home/user/polyedge/rw')
import replay as RP
import numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
DAYS = float(sys.argv[1]) if len(sys.argv) > 1 else 30
B = RP.B; NOW = RP.NOW; T0 = int(NOW - DAYS * 86400)
S = RP.SN[-1].drop_duplicates('cid').set_index('cid')


def rinfo(cid):
    try:
        d = (RP.J(RP.get(f'https://clob.polymarket.com/rewards/markets/{cid}')) or {}).get('data', [{}])[0]
        st = min((c.get('start_date') for c in d.get('rewards_config') or [] if c.get('start_date')), default=None)
        return cid, dict(mc=d.get('market_competitiveness'), start=pd.Timestamp(st, tz='UTC').timestamp() if st else None)
    except Exception: return cid, dict(mc=None, start=None)


tests = {}
for name, f, pause in [('combo (alltid tosidig)', 'reward_combo_state_v2.json', 0), ('combo + 6t pause', 'reward_combo_state_v2.json', 6),
                       ('unge markeder', 'reward_young_state_v2.json', 0), ('sportsfutures', 'reward_paper_ns_state_v2.json', 0)]:
    st = json.load(open(B + 'rw/' + f))
    tests[name] = (pause, [(cid, x.get('N', 100), x.get('D', 0.02), x['toks'][0], x.get('q') or x.get('slug'), bool(x.get('in200'))) for cid, x in st['mk'].items()])
cids = sorted({c for _, L in tests.values() for c, *_ in L})
with ThreadPoolExecutor(8) as ex: RI = dict(ex.map(rinfo, cids))

out = {}; per = []
for name, (pause, L) in tests.items():
    tot = dict(rew=0.0, inv=0.0, inv_bid=0.0, fills=0, mk=0, cap_days=0.0)
    for cid, N, D, tok, q, in200 in L:
        if cid not in S.index: continue
        s = S.loc[cid]; ri = RI.get(cid, {})
        h = RP.prices(tok, T0, NOW)
        if len(h) < 100: continue
        t0 = max(T0, h[0]['t']); tr = RP.trades(cid, t0)
        if tr and len(tr) >= 39000: t0 = max(t0, tr[0]['timestamp'])        # paging limit hit: start where the trade history starts
        tick = float(s.tick or 0.01); spr = float(RP.SPR.get(cid, s.spr))
        x = RP.sim(h, tr, np.array([]), t0, NOW, N, D, tick, spr, pause, 3, 'real247', snap=RP.SNAPS.get(cid))
        # rewards: current rate/competition, only after the current reward config started
        rs = max(t0, ri.get('start') or t0); frac = max(0.0, (NOW - rs) / max(1, NOW - t0))
        v = float(s.v); mn = float(s.mn)
        if N >= mn and D < v and ri.get('mc') is not None:
            sc = N * ((v - D) / v) ** 2; Q = ri['mc'] * float(s.rate)
            rew = float(s.rate) * sc / (Q + sc) * (x['w'] / 1440) * frac
        else: rew = 0.0
        inv = RP.value(x, spr); invb = RP.value(x, spr, 'bid')
        tot['rew'] += rew; tot['inv'] += inv; tot['inv_bid'] += invb; tot['fills'] += x['fills']; tot['mk'] += 1
        tot['cap_days'] += N * (1 - 2 * D) * (NOW - t0) / 86400
        per.append(dict(test=name, market=q, in200=in200, capd=N * (1 - 2 * D) * (NOW - t0) / 86400, inv_bid=round(invb, 2), days=round((NOW - t0) / 86400, 1), rew=round(rew, 2), inv=round(inv, 2), net=round(rew + inv, 2), fills=x['fills']))
    capd = tot['cap_days'] or 1
    out[name] = dict(markets=tot['mk'], reward=round(tot['rew'], 1), inventory_mid=round(tot['inv'], 1), inventory_bid=round(tot['inv_bid'], 1),
                     net_mid=round(tot['rew'] + tot['inv'], 1), fills=tot['fills'], capital_days=round(capd),
                     net_pct_per_day=round(100 * (tot['rew'] + tot['inv']) / capd, 3), reward_pct_per_day=round(100 * tot['rew'] / capd, 3))
    print(name, out[name], flush=True)
P = pd.DataFrame(per)
for name in list(out):
    sub = P[(P.test == name) & P.in200]
    if len(sub) and len(sub) < out[name]['markets']:
        capd = sub.capd.sum() or 1
        out[name + ' $200'] = dict(markets=len(sub), reward=round(sub.rew.sum(), 1), inventory_mid=round(sub.inv.sum(), 1), inventory_bid=round(sub.inv_bid.sum(), 1),
                                   net_mid=round(sub.net.sum(), 1), fills=int(sub.fills.sum()), capital_days=round(capd),
                                   net_pct_per_day=round(100 * sub.net.sum() / capd, 3), reward_pct_per_day=round(100 * sub.rew.sum() / capd, 3))
        print(name + ' $200', out[name + ' $200'], flush=True)
P.to_pickle(B + 'rw/bt30_markets.pkl')
json.dump(dict(at=NOW, days=DAYS, tests=out, worst=P.sort_values('net').head(12).to_dict('records'), best=P.sort_values('net').tail(8).to_dict('records')),
          open(B + 'rw/bt30_result.json', 'w'), indent=1, default=float)
pd.set_option('display.width', 200)
print(P.sort_values('net').head(10).to_string()); print(P.sort_values('net').tail(6).to_string())

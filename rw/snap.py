"""Snapshot of ALL current liquidity-reward markets: pool rate, max spread v, min size, live book,
competitor score per side (PM formula ((v-|p-mid|)/v)^2*size, books are mirrored so bids on each token cover both).
Saves data/rw_snap/<UTC yyyymmddHHMM>.pkl. With --loop: every 30 min."""
import sys, json, time, os
sys.path.insert(0, '/home/user/polyedge/wx'); sys.path.insert(0, '/home/user/polyedge')
from wxhttp import get
import paper_trader as P
import pandas as pd
J = lambda x: json.loads(x) if isinstance(x, (str, bytes)) else x
OUT = '/home/user/polyedge/data/rw_snap'; os.makedirs(OUT, exist_ok=True)

def rewards():
    R = {}; cur = ''
    for _ in range(400):
        r = J(get('https://clob.polymarket.com/rewards/markets/current?next_cursor=' + cur)) or {}
        for d in r.get('data', []): R[d['condition_id'].lower()] = d
        cur = r.get('next_cursor') or ''
        if not cur or cur == 'LTE=': break
    return R

def snap():
    R = rewards(); ids = list(R); G = {}
    for i in range(0, len(ids), 40):
        q = '&'.join('condition_ids=' + c for c in ids[i:i + 40])
        try:
            for m in J(get('https://gamma-api.polymarket.com/markets?limit=100&' + q)) or []: G[m['conditionId'].lower()] = m
        except Exception: pass
    ms = [m for m in G.values() if m.get('clobTokenIds') and m.get('active') and not m.get('closed')]
    toks = []
    for m in ms: toks += json.loads(m['clobTokenIds'])[:2]
    BK = {}
    for i in range(0, len(toks), 100):
        for b in P.get('https://clob.polymarket.com/books', [{'token_id': t} for t in toks[i:i + 100]]) or []: BK[b['asset_id']] = b
    out = []; ts = time.time()
    for m in ms:
        rw = R[m['conditionId'].lower()]; v = rw['rewards_max_spread'] / 100; mn = rw['rewards_min_size']
        t0, t1 = json.loads(m['clobTokenIds'])[:2]; b0 = BK.get(t0) or {}; b1 = BK.get(t1) or {}
        bids0 = [(float(x['price']), float(x['size'])) for x in b0.get('bids', [])]
        asks0 = [(float(x['price']), float(x['size'])) for x in b0.get('asks', [])]
        bids1 = [(float(x['price']), float(x['size'])) for x in b1.get('bids', [])]
        if not bids0 or not asks0: continue
        bb, ba = max(bids0)[0], min(asks0)[0]; mid = (bb + ba) / 2
        sc = lambda lv, ref: sum(z * ((v - abs(p - ref)) / v) ** 2 for p, z in lv if abs(p - ref) < v)
        out.append(dict(ts=ts, cid=m['conditionId'].lower(), slug=m.get('slug'), q=(m.get('question') or '')[:90],
                        rate=rw['total_daily_rate'], v=v, mn=mn, mid=mid, bb=bb, ba=ba, spr=ba - bb,
                        Q0=sc(bids0, mid), Q1=sc(bids1, 1 - mid), tick=float(m.get('orderPriceMinTickSize') or 0.01),
                        end=m.get('endDate'), created=m.get('createdAt'), vol24=m.get('volume24hr'), neg=bool(m.get('negRisk')),
                        t0=t0, t1=t1))
    D = pd.DataFrame(out); fn = f"{OUT}/{time.strftime('%Y%m%d%H%M', time.gmtime(ts))}.pkl"; D.to_pickle(fn)
    print(time.strftime('%m-%d %H:%M'), '| snap', len(D), 'markets, pool $/day', round(D.rate.sum()), '->', fn, flush=True)
    return D

if __name__ == '__main__':
    if '--loop' in sys.argv:
        while True:
            try: snap()
            except Exception as e: print('err', repr(e), flush=True)
            time.sleep(1800)
    else: snap()

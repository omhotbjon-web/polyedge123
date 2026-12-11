"""Out-of-sample catch-up for S4/S5 on ALL finished games since START (no gaps from the sleeping container).
Same method as the original backtest: executable ask from real taker trades at T-30min, main line by trade-mid, outcome + CLV vs T-1min mid."""
import sys, json, os, time
sys.path.insert(0, '/home/user/polyedge')
import numpy as np
from datetime import datetime, timezone
import paper_trader as P
from bt_core import Q, fee
from features import sport_of
START = '2026-12-07T19:00:00Z'
OUT = '/home/user/polyedge/oos/catchup.jsonl'
TYPES = ['spreads', 'totals', 'soccer_team_totals', 'first_half_totals']
def closed_markets():
    t1 = datetime.fromtimestamp(time.time(), timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    base = ("https://gamma-api.polymarket.com/markets/keyset?closed=true&limit=500" + ''.join('&sports_market_types=' + t for t in TYPES)
            + f"&end_date_min={START}&end_date_max={t1}")
    out, cur = [], None
    for _ in range(100):
        d = P.get(base + (f'&after_cursor={cur}' if cur else ''))
        if not d: break
        for m in d.get('markets') or []:
            ev = (m.get('events') or [{}])[0]
            if not m.get('gameStartTime'): continue
            m['_event'] = ev.get('id'); m['_series'] = ev.get('seriesSlug'); out.append(m)
        cur = d.get('next_cursor')
        if not cur: break
    return out
def trades(cid):
    rows, cur = [], None
    for _ in range(20):
        d = P.get(f"https://data-api.polymarket.com/v2/trades?conditionId={cid}&limit=1000" + (f"&cursor={cur}" if cur else ''))
        if not d: break
        for t in d.get('data') or []: rows.append((t['timestamp'], t['outcome_index'], 1 if t['side'] == 'BUY' else -1, t['price'], t['size']))
        pg = d.get('pagination') or {}; cur = pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    return sorted(rows)
def main():
    done = set()
    if os.path.exists(OUT):
        for l in open(OUT): done.add(json.loads(l)['id'])
    ms = closed_markets()
    keep = []
    for m in ms:
        sp = sport_of(m['_series']); t = m.get('sportsMarketType')
        s4 = (t == 'spreads' and sp in ('CBB', 'NBA', 'SOCCER')) or (t == 'totals' and sp == 'SOCCER')
        s5 = t in ('soccer_team_totals', 'first_half_totals')
        if sp == 'SOCCER' and t in ('spreads', 'totals') and (m.get('line') is None or abs(float(m['line'])) > 5): continue
        if (s4 or s5) and m['id'] not in done:
            try: op = [float(x) for x in json.loads(m['outcomePrices'])]
            except Exception: continue
            if max(op) < 0.99: continue
            m['_y1'] = op[1]; m['_sp'] = sp; keep.append(m)
    print('closed markets', len(ms), 'new to process', len(keep), flush=True)
    with open(OUT, 'a') as f:
        for i, m in enumerate(keep):
            g = P.ts(m['gameStartTime']); tr = [x for x in trades(m['conditionId']) if x[0] < g]
            q = Q(tr); tau = g - 1800
            rec = dict(id=m['id'], event=m['_event'], g=g, sport=m['_sp'], mtype=m['sportsMarketType'], line=m.get('line'), q=m['question'],
                       rate=P.rate(m), y1=m['_y1'], mid=q.mid0(tau, 7200), a1=q.ask(1, tau, 6 * 3600), a0=q.ask(0, tau, 6 * 3600),
                       close_mid=q.mid0(g - 60, 3600), n_tr=len(tr), mid80=q.mid0(g - 4800, 7200), a1_20=q.ask(1, g - 1200, 6 * 3600))
            if rec['mid80'] == rec['mid80']:
                bid = round(1 - rec['mid80'], 3)
                rec['bid80'] = bid
                rec['fill80'] = any(g - 4800 <= t <= g - 1200 and ((o == 1 and sd == -1 and p <= bid) or (o == 0 and sd == 1 and p >= 1 - bid)) for t, o, sd, p, z in tr)
            f.write(json.dumps(rec) + '\n'); f.flush()
            if i % 100 == 0: print(i, flush=True)
def report():
    import pandas as pd
    from bt_core import evaluate
    D = pd.DataFrame([json.loads(l) for l in open(OUT)])
    D = D.dropna(subset=['mid'])
    D['key'] = D.apply(lambda r: (r.event, r.mtype, r.q.split(' O/U')[0] if r.mtype == 'soccer_team_totals' else ''), axis=1)
    D['d'] = (D.mid - 0.5).abs()
    M = D.sort_values('d').drop_duplicates('key')
    M = M[(M.d <= 0.15) & M.a1.between(0.2, 0.85)].copy()
    M['strategy'] = np.where(M.mtype.isin(['soccer_team_totals', 'first_half_totals']), 'S5', 'S4')
    M = M.assign(price=M.a1, y=M.y1)
    M['clv'] = (1 - M.close_mid) / (M.price + fee(M.price, M.rate)) - 1
    print(f'OOS since {START}: finished markets {len(D)}, bets {len(M)}')
    for (st, sp, mt), g in M.groupby(['strategy', 'sport', 'mtype']):
        r = evaluate(g, nboot=500)
        print(f"  {st} {sp:7s} {mt:20s} n={r['n']:4d} ROI {r['roi']:+.3f} [{r['roi_lo']:+.3f},{r['roi_hi']:+.3f}]  CLV {g.clv.mean():+.3f} (se {g.clv.std() / max(1, len(g)) ** .5:.3f})")
    # S4b: maker bid at side-mid at T-80, fallback taker ask at T-20; soccer totals only 2.5; skip ask > mid + 0.02
    B = D.dropna(subset=['mid80']).copy(); B['d80'] = (B.mid80 - 0.5).abs()
    B = B[B.mtype.isin(['spreads', 'totals'])]
    B = B[~((B.mtype == 'totals') & (B.line.astype(float) != 2.5))]
    B = B.sort_values('d80').drop_duplicates('key'); B = B[B.d80 <= 0.15]
    B['fb'] = B.a1_20.fillna(B.a1)
    B = B[(B.fb - (1 - B.mid80)) <= 0.02]
    B['price'] = np.where(B.fill80 == True, B.bid80, B.fb); B['rate'] = np.where(B.fill80 == True, 0.0, B.rate)
    B = B[B.price.between(0.2, 0.85)].assign(y=B.y1)
    if len(B):
        r = evaluate(B, nboot=1000)
        print(f"  S4b TOTAL n={r['n']:4d} ROI {r['roi']:+.3f} [{r['roi_lo']:+.3f},{r['roi_hi']:+.3f}]  maker fill rate {B.fill80.astype(bool).mean():.2f}")
    for st, g in M.groupby('strategy'):
        r = evaluate(g, nboot=1000)
        print(f"  {st} TOTAL n={r['n']:4d} ROI {r['roi']:+.3f} [{r['roi_lo']:+.3f},{r['roi_hi']:+.3f}]  CLV {g.clv.mean():+.3f} (se {g.clv.std() / max(1, len(g)) ** .5:.3f})")
if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'report': report()
    else: main(); report()

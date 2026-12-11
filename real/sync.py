#!/usr/bin/env python3
"""Pull a Polymarket wallet's public activity + open positions into real/ledger.jsonl and real/positions.json.

Read-only: uses the public data-api (no keys, no signing, places no orders).
Set "wallet" in real/config.json to your Polymarket proxy-wallet address (shown on your profile page).
Attribution: real/config.json "map" maps a market slug, event slug or condition id to a strategy id;
anything unmapped goes to "default_strategy".
Run:  python3 real/sync.py        (append new activity, refresh positions, add an equity point)
"""
import json, os, time, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
API = 'https://data-api.polymarket.com/v2/'


def get(path, **q):
    url = API + path + '?' + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={'User-Agent': 'paper-dashboard/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def paged(path, **q):
    out, cur = [], None
    for _ in range(200):
        qq = dict(q, limit=500)
        if cur: qq['cursor'] = cur
        d = get(path, **qq)
        out += d.get('data', [])
        pg = d.get('pagination') or {}
        cur = pg.get('next_cursor')
        if not pg.get('has_more') or not cur: break
    return out


def strat(cfg, *keys):
    m = cfg.get('map', {})
    for k in keys:
        if k and k in m: return m[k]
    return cfg.get('default_strategy', 'manuell')


def main():
    cfg = json.load(open(P('real/config.json')))
    w = (cfg.get('wallet') or '').strip().lower()
    if not w:
        print('real/sync: no wallet in real/config.json - nothing to sync'); return
    seen = set()
    if os.path.exists(P('real/ledger.jsonl')):
        for ln in open(P('real/ledger.jsonl')):
            try: seen.add(json.loads(ln)['id'])
            except Exception: pass
    new = []
    for a in paged('activity', user=w):
        typ = a.get('type')
        if typ == 'TRADE': typ = a.get('side', 'TRADE')            # BUY / SELL
        rid = f"{a.get('transaction_hash')}:{a.get('token_id')}:{typ}:{a.get('size')}"
        if rid in seen: continue
        seen.add(rid)
        new.append(dict(id=rid, ts=a.get('timestamp'), type=typ, src='sync',
                        strategy=strat(cfg, a.get('slug'), a.get('event_slug'), a.get('condition_id')),
                        market=a.get('title'), slug=a.get('slug'), cid=a.get('condition_id'), outcome=a.get('outcome'),
                        size=a.get('size'), price=a.get('price'), usdc=a.get('usdc_size') or 0))
    with open(P('real/ledger.jsonl'), 'a') as fh:
        for r in sorted(new, key=lambda r: r['ts'] or 0): fh.write(json.dumps(r) + '\n')
    pos = []
    for p in paged('positions', user=w):
        if p.get('status') not in (None, 'OPEN') and not p.get('redeemable'): continue
        pos.append(dict(market=p.get('title'), slug=p.get('slug'), cid=p.get('condition_id'), outcome=p.get('outcome'),
                        size=p.get('current_size'), avg=p.get('avg_price'), price=p.get('current_price'),
                        value=p.get('current_value') or 0, upnl=p.get('unrealized_pnl'), redeemable=p.get('redeemable'),
                        strategy=strat(cfg, p.get('slug'), p.get('event_slug'), p.get('condition_id'))))
    json.dump(dict(synced=time.time(), wallet=w, positions=pos), open(P('real/positions.json'), 'w'))
    # equity point: net P&L = all non-deposit cash flows + open value
    cash = 0.0
    for ln in open(P('real/ledger.jsonl')):
        r = json.loads(ln); u = float(r.get('usdc') or 0); t = r.get('type')
        if t in ('BUY', 'SPLIT', 'FEE'): cash -= u
        elif t in ('SELL', 'REDEEM', 'REWARD', 'MERGE', 'CONVERSION', 'ADJUST'): cash += u
    val = sum(float(p['value']) for p in pos)
    with open(P('real/equity.jsonl'), 'a') as fh:
        fh.write(json.dumps(dict(ts=time.time(), cash=round(cash, 4), value=round(val, 4), net=round(cash + val, 4))) + '\n')
    print(f'real/sync: +{len(new)} ledger rows, {len(pos)} open positions, net ${cash + val:+.2f}')


if __name__ == '__main__':
    main()

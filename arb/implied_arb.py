"""Live scanner: logical-implication arbitrage between markets of the same match.
Pairs (X, Y) where payoff(X)+payoff(Y) >= 1 in every state; arb if ask(X)+ask(Y)+fees < 1."""
import sys, json, time, re
sys.path.insert(0, '/home/user/polyedge')
from datetime import datetime, timezone
import paper_trader as P
TYPES = ['moneyline','spreads','totals','both_teams_to_score','soccer_team_totals','first_half_totals','map_handicap','tennis_set_handicap','tennis_set_totals']
def discover(now, hrs=24):
    t0 = datetime.fromtimestamp(now, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    t1 = datetime.fromtimestamp(now + hrs * 3600, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    base = ("https://gamma-api.polymarket.com/markets/keyset?closed=false&limit=500" + ''.join('&sports_market_types=' + t for t in TYPES) + f"&end_date_min={t0}&end_date_max={t1}")
    out, cur = [], None
    for _ in range(60):
        d = P.get(base + (f'&after_cursor={cur}' if cur else ''))
        if not d: break
        for m in d.get('markets') or []:
            ev = (m.get('events') or [{}])[0]
            if not m.get('acceptingOrders') or not m.get('gameStartTime'): continue
            m['_event'] = ev.get('id'); m['_eventTitle'] = ev.get('title') or ''; out.append(m)
        cur = d.get('next_cursor')
        if not cur: break
    return out
def key(m): return (m['gameStartTime'][:16], m['_eventTitle'].split(' - ')[0].strip())
def scan():
    now = time.time(); ms = discover(now); ms = P.books(ms)
    G = {}
    for m in ms: G.setdefault(key(m), []).append(m)
    opps = []
    def leg(m, j):
        a = m['_a0'] if j == 0 else m['_a1']; sz = m['_a0sz'] if j == 0 else m['_a1sz']
        o = json.loads(m['outcomes'])[j]
        return (a, sz, P.rate(m), f"{m['question'][:60]} -> {o}")
    def chk(kind, L1, L2):
        (a1, s1, r1, d1), (a2, s2, r2, d2) = L1, L2
        if a1 is None or a2 is None: return
        cost = a1 + a2 + P.fee(a1, r1) + P.fee(a2, r2)
        if cost < 1.0:
            opps.append(dict(kind=kind, cost=round(cost, 4), edge=round(1 - cost, 4), depth=round(min(s1, s2), 1), l1=d1, l2=d2, a1=a1, a2=a2))
    for k, g in G.items():
        mls = [m for m in g if m.get('sportsMarketType') == 'moneyline']
        # team -> (market, outcome index) for "team wins"
        win = {}
        for m in mls:
            o = json.loads(m['outcomes'])
            if o[:2] == ['Yes', 'No']:
                t = re.sub(r'^Will (.*?) win.*$', r'\1', m['question']).strip(); win[t] = (m, 0, 1)   # yes idx, no idx
            else:
                for j, t in enumerate(o[:2]): win[t] = (m, j, 1 - j)
        for h in g:
            t = h.get('sportsMarketType')
            if t in ('spreads', 'map_handicap', 'tennis_set_handicap'):
                o = json.loads(h['outcomes']); line = float(h.get('line') or 0)
                fav = 0 if line < 0 else 1 if line > 0 else None
                if fav is None: continue
                A = o[fav]; B = o[1 - fav]
                # A covers (-k) implies A wins.  Buy "A wins" + "B +k"
                if A in win:
                    m, yi, ni = win[A]
                    chk('ML_A + spread_B+', leg(m, yi), leg(h, 1 - fav))
        # soccer: BTTS No + Over 1.5 ; first-half Under k + full Over k
        bt = [m for m in g if m.get('sportsMarketType') == 'both_teams_to_score']
        tot = {float(m.get('line')): m for m in g if m.get('sportsMarketType') == 'totals' and m.get('line') is not None}
        fh = {float(m.get('line')): m for m in g if m.get('sportsMarketType') == 'first_half_totals' and m.get('line') is not None}
        for b in bt:
            oo = json.loads(b['outcomes']); ino = oo.index('No') if 'No' in oo else 1
            if 1.5 in tot:
                tm = tot[1.5]; to = json.loads(tm['outcomes']); iov = to.index('Over') if 'Over' in to else 0
                chk('BTTS_No + Over1.5', leg(b, ino), leg(tm, iov))
        for L, f in fh.items():
            if L in tot:
                fo = json.loads(f['outcomes']); tm = tot[L]; to = json.loads(tm['outcomes'])
                chk('1H_Under + FT_Over', leg(f, fo.index('Under') if 'Under' in fo else 1), leg(tm, to.index('Over') if 'Over' in to else 0))
        # totals ladder: Over k_hi implies Over k_lo -> buy Under k_hi + Over k_lo
        Ls = sorted(tot)
        for i in range(len(Ls)):
            for j in range(i + 1, len(Ls)):
                lo, hi = tot[Ls[i]], tot[Ls[j]]
                ol = json.loads(lo['outcomes']); oh = json.loads(hi['outcomes'])
                if 'Over' in ol and 'Under' in oh:
                    chk('Over_lo + Under_hi', leg(lo, ol.index('Over')), leg(hi, oh.index('Under')))
    return ms, G, opps
if __name__ == '__main__':
    loop = len(sys.argv) > 1 and sys.argv[1] == 'loop'
    while True:
        try:
            ms, G, opps = scan()
            stamp = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')
            print(stamp, 'markets', len(ms), 'groups', len(G), 'opps', len(opps), flush=True)
            with open('/home/user/polyedge/arb/implied_arb.jsonl', 'a') as f:
                for o in opps: o['ts'] = stamp; f.write(json.dumps(o) + '\n')
            for o in sorted(opps, key=lambda o: -o['edge'])[:8]: print('  ', o['kind'], o['edge'], 'depth', o['depth'], '|', o['l1'], '|', o['l2'], flush=True)
        except Exception as e: print('err', repr(e), flush=True)
        if not loop: break
        time.sleep(900)

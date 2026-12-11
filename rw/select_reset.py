"""FULL RESET market selection (Dec 10 evening). Picks fresh markets for the fixed reward tests from today's data:
  universe = newest reward-universe snapshot (data/rw_snap), live reward markets with a tight book.
  Reward estimate per market = daily rate x our score / (Polymarket's own competition figure x rate + our score)  (no book guess).
  ns     ('sportsfutures'): 40 sports markets with the highest reward estimate at N=100, D=0.02 (the naive 'biggest reward' rule).
  combo  (and pause, same markets with a 6h pause): every candidate replayed honestly over the last 14 days (rw/replay.py
         real247 = same quoting/fill rules as the live sim) at D = 0.01/0.02/0.03; score per $ capital per day =
         reward estimate + min(0, inventory result at the bid)  -> a lucky price drift can never be the reason to pick a market;
         keep score > 0, best first, until $1000; the first $200 is the $200 subset.
  young: reward markets created < 14 days ago (not in combo), ranked by reward estimate per $ at N=max(min size,20), D=0.01.
Writes fresh state files for rw/reward_paper_ns.py, rw/reward_paper_combo.py (+ pause) and rw/reward_paper_young.py, and
rw/select_reset.json with the selection table."""
import sys, json, time, re
from types import SimpleNamespace
sys.path.insert(0, '/home/user/polyedge/rw')
import replay as RP
import numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
B = RP.B + 'rw/'; NOW = RP.NOW; T0 = NOW - 14 * 86400
SPORT = r'\bNBA\b|\bNFL\b|\bNHL\b|\bMLB\b|Premier League|Champions League|La Liga|Serie A|Bundesliga|Ligue 1|Super Bowl|Stanley Cup|World Series|Heisman|touchdown|rushing|receiving yards|passing yards|rebounds|assists|points per game|regular season|Rookie of the Year|MVP|Draft|playoffs|relegat|Ballon|Formula 1|F1 |Drivers|Grand Slam|Australian Open|UEFA|FIFA|NCAA|College Football'
S = RP.SN[-1].drop_duplicates('cid').copy()
end = pd.to_datetime(S.end, errors='coerce', utc=True); cr = pd.to_datetime(S.created, errors='coerce', utc=True)
S['days_left'] = (end - pd.Timestamp.now(tz='UTC')).dt.total_seconds() / 86400
S['age_d'] = (pd.Timestamp.now(tz='UTC') - cr).dt.total_seconds() / 86400
C = S[(S.rate > 0) & (S.v >= 0.02) & (S.spr <= 0.06) & S.mid.between(0.12, 0.88) & (S.days_left > 10) & (S.mn <= 250)].copy()
# rough pre-rank with the book, then Polymarket's competition figure for the top candidates
C['N'] = C.mn.clip(lower=20)
C['sc1'] = C.N * ((C.v - 0.01) / C.v) ** 2
C['pre'] = C.rate * C.sc1 / (np.minimum(C.Q0, C.Q1) + C.sc1) / (C.N * 0.98)
C = C.sort_values('pre', ascending=False).head(260)
sp = S[S.q.str.contains(SPORT, regex=True) & ~S.q.str.contains('OpenAI|Box Office|election|JOLTS|market cap', regex=True)
       & (S.rate > 0) & (S.v > 0.02) & (S.spr <= 0.06) & S.mid.between(0.12, 0.88) & (S.days_left > 3) & (S.mn <= 100)]
young = S[(S.age_d < 14) & (S.rate > 0) & (S.v >= 0.02) & (S.spr <= 0.06) & S.mid.between(0.12, 0.88) & (S.days_left > 7) & (S.mn <= 250)]
cids = sorted(set(C.cid) | set(sp.cid) | set(young.cid))


def mc(cid):
    try: return cid, (RP.J(RP.get(f'https://clob.polymarket.com/rewards/markets/{cid}')) or {}).get('data', [{}])[0].get('market_competitiveness')
    except Exception: return cid, None


with ThreadPoolExecutor(8) as ex: MC = dict(ex.map(mc, cids))
print('candidates', len(C), 'sports', len(sp), 'young', len(young), 'with PM competition', sum(v is not None for v in MC.values()), flush=True)


def rew_day(r, N, D):
    m = MC.get(r.cid)
    if m is None or N < r.mn or D >= r.v: return 0.0
    sc = N * ((r.v - D) / r.v) ** 2
    return float(r.rate) * sc / (m * float(r.rate) + sc)


# ---- combo: honest 14-day replay ----
def work(r):
    try:
        tok = r.t0; h = RP.prices(tok, T0, NOW)
        if len(h) < 200: return None
        t0 = max(T0, h[0]['t']); tr = RP.trades(r.cid, t0)
        if tr and len(tr) >= 39000: t0 = max(t0, tr[0]['timestamp'])
        days = (NOW - t0) / 86400
        if days < 5: return None
        tick = float(r.tick or 0.01); spr = float(RP.SPR.get(r.cid, r.spr)); N = int(r.N); best = None
        for D in (0.01, 0.02, 0.03):
            if D >= r.v: continue
            x = RP.sim(h, tr, np.array([]), t0, NOW, N, D, tick, spr, 0, 3, 'real247', snap=RP.SNAPS.get(r.cid))
            inv = RP.value(x, spr, 'bid'); cap = N * (1 - 2 * D); rd = rew_day(r, N, D)
            score = (rd * days + min(0.0, inv)) / cap / days
            row = dict(cid=r.cid, slug=r.slug, q=r.q, N=N, D=D, cap=cap, days=round(days, 1), rew_day=round(rd, 3), inv_bid=round(inv, 2),
                       fills=x['fills'], score=score, toks=[r.t0, r.t1])
            if best is None or score > best['score']: best = row
        return best
    except Exception as e:
        print('fail', r.slug, repr(e)[:120], flush=True); return None


def prefetch(r):
    try:
        h = RP.prices(r.t0, T0, NOW)
        if len(h) >= 200: RP.trades(r.cid, max(T0, h[0]['t']))
    except Exception as e: print('prefetch fail', r.slug, repr(e)[:100], flush=True)


import os
if '--reuse' in sys.argv and os.path.exists(B + 'select_reset_W.pkl') and time.time() - os.path.getmtime(B + 'select_reset_W.pkl') < 3 * 3600:
    W = pd.read_pickle(B + 'select_reset_W.pkl'); C = C.iloc[:0]
with ThreadPoolExecutor(8) as ex: list(ex.map(prefetch, C.itertuples()))          # network: threads
print('data cached', flush=True)
if len(C):
  with ProcessPoolExecutor(4) as ex: W = [w for w in ex.map(work, [SimpleNamespace(**d) for d in C.to_dict('records')], chunksize=4) if w]   # CPU: 4 processes
  W = pd.DataFrame(W).sort_values('score', ascending=False); W.to_pickle(B + 'select_reset_W.pkl')
print('replayed', len(W), 'positive', (W.score > 0).sum(), flush=True)
SI = S.set_index('cid')
def share(cid, N, D):
    r = SI.loc[cid]; m = MC.get(cid)
    if m is None or D >= r.v: return 1.0
    sc = N * ((r.v - D) / r.v) ** 2; return sc / (m * float(r.rate) + sc)
# trap guard: never rely on taking most of a pool nobody else wants (zero-competition markets = adverse selection; Dec 9-10)
W['share'] = [share(r.cid, r.N, r.D) for r in W.itertuples()]
# reward with TODAY's competition (new reward markets fill up with competitors within hours)
W['rew_day'] = [rew_day(SimpleNamespace(cid=r.cid, **SI.loc[r.cid][['rate', 'v', 'mn']].to_dict()), r.N, r.D) for r in W.itertuples()]
W['score'] = (W.rew_day * W.days + W.inv_bid.clip(upper=0)) / W.cap / W.days
W = W.sort_values('score', ascending=False)
print('combo candidates with our share <= 50%:', int(((W.score > 0) & (W.share <= 0.5)).sum()), flush=True)
combo = []; c = 0; c2 = 0
for r in W[(W.score > 0) & (W.share <= 0.5)].itertuples():
    if c + r.cap > 1000: continue
    c += r.cap; in200 = c2 + r.cap <= 200
    if in200: c2 += r.cap
    combo.append(dict(r._asdict(), in200=in200))
combo_c = {x['cid'] for x in combo}

# ---- ns: naive top reward, sports ----
sp = sp.assign(rd=[rew_day(r, 100, 0.02) for r in sp.itertuples()], sh=[share(r.cid, 100, 0.02) for r in sp.itertuples()])
sp = sp[sp.sh <= 0.5].sort_values('rd', ascending=False).head(40)
# ---- young ----
yg = young[~young.cid.isin(combo_c)].copy(); yg['N'] = yg.mn.clip(lower=20); yg['cap'] = yg.N * 0.98
yg['rd'] = [rew_day(r, int(r.N), 0.01) for r in yg.itertuples()]; yg['ypc'] = yg.rd / yg.cap
yg['sh'] = [share(r.cid, int(r.N), 0.01) for r in yg.itertuples()]
yg = yg[(yg.rd > 0) & (yg.sh <= 0.5)].sort_values('ypc', ascending=False)
young_sel = []; c = 0; c2 = 0
for r in yg.itertuples():
    if c + r.cap > 1000: continue
    c += r.cap; in200 = c2 + r.cap <= 200
    if in200: c2 += r.cap
    young_sel.append(SimpleNamespace(**r._asdict(), in200=in200))

now = time.time()
Z = dict(reward=0.0, inv0=0.0, inv1=0.0, cash=0.0, fills=0, samples=0, share_sum=0.0, q0=None, q1=None, c0=0.0, c1=0.0, p0=0, p1=0, xfills=0, mh=[])
def mk(slug, q, toks, **kw): return dict(slug=slug, q=q, toks=list(toks), last_ts=int(now), **Z, **kw)
st_ns = {'start': now, 'mk': {r.cid: mk(r.slug, r.q, [r.t0, r.t1]) for r in sp.itertuples()}}
st_combo = {'start': now, 'mk': {x['cid']: mk(x['slug'], x['q'], x['toks'], D=x['D'], N=x['N'], cap=x['cap'], in200=x['in200']) for x in combo}}
st_young = {'start': now, 'mk': {r.cid: mk(r.slug, r.q, [r.t0, r.t1], D=0.01, N=int(r.N), cap=float(r.cap), in200=bool(r.in200)) for r in young_sel}}
if '--write' in sys.argv:
    json.dump(st_ns, open(B + 'reward_paper_ns_state.json', 'w'))
    json.dump(st_combo, open(B + 'reward_combo_state.json', 'w'))
    json.dump(st_combo, open(B + 'reward_combo_pause_state.json', 'w'))
    json.dump(st_young, open(B + 'reward_young_state.json', 'w'))
json.dump(dict(at=now, combo=[{k: v for k, v in x.items() if k != 'Index'} for x in combo], replayed=W.drop(columns=['toks']).to_dict('records'),
               ns=sp[['slug', 'q', 'rd']].to_dict('records'), young=[dict(slug=r.slug, q=r.q, N=int(r.N), rd=r.rd, in200=bool(r.in200)) for r in young_sel]),
          open(B + 'select_reset.json', 'w'), indent=1, default=float)
pd.set_option('display.width', 220)
print('COMBO', len(combo), 'markets, $', round(sum(x['cap'] for x in combo)), '| $200 subset', sum(x['in200'] for x in combo))
print(pd.DataFrame(combo)[['q', 'N', 'D', 'days', 'rew_day', 'share', 'inv_bid', 'fills', 'score', 'in200']].head(40).to_string())
print('NS', len(sp), 'reward/day sum', round(sp.rd.sum(), 1)); print('YOUNG', len(young_sel), 'reward/day sum', round(sum(r.rd for r in young_sel), 1))

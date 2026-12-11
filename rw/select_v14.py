"""Reward v14 rotation selector: every day re-pick the reward markets from the last 7 days of 1-min replay (v13 kernel, rule base, daily windows) with score mix = (mean reward + min(0, mean inventory P&L at bid)) / cap, greedy within $1000 (first $200 flagged in200). Markets where the live hf2 simulator shows an inventory loss worse than 3% of cap in any portfolio are excluded. Writes reward_v14rot_state.json (all), reward_v14rot1_state.json (same set, used with cap 1xN in hf) and reward_v14rotsafe_state.json (share <= 0.5). Backtest: rw/v14_analyze.log (daily_mix7). Also writes v17 (Dec 11 evening): same selection but the 7-day inventory term includes an extra adverse cost of 3 c per filled share, and markets with competitiveness mc <= 0 are skipped. python3 rw/select_v14.py [--loop]"""
import sys, json, time, os, subprocess, datetime
sys.path.insert(0, '/home/user/polyedge/rw')
import v14_rot as V
import numpy as np, pandas as pd
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
RP = V.RP; G = V.G; T0 = V.T0; NOW = V.NOW; B = V.B


def build():
    V.RULES = {'base': G.RULES['base']}
    S = RP.SN[-1].drop_duplicates('cid').copy()
    end = pd.to_datetime(S.end, errors='coerce', utc=True)
    S['days_left'] = (end - pd.Timestamp.now(tz='UTC')).dt.total_seconds() / 86400
    C = S[(S.rate > 0) & (S.v >= 0.02) & (S.spr <= 0.08) & S.mid.between(0.10, 0.90) & (S.days_left > 5) & (S.mn <= 250)].copy()
    C['N'] = C.mn.clip(lower=20)
    C['sc1'] = C.N * ((C.v - 0.01) / C.v) ** 2
    C['pre'] = C.rate * C.sc1 / (np.minimum(C.Q0, C.Q1) + C.sc1) / (C.N * 0.98)
    C = C.sort_values('pre', ascending=False).head(300)

    def info(cid):
        try:
            d = (RP.J(RP.get(f'https://clob.polymarket.com/rewards/markets/{cid}')) or {}).get('data', [{}])[0]
            st = min((c.get('start_date') for c in d.get('rewards_config') or [] if c.get('start_date')), default=None)
            return cid, (d.get('market_competitiveness'), pd.Timestamp(st, tz='UTC').timestamp() if st else None)
        except Exception: return cid, (None, None)

    done = [0]
    t = time.time()

    def fetch(r):
        done[0] += 1
        if done[0] % 25 == 0: print('fetched', done[0], round(time.time() - t), 's', flush=True)
        try:
            h = RP.prices(r.t0, T0, NOW)
            tr = RP.trades(r.cid, max(T0, h[0]['t'])) if len(h) >= 200 else []
            return r.cid, (h, tr)
        except Exception as e: return r.cid, None

    print('start', len(C), flush=True)
    with ThreadPoolExecutor(8) as ex: INFO = dict(ex.map(info, C.cid))
    print('info done', round(time.time() - t), flush=True)
    with ThreadPoolExecutor(8) as ex: DATA = dict(ex.map(fetch, C.itertuples()))
    print(f'{len(C)} candidates, data in {time.time() - t:.0f}s', flush=True)
    rows = []; meta = {}; skipped = 0
    for r in C.itertuples():
        mc, rst = INFO.get(r.cid, (None, None)); d = DATA.get(r.cid)
        if mc is None or not d or len(d[0]) < 200: continue
        if len(d[1]) >= 39000:
            skipped += 1; continue
        rr = SimpleNamespace(cid=r.cid, N=r.N, tick=r.tick, v=float(r.v), rate=float(r.rate), mc=float(mc), rstart=rst, spr=r.spr)
        A = G.prep(rr, *d)
        rows += V.run_days(rr, A)
        meta[r.cid] = dict(q=r.q, slug=r.slug, rate=float(r.rate), v=float(r.v), mn=float(r.mn), mid=float(r.mid), mc=float(mc), days_left=float(r.days_left),
                           toks=[r.t0, r.t1], tick=float(r.tick or 0.01), wide_frac=float(A['wide'].mean()))
    R = pd.DataFrame(rows)
    print('skipped (>=39000 trades):', skipped, flush=True)
    print(f'{len(meta)} markets simulated, {len(R)} rows in {time.time() - t:.0f}s', flush=True)
    return R, meta


def hf2_bad():
    try:
        import hf as H
        st = json.load(open(B + 'hf2_state.json'))
        bad = set()
        for p in st['pf'].values():
            for cid, x in p['mk'].items():
                if H.value(x) < -0.03 * x['cap']: bad.add(cid)
        return bad
    except Exception as e:
        print('hf2_bad failed:', e, flush=True)
        return set()


def select(R, meta, bad, safe=False, X=0.0):
    R = R[R.rule == 'base']
    if len(R) == 0: return []
    last = R.day.max()
    R = R[R.day >= last - 6]
    cand = []
    for cid, g in R.groupby('cid'):
        if len(g) < 3 or cid in bad: continue
        if safe and g.share.iloc[0] > 0.5: continue
        if X > 0 and not (meta[cid].get('mc') or 0) > 0: continue
        rew_m = float(g.rew.mean()); inv_m = float((g.inv_bid - X * g.fills * g.N).mean()); cap = float(g.cap.iloc[0])
        score = (rew_m + min(0, inv_m)) / cap
        if score > 0:
            cand.append(dict(cid=cid, q=meta[cid]['q'], N=float(g.N.iloc[0]), cap=cap, score_pct=100 * score, rew_day=rew_m,
                             inv_day=inv_m, share=float(g.share.iloc[0]), in200=False))
    cand.sort(key=lambda x: -x['score_pct'])
    used = 0.0; c200 = 0.0; out = []
    for x in cand:
        if used + x['cap'] <= 1000:
            used += x['cap']
            x['in200'] = bool(c200 + x['cap'] <= 200)
            if x['in200']: c200 += x['cap']
            out.append(x)
    return out


def write(name, lst, meta):
    p = B + 'reward_%s_state.json' % name
    try: start = json.load(open(p))['start']
    except Exception: start = time.time()
    mk = {x['cid']: {'slug': meta[x['cid']]['slug'], 'q': x['q'], 'toks': meta[x['cid']]['toks'], 'N': x['N'], 'D': 0.04, 'cap': x['cap'], 'in200': x['in200']}
          for x in lst}
    json.dump({'start': start, 'mk': mk}, open(p + '.tmp', 'w'))
    os.replace(p + '.tmp', p)


def main_once():
    R, meta = build()
    bad = hf2_bad()
    lst = select(R, meta, bad)
    write('v14rot', lst, meta); write('v14rot1', lst, meta)
    lst_safe = select(R, meta, bad, safe=True)
    write('v14rotsafe', lst_safe, meta)
    lst17 = select(R, meta, bad, X=0.03)
    write('v17', lst17, meta)
    try: v12 = set(json.load(open(B + 'reward_v12_state.json'))['mk'])
    except Exception: v12 = set()
    by = {x['cid']: x for x in lst}
    cmp_ = []
    for cid in sorted(v12):
        x = by.get(cid)
        q = (meta.get(cid) or {}).get('q') or json.load(open(B + 'reward_v12_state.json'))['mk'][cid].get('q') or cid
        row = dict(cid=cid, q=q, kept=x is not None, score_pct=x['score_pct'] if x else None, rew_day=x['rew_day'] if x else None,
                   inv_day=x['inv_day'] if x else None, bad=cid in bad)
        cmp_.append(row)
        print(f"  {str(q)[:60]:60s} kept={'yes' if row['kept'] else 'no'} score%={'%.2f' % x['score_pct'] if x else 'n/a'} "
              f"rew={'%.2f' % x['rew_day'] if x else 'n/a'} inv={'%.2f' % x['inv_day'] if x else 'n/a'} hf2bad={'yes' if row['bad'] else 'no'}")
    ov = len(v12 & set(by))
    print(f"v14rot count {len(lst)} total cap {sum(x['cap'] for x in lst):.1f} | v14rotsafe count {len(lst_safe)} | overlap with v12 {ov} | "
          f"v12 dropped {len(v12) - ov} | new added {len(by) - ov} | hf2 bad {len(bad)} | v17 count {len(lst17)} cap {sum(x['cap'] for x in lst17):.1f}")
    json.dump({'at': time.time(), 'v14rot': lst, 'v14rotsafe': lst_safe, 'v17': lst17, 'v12_compare': cmp_, 'bad': sorted(bad)}, open(B + 'select_v14.json', 'w'))


def main_v17_only():
    R, meta = build()
    bad = hf2_bad()
    lst17 = select(R, meta, bad, X=0.03)
    write('v17', lst17, meta)
    print(f"v17 only: count {len(lst17)} cap {sum(x['cap'] for x in lst17):.1f}", flush=True)
    for x in lst17:
        print(f"  {x['q'][:70]:70s} score%={x['score_pct']:.2f} rew={x['rew_day']:.2f} inv={x['inv_day']:.2f}")


if __name__ == '__main__':
    if '--v17-only' in sys.argv:
        main_v17_only()
    elif '--loop' in sys.argv:
        while True:
            now = datetime.datetime.now(datetime.timezone.utc)
            b = now.replace(hour=0, minute=20, second=0, microsecond=0)
            if b > now: b -= datetime.timedelta(days=1)
            last = b.timestamp()
            try:
                at = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'select_v14.json')))['at']
            except Exception:
                at = None
            if at is not None and at >= last:
                iso = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).isoformat()
                print(time.strftime('%Y-%m-%d %H:%M:%S'), f'selection already done at {iso(at)} (after {iso(last)}), skipping', flush=True)
            else:
                subprocess.run([sys.executable, os.path.abspath(__file__)])
            now = datetime.datetime.now(datetime.timezone.utc)
            nxt = now.replace(hour=0, minute=20, second=0, microsecond=0)
            if nxt <= now: nxt += datetime.timedelta(days=1)
            print(time.strftime('%Y-%m-%d %H:%M:%S'), 'selection done, sleeping until', nxt.isoformat(), flush=True)
            time.sleep((nxt - now).total_seconds())
    else:
        main_once()

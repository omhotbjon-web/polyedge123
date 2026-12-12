#!/usr/bin/env python3
"""Build dash/index.html: one self-contained page tracking every paper test, plus real-money results.

Reads paper logs (time series of the summary lines) and state files (open positions/bets),
and real/ledger.jsonl + real/positions.json (written by real/sync.py or real/add.py).
Run:  python3 dash/build.py            -> writes dash/index.html and dash/data.json
"""
import json, os, re, time, datetime as dt, glob

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P = lambda *a: os.path.join(ROOT, *a)
NUM = r'\$?([+-]?[\d,]*\.?\d+)'


def f(x): return float(x.replace(',', ''))


def jload(path, default=None):
    try: return json.load(open(P(path)))
    except Exception: return default


# ---------- log parsing ----------
def read_lines(path):
    try: return open(P(path), errors='replace').read().splitlines()
    except Exception: return []


def stamp(lines, start_ts, rx):
    """Yield (epoch, match) for summary lines. Lines start with 'MM-DD HH:MM' or bare 'HH:MM';
    for bare times the day is inferred from the strategy start and rolls when the clock goes backwards."""
    year = dt.datetime.fromtimestamp(start_ts or time.time(), dt.timezone.utc).year
    day = dt.datetime.fromtimestamp(start_ts or time.time(), dt.timezone.utc).date()
    prev = None
    for ln in lines:
        m = rx.search(ln)
        if not m: continue
        d = re.match(r'(\d\d)-(\d\d) (\d\d):(\d\d)', ln)
        if d:
            mo, dd, hh, mi = map(int, d.groups())
            t = dt.datetime(year, mo, dd, hh, mi, tzinfo=dt.timezone.utc)
            day = t.date()
        else:
            h = re.match(r'(\d\d):(\d\d)', ln)
            if not h: continue
            hh, mi = map(int, h.groups())
            if prev is not None and hh * 60 + mi < prev - 60: day = day + dt.timedelta(days=1)
            prev = hh * 60 + mi
            t = dt.datetime(day.year, day.month, day.day, hh, mi, tzinfo=dt.timezone.utc)
        if d: prev = t.hour * 60 + t.minute
        yield t.timestamp(), m


def thin(pts, n=400):
    if len(pts) <= n: return pts
    step = len(pts) / n
    out = [pts[int(i * step)] for i in range(n)]
    if out[-1] != pts[-1]: out.append(pts[-1])
    return out


RW_BLOCK = re.compile(r'(\d+) mkts cap \$(\d+)(?: exp \$([\d.]+)/d)? rewards \$([+-]?[\d.]+) inv \$([+-]?[\d.]+) fills (\d+) net \$([+-]?[\d.]+)')
BET = re.compile(r'(\d+) bets(?: \((\d+) ev(?:ents)?\))?, (\d+) settled(?:, won (\d+))?, pnl \$([+-]?[\d.]+)')


def reward_series(lines, start, label_rx):
    rx = re.compile(label_rx + r'\s*' + RW_BLOCK.pattern)
    pts = []
    for t, m in stamp(lines, start, rx):
        n, cap, exp, rew, inv, fills, net = m.groups()
        ob = re.search(r' obs ([\d.]+)h', m.string)
        pts.append(dict(t=t, n=int(n), cap=f(cap), exp=f(exp) if exp else None, rew=f(rew), inv=f(inv), fills=int(fills), net=f(net), obs=f(ob.group(1)) if ob else None))
    return pts


def bet_series(lines, start, label_rx):
    rx = re.compile(label_rx + r'\s*' + BET.pattern)
    pts = []
    for t, m in stamp(lines, start, rx):
        bets, ev, settled, won, pnl = m.groups()
        pts.append(dict(t=t, bets=int(bets), settled=int(settled), won=int(won) if won else None, net=f(pnl)))
    return pts


# ---------- strategy registry ----------
def reward_positions(mk):
    rows = []
    for k, x in (mk or {}).items():
        rows.append(dict(market=x.get('q') or (x.get('slug') or k).replace('-', ' '), reward=round(x.get('reward', 0), 2),
                         inv_yes=round(x.get('inv0', 0), 1), inv_no=round(x.get('inv1', 0), 1),
                         fills=x.get('fills', 0), size=x.get('N'), mid=x.get('mid')))
    rows.sort(key=lambda r: -r['reward'])
    return rows


def bet_positions(pos, side=''):
    rows = []
    for k, x in (pos or {}).items():
        res = x.get('res')
        rows.append(dict(market=x.get('q') or x.get('slug') or k, side=x.get('side') or side, price=round(x.get('ask', 0), 3),
                         cost=round(x.get('cost', 0), 3), model=x.get('model'),
                         status='åpen' if res is None else ('vunnet' if res == 1 else 'tapt'),
                         opened=x.get('t')))
    rows.sort(key=lambda r: -(r['opened'] or 0))
    return rows


def fair_w(spr):
    """weight on the spread above the bid: 0.5 (= mid) when the spread is <= 2 c, sliding linearly to 0.2 at >= 30 c,
    so the wider the spread, the more pessimistic the value."""
    if spr <= 0.02: return 0.5
    if spr >= 0.30: return 0.2
    return 0.5 - 0.3 * (spr - 0.02) / 0.28


def fair_px(x, k):
    """fair value of one token-k share: bid + w(spread) x (ask - bid); ask_k = 1 - best bid of the other token."""
    b = x.get('b%d' % k) or []; o = x.get('b%d' % (1 - k)) or []
    bid = b[0][0] if b else None; ask = 1 - o[0][0] if o else None
    if bid is None and ask is None: return None
    if bid is None: return ask * 0.5
    if ask is None: return bid
    if ask < bid: return (ask + bid) / 2
    return bid + fair_w(ask - bid) * (ask - bid)


def inv_marks(mk):
    """(fair, mid) value of the open inventory + cash of the given markets"""
    fair = mid = 0.0
    for x in mk.values():
        m = x.get('mid') if x.get('mid') is not None else 0.5
        vm = x.get('cash', 0) + x.get('inv0', 0) * m + x.get('inv1', 0) * (1 - m)
        mid += vm
        if x.get('resolved'): fair += vm; continue
        v = x.get('cash', 0)
        for k in (0, 1):
            q = x.get('inv%d' % k, 0)
            if q:
                p = fair_px(x, k)
                v += q * (p if p is not None else (m if k == 0 else 1 - m))
        fair += v
    return fair, mid


RETIRED = {'ns', 'combo', 'pause', 'young', 'dyn200', 'dyn1000', 'v3all', 'v3sel', 'v3sel2', 'v4', 'v5', 'v5night', 'v14rot', 'v14rotsafe'}
def build_paper():
    S = []

    def add(sid, name, group, desc, series, unit_cap=None, positions=None, kind='reward', status='aktiv', extra=None):
        main = series.get('Netto') or next(iter(series.values()), [])
        last = main[-1] if main else None
        S.append(dict(id=sid, name=name, group=group, desc=desc, kind=kind, status=status, cap=unit_cap,
                      series={k: thin([[p['t'], p['net'] if k == 'Netto' or kind != 'reward' else p[{'Belønning': 'rew', 'Beholdning': 'inv'}[k]]] for p in v]) for k, v in series.items()},
                      last=last, first_t=main[0]['t'] if main else None, positions=positions or [], extra=extra or {}))

    # reward farming tests: ONLY the high-fidelity simulator (rw/hf.py) counts; the 5-min selector scripts just pick markets
    HF = [('rw-ns', 'ns', '', 'Reward: sportsfutures', 4000, '40 sportsmarkeder med størst belønning (naiv regel), 100 aksjer per side, 2 c fra midten.'),
          ('rw-combo', 'combo', '', 'Reward: combo $1000', 1000, 'Markeder valgt ved ærlig 14-dagers replay (belønning + tap på lager, flaks teller ikke), alltid tosidig.'),
          ('rw-combo-200', 'combo', '$200', 'Reward: combo $200', 200, 'De beste combo-markedene innenfor $200.'),
          ('rw-pause', 'pause', '', 'Reward: combo + pause $1000', 1000, 'Samme markeder som combo, men en side pauses 6 t etter fill.'),
          ('rw-pause-200', 'pause', '$200', 'Reward: combo + pause $200', 200, 'Combo + pause innenfor $200.'),
          ('rw-young', 'young', '', 'Reward: unge markeder $1000', 1000, 'Markeder som fikk belønning de siste 14 dagene, rangert på belønning per $.'),
          ('rw-young-200', 'young', '$200', 'Reward: unge markeder $200', 200, 'Unge markeder innenfor $200.'),
          ('rw-dyn-200', 'dyn200', '', 'Reward: dynamisk $200', 200, 'Omallokeres hver 30. min fra hele belønningsuniverset, 6 t pause etter fill.'),
          ('rw-dyn-1000', 'dyn1000', '', 'Reward: dynamisk $1000', 1000, 'Som dynamisk $200, med $1000.'),
          ('rw-v3-all', 'v3all', '', 'Reward v3: alle', 1000, 'Omallokeres hver 2. time, alle markeder, 1 tick fra midten. Kontrollgruppe.'),
          ('rw-v3-sel', 'v3sel', '', 'Reward v3: rolige markeder', 1000, 'Kun rolige markeder (ingen bok-kryss, lav volatilitet), 1 c fra midten.'),
          ('rw-v3-sel2', 'v3sel2', '', 'Reward v3: rolige, 2 c', 1000, 'Rolige markeder, 2 c fra midten.'),
          ('rw-v4', 'v4', '', 'Reward v4: 3 c + 6 t pause $1000', 1000, 'Ny modell (10. des): 3 c fra midten, 6 t pause på siden som ble fylt. Markeder valgt på siste 7 dagers ærlige replay (belønning + tap på lager).'),
          ('rw-v4-200', 'v4', '$200', 'Reward v4: 3 c + 6 t pause $200', 200, 'v4 innenfor $200.'),
          ('rw-v4safe', 'v4safe', '', 'Reward v4 trygg: maks 50 % av potten', 1000, 'Som v4, men bare markeder der vi ville tatt høyst halvparten av belønningspotten (unngår feller med lite konkurranse).'),
          ('rw-v5', 'v5', '', 'Reward v5: 3 c + rask avvikling + aktivitetsvakt $1000', 1000, 'Ny modell (10. des natt): 3 c fra midten; med lager bys motsatt side 1 c fra midten for å bli kvitt lageret raskt; står over når det er handlet mer enn 2x vår størrelse siste 10 min. Valgt på siste 7 dagers ærlige replay.'),
          ('rw-v5-200', 'v5', '$200', 'Reward v5 $200', 200, 'v5 innenfor $200.'),
          ('rw-v5safe', 'v5safe', '', 'Reward v5 trygg: maks 50 % av potten', 1000, 'Som v5, men bare markeder der vi tar høyst halve belønningspotten.'),
          ('rw-v5night', 'v5night', '', 'Reward v5 natt: pause i amerikansk handelstid', 1000, 'Som v5, men ingen quotes 13-21 UTC (når nyheter og informerte handlere er mest aktive); avvikling på midten.'),
          ('rw-v12', 'v12', '', 'Reward v12 $1000', 1000, 'v12 ($1000): 4 c fra midten, avvikling 1 c, aktivitetsvakt 2×N, wide-vakt. Beste regel i 6-ukers walk-forward (positiv hver uke, robust mot konkurranse 0,5–4×). Start 10. des ~22:10 UTC.'),
          ('rw-v12-200', 'v12', '$200', 'Reward v12 $200', 200, 'v12 $200-delsett (de øverste markedene, ikke en skalert kopi).'),
          ('rw-v12safe', 'v12safe', '', 'Reward v12 trygg: maks 50 % av potten', 1000, 'v12safe ($1000): som v12, men bare markeder der vår andel av poolen er ≤ 50 %.'),
          ('rw-v13', 'v13', '', 'Reward v13', 1000, 'Som v12, men maks én fylling per side per marked (cap 1×N), 24 t pause på siden etter fylling, og trekker alle ordre i 4 t hvis prisen beveger seg ≥2 cent på 5 min.'),
          ('rw-v13safe', 'v13safe', '', 'Reward v13 safe', 1000, 'Samme regler som v13, på v12safe-markedene.'),
          ('rw-v13mg', 'v13mg', '', 'Reward v13 (kun vakt)', 1000, 'v12 + kun bevegelsesvakten (≥2 cent på 5 min → ingen ordre i 4 t). Isolerer effekten av vakten.'),
          ('rw-v13cap', 'v13cap', '', 'Reward v13 (kun cap)', 1000, 'v12 + kun cap 1×N og 24 t pause etter fylling. Isolerer effekten av fyllingsgrensen.'),
          ('rw-v13c1', 'v13c1', '', 'Reward v13 (cap 1, ingen pause)', 1000, 'v12 med maks én fylling per side per marked (cap 1×N), uten pause og uten vakt. Best av de nye reglene i 42-dagers backtest (positiv alle 5 uker, verste marked −34 mot −88 for v12).'),
          ('rw-v14rot', 'v14rot', '', 'v14 rotasjon', 1000, 'Markedene velges på nytt hver natt: siste 7 dagers belønning minus tap på lager, markeder med tap i live-simulatoren kastes ut. Ellers som v12.'),
          ('rw-v14rot1', 'v14rot1', '', 'v14 rotasjon, lager maks 1×N', 1000, 'Som v14 rotasjon, men maks 1×N aksjer lager per side.'),
          ('rw-v14rotsafe', 'v14rotsafe', '', 'v14 rotasjon safe', 1000, 'Som v14 rotasjon, men bare markeder der vår andel av belønningen er ≤ 50 %.'),
          ('rw-v16', 'v16', '', 'Reward v16: rotasjon + cap 1 + stor-handel-vakt (10×N)', 1000, 'Som v14 rotasjon med lager maks 1×N, pluss vakt: en enkelt handel på ≥ 10×N aksjer mot én side trekker ordren vår på den siden og holder den av i 10 min.'),
          ('rw-v16g1', 'v16g1', '', 'Reward v16: rotasjon + cap 1 + stor-handel-vakt (1×N)', 1000, 'Som v16, men vakten utløses av en enkelt handel på ≥ 1×N aksjer.'),
          ('rw-v17', 'v17', '', 'Reward v17: omhu-utvalg (straff for fills)', 1000, 'Som v16 (rotasjon + maks 1×N + stor-handel-vakt), men markedene velges med et ekstra tap på 3 cent per fylte aksje i 7-dagers-scoren, slik live-simuleringene viser. Velger færre markeder der vi blir fylt ofte, og hopper over markeder uten målt konkurranse. Start 11. des kveld.')]
    def hf_rows(logpath, prefix, state, rows, id_fn=lambda x: x, name_sfx='', desc_fn=lambda d: d, skip_empty=False):
        hst = jload(state, {}); L = [l for l in read_lines(logpath) if prefix in l]
        for sid, k, sub, name, cap, desc in rows:
            lab = re.escape(k) + (r' \$200' if sub else '') + ':'
            pts = reward_series(L, hst.get('pf_start', {}).get(k, hst.get('start')), r'\| ' + lab)
            pf = (hst.get('pf') or {}).get(k, {})
            mk = {c: x for c, x in (pf.get('mk') or {}).items() if x.get('in200') or not sub}
            ex = {}
            Lk = next((l for l in reversed(L) if '| ' + k + (' $200' if sub else '') + ':' in l), None)
            if Lk:
                m = re.search(r'\| ' + lab + r' .*?\(queue fills (\d+), sweep (\d+), cross (\d+), peak cap \$(\d+), since ([\d.]+)h\)', Lk)
                if m: ex = dict(qfills=int(m.group(1)), wfills=int(m.group(2)), xfills=int(m.group(3)), peak=None if sub else float(m.group(4)), hours=float(m.group(5)))
            if not sub: ex['closed'] = pf.get('n_closed')
            ex['fsh'] = round(sum((x.get('fills') or 0) * (x.get('N') or 0) for x in mk.values()), 1)
            fr, md = inv_marks(mk); cl = 0.0 if sub else (pf.get('closed_pnl') or 0.0)
            ex['inv_fair'] = round(cl + fr, 2); ex['inv_mid'] = round(cl + md, 2)
            ex['inv_cost'] = round(sum((x.get('c0') or 0) + (x.get('c1') or 0) for x in mk.values() if not x.get('resolved')), 2)
            ex['inv_sh'] = round(sum((x.get('inv0') or 0) + (x.get('inv1') or 0) for x in mk.values() if not x.get('resolved')), 1)
            ob = [p['obs'] for p in pts if p.get('obs') is not None]
            ex['obs_h'] = round(ob[-1] - ob[0], 2) if len(ob) >= 2 else None
            if not L and skip_empty: continue
            add(id_fn(sid), name + name_sfx, 'Likviditetsbelønning', desc_fn(desc), {'Netto': pts, 'Belønning': pts, 'Beholdning': pts}, cap, reward_positions(mk), extra=ex, status='avsluttet' if k in RETIRED else 'aktiv')

    RT_KEYS = {'combo', 'pause', 'young', 'v4', 'v5', 'v5safe', 'v12', 'v12safe', 'v13', 'v13safe', 'v13mg', 'v13cap', 'v13c1', 'v14rot', 'v14rot1', 'v14rotsafe', 'v16', 'v16g1', 'v17'}
    hf_rows('rw/hf2.log', '| hf2 hrs', 'rw/hf2_state.json', [r for r in HF if r[1] in RT_KEYS], lambda i: 'rt-' + i[3:], '', lambda d: d, True)

    # directional / bet tests
    st = jload('mk/crypto_paper_state.json', {}); L = read_lines('mk/crypto_paper.log')
    ser = {lab: bet_series(L, st.get('start'), re.escape(lab) + ':') for lab in ('hit NO', 'hit YES', 'above NO', 'above YES')}
    ser = {k: v for k, v in ser.items() if v}
    tot = []
    if ser:
        vals = list(ser.values()); n = min(len(v) for v in vals)
        for i in range(n):
            tot.append(dict(t=vals[0][i]['t'], net=sum(v[i]['net'] for v in vals),
                            bets=sum(v[i]['bets'] for v in vals), settled=sum(v[i]['settled'] for v in vals), won=None))
    add('crypto', 'Krypto: barrier/above vs modell', 'Retningsspill', 'Kjøper siden der bootstrap-modellen gir edge (hit NO, above NO, above YES). P&L teller kun avgjorte spill.',
        {'Netto': tot, **ser}, None, bet_positions(st.get('pos')), kind='bet')

    for sid, name, log, stf, lab, desc, side in [
        ('nba', 'NBA player-prop Under', 'nbap/paper.log', 'nbap/paper_state.json', 'NBA Under:', 'Kontrolltest: Under på spillerprops.', 'Under'),
        ('earn', 'Earnings: beat YES', 'earn/paper.log', 'earn/paper_state.json', 'Earnings YES:', 'YES på «beat non-GAAP EPS» fra åpning, ask ≤ 0.88.', 'YES'),
        ('bo', 'Box office: NO ved åpning', 'bo/paper.log', 'bo/paper_state.json', 'Box-office open NO:', 'NO på brackets de første 12 t etter opprettelse.', 'NO'),
        ('nflo', 'NFL prop Under ved åpning', 'nflo/paper.log', 'nflo/paper_state.json', 'NFL open-Under:', 'Under kjøpt innen 90 min etter at markedet opprettes.', 'Under')]:
        st = jload(stf, {})
        s = bet_series(read_lines(log), st.get('start'), re.escape(lab))
        add(sid, name, 'Retningsspill', desc, {'Netto': s}, None, bet_positions(st.get('pos'), side), kind='bet')

    st = jload('mention/paper_state.json', {}); L = read_lines('mention/paper.log')
    a = bet_series(L, st.get('start'), r'Mention NO A:'); b = bet_series(L, st.get('start'), r'\| B:')
    tot = [dict(t=x['t'], net=x['net'] + y['net'], bets=x['bets'] + y['bets'], settled=x['settled'] + y['settled'], won=None) for x, y in zip(a, b)]
    add('mention', 'Mention-markeder NO', 'Retningsspill', 'NO på «vil X si ord Y»; signal A (taler gjentar) og B (global ordrate).',
        {'Netto': tot, 'Signal A': a, 'Signal B': b}, None, bet_positions(st.get('pos'), 'NO'), kind='bet')

    st = jload('arb/open_arb_state.json', {})
    rx = re.compile(r'open-arb: events seen (\d+), with arb (\d+)')
    pts = [dict(t=t, net=0.0, bets=int(m.group(1)), settled=int(m.group(2)), won=None) for t, m in stamp(read_lines('arb/open_arb.log'), st.get('start'), rx)]
    add('arb', 'Arbitrasje i nye negRisk-events', 'Logger', 'Kun logging: ser etter sum(NO/YES) < 1 i nyopprettede events.',
        {'Netto': pts}, None, [], kind='logger', extra=dict(events=pts[-1]['bets'] if pts else 0, arbs=pts[-1]['settled'] if pts else 0))
    return S


# ---------- real money ----------
def build_real():
    cfg = jload('real/config.json', {}) or {}
    led = []
    for ln in read_lines('real/ledger.jsonl'):
        try: led.append(json.loads(ln))
        except Exception: pass
    pos = jload('real/positions.json', {}) or {}
    eq = []
    for ln in read_lines('real/equity.jsonl'):
        try: eq.append(json.loads(ln))
        except Exception: pass
    by = {}
    for r in led:
        s = r.get('strategy') or 'ukjent'
        b = by.setdefault(s, dict(strategy=s, deposits=0.0, cash=0.0, rewards=0.0, fees=0.0, trades=0, value=0.0, first=r['ts'], last=r['ts']))
        b['first'] = min(b['first'], r['ts']); b['last'] = max(b['last'], r['ts'])
        u = float(r.get('usdc', 0))
        typ = r.get('type')
        if typ in ('DEPOSIT', 'WITHDRAW'): b['deposits'] += u if typ == 'DEPOSIT' else -u; continue
        if typ == 'REWARD': b['rewards'] += u
        if typ == 'FEE': b['fees'] += u
        if typ in ('BUY', 'SELL', 'TRADE'): b['trades'] += 1
        b['cash'] += {'BUY': -u, 'SPLIT': -u, 'FEE': -u}.get(typ, u if typ in ('SELL', 'REDEEM', 'REWARD', 'MERGE', 'CONVERSION', 'ADJUST') else 0)
    for p in pos.get('positions', []):
        s = p.get('strategy') or 'ukjent'
        b = by.setdefault(s, dict(strategy=s, deposits=0.0, cash=0.0, rewards=0.0, fees=0.0, trades=0, value=0.0, first=None, last=None))
        b['value'] += float(p.get('value', 0))
    for b in by.values():
        b['net'] = b['cash'] + b['value']
        b['roi'] = b['net'] / b['deposits'] if b['deposits'] > 0 else None
    return dict(config=dict(wallet=cfg.get('wallet'), strategies=cfg.get('strategies', {})),
                strategies=sorted(by.values(), key=lambda b: -abs(b['net'])),
                ledger=sorted(led, key=lambda r: -r['ts'])[:300], positions=pos.get('positions', []),
                synced=pos.get('synced'), equity=thin([[e['ts'], e['net']] for e in eq if 'net' in e]))


REPLAY_IDS = {'combo $1000': 'rw-combo', 'combo $200': 'rw-combo-200', 'pause $1000': 'rw-pause', 'pause $200': 'rw-pause-200',
              'young $1000': 'rw-young', 'young $200': 'rw-young-200', 'ns $4000': 'rw-ns', 'dyn $200': 'rw-dyn-200', 'dyn $1000': 'rw-dyn-1000'}


HF_IDS = {'rw-ns': 'ns', 'rw-combo': 'combo', 'rw-combo-200': 'combo $200', 'rw-pause': 'pause', 'rw-pause-200': 'pause $200',
          'rw-young': 'young', 'rw-young-200': 'young $200', 'rw-dyn-200': 'dyn200', 'rw-dyn-1000': 'dyn1000',
          'rw-v3-all': 'v3all', 'rw-v3-sel': 'v3sel', 'rw-v3-sel2': 'v3sel2', 'rw-v4': 'v4', 'rw-v4-200': 'v4 $200', 'rw-v4safe': 'v4safe',
          'rw-v5': 'v5', 'rw-v5-200': 'v5 $200', 'rw-v5safe': 'v5safe', 'rw-v5night': 'v5night',
          'rw-v12': 'v12', 'rw-v12-200': 'v12 $200', 'rw-v12safe': 'v12safe',
          'rw-v13': 'v13', 'rw-v13safe': 'v13safe', 'rw-v13mg': 'v13mg', 'rw-v13cap': 'v13cap', 'rw-v13c1': 'v13c1',
          'rw-v14rot': 'v14rot', 'rw-v14rot1': 'v14rot1', 'rw-v14rotsafe': 'v14rotsafe', 'rw-v16': 'v16', 'rw-v16g1': 'v16g1', 'rw-v17': 'v17'}


def attach_hf(S):
    """high-fidelity twin of each reward test (rw/hf.py: 15 s books + trades, queue model) -> extra.hf"""
    L = [l for l in read_lines('rw/hf.log') if '| hf hrs' in l]
    if not L: return S
    last = L[-1]
    for s in S:
        lab = HF_IDS.get(s['id'])
        if not lab: continue
        m = re.search(r'(?:^|\| )' + re.escape(lab) + r': (\d+) mkts cap \$(\d+) rewards \$([\d.]+) inv \$([+-][\d.]+) fills (\d+) net \$([+-][\d.]+)'
                      r' \(mid-mark net \$([+-][\d.]+), queue fills (\d+), cross (\d+), since ([\d.]+)h\)', last)
        if m:
            n, cap, rew, inv, fills, net, netm, qf, xf, h = m.groups()
            s['extra']['hf'] = dict(net=float(net), net_mid=float(netm), rew=float(rew), inv=float(inv), fills=int(fills), qfills=int(qf), hours=float(h))
    return S


def attach_replay(S):
    """realistic re-computation of the old reward tests (rw/replay.py) -> extra.real on each test"""
    R = jload('rw/replay_result.json', {}); R1 = jload('rw/replay_result_p1.json', {})
    reset = jload('rw/reward_combo_state.json', {}).get('start', 0)
    by = {REPLAY_IDS.get(t['test']): t for t in R.get('tests', [])} if R.get('at', 0) > reset + 3600 else {}   # replay of the fixed period only
    p1 = {REPLAY_IDS.get(t['test']): t for t in R1.get('tests', [])}
    for s in S:
        t = p1.get(s['id'])
        if t: s['extra']['p1'] = dict(paper=t['paper_net'], real=t['real_net_mid'], day247=t['b247_net_mid_day'])
    for s in S:
        t = by.get(s['id'])
        if t: s['extra']['real'] = dict(at=R.get('at'), net=t['real_net_mid'], net_bid=t['real_net_bid'], rew=t['real_reward'], inv=t['real_inv_mid'],
                                        fills=t['real_fills'], paper_net=t['paper_net'], day247=t['b247_net_mid_day'], rew247=t['b247_reward_day'],
                                        inv247=t['b247_inv_mid_day'], obs_days=t['obs_days'], worst=t.get('worst', [])[:3])
    return S


def main():
    data = dict(built=time.time(), paper=build_paper(), real=build_real())
    os.makedirs(P('dash'), exist_ok=True)
    js = json.dumps(data, separators=(',', ':'), default=str)
    open(P('dash/data.json'), 'w').write(js)
    tpl = open(P('dash/template.html')).read()
    open(P('dash/index.html'), 'w').write(tpl.replace('/*__DATA__*/null', js.replace('</', '<\\/')))
    print(f"dash: {len(data['paper'])} paper tests, {len(data['real']['ledger'])} ledger rows -> dash/index.html ({len(js)//1024} KB data)")


if __name__ == '__main__':
    main()

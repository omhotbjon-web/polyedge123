"""Build dashboard data files (JSON {rows, meta}) for the Polymarket sports research dashboard."""
import json, os, sys, time
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bt_core import evaluate, fee
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, 'dash'); SRC = open(os.path.abspath(__file__)).read()
def dump(name, rows, extra=()):
    meta = [{'label': 'make_dash_data.py', 'value': SRC, 'type': 'code', 'lang': 'python'}] + list(extra)
    json.dump({'rows': rows, 'meta': meta}, open(os.path.join(OUT, name), 'w'), default=float)
def backtest_and_calibration():
    df = pd.read_pickle(os.path.join(HERE, 'data/s_comb.pkl'))
    a = df.assign(price=df.a0_m30, yk=df.y); b = df.assign(price=df.a1_m30, yk=1 - df.y)
    s = pd.concat([a, b]).dropna(subset=['price']); s = s[(s.price > 0.01) & (s.price < 0.99)].drop(columns=['y']).rename(columns={'yk': 'y'})
    s = s[s.mtype.isin(['moneyline', 'child_moneyline'])]
    bins = [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1]
    s['b'] = pd.cut(s.price, bins); cal = []
    for k, x in s.groupby('b', observed=True):
        r = evaluate(x, nboot=300)
        cal.append(dict(bucket=f'{k.left:.1f}–{k.right:.1f}', n=int(len(x)), avg_ask=round(x.price.mean(), 4), win_rate=round(x.y.mean(), 4),
                        roi=r['roi'], roi_lo=r['roi_lo'], roi_hi=r['roi_hi']))
    dump('calibration.json', cal, [{'label': 'Input', 'value': 'data/s_comb.pkl: resolved Polymarket moneylines Jun–Dec 2026, executable ask at T-30m from taker trades'}])
    ctrl = evaluate(s, nboot=1000)
    return ctrl, len(s)
def backtest_rows(ctrl, nctrl):
    R = [
     dict(id='S0', strategy='Kontroll: kjøp tilfeldig side til ask', market='Moneyline, alle sporter', period='jun–des 2026', n=ctrl['n'], roi=ctrl['roi'], roi_lo=ctrl['roi_lo'], roi_hi=ctrl['roi_hi'], verdict='Referanse', note='Kostnaden ved å krysse spreaden + taker-avgift', script='make_dash_data.py'),
     dict(id='S1', strategy='Kalibrering / favoritt-longshot', market='Moneyline, T−30m, θ=0,02', period='Rullerende walk-forward jul–des', n=1968, roi=-0.0549, roi_lo=-0.1062, roi_hi=-0.0017, verdict='Avvist', note='30-dagers test viste +12–35 %, forsvant på 6 mnd', script='s1_wf.py'),
     dict(id='S2a', strategy='Stigemodell (leave-one-out) – totals', market='NBA/NFL/CFB/CBB/NHL totals, T−30m, θ=0,02', period='jun–des (θ valgt på 8.–24. nov)', n=459, roi=0.0761, roi_lo=-0.0270, roi_hi=0.1845, verdict='Kandidat – papertestes', note='93 % av bootstrap-trekk positive; måneder spriker', script='s2_wf.py'),
     dict(id='S2b', strategy='Stigemodell (leave-one-out) – spreads', market='NBA/NFL/CFB/CBB/NHL spreads+ML, T−30m, θ=0,02', period='jun–des', n=943, roi=-0.0239, roi_lo=-0.0992, roi_hi=0.0536, verdict='Avvist', note='Modell og marked like presise', script='s2_wf.py'),
     dict(id='S3', strategy='Fotball Dixon-Coles → derivater', market='BTTS, lagtotaler, 1. omg., alt. linjer, T−30m, θ=0,02', period='test 24. nov–7. des', n=162, roi=0.149, roi_lo=-0.0586, roi_hi=0.3975, verdict='Svak – papertestes', note='Treningsperioden ga −12,3 % (n=159)', script='s3_soccer.py'),
     dict(id='S4', strategy='In-play overreaksjon (fade brå fall)', market='Moneyline in-play, fall ≥15 pp på 15 min', period='test 24. nov–7. des', n=5873, roi=-0.0412, roi_lo=-0.0574, roi_hi=-0.0234, verdict='Avvist', note='Fall er ekte informasjon, ikke overreaksjon', script='s4_inplay.py'),
     dict(id='S5', strategy='Steam / linjebevegelse T−6t→T−30m', market='Moneyline, følg bevegelse ≥4 pp', period='test 24. nov–7. des', n=283, roi=0.0256, roi_lo=-0.1067, roi_hi=0.1547, verdict='Avvist', note='Trening −7,9 %; korrelasjon tidlig/sen bevegelse −0,04', script='s5_steam.py'),
     dict(id='S6', strategy='Late-game lock (kjøp 95–97 % in-play)', market='ML/spreads/totals in-play', period='test 24. nov–7. des', n=10990, roi=-0.0105, roi_lo=-0.0151, roi_hi=-0.0061, verdict='Avvist', note='In-play er nesten perfekt kalibrert', script='s6_lock.py'),
     dict(id='S7', strategy='Passiv maker-inngang (bid under mid)', market='ML/spreads/totals, T−2t, δ=1 c', period='test 24. nov–7. des', n=5626, roi=-0.0658, roi_lo=-0.1029, roi_hi=-0.0263, verdict='Avvist', note='Adverse selection: utfall 2,6 pp dårligere enn konsensus når fylt', script='s7_maker.py'),
    ]
    dump('backtest.json', R, [{'label': 'Method', 'value': 'Entry at executable ask reconstructed from Polymarket taker trades (no mid prices); taker fee rate*p*(1-p) from each market feeSchedule; ROI per $ staked, flat $1 per bet; 95% CI by event-clustered bootstrap. Figures transcribed from the named scripts\' runs on 7 Dec 2026.'}])
def paper():
    led_p = os.path.join(HERE, 'paper/ledger.jsonl'); res_p = os.path.join(HERE, 'paper/settled.json')
    led = [json.loads(l) for l in open(led_p)] if os.path.exists(led_p) else []
    res = json.load(open(res_p)) if os.path.exists(res_p) else {}
    names = {'S0_control_random': 'S0 Kontroll (tilfeldig)', 'S1_calibration': 'S1 Kalibrering', 'S2_ladder_TOT': 'S2a Stige – totals',
             'S2_ladder_SPR': 'S2b Stige – spreads', 'S3_soccer_DC': 'S3 Fotball Dixon-Coles'}
    agg = {k: dict(strategy=v, bets=0, open=0, settled=0, staked=0.0, pnl=0.0, exp_ev=0.0) for k, v in names.items()}
    trades = []
    for x in led:
        a = agg.setdefault(x['strategy'], dict(strategy=x['strategy'], bets=0, open=0, settled=0, staked=0.0, pnl=0.0, exp_ev=0.0))
        a['bets'] += 1; a['exp_ev'] += x['ev'] * x['shares']
        st, pnl = 'åpen', None
        if x['id'] in res:
            pay = res[x['id']][x['side']] * x['shares']; pnl = round(pay - x['stake'], 2)
            a['settled'] += 1; a['staked'] += x['stake']; a['pnl'] += pnl; st = 'vunnet' if pnl > 0 else ('tapt' if pnl < 0 else 'push')
        else: a['open'] += 1
        trades.append(dict(key=f"{x['strategy']}|{x['id']}", time=x['ts'], strategy=names.get(x['strategy'], x['strategy']), market=x['q_text'],
                           pick=x['outcome'], ask=x['ask'], model_prob=x['q'], ev_per_share=x['ev'], stake=x['stake'], status=st, pnl=pnl,
                           kickoff=x['g']))
    rows = []
    for k, a in agg.items():
        a['roi'] = round(a['pnl'] / a['staked'], 4) if a['staked'] else None
        a['pnl'] = round(a['pnl'], 2); a['exp_ev'] = round(a['exp_ev'], 2); a['staked'] = round(a['staked'], 2); a['id'] = k
        rows.append(a)
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    dump('paper_summary.json', rows, [{'label': 'Input', 'value': 'paper/ledger.jsonl + paper/settled.json'}, {'label': 'Built', 'value': stamp}])
    trades.sort(key=lambda t: t['time'], reverse=True)
    dump('paper_trades.json', trades[:400], [{'label': 'Input', 'value': 'paper/ledger.jsonl'}, {'label': 'Built', 'value': stamp}])
if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'paper': paper()
    else:
        ctrl, n = backtest_and_calibration(); backtest_rows(ctrl, n); paper()
    print('ok', os.listdir(OUT))

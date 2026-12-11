#!/usr/bin/env python3
"""Add a manual row to real/ledger.jsonl (deposits, fees, rewards paid off-wallet, corrections).

Examples:
  python3 real/add.py DEPOSIT 200 --strategy reward-dyn --note "startkapital"
  python3 real/add.py REWARD 3.41 --strategy reward-dyn --note "daglig utbetaling 12-12"
  python3 real/add.py FEE 0.50 --note "gass"
  python3 real/add.py ADJUST -1.20 --strategy manuell --note "korreksjon"
Types: DEPOSIT WITHDRAW BUY SELL REDEEM REWARD FEE ADJUST. usdc is the dollar amount (positive);
ADJUST is a signed P&L correction.
"""
import argparse, json, os, time, uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser()
ap.add_argument('type', choices=['DEPOSIT', 'WITHDRAW', 'BUY', 'SELL', 'REDEEM', 'REWARD', 'FEE', 'ADJUST'])
ap.add_argument('usdc', type=float)
ap.add_argument('--strategy', default=None)
ap.add_argument('--market', default='')
ap.add_argument('--outcome', default='')
ap.add_argument('--size', type=float, default=None)
ap.add_argument('--price', type=float, default=None)
ap.add_argument('--note', default='')
a = ap.parse_args()
cfg = json.load(open(os.path.join(ROOT, 'real/config.json')))
row = dict(id='manual:' + uuid.uuid4().hex[:12], ts=time.time(), type=a.type, src='manual',
           strategy=a.strategy or cfg.get('default_strategy', 'manuell'), market=a.market, outcome=a.outcome,
           size=a.size, price=a.price, usdc=a.usdc, note=a.note)
with open(os.path.join(ROOT, 'real/ledger.jsonl'), 'a') as fh: fh.write(json.dumps(row) + '\n')
print('lagt til:', row)

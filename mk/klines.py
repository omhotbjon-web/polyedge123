"""Hourly spot klines from the public Binance data mirror -> data/klines_<SYM>.pkl (open time, high, low, close)."""
import json, time, urllib.request, pandas as pd
for sym in ('BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'XRPUSDT'):
    t = int(pd.Timestamp('2024-08-01', tz='UTC').timestamp() * 1000); rows = []
    while True:
        u = f'https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1h&limit=1000&startTime={t}'
        for a in range(5):
            try: d = json.loads(urllib.request.urlopen(u, timeout=60).read()); break
            except Exception: time.sleep(3)
        if not d: break
        rows += [(r[0] // 1000, float(r[2]), float(r[3]), float(r[4])) for r in d]
        t = d[-1][0] + 3600_000
        if len(d) < 1000: break
    df = pd.DataFrame(rows, columns=['t', 'high', 'low', 'close']).drop_duplicates('t')
    df.to_pickle(f'/home/user/polyedge/data/klines_{sym}.pkl'); print(sym, len(df), flush=True)

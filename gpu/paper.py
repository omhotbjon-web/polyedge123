# GPU (Ornn) bracket paper test: 2-6 days before event end buy YES on top favourite (ask 0.70-0.95)
# and NO on longshots (NO ask 0.85-0.97). $10 per bet, one entry per market. Run: python3 gpu/paper.py [scan|report]
import json, urllib.request, time, sys, os, pandas as pd
ST='/home/user/polyedge/gpu/paper_state.json'
def get(u):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent':'Mozilla/5.0'}), timeout=20))
        except Exception: time.sleep(2)
S=json.load(open(ST)) if os.path.exists(ST) else {'bets':{}}
now=pd.Timestamp.now("UTC")
def books(toks):
    b=get('https://clob.polymarket.com/books') if False else None
    out={}
    for t in toks:
        x=get(f'https://clob.polymarket.com/book?token_id={t}') or {}
        a=[float(o['price']) for o in x.get('asks',[])]; out[t]=min(a) if a else None
    return out
if sys.argv[1:2]!=['report']:
    cur=None
    while True:
        r=get('https://gamma-api.polymarket.com/events/keyset?closed=false&limit=50&tag_slug=ornn'+(f'&after_cursor={cur}' if cur else '')) or {}
        for e in r.get('events',[]):
            end=pd.Timestamp(e.get('endDate')); dd=(end-now).total_seconds()/86400
            if not (2<=dd<=6) or 'hit' in e['slug']: continue
            ms=[m for m in e.get('markets',[]) if not m.get('closed')]
            toks={m['id']:json.loads(m['clobTokenIds']) for m in ms}
            asks={m['id']:books(toks[m['id']]) for m in ms}
            ya={k:v[toks[k][0]] for k,v in asks.items()}; na={k:v[toks[k][1]] for k,v in asks.items()}
            fav=max(ya, key=lambda k: ya[k] or 0) if ya else None
            for m in ms:
                k=m['id']
                if k in S['bets']: continue
                side=None
                if k==fav and ya[k] and 0.70<=ya[k]<=0.95: side,px='YES',ya[k]
                elif na[k] and 0.85<=na[k]<=0.97: side,px='NO',na[k]
                if side:
                    S['bets'][k]=dict(ev=e['slug'],q=m['question'],side=side,px=px,stake=10,t=str(now),days_left=round(dd,2))
                    print(now.strftime('%m-%d %H:%M'),'ENTER',side,px,m['question'],flush=True)
        cur=r.get('next_cursor')
        if not cur or not r.get('events'): break
# settle
for k,b in S['bets'].items():
    if 'pnl' in b: continue
    m=(get(f'https://gamma-api.polymarket.com/markets/{k}') or {})
    op=json.loads(m.get('outcomePrices') or '[]')
    if m.get('closed') and op and op[0] in ('0','1'):
        y=int(op[0]=='1'); win=y if b['side']=='YES' else 1-y; b['pnl']=b['stake']*(win/b['px']-1)
json.dump(S,open(ST,'w'),indent=1)
B=pd.DataFrame(S['bets'].values())
if len(B):
    st=B.dropna(subset=['pnl']) if 'pnl' in B else B.iloc[:0]
    print(now.strftime('%m-%d %H:%M'),f"| bets {len(B)} settled {len(st)} pnl ${st.pnl.sum() if len(st) else 0:+.2f} staked ${B.stake.sum():.0f}")
else: print(now.strftime('%m-%d %H:%M'),'| no bets yet (window 2-6 days before end; next: Dec 25-29)')

"""Paper test: NFL player/team props, buy UNDER in the first ~90 min after the market is created.
Backtest (Sep-Dec 2026, 200 games, first hour after first trade, Over mid 0.35-0.95): Overs priced +4.9pt too high;
Under at mid+1c: +8.7% [+1.3,+15.8], positive in all 4 months (Oct/Dec ~0). Thin: ~$10-25 liquidity per market.
Every 10 min: open NFL prop markets created <=90 min ago, kickoff >=1h away -> book -> $10 UNDER at depth ask + fee
if Under mid in [0.05,0.65] and ask <= Under mid + 0.03. One entry per market. State nflo/paper_state.json"""
import json, time, os, urllib.request, sys
sys.path.insert(0,'/home/user/polyedge/nbap'); 
H={'User-Agent':'Mozilla/5.0'}; ST='/home/user/polyedge/nflo/paper_state.json'; STAKE=10.0
SMT=['receiving_yards','receptions','rushing_yards','passing_yards','passing_touchdowns','passing_completions','passing_attempts','team_offensive_yards']
def J(u, data=None):
    for i in range(3):
        try:
            req=urllib.request.Request(u,headers={**H,'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None)
            return json.load(urllib.request.urlopen(req,timeout=30))
        except Exception: time.sleep(2)
def ts(s):
    try: return time.mktime(time.strptime(s[:19].replace(' ','T'),'%Y-%m-%dT%H:%M:%S'))-time.timezone
    except Exception: return None
def ask_for(book):
    lv=sorted((float(x['price']),float(x['size'])) for x in (book or {}).get('asks',[])); need=STAKE; c=s=0.0
    for p,z in lv:
        t=min(z,need/p); s+=t; c+=t*p; need-=t*p
        if need<=1e-9: return c/s
    return None
def best(book,side):
    v=[float(x['price']) for x in (book or {}).get(side,[])]
    return (max(v) if side=='bids' else min(v)) if v else None
def step(st):
    now=time.time(); cand=[]
    for smt in SMT:
        cur=None
        for _ in range(40):
            r=J(f'https://gamma-api.polymarket.com/markets/keyset?closed=false&limit=500&sports_market_types={smt}'+(f'&after_cursor={cur}' if cur else '')) or {}
            for m in r.get('markets',[]):
                if m['conditionId'] in st['pos'] or m['conditionId'] in st['seen']: continue
                tg=ts(m.get('gameStartTime') or ''); tc=ts(m.get('createdAt') or '')
                if tg is None or tc is None: continue
                age=(now-tc)/3600; h=(tg-now)/3600
                outs=[o.lower() for o in json.loads(m.get('outcomes') or '[]')]
                if 'under' not in outs: continue
                if age>1.5: st['seen'][m['conditionId']]=1; continue
                if h>=1: cand.append((m,age,h,outs.index('under')))
            cur=r.get('next_cursor')
            if not cur or not r.get('markets'): break
    toks=[json.loads(m['clobTokenIds'])[ui] for m,_,_,ui in cand]; BK={}
    for i in range(0,len(toks),100):
        for b in J('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    for m,age,h,ui in cand:
        bk=BK.get(json.loads(m['clobTokenIds'])[ui]); bb,ba=best(bk,'bids'),best(bk,'asks'); a=ask_for(bk)
        if None in (bb,ba,a): continue
        mid=(bb+ba)/2
        if not (0.05<=mid<=0.65) or a>mid+0.03: continue
        rate=(m.get('feeSchedule') or {}).get('rate') or 0.0; cost=a+rate*a*(1-a)
        st['pos'][m['conditionId']]=dict(ui=ui,q=m['question'],slug=m.get('slug'),ask=a,mid=mid,cost=cost,age=round(age,2),h=round(h,1),t=now,res=None)
        print(time.strftime('%m-%d %H:%M'),'ENTER UNDER',f'{a:.3f} mid {mid:.3f}',f'age {age:.1f}h ko {h:.0f}h',m['question'][:70],flush=True)
    for cid,x in st['pos'].items():
        if x['res'] is not None: continue
        m=(J(f"https://gamma-api.polymarket.com/markets?slug={x['slug']}&closed=true") or [{}])[0]
        if m.get('closed'):
            op=json.loads(m.get('outcomePrices') or '[]')
            if op in (['0','1'],['1','0']): x['res']=1 if op[x['ui']]=='1' else 0
            elif op==['0.5','0.5']: x['res']=0.5
def report(st):
    P=list(st['pos'].values()); d=[x for x in P if x['res'] is not None]
    pnl=sum(STAKE/x['cost']*x['res']-STAKE for x in d)
    return time.strftime('%m-%d %H:%M')+f" | NFL open-Under: {len(P)} bets, {len(d)} settled, won {sum(1 for x in d if x['res']==1)}, pnl ${pnl:+.2f}, ROI {pnl/(STAKE*len(d))*100 if d else 0:+.1f}%"
if __name__=='__main__':
    st=json.load(open(ST)) if os.path.exists(ST) else {'start':time.time(),'pos':{},'seen':{}}
    while True:
        try: step(st); json.dump(st,open(ST,'w')); print(report(st),flush=True)
        except Exception as e: print('ERR',repr(e)[:200],flush=True)
        time.sleep(600)

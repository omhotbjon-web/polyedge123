"""Paper test: NBA player props (Points/Rebounds/Assists Over X). Backtest (Oct-Dec 2026, executable trade prices):
buying NO (=Under) 3-6h before tip: +8.5% [+0.8,+16.7] at taker-trade prices, BUT only +1.8% [-3,+6] at a neutral price (selection bias: takers who bought NO were informed). Kept as a control test. Overs are overpriced early, calibrated by 30-90 min before tip.
Every 15 min: open NBA prop markets with tip-off in 3-6h -> real book -> buy $10 NO at depth-aware ask + taker fee if 0.25 <= ask <= 0.55. One entry per market.
Rule: inactive/DNP player resolves 'No' (helps NO). State nbap/paper_state.json, log nbap/paper.log"""
import json, re, time, os, urllib.request, numpy as np
H={'User-Agent':'Mozilla/5.0'}; ST='/home/user/polyedge/nbap/paper_state.json'; STAKE=10.0
def J(u, data=None):
    for i in range(3):
        try:
            req=urllib.request.Request(u,headers={**H,'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None)
            return json.load(urllib.request.urlopen(req,timeout=30))
        except Exception: time.sleep(2)
PAT=re.compile(r': (Points|Rebounds|Assists)[^:]*Over',re.I)
def ask_for(book):
    lv=sorted((float(x['price']),float(x['size'])) for x in (book or {}).get('asks',[])); need=STAKE; c=s=0.0
    for p,z in lv:
        t=min(z,need/p); s+=t; c+=t*p; need-=t*p
        if need<=1e-9: return c/s
    return None
def step(st):
    now=time.time(); cand=[]
    for smt in ('points','rebounds','assists'):
        cur=None
        for _ in range(60):
            r=J(f'https://gamma-api.polymarket.com/markets/keyset?closed=false&limit=500&sports_market_types={smt}'+(f'&after_cursor={cur}' if cur else '')) or {}
            for m in r.get('markets',[]):
                g=m.get('gameStartTime')
                if not g or m['conditionId'] in st['pos']: continue
                try: tg=time.mktime(time.strptime(g[:19].replace(' ','T'),'%Y-%m-%dT%H:%M:%S'))-time.timezone
                except Exception: continue
                h=(tg-now)/3600
                outs=[o.lower() for o in json.loads(m.get('outcomes') or '[]')]
                ui=outs.index('under') if 'under' in outs else (outs.index('no') if 'no' in outs else None)
                if ui is not None and 3<=h<=6: cand.append((m,h,ui))
            cur=r.get('next_cursor')
            if not cur or not r.get('markets'): break
    toks=[json.loads(m['clobTokenIds'])[ui] for m,_,ui in cand]; BK={}
    for i in range(0,len(toks),100):
        for b in J('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    for m,h,ui in cand:
        tno=json.loads(m['clobTokenIds'])[ui]; a=ask_for(BK.get(tno))
        if a is None or not (0.25<=a<=0.55): continue
        rate=(m.get('feeSchedule') or {}).get('rate') or 0.0; cost=a+rate*a*(1-a)
        st['pos'][m['conditionId']]=dict(ui=ui,q=m['question'],slug=m.get('slug'),ask=a,cost=cost,h=round(h,2),t=now,res=None)
        print(time.strftime('%m-%d %H:%M'),'ENTER NO',f'{a:.3f}',f'{h:.1f}h',m['question'][:70],flush=True)
    for cid,x in st['pos'].items():
        if x['res'] is not None: continue
        m=(J(f"https://gamma-api.polymarket.com/markets?slug={x['slug']}&closed=true") or [{}])[0]
        if m.get('closed'):
            op=json.loads(m.get('outcomePrices') or '[]')
            if op in (['0','1'],['1','0']): x['res']=1 if op[x.get('ui',1)]=='1' else 0
            elif op==['0.5','0.5']: x['res']=0.5
def report(st):
    P=list(st['pos'].values()); d=[x for x in P if x['res'] is not None]
    pnl=sum(STAKE/x['cost']*x['res']-STAKE for x in d)
    return time.strftime('%m-%d %H:%M')+f" | NBA Under: {len(P)} bets, {len(d)} settled, won {sum(1 for x in d if x['res']==1)}, pnl ${pnl:+.2f}, ROI {pnl/(STAKE*len(d))*100 if d else 0:+.1f}%"
if __name__=='__main__':
    st=json.load(open(ST)) if os.path.exists(ST) else {'start':time.time(),'pos':{}}
    while True:
        try: step(st); json.dump(st,open(ST,'w')); print(report(st),flush=True)
        except Exception as e: print('err',repr(e),flush=True)
        time.sleep(900)

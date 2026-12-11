"""Paper test (updated Dec 8 16:50: enter as soon as the market opens, scan every 15 min): YES on 'beat non-GAAP EPS consensus' markets (tag earnings, slug contains 'nongaap').
Backtest Jul 2025-Dec 2026 (neutral trade price +1c, endDate-anchored, early-closed markets removed): YES px 0.30-0.97, 30-102h before end:
+5% [+1,+9], n~780 (market prices beat-rate ~77%, realised ~80%). Every 30 min: open earnings events 30-100h before endDate,
buy $10 YES at depth-aware ask + fee if ask in [0.31,0.95] and spread <= 4c. One entry per market. State earn/paper_state.json, log earn/paper.log"""
import json, time, os, urllib.request
H={'User-Agent':'Mozilla/5.0','Content-Type':'application/json'}; ST='/home/user/polyedge/earn/paper_state.json'; STAKE=10.0
def J(u, data=None):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H,data=json.dumps(data).encode() if data is not None else None),timeout=30))
        except Exception: time.sleep(2)
def fill(book,side='asks'):
    lv=sorted((float(x['price']),float(x['size'])) for x in (book or {}).get(side,[])); need=STAKE; c=s=0.0
    for p,z in lv:
        t=min(z,need/p); s+=t; c+=t*p; need-=t*p
        if need<=1e-9: return c/s
def ts(x): return time.mktime(time.strptime(x[:19],'%Y-%m-%dT%H:%M:%S'))-time.timezone
def step(st):
    now=time.time(); cur=None; cand=[]
    while True:
        r=J('https://gamma-api.polymarket.com/events/keyset?closed=false&limit=50&tag_slug=earnings'+(f'&after_cursor={cur}' if cur else '')) or {}
        for e in r.get('events',[]):
            if 'nongaap' not in e['slug']: continue
            for m in e.get('markets',[]):
                if m.get('closed') or not m.get('clobTokenIds'): continue
                end=m.get('endDate') or e.get('endDate')
                if not end: continue
                h=(ts(end)-now)/3600
                if 30<=h<=20*24 and m['conditionId'] not in st['pos']: cand.append((e,m,h))   # any age >30h before end (opening hours are best: 0-24h after open +9..+22% at actual YES buy prices)
        cur=r.get('next_cursor')
        if not cur or not r.get('events'): break
    toks=[json.loads(m['clobTokenIds'])[0] for _,m,_ in cand]; BK={}
    for i in range(0,len(toks),100):
        for b in J('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    for e,m,h in cand:
        b0=BK.get(json.loads(m['clobTokenIds'])[0]) or {}
        bids=[float(x['price']) for x in b0.get('bids',[])]; asks=[float(x['price']) for x in b0.get('asks',[])]
        if not bids or not asks or min(asks)-max(bids)>0.06: continue
        a=fill(b0)
        if a is None or not (0.31<=a<=0.88): continue     # by price: 0.3-0.6 +17%, 0.6-0.8 +6%, 0.8-0.9 +2%, >0.9 -1.5%
        rate=(m.get('feeSchedule') or {}).get('rate') or 0.0; cost=a+rate*a*(1-a)
        c_=m.get('createdAt'); age=(now-ts(c_))/3600 if c_ else None
        st['pos'][m['conditionId']]=dict(age=age,ev=e['slug'],q=m['question'],slug=m.get('slug'),ask=a,cost=cost,h=round(h,1),t=now,res=None)
        print(time.strftime('%m-%d %H:%M'),'ENTER YES',f'{a:.3f}',f'{h:.0f}h',e['slug'][:60],flush=True)
    for cid,x in st['pos'].items():
        if x['res'] is not None: continue
        m=(J(f"https://gamma-api.polymarket.com/markets?slug={x['slug']}&closed=true") or [{}])[0]
        if m.get('closed'):
            op=json.loads(m.get('outcomePrices') or '[]')
            if op in (['0','1'],['1','0']): x['res']=1 if op[0]=='1' else 0
            elif op==['0.5','0.5']: x['res']=0.5
def report(st):
    P=list(st['pos'].values()); d=[x for x in P if x['res'] is not None]; pnl=sum(STAKE/x['cost']*x['res']-STAKE for x in d)
    return time.strftime('%m-%d %H:%M')+f" | Earnings YES: {len(P)} bets, {len(d)} settled, won {sum(1 for x in d if x['res']==1)}, pnl ${pnl:+.2f}, ROI {pnl/(STAKE*len(d))*100 if d else 0:+.1f}%"
if __name__=='__main__':
    st=json.load(open(ST)) if os.path.exists(ST) else {'start':time.time(),'pos':{}}
    while True:
        try: step(st); json.dump(st,open(ST,'w')); print(report(st),flush=True)
        except Exception as e: print('err',repr(e),flush=True)
        time.sleep(900)

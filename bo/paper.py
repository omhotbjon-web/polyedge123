"""Paper test: box-office markets right after they open. Backtest (actual NO-buy prices, 2026): first 0-3h after first trade,
YES px 0.35-0.65 -> NO +24% [+10,+39] n=135; 3-12h +17% [+1,+33]; later negative (market has corrected). Brackets seem to open
near 0.5 and correct within ~12h. Every 15 min: open box-office markets created <=12h ago, YES mid 0.35-0.65, buy $10 NO at
depth-aware ask + fee. One entry per market. State bo/paper_state.json, log bo/paper.log"""
import json, time, os, urllib.request
H={'User-Agent':'Mozilla/5.0','Content-Type':'application/json'}; ST='/home/user/polyedge/bo/paper_state.json'; STAKE=10.0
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
        r=J('https://gamma-api.polymarket.com/events/keyset?closed=false&limit=50&tag_slug=box-office'+(f'&after_cursor={cur}' if cur else '')) or {}
        for e in r.get('events',[]):
            ms=[m for m in e.get('markets',[]) if not m.get('closed') and m.get('clobTokenIds')]
            for m in ms:
                c=m.get('createdAt'); end=m.get('endDate') or e.get('endDate')
                if not c or not end: continue
                age=(now-ts(c))/3600; h=(ts(end)-now)/3600
                if age<=12 and h>=6 and m['conditionId'] not in st['pos']: cand.append((e,m,age))
        cur=r.get('next_cursor')
        if not cur or not r.get('events'): break
    toks=[t for _,m,_ in cand for t in json.loads(m['clobTokenIds'])[:2]]; BK={}
    for i in range(0,len(toks),100):
        for b in J('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    for e,m,h in cand:
        t0,t1=json.loads(m['clobTokenIds'])[:2]; b0=BK.get(t0) or {}
        bids=[float(x['price']) for x in b0.get('bids',[])]; asks=[float(x['price']) for x in b0.get('asks',[])]
        if not bids or not asks: continue
        mid=(max(bids)+min(asks))/2
        if not (0.35<=mid<=0.65): continue
        a=fill(BK.get(t1))
        if a is None or a>0.97 or a>1-mid+0.04: continue      # spread guard: empty books make mid meaningless
        rate=(m.get('feeSchedule') or {}).get('rate') or 0.0; cost=a+rate*a*(1-a)
        st['pos'][m['conditionId']]=dict(ev=e['slug'],q=m['question'],slug=m.get('slug'),mid=mid,ask=a,cost=cost,age=round(h,1),t=now,res=None)
        print(time.strftime('%m-%d %H:%M'),'ENTER NO',f'{a:.3f}',f'yes-mid {mid:.3f}',f'age {h:.1f}h',m['question'][:70],flush=True)
    for cid,x in st['pos'].items():
        if x['res'] is not None: continue
        m=(J(f"https://gamma-api.polymarket.com/markets?slug={x['slug']}&closed=true") or [{}])[0]
        if m.get('closed'):
            op=json.loads(m.get('outcomePrices') or '[]')
            if op in (['0','1'],['1','0']): x['res']=1 if op[1]=='1' else 0
            elif op==['0.5','0.5']: x['res']=0.5
def report(st):
    P=list(st['pos'].values()); d=[x for x in P if x['res'] is not None]; pnl=sum(STAKE/x['cost']*x['res']-STAKE for x in d)
    return time.strftime('%m-%d %H:%M')+f" | Box-office open NO: {len(P)} bets ({len({x['ev'] for x in P})} events), {len(d)} settled, won {sum(1 for x in d if x['res']==1)}, pnl ${pnl:+.2f}, ROI {pnl/(STAKE*len(d))*100 if d else 0:+.1f}%"
if __name__=='__main__':
    st=json.load(open(ST)) if os.path.exists(ST) else {'start':time.time(),'pos':{}}
    while True:
        try: step(st); json.dump(st,open(ST,'w')); print(report(st),flush=True)
        except Exception as e: print('err',repr(e),flush=True)
        time.sleep(900)

"""Paper test: mention markets, 'repeat-NO' signal. If the same word (same series, same count threshold) was NOT said in the
previous event of the series, buy NO in the new market early (market <=4h old, no market of the event closed yet).
Key = (speaker, word, threshold). Backtest 2026 (median of first 3h trades +1c, fee): prev=NO -> NO +22% [+15,+29], n~2300, positive every month; with YES px>0.4: +41%.
Every 30 min. $10 NO at depth-aware ask + fee, YES mid 0.35-0.95, sports announcers excluded (walk-forward H1 +27%, H2 +26%). State mention/paper_state.json, log mention/paper.log"""
import json, time, os, re, urllib.request
H={'User-Agent':'Mozilla/5.0','Content-Type':'application/json'}; ST='/home/user/polyedge/mention/paper_state.json'; STAKE=10.0
def J(u, data=None):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H,data=json.dumps(data).encode() if data is not None else None),timeout=30))
        except Exception: time.sleep(2)
MON='(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)'
def series(slug):
    m=re.match(r'^(?:what-will-)?(.+?)-(?:say|post|be-said|tweet)',slug)   # speaker-level key (backtest: prev=NO -> NO +22% [+15,+29], n~2300)
    return m.group(1) if m else slug
def word(q):
    m=re.search(r'(\d+)\+',q); return ' '.join(re.findall(r'"([^"]+)"',q)).lower()+'|'+(m.group(1) if m else '1')
def ts(x): return time.mktime(time.strptime(x[:19],'%Y-%m-%dT%H:%M:%S'))-time.timezone
def fill(book,side='asks'):
    lv=sorted((float(x['price']),float(x['size'])) for x in (book or {}).get(side,[])); need=STAKE; c=s=0.0
    for p,z in lv:
        t=min(z,need/p); s+=t; c+=t*p; need-=t*p
        if need<=1e-9: return c/s
def events(closed):
    cur=None; out=[]
    while True:
        r=J('https://gamma-api.polymarket.com/events/keyset?limit=50&tag_slug=mention-markets&closed='+('true&end_date_min=2025-12-01T00:00:00Z' if closed else 'false')+(f'&after_cursor={cur}' if cur else '')) or {}
        out+=r.get('events',[]); cur=r.get('next_cursor')
        if not cur or not r.get('events'): return out
def history():
    """(series,word) -> (last close time, outcome) from closed events; plus global word -> [outcomes] (any speaker)"""
    h={}; g={}
    for e in events(True):
        s=series(e['slug'])
        for m in e.get('markets',[]):
            op=m.get('outcomePrices'); ct=m.get('closedTime') or m.get('endDate')
            if op not in ('["0", "1"]','["1", "0"]') or not ct: continue
            k=(s,word(m['question'])); t=ts(ct.replace(' ','T')); y=1 if op=='["1", "0"]' else 0
            if k not in h or t>h[k][0]: h[k]=(t,y)
            g.setdefault(k[1].split('|')[0],[]).append(y)
    return h,g
def step(st):
    now=time.time()
    if now-st.get('hist_t',0)>6*3600 or 'glob' not in st:
        h,g=history(); st['hist']={'§'.join(k):v for k,v in h.items()}; st['glob']=g; st['hist_t']=now
    H_={tuple(k.split('§')):v for k,v in st['hist'].items()}; cand=[]
    for e in events(False):
        ms=e.get('markets',[])
        if any(m.get('closed') for m in ms): continue                    # event already under way
        s=series(e['slug'])
        if s=='the-announcers': continue            # sports announcers: weak (+4%), excluded
        for m in ms:
            if not m.get('clobTokenIds') or m['conditionId'] in st['pos']: continue
            c=m.get('createdAt') or m.get('startDate')
            if not c or now-ts(c)>4*3600: continue        # edge decays fast: 0-3h +42%, 3-8h +13%, >8h ~+4%
            w=word(m['question']); hv=H_.get((s,w)); gl=st['glob'].get(w.split('|')[0],[])
            if hv and hv[1]==0 and hv[0]<now: cand.append((e,m,'A'))                       # A: same speaker, word not said last time
            elif not hv and len(gl)>=2 and sum(gl)/len(gl)<=0.67: cand.append((e,m,'B'))  # B: new speaker/word combo, word globally said <=67%
    toks=[t for _,m,_ in cand for t in json.loads(m['clobTokenIds'])[:2]]; BK={}
    for i in range(0,len(toks),100):
        for b in J('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    for e,m,sig in cand:
        t0,t1=json.loads(m['clobTokenIds'])[:2]; b0=BK.get(t0) or {}
        bids=[float(x['price']) for x in b0.get('bids',[])]; asks=[float(x['price']) for x in b0.get('asks',[])]
        if not bids or not asks: continue
        mid=(max(bids)+min(asks))/2
        if not 0.35<=mid<=0.95: continue          # walk-forward: edge only when market leans YES (H1/H2: px>=0.4 +12..+190%, <0.2 ~+2%)
        a=fill(BK.get(t1))
        if a is None or a>0.97 or a>1-mid+0.04: continue      # spread guard
        rate=(m.get('feeSchedule') or {}).get('rate') or 0.0; cost=a+rate*a*(1-a)
        st['pos'][m['conditionId']]=dict(sig=sig,ev=e['slug'],q=m['question'],slug=m.get('slug'),mid=mid,ask=a,cost=cost,t=now,res=None)
        print(time.strftime('%m-%d %H:%M'),'ENTER',sig,'NO',f'{a:.3f}',f'yes-mid {mid:.2f}',m['question'][:80],flush=True)
    for cid,x in st['pos'].items():
        if x['res'] is not None: continue
        m=(J(f"https://gamma-api.polymarket.com/markets?slug={x['slug']}&closed=true") or [{}])[0]
        if m.get('closed'):
            op=json.loads(m.get('outcomePrices') or '[]')
            if op in (['0','1'],['1','0']): x['res']=1 if op[1]=='1' else 0
            elif op==['0.5','0.5']: x['res']=0.5
def report(st):
    out=[]
    for sig in ['A','B']:
        P=[x for x in st['pos'].values() if x.get('sig','A')==sig]; d=[x for x in P if x['res'] is not None]; pnl=sum(STAKE/x['cost']*x['res']-STAKE for x in d)
        out.append(f"{sig}: {len(P)} bets ({len({x['ev'] for x in P})} ev), {len(d)} settled, won {sum(1 for x in d if x['res']==1)}, pnl ${pnl:+.2f}, ROI {pnl/(STAKE*len(d))*100 if d else 0:+.1f}%")
    return time.strftime('%m-%d %H:%M')+" | Mention NO "+' | '.join(out)+f" | keys {len(st.get('hist',{}))}"
if __name__=='__main__':
    st=json.load(open(ST)) if os.path.exists(ST) else {'start':time.time(),'pos':{}}
    while True:
        try: step(st); json.dump(st,open(ST,'w')); print(report(st),flush=True)
        except Exception as e: print('err',repr(e),flush=True)
        time.sleep(600)

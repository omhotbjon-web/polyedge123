import json, sys, urllib.request, time
sys.path.insert(0,'/home/user/polyedge'); import paper_trader as P
def J(u): return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=30))
R={}; cur=''
for _ in range(400):
    r=J('https://clob.polymarket.com/rewards/markets/current?next_cursor='+cur)
    for d in r.get('data',[]): R[d['condition_id'].lower()]=d
    cur=r.get('next_cursor') or ''
    if not cur or cur=='LTE=': break
for name,f,size in [('ns (sport-futures)','rw/reward_paper_ns_state.json',100),('combo','rw/reward_combo_state.json',None),('pause','rw/reward_combo_pause_state.json',None),('young','rw/reward_young_state.json',None)]:
    st=json.load(open(f)); mk=st['mk']
    toks=[t for x in mk.values() for t in x['toks']]; BK={}
    for i in range(0,len(toks),100):
        for b in P.get('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    rew=mid_m=bid_m=0; cash=0; invval=0; over=0; capq=0; capinv=0
    for cid,x in mk.items():
        b0=BK.get(x['toks'][0]) or {}; b1=BK.get(x['toks'][1]) or {}
        bb0=max([float(a['price']) for a in b0.get('bids',[])] or [0]); bb1=max([float(a['price']) for a in b1.get('bids',[])] or [0])
        m=x.get('mid',0.5); rew+=x['reward']
        mid_m+=x['cash']+x['inv0']*m+x['inv1']*(1-m); bid_m+=x['cash']+x['inv0']*bb0+x['inv1']*bb1
        capinv+=x['inv0']*m+x['inv1']*(1-m)
        N=x.get('N',size); mn=(R.get(cid.lower()) or {}).get('rewards_min_size',0)
        if size and mn>N: over+=x['reward']   # ns credits reward on max(N,mn) shares but only fills N
        capq+= (N*m + N*(1-m)) if N else 0
    hrs=(time.time()-st['start'])/3600
    print(f"{name:20s} hrs {hrs:5.1f} rewards ${rew:7.2f} | inv@mid ${mid_m:+7.2f} inv@bid(exit) ${bid_m:+7.2f} | net@exit ${rew+bid_m:+7.2f} | quote cap ${capq:6.0f} + inventory ${capinv:5.0f} | reward from mkts where min_size>our size: ${over:.2f}")

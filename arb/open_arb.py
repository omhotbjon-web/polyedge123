"""Logger (no trading): negRisk events in their first hours. Every 2 min, for events created <6h ago with >=3 open markets:
 - NO-sweep: buy 1 NO share in every market at best ask; payout n-1 (exactly one YES). Edge = (n-1) - sum(NO asks).
 - YES-sweep: buy 1 YES in every market; payout 1. Edge = 1 - sum(YES asks)  (only valid if the outcome list is exhaustive)
 Also records executable size: min over markets of shares available at the best ask. Fees: taker fee rate*p*(1-p) per share.
Logs one line per event when edge after fees > 0. State arb/open_arb_state.json (first/last seen, max edge, max $), log arb/open_arb.log."""
import json, time, os, urllib.request
H={'User-Agent':'Mozilla/5.0','Content-Type':'application/json'}; ST='/home/user/polyedge/arb/open_arb_state.json'
def J(u, data=None):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=H,data=json.dumps(data).encode() if data is not None else None),timeout=30))
        except Exception: time.sleep(2)
def ts(x): return time.mktime(time.strptime(x[:19],'%Y-%m-%dT%H:%M:%S'))-time.timezone
def step(st):
    now=time.time(); evs=[]
    for off in range(0,1500,50):
        r=J(f'https://gamma-api.polymarket.com/events?closed=false&order=createdAt&ascending=false&limit=50&offset={off}') or []
        if not r: break
        for e in r:
            c=e.get('createdAt')
            if not c or now-ts(c)>6*3600: continue
            ms=[m for m in e.get('markets',[]) if not m.get('closed') and m.get('clobTokenIds') and m.get('acceptingOrders',True)]
            if e.get('negRisk') and len(ms)>=3: evs.append((e,ms))
        if r and now-ts(r[-1].get('createdAt') or '2000-01-01T00:00:00')>6*3600: break
    toks=[t for _,ms in evs for m in ms for t in json.loads(m['clobTokenIds'])[:2]]; BK={}
    for i in range(0,len(toks),100):
        for b in J('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    nfound=0
    for e,ms in evs:
        n=len(ms); no=[]; yes=[]; ok=True
        for m in ms:
            t0,t1=json.loads(m['clobTokenIds'])[:2]; rate=(m.get('feeSchedule') or {}).get('rate') or 0.0
            a0=(BK.get(t0) or {}).get('asks') or []; a1=(BK.get(t1) or {}).get('asks') or []
            if not a0 or not a1: ok=False; break
            y=min(a0,key=lambda x:float(x['price'])); o=min(a1,key=lambda x:float(x['price']))
            py,po=float(y['price']),float(o['price'])
            yes.append((py+rate*py*(1-py),float(y['size']))); no.append((po+rate*po*(1-po),float(o['size'])))
        if not ok: continue
        eno=(n-1)-sum(p for p,_ in no); eyes=1-sum(p for p,_ in yes)
        sz_no=min(s for _,s in no); sz_yes=min(s for _,s in yes)
        k=e['slug']; x=st['ev'].setdefault(k,dict(n=n,created=e.get('createdAt'),first=now,max_no=-9,max_yes=-9,usd_no=0,usd_yes=0,hits=0))
        x['last']=now; x['max_no']=max(x['max_no'],eno); x['max_yes']=max(x['max_yes'],eyes)
        if eno>0.005:
            x['hits']+=1; x['usd_no']=max(x['usd_no'],eno*sz_no); nfound+=1
            print(time.strftime('%m-%d %H:%M'),f'NO-sweep n={n} edge/set ${eno:.3f} sets {sz_no:.0f} -> ${eno*sz_no:.2f} age {(now-ts(e["createdAt"]))/60:.0f}m',k[:60],flush=True)
        if eyes>0.005:
            x['hits']+=1; x['usd_yes']=max(x['usd_yes'],eyes*sz_yes); nfound+=1
            print(time.strftime('%m-%d %H:%M'),f'YES-sweep n={n} edge/set ${eyes:.3f} sets {sz_yes:.0f} -> ${eyes*sz_yes:.2f} age {(now-ts(e["createdAt"]))/60:.0f}m (check outcome list is exhaustive)',k[:60],flush=True)
    return len(evs),nfound
if __name__=='__main__':
    st=json.load(open(ST)) if os.path.exists(ST) else {'start':time.time(),'ev':{}}
    i=0
    while True:
        try:
            ne,nf=step(st); json.dump(st,open(ST,'w')); i+=1
            if i%15==1:
                E=st['ev'].values(); hit=[x for x in E if x['hits']>0]
                print(time.strftime('%m-%d %H:%M'),f'| open-arb: events seen {len(st["ev"])}, with arb {len(hit)}, sum best-$ NO {sum(x["usd_no"] for x in hit):.2f} YES {sum(x["usd_yes"] for x in hit):.2f} (this scan: {ne} young events)',flush=True)
        except Exception as e: print('err',repr(e),flush=True)
        time.sleep(120)

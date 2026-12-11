"""Forward paper test of liquidity-reward farming on sports futures/season markets.
Every 5 min: real books -> our virtual 2-sided quotes at mid +/- D, reward share vs real competitor depth (PM score ((v-s)/v)^2*size),
fills when real taker trades trade through our level. Inventory marked at mid. Log to rw/reward_paper_state.json + .log"""
import sys, json, time, os, re
sys.path.insert(0,'/home/user/polyedge/wx'); sys.path.insert(0,'/home/user/polyedge')
from wxhttp import get
import paper_trader as P
import pandas as pd
def J(x): return json.loads(x) if isinstance(x,(str,bytes)) else x
D_OFF=float(os.environ.get('RW_D','0.02')); NMK=40; SIZE=100; INV_CAP=300
ST='/home/user/polyedge/rw/reward_paper_state.json'
SPORT=r'\bNBA\b|\bNFL\b|\bNHL\b|\bMLB\b|Premier League|Champions League|La Liga|Serie A|Bundesliga|Ligue 1|Super Bowl|Stanley Cup|World Series|Heisman|touchdown|rushing|receiving yards|passing yards|rebounds|assists|points per game|regular season|Rookie of the Year|MVP|Draft|playoffs|relegat|Ballon|Formula 1|F1 |Drivers|Grand Slam|Australian Open|UEFA|FIFA|NCAA|College Football'
def pick():
    D=pd.read_pickle('/home/user/polyedge/rw/reward_yield.pkl')
    S=D[D.q.str.contains(SPORT,regex=True)&~D.q.str.contains('OpenAI|Box Office|election|JOLTS|market cap',regex=True)]
    S=S[(S.spr<=0.06)&S.mid.between(0.12,0.88)]
    return S.sort_values('usd_day',ascending=False).head(NMK).slug.tolist()
def load():
    if os.path.exists(ST): return json.load(open(ST))
    st={'start':time.time(),'mk':{}}
    for slug in pick():
        m=J(get(f'https://gamma-api.polymarket.com/markets?slug={slug}'))[0]
        st['mk'][m['conditionId']]=dict(slug=slug,q=m['question'],toks=json.loads(m['clobTokenIds'])[:2],last_ts=int(time.time()),
                                        reward=0.0,inv0=0.0,inv1=0.0,cash=0.0,fills=0,samples=0,share_sum=0.0)
    return st
def rwinfo():
    R={}; cur=''
    for _ in range(400):
        r=J(get('https://clob.polymarket.com/rewards/markets/current?next_cursor='+cur))
        for d in r.get('data',[]): R[d['condition_id'].lower()]=d
        cur=r.get('next_cursor') or ''
        if not cur or cur=='LTE=': break
    return R
def step(st,R,dt_min):
    toks=[t for x in st['mk'].values() for t in x['toks']]
    BK={}
    for i in range(0,len(toks),100):
        for b in P.get('https://clob.polymarket.com/books',[{'token_id':t} for t in toks[i:i+100]]) or []: BK[b['asset_id']]=b
    for cid,x in st['mk'].items():
        rw=R.get(cid.lower())
        b0=BK.get(x['toks'][0]) or {}; b1=BK.get(x['toks'][1]) or {}
        bids0=[(float(a['price']),float(a['size'])) for a in b0.get('bids',[])]; asks0=[(float(a['price']),float(a['size'])) for a in b0.get('asks',[])]
        bids1=[(float(a['price']),float(a['size'])) for a in b1.get('bids',[])]
        if not bids0 or not asks0: continue
        mid=(max(bids0)[0]+min(asks0)[0])/2; x['mid']=mid
        my0=round(mid-D_OFF,3); my1=round(1-mid-D_OFF,3)
        # fills from real trades since last poll
        try: tr=(J(get(f"https://data-api.polymarket.com/v2/trades?conditionId={cid}&limit=500")) or {}).get("data") or []
        except Exception: tr=[]
        for t in tr:
            if t['timestamp']<=x['last_ts']: continue
            # taker SELL of token k at price p fills resting bids on k priced >= p ; we need trade-through: p < our bid
            k=t['outcome_index']; p=t['price']; s=t['size']
            if t['side']=='SELL':
                if k==0 and p<my0 and x['inv0']<INV_CAP: q=min(SIZE,s); x['inv0']+=q; x['cash']-=q*my0; x['fills']+=1
                if k==1 and p<my1 and x['inv1']<INV_CAP: q=min(SIZE,s); x['inv1']+=q; x['cash']-=q*my1; x['fills']+=1
            else:  # taker BUY of token k at p == someone sold k == fills bids on (1-k) at 1-p
                if k==0 and (1-p)<my1 and x['inv1']<INV_CAP: q=min(SIZE,s); x['inv1']+=q; x['cash']-=q*my1; x['fills']+=1
                if k==1 and (1-p)<my0 and x['inv0']<INV_CAP: q=min(SIZE,s); x['inv0']+=q; x['cash']-=q*my0; x['fills']+=1
        if tr: x['last_ts']=max(x['last_ts'],max(t['timestamp'] for t in tr))
        # merge complementary inventory (YES+NO = $1)
        pair=min(x['inv0'],x['inv1']); x['inv0']-=pair; x['inv1']-=pair; x['cash']+=pair
        if not rw: continue
        v=rw['rewards_max_spread']/100; mn=rw['rewards_min_size']; sz=max(SIZE,mn)
        sc=lambda lv,ref: sum(z*((v-abs(p_-ref))/v)**2 for p_,z in lv if abs(p_-ref)<v)
        Q0=sc(bids0,mid); Q1=sc(bids1,1-mid); me=sz*((v-D_OFF)/v)**2 if D_OFF<v else 0
        share=min(me/(Q0+me),me/(Q1+me)) if me>0 else 0
        x['reward']+=rw['total_daily_rate']*share*dt_min/1440; x['samples']+=1; x['share_sum']+=share
def report(st):
    tot_r=sum(x['reward'] for x in st['mk'].values())
    mtm=sum(x['cash']+x['inv0']*x.get('mid',0.5)+x['inv1']*(1-x.get('mid',0.5)) for x in st['mk'].values())
    fills=sum(x['fills'] for x in st['mk'].values()); hrs=(time.time()-st['start'])/3600
    cap=len(st['mk'])*SIZE
    return f"{time.strftime('%H:%M')} hrs {hrs:.1f} markets {len(st['mk'])} rewards ${tot_r:.2f} inventory MtM ${mtm:+.2f} fills {fills} net ${tot_r+mtm:+.2f} (quote capital ~${cap})"
if __name__=='__main__':
    st=load(); R=rwinfo(); last=time.time(); n=0
    while True:
        now=time.time()
        try:
            step(st,R,min(240,(now-st.get('last_tick',now-300))/60)); st['last_tick']=now; last=now; n+=1
            json.dump(st,open(ST,'w')); print(report(st),flush=True)
            if n%36==0: R=rwinfo()
        except Exception as e: print('err',repr(e),flush=True)
        time.sleep(300)

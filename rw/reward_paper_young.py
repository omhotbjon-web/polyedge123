"""YOUNG reward markets (rewarded <14 days, little competition; no history needed). Same mechanics as COMBINED portfolio (walk-forward selected in rw/reward_wf.py, per-market size N and offset D; $200 subset tracked).
Forward paper test of liquidity-reward farming on sports futures/season markets.
Every 5 min: real books -> our virtual 2-sided quotes at mid +/- D, reward share vs real competitor depth (PM score ((v-s)/v)^2*size),
fills when real taker trades trade through our level. Inventory marked at mid. Log to rw/reward_paper_ns_state.json + .log"""
import sys, json, time, os, re
sys.path.insert(0,'/home/user/polyedge/wx'); sys.path.insert(0,'/home/user/polyedge'); sys.path.insert(0,'/home/user/polyedge/rw')
from wxhttp import get
import paper_trader as P
import mm as MM  # honest fills + sane-bot quoting + PM competition (fixed Dec 10)
import pandas as pd
def J(x): return json.loads(x) if isinstance(x,(str,bytes)) else x
D_OFF=float(os.environ.get('RW_D','0.02')); NMK=40; SIZE=100; INV_CAP=300
ST='/home/user/polyedge/rw/reward_young_state.json'
BUDGET=float(os.environ.get('RW_BUDGET','1000'))
SPORT=r'\bNBA\b|\bNFL\b|\bNHL\b|\bMLB\b|Premier League|Champions League|La Liga|Serie A|Bundesliga|Ligue 1|Super Bowl|Stanley Cup|World Series|Heisman|touchdown|rushing|receiving yards|passing yards|rebounds|assists|points per game|regular season|Rookie of the Year|MVP|Draft|playoffs|relegat|Ballon|Formula 1|F1 |Drivers|Grand Slam|Australian Open|UEFA|FIFA|NCAA|College Football'
def pick():
    A=pd.read_pickle('/home/user/polyedge/rw/reward_age.pkl'); Y=pd.read_pickle('/home/user/polyedge/rw/reward_yield.pkl')
    x=A.merge(Y[['slug','usd_day','cap','mid','spr','end','mn','v']].rename(columns={'mn':'mn_y','v':'v_y'}),on='slug',how='inner')
    x=x[(x.age_h<24*14)&x.mid.between(0.12,0.88)&(x.spr<=0.06)]
    x=x[pd.to_datetime(x.end,errors='coerce',utc=True)>pd.Timestamp.now(tz='UTC')+pd.Timedelta(days=7)]
    combo=set(m['slug'] for m in json.load(open('/home/user/polyedge/rw/reward_combo_state.json'))['mk'].values())
    x=x[~x.slug.isin(combo)]
    x['N']=x.mn_y.clip(lower=20); x['capN']=x.N*0.98; x['ypc']=x.usd_day*(x.N/x.mn_y.clip(lower=100))/x.capN
    x=x.sort_values('ypc',ascending=False); sel=[]; c=0; c200=0
    for r in x.itertuples():
        if c+r.capN>BUDGET: continue
        c+=r.capN; in200=c200+r.capN<=200
        if in200: c200+=r.capN
        sel.append((r.slug,0.01,int(r.N),r.capN,in200))
    return sel
def load():
    if os.path.exists(ST): return json.load(open(ST))
    st={'start':time.time(),'mk':{}}
    for slug,d,N,cap,in200 in pick():
        m=J(get(f'https://gamma-api.polymarket.com/markets?slug={slug}'))[0]
        st['mk'][m['conditionId']]=dict(slug=slug,D=d,N=N,cap=cap,in200=in200,q=m['question'],toks=json.loads(m['clobTokenIds'])[:2],last_ts=int(time.time()),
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
    t_now=time.time()
    for cid,x in st['mk'].items():
        rw=R.get(cid.lower())
        try: tr=(J(get(f"https://data-api.polymarket.com/v2/trades?conditionId={cid}&limit=500")) or {}).get("data") or []
        except Exception: tr=[]
        MM.tick_market(x,cid,BK.get(x['toks'][0]),BK.get(x['toks'][1]),tr,t_now,x['N'],x['D'],0,rw,dt_min)
def report(st):
    hrs=(time.time()-st['start'])/3600; out=[]
    for lab,f in (('ALL',lambda x:True),('$200',lambda x:x.get('in200'))):
        xs=[x for x in st['mk'].values() if f(x)]
        r=sum(x['reward'] for x in xs); m=sum(x['cash']+x['inv0']*x.get('bb0',x.get('mid',0.5))+x['inv1']*x.get('bb1',1-x.get('mid',0.5)) for x in xs)
        out.append(f"{lab}: {len(xs)} mkts cap ${sum(x['cap'] for x in xs):.0f} rewards ${r:.2f} inv ${m:+.2f} fills {sum(x['fills'] for x in xs)} net ${r+m:+.2f}")
    return f"{time.strftime('%H:%M')} hrs {hrs:.1f} obs {st.get('obs_min',0)/60:.1f}h | "+' | '.join(out)
if __name__=='__main__':
    st=load(); R=rwinfo(); last=time.time(); n=0
    while True:
        now=time.time()
        try:
            dtm=min(10,(now-st.get('last_tick',now-300))/60); step(st,R,dtm); st['obs_min']=st.get('obs_min',0)+dtm; st['last_tick']=now; last=now; n+=1
            json.dump(st,open(ST,'w')); print(report(st),flush=True)
            if n%36==0: R=rwinfo()
        except Exception as e: print('err',repr(e),flush=True)
        time.sleep(300)

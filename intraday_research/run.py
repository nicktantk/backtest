"""Backtest grid for intraday option rides. python run.py <intraday parquet glob> <daily parquet> <out prefix>"""
import sys, glob, itertools, numpy as np, pandas as pd
import engine as E, signals as S
def daily_info(D):
    D=D.sort_values(['ticker','date']).copy(); g=D.groupby('ticker',group_keys=False)
    D['pc']=g.Close.shift(1)
    tr=np.maximum(D.High-D.Low,np.maximum((D.High-D.pc).abs(),(D.Low-D.pc).abs()))
    D['atr']=tr.groupby(D.ticker).transform(lambda x:x.rolling(14).mean().shift(1))
    D['v50']=g.Volume.transform(lambda x:x.rolling(50,min_periods=20).mean().shift(1))
    lr=np.log(D.Close/D.pc)
    r20=lr.groupby(D.ticker).transform(lambda x:x.rolling(20).std().shift(1))*np.sqrt(252)
    r60=lr.groupby(D.ticker).transform(lambda x:x.rolling(60,min_periods=30).std().shift(1))*np.sqrt(252)
    D['iv']=np.sqrt(0.5*r20**2+0.5*r60**2).clip(0.12,2.0)   # ~ live ATM short-dated IV on average (checked vs IBKR)
    D['dv20']=(D.Close*D.Volume).groupby(D.ticker).transform(lambda x:x.rolling(20).mean().shift(1))
    D['rk']=D.groupby('date').dv20.rank(ascending=False)
    D['date']=D.date.astype(str)
    return D.set_index(['ticker','date'])[['pc','atr','v50','iv','rk','Open']]

SIGS={
 'orb15_or': lambda b,i: S.orb(b,i,15,'or'),
 'orb15_mid':lambda b,i: S.orb(b,i,15,'mid'),
 'orb30_or': lambda b,i: S.orb(b,i,30,'or'),
 'orb5_atr': lambda b,i: S.orb(b,i,5,'atr',0.1),
 'fc5_atr10':lambda b,i: S.first_candle(b,i,5,0.10),
 'fc5_atr25':lambda b,i: S.first_candle(b,i,5,0.25),
 'gap15':    lambda b,i: S.gap_go(b,i,15,0.03),
 'rand15':   lambda b,i: S.rand15(b,i,15),
}
EXITS={'hold':{}, 'be1':dict(be_R=1), 'trail2':dict(trail_R=2), 'trail1':dict(trail_R=1), 'tp2':dict(tp_R=2), 'tp3be1':dict(tp_R=3,be_R=1)}
def build(Xb,info):
    days=[]
    for (t,d),x in Xb.groupby(['ticker','date'],sort=False):
        try: inf=info.loc[(t,d)]
        except KeyError: continue
        if not np.isfinite(inf.atr) or not np.isfinite(inf.v50) or inf.v50<=0: continue
        x=x.sort_values('m'); b={k:x[k].values.astype(float) for k in 'mohlcv'}
        if len(b['m'])<10 or b['m'][0]!=570: continue
        days.append((t,d,b,inf))
    return days
def trades(days,sig,exn,exit_m=750,rv_min=0,topn=None,gap_min=0,dte=2,ivm=1.0):
    rows=[]
    for t,d,b,inf in days:
        gap=b['o'][0]/inf.pc-1
        if abs(gap)<gap_min: continue
        rv5=b['v'][0]/(inf.v50/78)          # first 5-min volume vs a normal 5-min bar
        rv15=b['v'][:3].sum()/(inf.v50*3/78)
        if rv5<rv_min: continue
        for side,i,px,st in SIGS[sig](b,inf):
            if b['m'][i]>=exit_m: continue
            # stop inside the entry bar -> stopped out at the stop
            # entered inside bar i at a stop order: if the same bar also reached the protective stop, assume stopped
            if sig not in ('gap15','rand15') and ((side>0 and b['l'][i]<=st) or (side<0 and b['h'][i]>=st)):
                j,xp,why,mfe=i,st,'stop',0
            else:
                j,xp,why,mfe=E.ride(b,side,i,px,st,exit_m,**EXITS[exn])
            m0=b['m'][i]+5
            m1=b['m'][j]+5 if why!='time' or xp!=b['o'][j] else b['m'][j]
            r,prem=E.option_ret(t,side,px,m0,xp,m1,inf.iv*ivm*(1.3 if abs(gap)>=0.04 else 1.0),dte)
            rows.append(dict(ticker=t,date=d,side=side,gap=gap,rv5=rv5,rv15=rv15,entry_m=b['m'][i],px=px,stop=st,exit_px=xp,why=why,
                             R=(xp-px)*side/abs(px-st),m0=m0,m1=m1,iv=inf.iv,stock=(xp/px-1)*side,ret=r,prem=prem,mfe=mfe))
    T=pd.DataFrame(rows)
    if topn and len(T):
        T=T.sort_values('rv5',ascending=False).groupby('date').head(topn)
    return T
def stats(T):
    if len(T)==0: return dict(n=0)
    w=T[T.ret>0]; l=T[T.ret<=0]; nd=T.date.nunique()
    aw=w.ret.mean() if len(w) else 0; al=l.ret.mean() if len(l) else 0
    eq=T.groupby('date').ret.mean().cumsum()
    return dict(n=len(T),per_day=round(len(T)/max(nd,1),2),win=round(len(w)/len(T),3),avg_win=round(aw,3),avg_loss=round(al,3),
                payoff=round(aw/abs(al),2) if al else np.nan,exp=round(T.ret.mean(),4),pf=round(w.ret.sum()/abs(l.ret.sum()),2) if len(l) else np.nan,
                avgR=round(T.R.mean(),3),stock_bp=round(T.stock.mean()*1e4,1),t=round(T.ret.mean()/T.ret.std()*np.sqrt(len(T)),2))

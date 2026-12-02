import sys, pickle, itertools, numpy as np, pandas as pd
from multiprocessing import Pool
import engine as E
P=E.P; RANK=E.RANK
START=pd.Timestamp('2008-01-01')
def sig_mask(d,kind,par,side):
    C=d.Close; 
    if kind=='brk':
        N=par['N']
        if side>0: m=(C>d[f'hh{N}'])&(C>d.sma200)&(d.sma50>d.sma200)
        else: m=(C<d[f'll{N}'])&(C<d.sma200)&(d.sma50<d.sma200)
    elif kind=='gap':
        g,vm=par['g'],par['vm']
        if side>0: m=(d.gap>=g)&(d.Volume>=vm*d.v50)&(d.rng>=0.5)&(d.ret1>=g/2)
        else: m=(d.gap<=-g)&(d.Volume>=vm*d.v50)&(d.rng<=0.5)&(d.ret1<=-g/2)
        if par.get('trend'):
            m&=(C>d.sma200) if side>0 else (C<d.sma200)
    elif kind=='brkv':   # breakout to N-day high on >= vm x average volume
        N,vm=par['N'],par['vm']
        if side>0: m=(C>d[f'hh{N}'])&(C>d.sma200)&(d.Volume>=vm*d.v50)
        else: m=(C<d[f'll{N}'])&(C<d.sma200)&(d.Volume>=vm*d.v50)
    elif kind=='gapbrk':  # gap + volume that also closes at a new N-day high/low
        g,vm,N=par['g'],par['vm'],par['N']
        if side>0: m=(d.gap>=g)&(d.Volume>=vm*d.v50)&(d.rng>=0.5)&(C>d[f'hh{N}'])
        else: m=(d.gap<=-g)&(d.Volume>=vm*d.v50)&(d.rng<=0.5)&(C<d[f'll{N}'])
    elif kind=='rand':
        m=pd.Series(False,index=d.index); m.iloc[np.arange(len(d))%21==(hash(d.index[0])%21)]=True
    if par.get('regime'):   # calls only in SPY uptrend, puts only in SPY downtrend
        m&=(SPYUP if side>0 else ~SPYUP).reindex(d.index).fillna(False).astype(bool)
    return m
_s=P['SPY']; SPYUP=_s.Close>_s.sma200
EXITS={'don20':E.ex_donchian(20),'chand3':E.ex_chandelier(3),'sma50':E.ex_sma(50),'time20':E.ex_time(20),'don50':E.ex_donchian(50),'chand5':E.ex_chandelier(5)}
def run_ticker(args):
    t,kind,par,side,exn,opt,ivm=args
    d=P[t]; m=sig_mask(d,kind,par,side).values
    rk=RANK[t].reindex(d.index).values
    out=[]; busy_until=-1
    idx=np.where(m&(rk<=300)&(d.index>=START))[0]
    for i0 in idx:
        if i0<=busy_until: continue
        r=E.simulate(t,i0,side,EXITS[exn],opt,ivm)
        if r is None: continue
        busy_until=d.index.get_loc(r['exit'])-1
        out.append(r)
    return out
def run(kind,par,side,exn,opt,ivm=1.0,keep_path=False,pool=None):
    args=[(t,kind,par,side,exn,opt,ivm) for t in P]
    res=pool.map(run_ticker,args,chunksize=8)
    rows=[r for rr in res for r in rr]
    if not keep_path:
        for r in rows: r.pop('path')
    return rows
def stats(df):
    if len(df)==0: return {}
    w=df[df.ret>0]; l=df[df.ret<=0]
    months=(df.entry.max()-df.entry.min()).days/30.4 or 1
    aw=w.ret.mean() if len(w) else 0; al=l.ret.mean() if len(l) else 0
    return dict(n=len(df),per_month=round(len(df)/months,1),win=round(len(w)/len(df),3),avg_win=round(aw,3),avg_loss=round(al,3),
        payoff=round(aw/abs(al),2) if al else np.nan,exp=round(df.ret.mean(),4),
        pf=round(w.ret.sum()/abs(l.ret.sum()),2) if len(l) else np.nan,
        med=round(df.ret.median(),3),stock=round(df.stock.mean(),4),days=round(df.days.mean(),1),
        top5pct_share=round(df.ret.nlargest(max(1,len(df)//20)).sum()/df.ret.sum(),2) if df.ret.sum()>0 else np.nan)

"""Trend-riding single-leg option backtest on daily bars with Black-Scholes prices from an IV proxy.
Signal on day t's close -> buy option at t+1 open (IV of day t). Exit decided on a close -> sold at next open.
Rolls: when < ROLL_DTE days remain, sell and buy a fresh option (pays the spread again), same trade."""
import pickle, numpy as np, pandas as pd
from scipy.special import ndtr, ndtri
P=pickle.load(open('raw/panel.pkl','rb'))
ETF=set(pickle.load(open('raw/meta.pkl','rb'))['etf'])
# ---- tradable universe: top 300 by 20-day dollar volume each day ----
DV=pd.DataFrame({t:d.dv20 for t,d in P.items()})
RANK=DV.rank(axis=1,ascending=False)
def bs(s,k,T,r,v,cp):
    T=np.maximum(T,1e-6); sq=v*np.sqrt(T)
    d1=(np.log(s/k)+(r+0.5*v*v)*T)/sq; d2=d1-sq
    return s*ndtr(d1)-k*np.exp(-r*T)*ndtr(d2) if cp=='C' else k*np.exp(-r*T)*ndtr(-d2)-s*ndtr(-d1)
def skew(atm,k,s,T,etf):
    z=np.clip(np.log(k/s)/(atm*np.sqrt(np.maximum(T,1e-4))),-3,3)
    return np.clip(atm*(1-(0.15 if etf else 0.08)*z+0.02*z*z),0.05,4)
def strike(s,T,r,a,delta,cp,etf):
    k=s
    for _ in range(4):
        v=skew(a,k,s,T,etf); n=ndtri(delta) if cp=='C' else ndtri(1-delta)
        k=s*np.exp(-n*v*np.sqrt(T)+(r+0.5*v*v)*T)
    return k
def half_spread(t,rank):
    if t in ('SPY','QQQ','IWM'): return 0.0075
    if t in ETF: return 0.02
    return 0.015 if rank<=50 else 0.025 if rank<=150 else 0.04
COMM=0.002   # $0.65/contract per side ~0.1-0.3% of a 60-delta 60-120 DTE premium; rounded up

def simulate(t,i0,side,exit_rule,opt,ivmult=1.0):
    """One trade. i0 = signal row (entry at i0+1 open). Returns dict or None."""
    d=P[t]; O,C,H,L=d.Open.values,d.Close.values,d.High.values,d.Low.values
    IV=d.iv.values*ivmult; Rr=d.r.values; ATR=d.atr.values; n=len(d)
    if i0+2>=n: return None
    cp='C' if side>0 else 'P'; etf=t in ETF
    rk=RANK[t].iloc[RANK.index.get_loc(d.index[i0])] if d.index[i0] in RANK.index else 300
    hs=half_spread(t,rk)+COMM
    dte,delta,roll_dte,stop,maxhold=opt['dte'],opt['delta'],opt.get('roll',30),opt.get('stop'),opt.get('maxhold',250)
    days=d.index.values.astype('datetime64[D]').astype(np.int64)
    j=i0+1; s=O[j]; T=dte/365; k=strike(s,T,Rr[i0],IV[i0],delta,cp,etf); exp=days[j]+dte
    mid=bs(s,k,T,Rr[i0],skew(IV[i0],k,s,T,etf),cp)
    if mid<=0.01*s*0.05: return None
    units=1.0/(mid*(1+hs))           # $1 of capital buys this many options
    cash=0.0; rolls=0; peak=C[j]; trough=C[j]; ext=None; path=[]
    for i in range(j,min(n-1,j+maxhold)):
        Ti=(exp-days[i])/365; v=skew(IV[i],k,C[i],Ti,etf)
        val=units*bs(C[i],k,Ti,Rr[i],v,cp); path.append((d.index[i],cash+val*(1-hs)))
        peak=max(peak,C[i]); trough=min(trough,C[i])
        # ---- exit decision on close i ----
        x=exit_rule(d,i,side,peak,trough,j)
        if stop is not None and val*(1-hs)<=stop: x='stop'
        if x: ext=x; break
        if Ti*365<roll_dte:   # roll at next open into a fresh option with all proceeds
            s2=O[i+1]; T2=(exp-days[i+1])/365
            proceeds=units*bs(s2,k,T2,Rr[i],skew(IV[i],k,s2,T2,etf),cp)*(1-hs)
            T=dte/365; k=strike(s2,T,Rr[i],IV[i],delta,cp,etf); exp=days[i+1]+dte
            m2=bs(s2,k,T,Rr[i],skew(IV[i],k,s2,T,etf),cp)
            if proceeds>1: cash+=proceeds-1; proceeds=1.0   # bank profits, re-risk only the original stake
            units=proceeds/(m2*(1+hs)); rolls+=1
    else:
        ext='end'
    i=min(i,n-2); s2=O[i+1]; T2=max((exp-days[i+1])/365,0)
    v2=units*(bs(s2,k,T2,Rr[i],skew(IV[i],k,s2,T2,etf),cp) if T2>0 else max(0,(s2-k) if cp=='C' else (k-s2)))
    ret=cash+v2*(1-hs)-1
    stock=side*(O[i+1]/O[j]-1)
    return dict(ticker=t,side=side,entry=d.index[j],exit=d.index[i+1],days=i+1-j,ret=ret,stock=stock,
                rolls=rolls,why=ext,path=path)

# ---- exit rules (decided on the close) ----
def ex_donchian(n):
    def f(d,i,side,peak,trough,j):
        if side>0 and d.Close.values[i]<d[f'll{n}'].values[i]: return 'trail'
        if side<0 and d.Close.values[i]>d[f'hh{n}'].values[i]: return 'trail'
    return f
def ex_chandelier(k):
    def f(d,i,side,peak,trough,j):
        a=d.atr.values[i]; c=d.Close.values[i]
        if side>0 and c<peak-k*a: return 'trail'
        if side<0 and c>trough+k*a: return 'trail'
    return f
def ex_sma(n=50):
    def f(d,i,side,peak,trough,j):
        c=d.Close.values[i]; m=d[f'sma{n}'].values[i]
        if side>0 and c<m: return 'trail'
        if side<0 and c>m: return 'trail'
    return f
def ex_time(nd):
    def f(d,i,side,peak,trough,j):
        if i-j+1>=nd: return 'time'
    return f

"""Intraday single-leg option rides on 5-minute bars.
Entry only after the open, exit no later than EXIT_M (default 12:30 ET, 3h after the open), stop on the
underlying, optional trailing stop. Option P&L = Black-Scholes ATM option re-priced at the exit price and time,
IV = daily IV proxy x IVM, minus a half-spread on entry and exit."""
import numpy as np, pandas as pd
from scipy.special import ndtr
OPEN=570
def bs(s,k,T,v,cp,r=0.04):
    T=np.maximum(T,1e-7); sq=v*np.sqrt(T); d1=(np.log(s/k)+(r+0.5*v*v)*T)/sq; d2=d1-sq
    return s*ndtr(d1)-k*np.exp(-r*T)*ndtr(d2) if cp>0 else k*np.exp(-r*T)*ndtr(-d2)-s*ndtr(-d1)
TIGHT1={'SPY','QQQ','IWM'}; TIGHT2={'TSLA','NVDA','AAPL','AMD','META','AMZN','MSFT','GOOGL','NFLX','PLTR','COIN','MSTR','AVGO','SMCI','MU','BABA','UBER','HOOD','SOFI','INTC','BAC','GOOG'}
def half_spread(t):
    return 0.01 if t in TIGHT1 else 0.02 if t in TIGHT2 else 0.035

def ride(b,side,i_entry,px_entry,stop,exit_m,trail_R=None,be_R=None,tp_R=None):
    """b: dict of numpy arrays for one ticker-day (m,o,h,l,c). Returns (exit_idx, exit_px, reason, mfe_R)."""
    m,o,h,l,c=b['m'],b['o'],b['h'],b['l'],b['c']
    R=abs(px_entry-stop); best=px_entry; st=stop
    for i in range(i_entry+1,len(m)):
        if m[i]+5>exit_m+0.1:   # bar starting at exit_m or later: exit at its open
            return i,o[i],'time',(best-px_entry)*side/R
        # stop first (conservative)
        if side>0 and l[i]<=st: return i,min(o[i],st),'stop' if st<=stop+1e-9 else 'trail',(best-px_entry)/R
        if side<0 and h[i]>=st: return i,max(o[i],st),'stop' if st>=stop-1e-9 else 'trail',(px_entry-best)/R
        if tp_R is not None:
            tp=px_entry+side*tp_R*R
            if (side>0 and h[i]>=tp) or (side<0 and l[i]<=tp): return i,tp,'tp',tp_R
        best=max(best,c[i]) if side>0 else min(best,c[i])
        gain=(best-px_entry)*side
        if be_R is not None and gain>=be_R*R:
            st=max(st,px_entry) if side>0 else min(st,px_entry)
        if trail_R is not None and gain>=trail_R*R:
            ts=best-side*trail_R*R
            st=max(st,ts) if side>0 else min(st,ts)
        if m[i]+5>=exit_m-0.1:  # this bar closes at exit_m
            return i,c[i],'time',gain/R
    return len(m)-1,c[-1],'eod',(best-px_entry)*side/R

def option_ret(t,side,s0,m0,s1,m1,iv,dte_days):
    """ATM option bought at underlying s0 at minute m0, sold at s1 at minute m1, dte_days trading days to expiry
    at the entry day's close (0 = expires today at 16:00)."""
    T0=(dte_days+(960-m0)/390)/252; T1=(dte_days+(960-m1)/390)/252
    cp=1 if side>0 else -1
    p0=bs(s0,s0,T0,iv,cp); p1=bs(s1,s0,T1,iv,cp)
    hs=half_spread(t)
    return (p1*(1-hs))/(p0*(1+hs))-1, p0/s0

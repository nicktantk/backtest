import pandas as pd, numpy as np
from bt import *
pd.set_option('display.width',250)
def run_open(d,pos,cost_bps=5):
    """Signal at close t, fill at next open. Returns measured open-to-open."""
    o=d['Open']; r=o.pct_change().shift(-1).fillna(0)  # r[t] = open t -> open t+1
    w=pos.shift(1).fillna(0)  # held from open t (decided close t-1)
    rf=rf_daily(o.index); turn=w.diff().abs().fillna(0)
    return w*r+(1-w)*rf-turn*cost_bps/1e4, w
def s(r,a,b=None): x=stats(r[a:b]); return f"{x['CAGR']*100:5.1f}% Sh{x['Sharpe']:.2f} DD{x['MaxDD']*100:4.0f}%"
print('--- execution sensitivity (Full 2003+, OOS 2015+)')
for tk in ['SPY','QQQ']:
    d=load(tk); c=d['Close']
    for nm,f in [('IBS',sig_ibs),('Turnaround',sig_turnaround),('RSI2',sig_rsi2),('Trend200',sig_trend)]:
        p=f(d); a,_=run(c,p); b,_=run_open(d,p)
        print(f"{tk} {nm:11s} MOC: {s(a,'2003')} | OOS {s(a,'2015')} || next-open: {s(b,'2003')} | OOS {s(b,'2015')}")
print('--- pre-sample check (before 2003)')
for tk,a in [('SPY','1994'),('QQQ','2000')]:
    d=load(tk); c=d['Close']
    for nm,f in [('B&H',lambda d: pd.Series(1.0,index=d.index)),('IBS',sig_ibs),('Turnaround',sig_turnaround),('Trend200',sig_trend)]:
        r,_=run(c,f(d)); print(tk,nm,a,'-2002:',s(r,a,'2002-12-31'))
print('--- IBS threshold grid, QQQ/SPY Sharpe Full(2003+) / OOS')
for tk in ['SPY','QQQ']:
    d=load(tk); c=d['Close']; g={}
    for lo in [0.1,0.15,0.2,0.25,0.3]:
        for hi in [0.5,0.6,0.7,0.8,0.9]:
            r,_=run(c,sig_ibs(d,lo,hi)); g[(lo,hi)]=f"{stats(r['2003':])['Sharpe']:.2f}/{stats(r['2015':])['Sharpe']:.2f}"
    print(tk); print(pd.Series(g).unstack().to_string())
print('--- IBS on other ETFs (MOC, 5bp), Sharpe full / OOS, CAGR')
for tk in ['IWM','EFA','VTI','TLT','GLD','DBC']:
    d=load(tk); c=d['Close']; r,_=run(c,sig_ibs(d)); bh,_=run(c,pd.Series(1.0,index=c.index),0)
    print(tk,'IBS',s(r,'2003'),'| OOS',s(r,'2015'),' || B&H',s(bh,'2003'))
print('--- cost sensitivity IBS QQQ')
d=load('QQQ')
for cb in [0,2,5,10,15]:
    r,_=run(d['Close'],sig_ibs(d),cost_bps=cb); print(cb,'bp/side',s(r,'2003'),'| OOS',s(r,'2015'))
print('--- trend SMA grid QQQ Sharpe/MaxDD full')
for n in [50,100,150,200,250]:
    for band in [0,0.02]:
        r,_=run(d['Close'],sig_trend(d,n,band)); x=stats(r['2003':]); print(n,band,f"{x['CAGR']*100:.1f}% Sh{x['Sharpe']:.2f} DD{x['MaxDD']*100:.0f}%")

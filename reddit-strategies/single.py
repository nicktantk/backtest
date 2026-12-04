import pandas as pd, numpy as np
from bt import *
from robust import run_open
pd.set_option('display.width',250)
def tom(d, before=1, after=3):
    """Turn of month: hold from close of the Nth-last trading day through close of the 3rd trading day."""
    idx=d.index; m=idx.to_period('M'); s=pd.Series(idx,index=idx)
    rank=s.groupby(m).cumcount()+1; n=s.groupby(m).transform('count'); fromend=n-rank  # 0 = last day
    # position decided at close t applies to t+1 return; want to hold returns of last `before` days? standard: buy close of day (last - before), sell close of day `after`
    pos=((fromend<=before)&(fromend>=1))|(fromend==0)|(rank<after)
    return pos.astype(float)
def bb_sma(d, n=20, k=2.0):
    c=d['Close']; m=sma(c,n); sd=c.rolling(n).std()
    return pd.Series(np.where(True,0,0),index=c.index).pipe(lambda _: __import__('bt')._state((c<m-k*sd)&(c>sma(c,200)), c>m+k*sd))
def overnight(d,cost=1):
    r=(d['Open']/d['Close'].shift(1)-1).fillna(0); return r - 2*cost/1e4
def intraday(d,cost=1):
    return (d['Close']/d['Open']-1)-2*cost/1e4
out={}
for tk in ['SPY','QQQ']:
    d=load(tk); c=d['Close']; rf=rf_daily(c.index)
    S={}
    S['Turnaround'],_=run(c,sig_turnaround(d))
    S['Trend200'],_=run(c,sig_trend(d))
    S['TurnOfMonth'],_=run(c,tom(d))
    S['BB+SMA200 (post 1qdqnyl)'],_=run(c,bb_sma(d))
    S['RSI2'],_=run(c,sig_rsi2(d))
    S['Overnight (1bp/side)']=overnight(d)
    S=pd.DataFrame(S)['2003':]
    X=S.sub(rf_daily(S.index),axis=0)
    print('=====',tk); 
    for k in S: 
        a,b=stats(S[k]['2003':'2014']),stats(S[k]['2015':]); print(f"{k:28s} IS {a['CAGR']*100:5.1f}% Sh{a['Sharpe']:.2f} | OOS {b['CAGR']*100:5.1f}% Sh{b['Sharpe']:.2f} DD{b['MaxDD']*100:.0f}%")
    print(X.corr().round(2).to_string())
    out[tk]=S
pd.to_pickle(out,'single.pkl')

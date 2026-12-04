import pandas as pd, numpy as np
from bt import *
pd.set_option('display.width',250)
CTRY='EFA EEM EWJ EWG EWU EWZ EWA EWC FXI EWH EWT EWY EWW EWS EWP EWQ EWI EWL EWD'.split()
SECT='XLK XLF XLE XLV XLU XLP XLI XLB XLY SMH'.split()
US='SPY QQQ IWM DIA'.split()
ALL=US+CTRY+SECT
def quality(d):
    bad=((d.High<=d.Low)|(d.Close>d.High*1.001)|(d.Close<d.Low*0.999))
    return bad
def sleeve(t, f=sig_turnaround, cost=None):
    d=load(t); d=d[d.index>='1999-01-01']
    bad=quality(d)
    p=f(d); p[bad]=np.nan; p=p.ffill().fillna(0)   # don't act on corrupt bars
    c = cost if cost is not None else (5 if t in ('SPY','QQQ','IWM','DIA') else 10)
    r,w=run(d['Close'],p,cost_bps=c)
    return r, w, bad.mean()
R={};W={}
rows=[]
for t in ALL:
    r,w,b=sleeve(t); R[t]=r; W[t]=w
    s1=stats(r['2003':'2014']); s2=stats(r['2015':])
    rows.append(dict(t=t,bad=round(b,3),IS_CAGR=s1['CAGR'],IS_Sh=s1['Sharpe'],OOS_CAGR=s2['CAGR'],OOS_Sh=s2['Sharpe'],InMkt=(w['2003':]>0).mean()))
T=pd.DataFrame(rows).set_index('t'); print(T.round(3).to_string())
R=pd.DataFrame(R)['2003':]; W=pd.DataFrame(W)['2003':]
rf=rf_daily(R.index)
# excess return per sleeve (strategy minus cash) to measure the *trade* streams
X=R.sub(rf,axis=0)
print('avg pairwise corr of sleeve excess returns, all:',round(X.corr().values[np.triu_indices(len(ALL),1)].mean(),2))
pd.to_pickle((R,W,X),'multi.pkl')

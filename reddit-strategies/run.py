import pandas as pd, numpy as np
from bt import *
pd.set_option('display.width',250); pd.set_option('display.max_rows',200)
S, IS_END, OOS = '2003-01-01', '2014-12-31', '2015-01-01'
rows=[]
def add(name, ret, w=None):
    ret=ret[ret.index>=S]
    for per,(a,b) in dict(Full=(S,None),IS=(S,IS_END),OOS=(OOS,None)).items():
        rr=ret[a:b]; ww=None if w is None else w[a:b]
        d=stats(rr,ww); d.update(strategy=name, period=per); rows.append(d)
rets={}
for tk in ['SPY','QQQ']:
    d=load(tk); c=d['Close']
    one=pd.Series(1.0,index=c.index)
    rets[f'B&H {tk}']=run(c,one,0)
    rets[f'Trend200 {tk}']=run(c,sig_trend(d))
    rets[f'Trend200 {tk} +1d delay']=run(c,sig_trend(d),delay=1)
    rets[f'RSI2 {tk}']=run(c,sig_rsi2(d))
    rets[f'IBS {tk}']=run(c,sig_ibs(d))
    rets[f'Turnaround {tk}']=run(c,sig_turnaround(d))
    rets[f'Turnaround {tk} +1d delay']=run(c,sig_turnaround(d),delay=1)
q=load('QQQ'); c=q['Close']
rets['B&H 3x QQQ (synthetic)']=run(c,pd.Series(1.0,index=c.index),0,lev=3,er=0.0095)
rets['Trend200 3x QQQ (synthetic)']=run(c,sig_trend(q),lev=3,er=0.0095)
rets['Trend200 2x QQQ (synthetic)']=run(c,sig_trend(q),lev=2,er=0.0095)
rets['Trend200 2x SPY (synthetic)']=run(load('SPY')['Close'],sig_trend(load('SPY')),lev=2,er=0.0091)
rets['GEM dual momentum']=gem(S)
for k,(r,w) in rets.items(): add(k,r,w)
T=pd.DataFrame(rows).set_index(['strategy','period'])
T.round(3).to_csv('results_main.csv')
fmt=T.copy()
for col in ['CAGR','Vol','MaxDD','InMkt']: fmt[col]=(fmt[col]*100).round(1)
print(fmt.round(2).to_string())
pd.to_pickle(rets,'rets.pkl')

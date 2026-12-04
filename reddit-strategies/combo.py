import pandas as pd, numpy as np
from bt import *
from robust import run_open
pd.set_option('display.width',250)
q=load('QQQ'); s=load('SPY')
R={}
R['B&H QQQ'],_=run(q['Close'],pd.Series(1.0,index=q.index),0)
R['B&H SPY'],_=run(s['Close'],pd.Series(1.0,index=s.index),0)
R['Turnaround QQQ (MOC)'],wt=run(q['Close'],sig_turnaround(q))
R['Turnaround QQQ (next open)'],_=run_open(q,sig_turnaround(q))
R['IBS QQQ (MOC)'],_=run(q['Close'],sig_ibs(q))
R['Trend200 QQQ'],_=run(q['Close'],sig_trend(q))
# combo: 50% trend sleeve + 50% turnaround sleeve, rebalanced daily
R['Combo 50/50 Trend+Turnaround']=0.5*R['Trend200 QQQ']+0.5*R['Turnaround QQQ (MOC)']
# combo2: turnaround position overrides, else hold trend (single account, max 100%)
pt=sig_turnaround(q); ptr=sig_trend(q)
R['Turnaround-or-Trend (single acct)'],_=run(q['Close'],np.maximum(pt,ptr))
R['Turnaround QQQ + SPY 50/50']=0.5*R['Turnaround QQQ (MOC)']+0.5*run(s['Close'],sig_turnaround(s))[0]
rows={}
for k,r in R.items():
    for per,a,b in [('2000-26',"2000-01-01",None),('2003-26',"2003",None),('OOS 2015-26',"2015",None)]:
        x=stats(r[a:b] if b else r[a:]); rows[(k,per)]=x
T=pd.DataFrame(rows).T
for c in ['CAGR','Vol','MaxDD']: T[c]=(T[c]*100).round(1)
print(T.round(2).to_string()); T.to_csv('results_combo.csv')
Y=pd.DataFrame({k:(1+r['2000':]).groupby(r['2000':].index.year).prod()-1 for k,r in R.items()})
print((Y*100).round(1).to_string()); Y.to_csv('results_by_year.csv')
pd.to_pickle(R,'combo.pkl')
# corr
print(pd.DataFrame(R)['2003':].corr().round(2).iloc[:, :6].to_string())

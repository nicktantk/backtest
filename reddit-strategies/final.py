import pandas as pd, numpy as np
from bt import *
import tsmom
pd.set_option('display.width',250)
R,W,X=pd.read_pickle('multi.pkl'); S=pd.read_pickle('single.pkl')
rf=rf_daily(R.index)
def show(nm,r):
    a,b,c=stats(r['2003':'2014']),stats(r['2015':]),stats(r['2003':])
    print(f"{nm:55s} Full {c['CAGR']*100:5.1f}% Sh{c['Sharpe']:.2f} DD{c['MaxDD']*100:4.0f}% | IS Sh{a['Sharpe']:.2f} | OOS {b['CAGR']*100:5.1f}% Sh{b['Sharpe']:.2f} DD{b['MaxDD']*100:4.0f}% vol{b['Vol']*100:.0f}%")
    return r
out={}
# A) one strategy, many ETFs; basket picked using in-sample Sharpe only
isSh={t:stats(R[t]['2003':'2014'])['Sharpe'] for t in R}
pick=[t for t,v in isSh.items() if v>0.5]; print('IS-selected basket:',pick)
def basket(cols,K=4):
    w=W[cols]; n=w.gt(0).sum(axis=1)
    alloc=w.gt(0).div(np.maximum(n,K),axis=0)   # each active signal gets 1/max(n,K)
    al=alloc  # W is already lagged position
    ex=X[cols]  # sleeve excess return when fully in position = (r_asset - rf) on held days minus costs
    # per-sleeve excess per unit of position:
    unit=(ex.div(w.replace(0,np.nan))).fillna(0)
    return (al*unit).sum(axis=1)+rf
out['A1 Turnaround, all 33 ETFs (equal sleeves)']=show('A1 Turnaround on all 33 ETFs, 1/max(n,4)',basket(list(R.columns)))
out['A2 Turnaround, IS-picked ETFs']=show('A2 Turnaround on IS-picked ETFs, 1/max(n,4)',basket(pick))
out['A3 Turnaround US+tech 6']=show('A3 Turnaround on SPY QQQ DIA XLK SMH XLY, 1/max(n,3)',basket(['SPY','QQQ','DIA','XLK','SMH','XLY'],3))
ts,_=tsmom.build(tsmom.U,look=252,start='2003-01-01'); ts=ts.reindex(R.index).fillna(rf)
out['TSMOM']=show('TSMOM cross-asset 16 ETFs (from 2008)',ts['2008':])
# B) many strategies, one ticker (QQQ): equal risk using IS vol
q=S['QQQ']; comps=['Turnaround','Trend200','TurnOfMonth','RSI2']
qx=q[comps].sub(rf_daily(q.index),axis=0)
iv=1/qx['2003':'2014'].std(); wts=iv/iv.sum(); print('B weights (IS inverse-vol):',wts.round(2).to_dict())
out['B1']=show('B1 QQQ: Turnaround+Trend+TOM+RSI2, IS inverse-vol',(qx*wts).sum(axis=1)+rf_daily(q.index))
out['B2']=show('B2 QQQ: 50/50 Turnaround+Trend200',0.5*q['Turnaround']+0.5*q['Trend200'])
# C) combined: B2 + A3 + TSMOM (thirds)
c=pd.concat([out['B2'],out['A3 Turnaround US+tech 6'],ts],axis=1).dropna()
out['C']=show('C  1/3 each: B2 + A3 + TSMOM',c.mean(axis=1))
c2=pd.concat([q['Turnaround'],out['A3 Turnaround US+tech 6'],q['Trend200'],ts],axis=1).dropna()
xx=c2.sub(rf_daily(c2.index),axis=0); print('corr of components (excess):'); print(xx.corr().round(2).to_string())
# leverage check: scale C to 12% vol using margin at T-bill+1%
pd.to_pickle(out,'final.pkl')

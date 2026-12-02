import pickle, itertools, pandas as pd, numpy as np, time
from multiprocessing import Pool
import run as R
CUT=pd.Timestamp('2018-01-01')
ENTRIES=[('brk',dict(N=50)),('brk',dict(N=252)),('gap',dict(g=0.04,vm=2)),('gap',dict(g=0.04,vm=4)),('gap',dict(g=0.08,vm=3)),
         ('gap',dict(g=0.04,vm=2,trend=1)),('rand',{})]
EXN=['don20','chand3','sma50','time20']
OPT=dict(dte=90,delta=0.6,roll=30)
if __name__=='__main__':
    pool=Pool(4); rows=[]; allt={}
    for (kind,par),side,exn in itertools.product(ENTRIES,[1,-1],EXN):
        t0=time.time(); tr=pd.DataFrame(R.run(kind,par,side,exn,OPT,pool=pool))
        key=f"{kind}{par}|{'C' if side>0 else 'P'}|{exn}"; allt[key]=tr
        for per,sub in [('IS',tr[tr.entry<CUT]),('OOS',tr[tr.entry>=CUT])]:
            rows.append(dict(key=key,period=per,**R.stats(sub)))
        print(key,len(tr),'%.0fs'%(time.time()-t0),rows[-2].get('exp'),rows[-1].get('exp'),flush=True)
    pickle.dump(allt,open('raw/grid_trades.pkl','wb'))
    pd.DataFrame(rows).to_csv('grid.csv',index=False)

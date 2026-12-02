import pickle, itertools, pandas as pd, numpy as np, time, sys
from multiprocessing import Pool
import run as R
CUT=pd.Timestamp('2018-01-01')
ENTRIES=[('brk',dict(N=252)),('brk',dict(N=252,regime=1)),('brkv',dict(N=252,vm=1.5)),('brkv',dict(N=50,vm=2)),
         ('gap',dict(g=0.04,vm=2)),('gap',dict(g=0.04,vm=2,regime=1)),('gapbrk',dict(g=0.03,vm=2,N=252)),('gapbrk',dict(g=0.03,vm=2,N=50)),
         ('rand',{}),('rand',dict(regime=1))]
EXN=['don20','chand3','chand5']
OPTS={'d60':dict(dte=90,delta=0.6,roll=30),'d80':dict(dte=120,delta=0.8,roll=45)}
IVM={'fair':1/1.2,'proxy':1.0,'rich':1.2}
if __name__=='__main__':
    pool=Pool(4); rows=[]; allt={}
    for (kind,par),side,exn,(on,opt),(ivn,ivm) in itertools.product(ENTRIES,[1,-1],EXN,OPTS.items(),IVM.items()):
        tr=pd.DataFrame(R.run(kind,par,side,exn,opt,ivm,pool=pool))
        key=f"{kind}{par}|{'C' if side>0 else 'P'}|{exn}|{on}|{ivn}"; allt[key]=tr
        for per,sub in [('IS',tr[tr.entry<CUT]),('OOS',tr[tr.entry>=CUT])]:
            rows.append(dict(key=key,entry=f'{kind}{par}',side='C' if side>0 else 'P',exit=exn,opt=on,iv=ivn,period=per,**R.stats(sub)))
        print(key,len(tr),rows[-2].get('exp'),rows[-1].get('exp'),flush=True)
    pickle.dump(allt,open('raw/grid2_trades.pkl','wb'))
    pd.DataFrame(rows).to_csv('grid2.csv',index=False)

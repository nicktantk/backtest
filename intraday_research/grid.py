"""Run the grid on Alpaca data. In-sample 2016-2021, out-of-sample 2022+."""
import glob, itertools, pickle, sys, numpy as np, pandas as pd
from multiprocessing import Pool
import run as R
CUT='2022-01-01'
def load():
    D=pd.read_parquet('data/daily.parquet'); info=R.daily_info(D)
    X=pd.concat([pd.read_parquet(f) for f in sorted(glob.glob('data/intraday_*.parquet'))])
    X=X[(X.m>=570)&(X.m<755)]
    return R.build(X,info)
DAYS=None
def init():
    global DAYS; DAYS=pickle.load(open('data/days.pkl','rb'))
def job(a):
    sig,exn,rv,topn,gmin,uni=a
    days=DAYS if uni=='all' else [d for d in DAYS if d[0] in R.E.TIGHT1|R.E.TIGHT2]
    T=R.trades(days,sig,exn,rv_min=rv,topn=topn,gap_min=gmin)
    out=[]
    for per,sub in [('IS',T[T.date<CUT]),('OOS',T[T.date>=CUT])] if len(T) else []:
        out.append(dict(sig=sig,exit=exn,rv=rv,topn=topn,gap_min=gmin,uni=uni,period=per,**R.stats(sub)))
    return out
if __name__=='__main__':
    import os
    if not os.path.exists('data/days.pkl'): pickle.dump(load(),open('data/days.pkl','wb'))
    grid=[(s,e,rv,tn,g,u) for s in R.SIGS for e in R.EXITS for rv,tn,g,u in
          [(0,None,0,'liquid'),(2,None,0,'liquid'),(0,None,0.02,'all'),(3,None,0.02,'all'),(3,20,0.02,'all'),(5,10,0.02,'all'),(5,3,0.03,'all')]]
    with Pool(4,initializer=init) as p: res=p.map(job,grid,chunksize=2)
    pd.DataFrame([r for rr in res for r in rr]).to_csv('results/grid.csv',index=False)
    print('done',len(grid))

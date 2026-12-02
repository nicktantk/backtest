"""Paper-test gap rule on real option bars: buy at the first 1-min bar VWAP at/after 09:45 plus half-spread,
+50% / -30% bracket on 1-min bar high/low (stop first), else exit at the 11:29 bar close; minus half-spread."""
import sys, json, pandas as pd, numpy as np, engine as E
HS=float(sys.argv[1]) if len(sys.argv)>1 else None
v=pd.read_csv('results/val_out_gap7.csv'); print('trades',len(v), v.err.value_counts(dropna=False).to_dict())
v=v[v.err.isna()].copy(); res=[]
for _,r in v.iterrows():
    hs=HS if HS is not None else max(E.half_spread(r.ticker),0.035)  # gap names: >= 3.5% half spread
    B=[b for b in json.loads(r.bars) if 585<=b[0]<=689]
    e=B[0][5]*(1+hs); tp,sl=e*1.5,e*0.7; out=None
    for m,o,h,l,c,vw,vol in B[1:]:
        if o<=sl or o>=tp: out=(o,'gap'); break
        if l<=sl: out=(sl,'SL'); break
        if h>=tp: out=(tp,'TP'); break
    if out is None: out=(B[-1][4],'TIME')
    res.append(dict(date=r.date,ticker=r.ticker,real=out[0]*(1-hs)/e-1,exit=out[1],prem_pct=r.opt_entry/r.spot,vol=r.entry_vol))
R=pd.DataFrame(res); w=R[R.real>0].real; l=R[R.real<=0].real
print('n %d win %.3f avg %.4f med %.3f payoff %.2f t %.2f'%(len(R),(R.real>0).mean(),R.real.mean(),R.real.median(),w.mean()/abs(l.mean()),R.real.mean()/R.real.std()*np.sqrt(len(R))))
print(R.exit.value_counts().to_dict()); print(R.groupby(R.date.str[:4]).real.agg(['size','mean']).round(3))
print('no-cost version: hs=0 ->'); 
R.to_csv('results/val_gap7_scored.csv',index=False)

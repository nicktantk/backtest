import pandas as pd, numpy as np, engine as E
v=pd.read_csv('results/val_out.csv'); v=v[v.err.isna()].copy()
v['hs']=v.ticker.map(E.half_spread)
v['real']=v.opt_exit*(1-v.hs)/(v.opt_entry*(1+v.hs))-1
v['real_nocost']=v.opt_exit/v.opt_entry-1
# model premium for the actual contract: BS at entry spot, actual strike, actual expiry (trading days), IV proxy (x1.3 on 4%+ gaps)
td=np.array([np.busday_count(pd.Timestamp(d).date(),pd.Timestamp(e).date()) for d,e in zip(v.date,v.expiry)])
ivm=np.where(v.gap.abs()>=0.04,1.3,1.0)
T0=(td-1+(960-v.m0)/390)/252
v['model_prem']=[E.bs(s,k,t,iv*m,1 if sd>0 else -1) for s,k,t,iv,m,sd in zip(v.spot,v.strike,T0,v.iv,ivm,v.side)]
v['prem_ratio']=v.opt_entry/v.model_prem
g=v.groupby('set')
print(g.agg(n=('real','size'),model_ret=('ret','mean'),real_ret=('real','mean'),real_med=('real','median'),real_win=('real',lambda x:(x>0).mean()),
            real_nocost=('real_nocost','mean'),prem_ratio_med=('prem_ratio','median')).round(3).to_string())
for s,x in g:
    w=x[x.real>0].real; l=x[x.real<=0].real
    print(s,'payoff %.2f  t %.2f  avg win %.3f avg loss %.3f'%(w.mean()/abs(l.mean()),x.real.mean()/x.real.std()*np.sqrt(len(x)),w.mean(),l.mean()))
    print('   by year', x.groupby(x.date.str[:4]).real.agg(['size','mean']).round(3).to_dict('index'))
v.to_csv('results/val_scored.csv',index=False)

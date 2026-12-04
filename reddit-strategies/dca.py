import pandas as pd, numpy as np, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from bt import *
q=load('QQQ'); c=q['Close']; rf=rf_daily(c.index)
D={}
D['QQQ buy & hold'],_=run(c,pd.Series(1.0,index=c.index),0)
D['Dip-buy (Turnaround)'],_=run(c,sig_turnaround(q))
tr,_=run(c,sig_trend(q)); D['50/50 Dip-buy + Trend']=0.5*D['Dip-buy (Turnaround)']+0.5*tr
D=pd.DataFrame(D)
def irr(flows, dates, final):
    t=np.array([(d-dates[0]).days/365.25 for d in dates]+[(D.index[-1]-dates[0]).days/365.25])
    f=np.array(list(-np.array(flows))+[final])
    lo,hi=-0.9,1.0
    for _ in range(200):
        m=(lo+hi)/2; v=(f/(1+m)**t).sum()
        lo,hi=(m,hi) if v>0 else (lo,m)
    return m
def sim(ret, contrib):
    """contrib: Series of cash added on given dates (start of that day, before that day's return)."""
    v=0.0; out=[]
    cdates=set(contrib.index)
    for d,r in ret.items():
        if d in cdates: v+=contrib[d]
        v*=1+r; out.append(v)
    return pd.Series(out,index=ret.index)
def mstarts(idx): s=idx.to_series(); return s.groupby(idx.to_period('M')).first().values
rows=[]; curves={}
for start in ['2003-01-02','2015-01-02']:
    R=D[start:]; idx=R.index; ms=pd.DatetimeIndex(mstarts(idx)); yrs=(idx[-1]-idx[0]).days/365.25
    # 1) $100k lump sum into each
    for k in R:
        eq=sim(R[k],pd.Series({idx[0]:100000.0})); s=stats(R[k])
        rows.append(dict(start=start[:4],mode='$100k lump sum',strategy=k,final=eq.iloc[-1],CAGR_IRR=(eq.iloc[-1]/1e5)**(1/yrs)-1,Sharpe=s['Sharpe'],MaxDD=(eq/eq.cummax()-1).min()))
        curves[(start[:4],'lump',k)]=eq
    # 2) $100k DCA'd into QQQ over 12 months, rest in T-bills
    n=12; sched=ms[:n]; wts=pd.Series(0.0,index=idx)
    for i,d in enumerate(sched): wts[d:]=(i+1)/n
    r=wts*R['QQQ buy & hold']+(1-wts)*rf.reindex(idx)
    eq=sim(r,pd.Series({idx[0]:100000.0})); s=stats(r)
    rows.append(dict(start=start[:4],mode='$100k lump sum',strategy='QQQ DCA over 12 months',final=eq.iloc[-1],CAGR_IRR=(eq.iloc[-1]/1e5)**(1/yrs)-1,Sharpe=s['Sharpe'],MaxDD=(eq/eq.cummax()-1).min()))
    curves[(start[:4],'lump','QQQ DCA over 12 months')]=eq
    # 3) $1,000 every month into each (money-weighted)
    contrib=pd.Series(1000.0,index=ms)
    for k in R:
        eq=sim(R[k],contrib)
        # drawdown on a contribution-adjusted basis = time-weighted DD of the strategy itself
        rows.append(dict(start=start[:4],mode='$1,000/month',strategy=('QQQ DCA' if k=='QQQ buy & hold' else k),final=eq.iloc[-1],invested=contrib.sum(),CAGR_IRR=irr(contrib.values,list(ms),eq.iloc[-1]),Sharpe=stats(R[k])['Sharpe'],MaxDD=((1+R[k]).cumprod()/(1+R[k]).cumprod().cummax()-1).min()))
T=pd.DataFrame(rows); T.to_csv('dca_results.csv',index=False)
f=T.copy(); f['final']=f['final'].map('${:,.0f}'.format); f['invested']=f['invested'].map(lambda x:'' if pd.isna(x) else f'${x:,.0f}')
for col in ['CAGR_IRR','MaxDD']: f[col]=(f[col]*100).round(1)
f['Sharpe']=f['Sharpe'].round(2); print(f.to_string(index=False))
fig,axs=plt.subplots(1,2,figsize=(13,5))
cols={'QQQ buy & hold':'#9aa0a6','QQQ DCA over 12 months':'#e37400','Dip-buy (Turnaround)':'#1a73e8','50/50 Dip-buy + Trend':'#188038'}
for ax,st in zip(axs,['2003','2015']):
    for k,col in cols.items():
        e=curves[(st,'lump',k)]; ax.plot(e/1000,label=k,color=col,lw=1.6)
    ax.set_yscale('log'); ax.set_title(f'$100k invested from {st} (after costs)'); ax.set_ylabel('$ thousands'); ax.grid(alpha=.2); ax.spines[['top','right']].set_visible(False)
axs[0].legend(frameon=False); plt.tight_layout(); plt.savefig('dca_vs_lump.png',dpi=130)

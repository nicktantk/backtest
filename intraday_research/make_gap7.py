"""Trades of the frozen paper-test gap rule (gap >= 7%, first-15-min volume >= 0.30 x 20-day avg daily volume,
first 15 min agrees, top |gap| x rvol per day), Feb 2024 onward, for the real-option-bar check."""
import pickle, pandas as pd, numpy as np
D=pd.read_parquet('data/daily.parquet').sort_values(['ticker','date'])
D['v20']=D.groupby('ticker').Volume.transform(lambda x:x.rolling(20).mean().shift(1)); D['date']=D.date.astype(str)
v20=D.set_index(['ticker','date']).v20
DAYS=pickle.load(open('data/days.pkl','rb'))
rows=[]
for t,d,b,inf in DAYS:
    if d<'2024-02-15': continue
    gap=b['o'][0]/inf.pc-1
    if abs(gap)<0.07 or len(b['m'])<4: continue
    vv=v20.get((t,d),np.nan)
    if not vv>0: continue
    rv=b['v'][:3].sum()/vv; side=1 if gap>0 else -1
    if rv<0.30 or (b['c'][2]-b['o'][0])*side<=0: continue
    rows.append(dict(set='gap7_paper_rule',ticker=t,date=d,side=side,m0=585,m1=690,px=b['c'][2],exit_px=np.nan,why='',ret=np.nan,iv=inf.iv,gap=gap,score=abs(gap)*rv))
T=pd.DataFrame(rows).sort_values('score',ascending=False).groupby('date').head(1).sort_values('date')
T.drop(columns='score').to_csv('val_trades.csv',index=False); print(len(T))

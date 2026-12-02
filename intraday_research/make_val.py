"""Trades for the real-option-bar check (Feb 2024 onward)."""
import pickle, pandas as pd, numpy as np, run as R
DAYS=pickle.load(open('data/days.pkl','rb'))
DAYS=[d for d in DAYS if d[1]>='2024-02-15']
liq=[d for d in DAYS if d[0] in R.E.TIGHT1|R.E.TIGHT2]
A=R.trades(DAYS,'gap15','hold',rv_min=5,topn=3,gap_min=0.03).assign(set='gap15_top3')
B=R.trades(liq,'rand15','hold').sample(600,random_state=1).assign(set='rand15_liquid')
C=R.trades(liq,'orb15_or','hold').sample(600,random_state=2).assign(set='orb15_liquid')
T=pd.concat([A,B,C])
T[['set','ticker','date','side','m0','m1','px','exit_px','why','ret','iv','gap']].to_csv('val_trades.csv',index=False)
print(T.groupby('set').agg(n=('ret','size'),model=('ret','mean')))

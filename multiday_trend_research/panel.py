"""Per-ticker daily panel with indicators and an IV proxy. -> raw/panel.pkl"""
import pickle, numpy as np, pandas as pd
R=pickle.load(open('raw/daily.pkl','rb')); M=pickle.load(open('raw/meta.pkl','rb'))
vix=R['^VIX'].Close/100; irx=(R['^IRX'].Close/100)
def rv(lr,n): return lr.rolling(n).std()*np.sqrt(252)
def blend(lr):
    r60=rv(lr,60); return np.sqrt(0.25*rv(lr,20)**2+0.25*r60**2+0.5*rv(lr,252).fillna(r60)**2)
spy=R['SPY']; spylr=np.log(spy.Close).diff()
mult=(vix.reindex(spy.index).ffill()/blend(spylr)).clip(0.9,1.6)   # market implied/realized
P={}
for t,d in R.items():
    if t.startswith('^'): continue
    d=d.copy(); d=d[d.Close>0]
    d=d[~d.index.duplicated()]
    lr=np.log(d.Close).diff()
    # drop obviously broken rows (yfinance glitches): >80% one-day moves that revert
    if (lr.abs()>1.0).any(): d=d[(lr.abs()<=1.0)|lr.isna()]; lr=np.log(d.Close).diff()
    m=mult.reindex(d.index).ffill().fillna(1.15)
    d['iv']=(blend(lr)*m).clip(0.10,2.0)
    d['r']=irx.reindex(d.index).ffill().fillna(0.02)
    pc=d.Close.shift(1)
    tr=pd.concat([d.High-d.Low,(d.High-pc).abs(),(d.Low-pc).abs()],axis=1).max(axis=1)
    d['atr']=tr.rolling(20).mean()
    d['sma50']=d.Close.rolling(50).mean(); d['sma200']=d.Close.rolling(200).mean()
    d['dv20']=(d.Close*d.Volume).rolling(20).mean()
    d['v50']=d.Volume.rolling(50).mean().shift(1)
    for n in (20,50,100,252):
        d[f'hh{n}']=d.High.rolling(n).max().shift(1); d[f'll{n}']=d.Low.rolling(n).min().shift(1)
    d['gap']=d.Open/pc-1
    d['rng']=(d.Close-d.Low)/(d.High-d.Low).replace(0,np.nan)
    d['ret1']=d.Close/pc-1
    d['mom252']=d.Close.shift(21)/d.Close.shift(252)-1
    P[t]=d.dropna(subset=['iv','atr'])
pickle.dump(P,open('raw/panel.pkl','wb'))
print(len(P),'tickers; mult mean %.2f'%mult.mean())

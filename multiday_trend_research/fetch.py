"""Daily OHLCV (split-adjusted, not dividend-adjusted) for the pool via yfinance -> raw/*.pkl"""
import pandas as pd, yfinance as yf, os, pickle, sys
NP='/mnt/project-files/nvda-pattern-backtest/universe/'
sp=pd.read_csv(NP+'sp500_ticker_start_end.csv')
sp=sp[sp.end_date.isna()|(pd.to_datetime(sp.end_date)>='2008-01-01')]
ex=" ".join(l for l in open(NP+'extra_tickers.txt') if not l.startswith('#')).split()
etf='SPY QQQ IWM DIA XLK XLF XLE XLV XLI XLY XLP XLU XLB XLRE XLC SMH SOXX XBI KRE XHB XRT XME XOP GDX GLD SLV TLT HYG EEM EFA FXI EWZ EWJ USO UNG ARKK KWEB IBB ITB OIH'.split()
pool=sorted(set(t.replace('.','-') for t in list(sp.ticker)+ex+etf))
idx='^VIX ^VXN ^IRX'.split()
os.makedirs('raw',exist_ok=True)
allt=pool+idx
out={}
for i in range(0,len(allt),80):
    ch=allt[i:i+80]
    d=yf.download(ch,start='2006-01-01',end='2026-11-28',auto_adjust=False,progress=False,group_by='ticker',threads=True)
    for t in ch:
        try:
            x=d[t][['Open','High','Low','Close','Volume']].dropna(subset=['Close'])
            if len(x)>250: out[t]=x
        except Exception: pass
    print(i,len(out),flush=True)
pickle.dump(out,open('raw/daily.pkl','wb'))
pickle.dump(dict(pool=pool,sp=sp,etf=etf,extra=ex),open('raw/meta.pkl','wb'))
print('have',len(out),'of',len(allt))

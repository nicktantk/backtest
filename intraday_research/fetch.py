"""Alpaca SIP: daily bars for the pool, then 09:30-12:35 ET 5-min bars on candidate days
(|gap| >= 2% among the top-300 by 20d dollar volume, close >= $10) plus every day for ALWAYS."""
import os, sys, time, json, datetime as dt, numpy as np, pandas as pd, requests
URL="https://data.alpaca.markets/v2/stocks/bars"
NP=os.path.dirname(os.path.abspath(__file__))+'/'
ALWAYS='SPY QQQ IWM TSLA NVDA AAPL AMD META AMZN MSFT'.split()
os.makedirs('data',exist_ok=True)
S=requests.Session(); S.headers.update({"APCA-API-KEY-ID":os.environ["ALPACA_API_KEY_ID"],"APCA-API-SECRET-KEY":os.environ["ALPACA_API_SECRET_KEY"]})
def get_multi(syms,tf,start,end):
    out,tok={},None
    while True:
        p=dict(symbols=",".join(syms),timeframe=tf,start=start,end=end,limit=10000,adjustment="all",feed="sip",sort="asc")
        if tok: p["page_token"]=tok
        for a in range(8):
            try:
                r=S.get(URL,params=p,timeout=90)
                if r.status_code==429: time.sleep(3*2**a); continue
                r.raise_for_status(); break
            except requests.RequestException: time.sleep(3*2**a)
        j=r.json()
        for k,v in (j.get("bars") or {}).items(): out.setdefault(k,[]).extend(v)
        tok=j.get("next_page_token")
        if not tok: return out
def pool():
    sp=pd.read_csv(NP+'sp500_ticker_start_end.csv'); sp=sp[sp.end_date.isna()|(pd.to_datetime(sp.end_date)>='2016-01-01')].ticker
    ex=" ".join(l for l in open(NP+'extra_tickers.txt') if not l.startswith('#')).split()
    return sorted(set(t.replace('-','.').strip() for t in list(sp)+ex+ALWAYS+['DIA','SMH','XLF','XLE','GLD','TLT','ARKK','SOXL','TQQQ'])-{''})
if not os.path.exists('data/daily.pkl'):
    P=pool(); rows=[]
    for i in range(0,len(P),100):
        b=get_multi(P[i:i+100],"1Day","2015-11-01","2026-11-28T00:00:00Z")
        for k,v in b.items(): d=pd.DataFrame(v); d['ticker']=k; rows.append(d)
        print('daily',i,flush=True)
    D=pd.concat(rows).rename(columns=dict(t='ts',o='Open',h='High',l='Low',c='Close',v='Volume'))
    D['date']=pd.to_datetime(D.ts).dt.tz_convert('America/New_York').dt.date
    D[['ticker','date','Open','High','Low','Close','Volume']].to_pickle('data/daily.pkl'); D[['ticker','date','Open','High','Low','Close','Volume']].assign(date=lambda x:x.date.astype(str)).to_parquet('data/daily.parquet',index=False)
D=pd.read_pickle('data/daily.pkl').sort_values(['ticker','date'])
g=D.groupby('ticker')
D['pc']=g.Close.shift(1); D['dv20']=g.apply(lambda x:(x.Close*x.Volume).rolling(20).mean().shift(1)).reset_index(level=0,drop=True)
D['gap']=D.Open/D.pc-1
D['rk']=D.groupby('date').dv20.rank(ascending=False)
C=D[((D.gap.abs()>=0.02)&(D.rk<=300)&(D.pc>=10))|D.ticker.isin(ALWAYS)]
C=C[C.date>=dt.date(2016,1,4)]
print('candidates',len(C),'days',C.date.nunique(),flush=True)
BUF=[]; CUR=[2016]
def flush(y):
    if not BUF: return
    X=pd.DataFrame(BUF,columns=['ticker','date','t','o','h','l','c','v','vw'])
    t=pd.to_datetime(X.t).dt.tz_convert('America/New_York'); X['m']=(t.dt.hour*60+t.dt.minute).astype('int16')
    X=X.drop(columns='t')
    for c in 'ohlcv': X[c]=X[c].astype('float32')
    X['vw']=X.vw.astype('float32'); X.to_parquet(f'data/intraday_{y}.parquet',index=False); BUF.clear(); print('wrote',y,len(X),flush=True)
done=set()
for k,(day,gg) in enumerate(C.groupby('date')):
    fn=f"{day}.json"
    if fn in done: continue
    st=pd.Timestamp(f"{day} 09:30",tz="America/New_York"); en=pd.Timestamp(f"{day} 12:35",tz="America/New_York")
    syms=list(gg.ticker); b={}
    for i in range(0,len(syms),100): b.update(get_multi(syms[i:i+100],"5Min",st.isoformat(),en.isoformat()))
    rows=[]
    for tk,v in b.items():
        for x in v: rows.append((tk,str(day),x['t'],x['o'],x['h'],x['l'],x['c'],x['v'],x.get('vw',x['c'])))
    BUF.extend(rows)
    if day.year!=CUR[0]: flush(CUR[0]); CUR[0]=day.year
    if k%100==0: print('intraday',day,len(syms),flush=True)
flush(CUR[0]); print('done')

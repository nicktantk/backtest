"""Real option prices for the backtest trades (Alpaca historical option bars, Feb 2024 onward).
For each trade: the ATM contract (nearest strike to the raw stock price at entry) of the first expiry at least
2 trading days after the trade date; entry = VWAP of the first 1-min option bar at/after the entry minute,
exit = VWAP of the first bar at/after the exit minute (within 5 min). Read-only market data."""
import os, sys, time, json, datetime as dt, pandas as pd, numpy as np, requests
from zoneinfo import ZoneInfo
ET=ZoneInfo("America/New_York")
S=requests.Session(); S.headers.update({"APCA-API-KEY-ID":os.environ["ALPACA_API_KEY_ID"].strip(),"APCA-API-SECRET-KEY":os.environ["ALPACA_API_SECRET_KEY"].strip()})
def get(url,params):
    for a in range(6):
        try:
            r=S.get(url,params=params,timeout=60)
            if r.status_code==429 or r.status_code>=500: time.sleep(2*2**a); continue
            if r.status_code>=400: return {"_err":f"{r.status_code} {r.text[:200]}"}
            return r.json()
        except requests.RequestException: time.sleep(2*2**a)
    return {"_err":"retries"}
def iso(d,m): return dt.datetime.combine(d,dt.time(m//60,m%60),tzinfo=ET).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def mins(ts): t=dt.datetime.fromisoformat(ts.replace("Z","+00:00")).astimezone(ET); return t.hour*60+t.minute
T=pd.read_csv('val_trades.csv'); out=[]
for k,r in T.iterrows():
    d=dt.date.fromisoformat(r.date); typ='call' if r.side>0 else 'put'
    sb=get("https://data.alpaca.markets/v2/stocks/bars",dict(symbols=r.ticker,timeframe="1Min",start=iso(d,int(r.m0)),end=iso(d,int(r.m0)+3),adjustment="raw",feed="sip",limit=10))
    bars=(sb.get("bars") or {}).get(r.ticker) or []
    if not bars: out.append(dict(r,err='no_stock_bar')); continue
    spot=bars[0]['o']
    cons=[];tok=None
    for st in ("inactive","active"):
        p=dict(underlying_symbols=r.ticker,type=typ,expiration_date_gte=str(d+dt.timedelta(days=2)),expiration_date_lte=str(d+dt.timedelta(days=12)),
               strike_price_gte=round(spot*0.95,2),strike_price_lte=round(spot*1.05,2),status=st,limit=1000)
        j=get("https://paper-api.alpaca.markets/v2/options/contracts",p); cons+=j.get("option_contracts") or []
    # first expiry at least 2 trading days out: skip expiries on the next business day
    nb=np.busday_offset(np.datetime64(d),2,roll='forward').astype(object)
    cons=[c for c in cons if dt.date.fromisoformat(c['expiration_date'])>=nb]
    if not cons: out.append(dict(r,err='no_contracts',spot=spot)); continue
    exp=min(c['expiration_date'] for c in cons); cons=[c for c in cons if c['expiration_date']==exp]
    c=min(cons,key=lambda c:abs(float(c['strike_price'])-spot)); sym=c['symbol']
    ob=get("https://data.alpaca.markets/v1beta1/options/bars",dict(symbols=sym,timeframe="1Min",start=iso(d,int(r.m0)),end=iso(d,int(r.m1)+6),limit=10000))
    ob=(ob.get("bars") or {}).get(sym) or []
    e=[b for b in ob if int(r.m0)<=mins(b['t'])<=int(r.m0)+5]; x=[b for b in ob if int(r.m1)<=mins(b['t'])<=int(r.m1)+5]
    xs=get("https://data.alpaca.markets/v2/stocks/bars",dict(symbols=r.ticker,timeframe="1Min",start=iso(d,int(r.m1)),end=iso(d,int(r.m1)+3),adjustment="raw",feed="sip",limit=10))
    xb=(xs.get("bars") or {}).get(r.ticker) or []
    out.append(dict(r,contract=sym,expiry=exp,strike=float(c['strike_price']),spot=spot,spot_exit=xb[0]['o'] if xb else None,
        opt_entry=e[0]['vw'] if e else None,opt_entry_t=mins(e[0]['t']) if e else None,opt_exit=x[0]['vw'] if x else None,
        opt_exit_t=mins(x[0]['t']) if x else None,n_bars=len(ob),bars=json.dumps([[mins(b['t']),b['o'],b['h'],b['l'],b['c'],b['vw'],b['v']] for b in ob]),entry_vol=e[0]['v'] if e else None,err=None if (e and x) else 'no_opt_bar'))
    if k%100==0: print(k,len(T),flush=True); pd.DataFrame(out).to_csv('val_out.csv',index=False)
pd.DataFrame(out).to_csv(sys.argv[1] if len(sys.argv)>1 else 'val_out.csv',index=False); print('done')

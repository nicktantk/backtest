"""Download ~2 years of regular-hours 5-min bars for the semis universe from Alpaca.

Writes data/{TICKER}_a5m.csv in the same layout as the yfinance files, so
`python backtest.py --mode a5m` runs the exact 09:45 -> 11:30 ET test on them.

Needs a free Alpaca account. Keys are read from the environment, never from code:
    ALPACA_API_KEY_ID, ALPACA_API_SECRET_KEY
Free (Basic) plan: SIP history is allowed as long as the request ends >15 min ago.

Usage:  python fetch_alpaca.py [--years 2] [--feed sip|iex] [--tf 5Min|1Min]
"""
import argparse, os, time, datetime as dt
import pandas as pd, requests

LIQUID = ["SPY","QQQ","IWM","TSLA","AAPL","META","AMZN","MSFT","GOOGL","NFLX","PLTR","COIN","MSTR","HOOD","SOFI","BAC","JPM","XOM","UBER","BABA","NVDA","AMD"]
TICKERS = ["NVDA","AMD","AVGO","TSM","MU","SMCI","SOXX","QCOM","INTC","MRVL","ARM","AMAT","LRCX","KLAC","TXN","ON","MPWR","ADI"]
HERE = os.path.dirname(os.path.abspath(__file__))
URL = "https://data.alpaca.markets/v2/stocks/{sym}/bars"

def fetch(sym, start, end, feed, s, tf="5Min"):
    rows, tok = [], None
    while True:
        p = dict(timeframe=tf, start=start, end=end, limit=10000, adjustment="all", feed=feed, sort="asc")
        if tok: p["page_token"] = tok
        for attempt in range(5):
            r = s.get(URL.format(sym=sym), params=p, timeout=60)
            if r.status_code == 429: time.sleep(2 ** attempt * 5); continue
            r.raise_for_status(); break
        j = r.json(); rows += j.get("bars") or []
        tok = j.get("next_page_token")
        time.sleep(0.35)                                    # stay well under 200 req/min
        if not tok: return rows

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--years", type=float, default=2); ap.add_argument("--feed", default="sip")
    ap.add_argument("--tf", default="5Min", help="5Min (default), 1Min (keeps only 09:30-09:44 bars -> *_a1m.csv) or 1Day (-> *_1d.csv)")
    ap.add_argument("--universe", default="semis", choices=["semis", "liquid"], help="liquid = high option-volume names, written to data_liquid/")
    ap.add_argument("--tickers", help="comma list, overrides --universe tickers")
    ap.add_argument("--start", help="YYYY-MM-DD, overrides --years"); ap.add_argument("--end", help="YYYY-MM-DD")
    ap.add_argument("--out", help="output folder name under this directory")
    a = ap.parse_args()
    s = requests.Session()
    s.headers.update({"APCA-API-KEY-ID": os.environ["ALPACA_API_KEY_ID"], "APCA-API-SECRET-KEY": os.environ["ALPACA_API_SECRET_KEY"]})
    end = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=20)
    start = end - dt.timedelta(days=int(365 * a.years) + 30)   # +30d warm-up for the vol filter / min history
    if a.end: end = dt.datetime.fromisoformat(a.end).replace(tzinfo=dt.timezone.utc)
    if a.start: start = dt.datetime.fromisoformat(a.start).replace(tzinfo=dt.timezone.utc)
    if a.tf == "1Day": start -= dt.timedelta(days=60)          # extra history for the 20-day vol
    OUT = os.path.join(HERE, a.out or ("data" if a.universe == "semis" else "data_liquid"))
    os.makedirs(OUT, exist_ok=True)
    for t in (a.tickers.split(",") if a.tickers else TICKERS if a.universe == "semis" else LIQUID):
        b = fetch(t, start.isoformat(), end.isoformat(), a.feed, s, a.tf)
        if not b: print("EMPTY", t); continue
        d = pd.DataFrame(b).rename(columns=dict(t="Datetime", o="Open", h="High", l="Low", c="Close", v="Volume"))
        d["Datetime"] = pd.to_datetime(d["Datetime"], utc=True).dt.tz_convert("America/New_York")
        d = d.set_index("Datetime")[["Open","High","Low","Close","Volume"]]
        if a.tf == "1Day":
            d.index = d.index.date; d.index.name = "Date"; d.to_csv(f"{OUT}/{t}_1d.csv")
            print(t, len(d), d.index[0], "->", d.index[-1]); continue
        hm = d.index.strftime("%H:%M")
        d = d[(hm >= "09:30") & (hm < "16:00")]             # regular hours only, bars labelled by start time
        if a.tf == "1Min":
            hm = d.index.strftime("%H:%M"); d = d[hm < "09:45"]       # first 15 one-minute candles only
        d.to_csv(f"{OUT}/{t}_{'a1m' if a.tf == '1Min' else 'a5m'}.csv")
        print(t, len(d), d.index[0].date(), "->", d.index[-1].date())

if __name__ == "__main__":
    main()

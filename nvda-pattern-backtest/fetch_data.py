"""Download daily, hourly (~2y) and 5-min (~60d) bars for the semis universe via yfinance."""
import os, yfinance as yf
TICKERS = ["NVDA","AMD","AVGO","TSM","MU","SMCI","SOXX","QCOM","INTC","MRVL","ARM","AMAT","LRCX","KLAC","TXN","ON","MPWR","ADI"]
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
os.makedirs(OUT, exist_ok=True)
for t in TICKERS:
    for iv, per in [("1d", "5y"), ("1h", "730d"), ("5m", "60d")]:
        d = yf.download(t, period=per, interval=iv, progress=False, auto_adjust=True, prepost=False)
        if d.empty: print("EMPTY", t, iv); continue
        d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
        if iv != "1d":
            d.index = d.index.tz_convert("America/New_York")
        d.to_csv(f"{OUT}/{t}_{iv}.csv")
        print(t, iv, len(d))

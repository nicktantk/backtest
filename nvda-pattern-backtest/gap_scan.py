"""
Gap + heavy opening volume continuation, top 1 per day.

Universe (point-in-time as far as free data allows): every ticker that was an S&P 500 member at any
point since 2016 (universe/sp500_ticker_start_end.csv, from github.com/fja05680/sp500, so removed and
acquired names are included where Alpaca still has their history) plus ~100 high option-volume
non-S&P names (universe/extra_tickers.txt). Each day the tradable universe is the top 300 of that pool
by 20-day average dollar volume as of the prior close, with prior close >= $10.

Signal at 09:45 ET:
  gap = open / prior close - 1, |gap| >= GAP
  rvol = first-15-min volume / 20-day average DAILY volume >= RVOL   (proxy for "2-3x the normal
         first 15 minutes": a normal first 15 min is ~8-10% of a day's volume)
  first-15-min move (09:30 open -> 09:45) in the same direction as the gap ("agree"), or the
  opposite ("reverse", reported separately, traded in the gap direction)
  rank by |gap| x rvol, trade only the top name each day.
Exit: ATM 2-day option, +50% / -30% / 11:30, same model as momentum.py.

Steps:  python gap_scan.py fetch   # daily bars for the pool, then 09:30-11:30 5-min bars on gap days
        python gap_scan.py run     # tune on 2016-2023, test once on 2024-2026
"""
import os, sys, time, json, math, itertools, datetime as dt
import numpy as np, pandas as pd, requests
import tsla_bracket as tb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data_gap"); os.makedirs(OUT, exist_ok=True)
URL = "https://data.alpaca.markets/v2/stocks/bars"
TOPN, MINPX, GAP_MIN = 300, 10.0, 0.03
CUT = pd.Timestamp("2024-01-01").date()

def session():
    s = requests.Session()
    s.headers.update({"APCA-API-KEY-ID": os.environ["ALPACA_API_KEY_ID"], "APCA-API-SECRET-KEY": os.environ["ALPACA_API_SECRET_KEY"]})
    return s

def get_multi(s, syms, tf, start, end, adj="all"):
    out, tok = {}, None
    while True:
        p = dict(symbols=",".join(syms), timeframe=tf, start=start, end=end, limit=10000, adjustment=adj, feed="sip", sort="asc")
        if tok: p["page_token"] = tok
        for a in range(6):
            r = s.get(URL, params=p, timeout=90)
            if r.status_code == 429: time.sleep(5 * 2 ** a); continue
            r.raise_for_status(); break
        j = r.json()
        for k, v in (j.get("bars") or {}).items(): out.setdefault(k, []).extend(v)
        tok = j.get("next_page_token"); time.sleep(0.3)
        if not tok: return out

def pool():
    sp = pd.read_csv(f"{HERE}/universe/sp500_ticker_start_end.csv")
    sp = sp[sp.end_date.isna() | (pd.to_datetime(sp.end_date) >= "2016-01-01")].ticker
    ex = " ".join(l for l in open(f"{HERE}/universe/extra_tickers.txt") if not l.startswith("#")).split()
    return sorted(set(t.replace(".", "-").strip() for t in list(sp) + ex) - {""})

def fetch():
    s = session(); P = pool(); print("pool", len(P))
    f = f"{OUT}/daily.pkl"
    if not os.path.exists(f):
        rows = []
        for i in range(0, len(P), 100):
            b = get_multi(s, [x.replace("-", ".") for x in P[i:i+100]], "1Day", "2015-11-01", (dt.datetime.utcnow() - dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
            for k, v in b.items():
                d = pd.DataFrame(v); d["ticker"] = k; rows.append(d)
            print("daily", i, len(rows), flush=True)
        D = pd.concat(rows).rename(columns=dict(t="ts", o="Open", h="High", l="Low", c="Close", v="Volume"))
        D["date"] = pd.to_datetime(D.ts).dt.tz_convert("America/New_York").dt.date
        D[["ticker", "date", "Open", "High", "Low", "Close", "Volume"]].to_pickle(f)
    C = candidates()
    print("gap candidates", len(C), "days", C.date.nunique())
    done = set(os.listdir(f"{OUT}/intraday")) if os.path.isdir(f"{OUT}/intraday") else set()
    os.makedirs(f"{OUT}/intraday", exist_ok=True)
    for day, g in C.groupby("date"):
        fn = f"{day}.json"
        if fn in done: continue
        st = pd.Timestamp(f"{day} 09:30", tz="America/New_York"); en = pd.Timestamp(f"{day} 11:30", tz="America/New_York")
        b = get_multi(s, [x.replace("-", ".") for x in g.ticker], "5Min", st.isoformat(), en.isoformat())
        json.dump(b, open(f"{OUT}/intraday/{fn}", "w"))
    print("intraday done")

def daily_features():
    D = pd.read_pickle(f"{OUT}/daily.pkl").sort_values(["ticker", "date"])
    g = D.groupby("ticker")
    D["pc"] = g.Close.shift(1)
    D["gap"] = D.Open / D.pc - 1
    D["dv20"] = g.apply(lambda x: (x.Close * x.Volume).rolling(20).mean().shift(1)).reset_index(level=0, drop=True)
    D["v20"] = g.Volume.transform(lambda x: x.rolling(20).mean().shift(1))
    D["sig"] = g.Close.transform(lambda x: x.pct_change().rolling(20).std().shift(1))
    D = D.dropna(subset=["pc", "dv20", "sig"])
    D["rank"] = D.groupby("date").dv20.rank(ascending=False)
    D["inuni"] = (D["rank"] <= TOPN) & (D.pc >= MINPX)
    return D

def candidates():
    D = daily_features()
    return D[D.inuni & (D.gap.abs() >= GAP_MIN)][["ticker", "date", "gap", "pc", "v20", "sig", "rank"]]

def build():
    C = candidates(); rows = []
    for day, g in C.groupby("date"):
        fn = f"{OUT}/intraday/{day}.json"
        if not os.path.exists(fn): continue
        b = json.load(open(fn))
        for r in g.itertuples():
            v = b.get(r.ticker.replace("-", "."))
            if not v: continue
            x = pd.DataFrame(v); x.index = pd.to_datetime(x.t).dt.tz_convert("America/New_York").dt.strftime("%H:%M")
            if not {"09:30", "09:35", "09:40"} <= set(x.index): continue
            path = x.loc[[h for h in x.index if "09:45" <= h <= "11:25"]]
            if len(path) < 18: continue
            o, entry = x.loc["09:30", "o"], x.loc["09:40", "c"]
            rows.append(dict(ticker=r.ticker, date=day, gap=r.gap, sig=r.sig, entry=entry, m15=entry / o - 1,
                             rvol=x.loc[["09:30", "09:35", "09:40"], "v"].sum() / r.v20, dvrank=r.rank,
                             out=path.c.iloc[-1] / entry - 1, path=path[["o", "h", "l", "c"]].values / entry - 1))
    B = pd.DataFrame(rows)
    B["dir"] = np.sign(B.gap)
    B["agree"] = np.sign(B.m15) == B.dir
    B["pnl"] = [tb.simulate(tb.option_paths(r, r.dir > 0), 0.50, -0.30, len(r.path) - 1, None)[0] for r in B.itertuples()]
    # controls: the same trade in the opposite direction, and option prices at 1.5x / 2x the normal IV proxy
    B["pnl_opp"] = [tb.simulate(tb.option_paths(r, r.dir < 0), 0.50, -0.30, len(r.path) - 1, None)[0] for r in B.itertuples()]
    for k in (1.5, 2.0):
        B[f"pnl_iv{k}"] = [tb.simulate(tb.option_paths(r._replace(sig=r.sig * k), r.dir > 0), 0.50, -0.30, len(r.path) - 1, None)[0] for r in B.itertuples()]
    B["hit"] = np.sign(B.out) == B.dir
    return B.drop(columns=["path"])

def pick(B, gap, rvol, agree=True):
    s = B[(B.gap.abs() >= gap) & (B.rvol >= rvol) & (B.agree == agree)].copy()
    s["score"] = s.gap.abs() * s.rvol
    return s.sort_values("score", ascending=False).groupby("date").head(1).sort_values("date")

def stats(t, months):
    n = len(t)
    if n < 3: return dict(trades=n)
    from scipy.stats import ttest_1samp, binomtest
    return dict(trades=n, per_month=round(n / months, 1), hit=round(t.hit.mean(), 3), p_hit=round(binomtest(int(t.hit.sum()), n).pvalue, 3),
                opt_win=round((t.pnl > 0).mean(), 3), avg=round(t.pnl.mean(), 4), p_avg=round(ttest_1samp(t.pnl, 0).pvalue, 3))

def run():
    cache = f"{OUT}/built.pkl"
    B = pd.read_pickle(cache) if os.path.exists(cache) and "--fresh" not in sys.argv else build()
    B.to_pickle(cache)
    IS, OS = B[B.date < CUT], B[B.date >= CUT]
    mi = (pd.Timestamp("2023-12-31") - pd.Timestamp(IS.date.min())).days / 30.44
    mo = (pd.Timestamp(OS.date.max()) - pd.Timestamp("2024-01-01")).days / 30.44
    grid = []
    for gap, rv in itertools.product([0.03, 0.04, 0.05, 0.07], [0.10, 0.15, 0.20, 0.30, 0.40]):
        t = pick(IS, gap, rv); grid.append(dict(gap=gap, rvol=rv, **stats(t, mi)))
    G = pd.DataFrame(grid); pd.set_option("display.width", 250)
    print("IN-SAMPLE grid (agree, top 1/day):"); print(G.to_string(index=False)); G.to_csv(f"{HERE}/results/gap_grid_insample.csv", index=False)
    best = G[G.per_month >= 4].sort_values("avg", ascending=False).iloc[0]   # keep >= ~1 trade a week
    gap, rv = best.gap, best.rvol
    print(f"\nFROZEN: gap >= {gap:.0%}, rvol >= {rv:.2f}")
    out = []
    for lab, agree in [("agree (trade)", True), ("reverse (for comparison)", False)]:
        for per, X, m in [("2016-23", IS, mi), ("2024-26", OS, mo)]:
            t = pick(X, gap, rv, agree); out.append(dict(set=f"{lab} {per}", **stats(t, m)))
    R = pd.DataFrame(out); print(R.to_string(index=False)); R.to_csv(f"{HERE}/results/gap_summary.csv", index=False)
    T = pd.concat([pick(IS, gap, rv).assign(period="2016-23"), pick(OS, gap, rv).assign(period="2024-26")])
    T.to_csv(f"{HERE}/results/gap_trades.csv", index=False)
    json.dump(dict(gap=gap, rvol=rv), open(f"{HERE}/results/gap_frozen.json", "w"))

if __name__ == "__main__":
    {"fetch": fetch, "run": run}[sys.argv[1]]()

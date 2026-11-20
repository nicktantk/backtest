"""
Walk-forward pattern-matching backtest for intraday semis option trades.

Idea: at entry time, describe each (ticker, day) by a vol-scaled return pattern
(last K daily returns + overnight gap + today's first minutes), find the 10 most
similar patterns from EARLIER dates across the semis universe, and trade a call/put
if >= N of the 10 neighbours went the same way from entry to exit.

Two modes:
  5m : entry 09:45 ET, exit 11:30 ET, exact to Nicholas's plan (yfinance: last ~60 days only)
  a5m: same exact timing on ~2 years of Alpaca 5-min bars (run fetch_alpaca.py first)
  1h : entry 10:30 ET, exit 12:30 ET, coarser but ~2 years of history

Usage:  python backtest.py --mode 5m | a5m | 1h
"""
import argparse, glob, os, math
import numpy as np, pandas as pd
from scipy.stats import norm, binomtest, spearmanr

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

# ---------------------------------------------------------------- parameters
P = dict(
    K_DAILY=10,          # daily bars in the pattern
    N_NEIGH=10,          # neighbours
    AGREE=7,             # min neighbours agreeing in direction
    STOP=-0.30, TP=0.50, # option bracket
    COST=0.025,          # round-trip spread+commission as fraction of premium
    DTE=2,               # trading days to expiry at entry (ATM option)
    IV_MULT=1.15, IV_FLOOR=0.25,  # IV proxy = trailing 20d realized vol * mult
    MIN_HIST_DAYS=None,  # set per mode
)

def bs(S, K, T, sig, call):
    if T <= 0: return max(S-K, 0) if call else max(K-S, 0)
    d1 = (math.log(S/K) + 0.5*sig*sig*T)/(sig*math.sqrt(T)); d2 = d1 - sig*math.sqrt(T)
    return S*norm.cdf(d1)-K*norm.cdf(d2) if call else K*norm.cdf(-d2)-S*norm.cdf(-d1)

def load(mode):
    rows = []
    for f in sorted(glob.glob(f"{DATA}/*_1d.csv")):
        t = os.path.basename(f).split("_")[0]
        d = pd.read_csv(f, index_col=0, parse_dates=True)
        d.index = pd.to_datetime(d.index).date
        r = d["Close"].pct_change()
        sig = r.rolling(20).std().shift(1)                 # known at prev close
        past = np.column_stack([r.shift(i) for i in range(1, P["K_DAILY"]+1)])  # returns up to prev close
        gap = d["Open"]/d["Close"].shift(1) - 1
        dd = pd.DataFrame(past, index=d.index, columns=[f"r{i}" for i in range(1, P["K_DAILY"]+1)])
        dd["gap"], dd["sig"], dd["prevclose"] = gap, sig, d["Close"].shift(1)

        ib = pd.read_csv(f"{DATA}/{t}_{mode}.csv", index_col=0)
        ib.index = pd.to_datetime(ib.index, utc=True).tz_convert("America/New_York")
        ib["date"], ib["hm"] = ib.index.date, ib.index.strftime("%H:%M")
        for day, g in ib.groupby("date"):
            if day not in dd.index or g.iloc[0]["hm"] != "09:30": continue
            g = g.set_index("hm"); o = g.loc["09:30", "Open"]
            if mode in ("5m", "a5m"):
                need = ["09:30","09:35","09:40"]; entry_bar = "09:40"; path = [h for h in g.index if "09:45" <= h <= "11:25"]
            else:
                need = ["09:30"]; entry_bar = "09:30"; path = [h for h in g.index if "10:30" <= h <= "11:30"]
            if not all(h in g.index for h in need) or len(path) < (21 if mode in ("5m", "a5m") else 2): continue
            entry = g.loc[entry_bar, "Close"]
            intr = [g.loc[h, "Close"]/o - 1 for h in need]      # cumulative path from open
            pth = g.loc[path, ["High","Low","Close"]].values / entry - 1
            rec = dict(ticker=t, date=day, entry=entry, out=g.loc[path[-1], "Close"]/entry - 1, path=pth,
                       **{f"i{j}": v for j, v in enumerate(intr)}, **dd.loc[day].to_dict())
            rows.append(rec)
    df = pd.DataFrame(rows).dropna(subset=["sig","r%d" % P["K_DAILY"]])
    s = df["sig"]
    feat = [f"r{i}" for i in range(1, P["K_DAILY"]+1)] + ["gap"] + [c for c in df.columns if c.startswith("i") and c[1:].isdigit()]
    X = df[feat].div(s, axis=0).values                     # vol-scaled -> comparable across tickers
    df["y"] = df["out"] / s                                 # vol-scaled outcome
    return df.sort_values(["date","ticker"]).reset_index(drop=True), X

def neighbours(X, df, i, metric, dedupe):
    pool = np.where(df["date"].values < df.at[i, "date"])[0]   # strictly earlier dates only
    q = X[i]
    if metric == "corr":
        A = X[pool]; Ac = A - A.mean(1, keepdims=True); qc = q - q.mean()
        sim = (Ac @ qc) / (np.linalg.norm(Ac, axis=1)*np.linalg.norm(qc) + 1e-12)
    else:
        sim = -np.linalg.norm(X[pool] - q, axis=1)
    order = pool[np.argsort(-sim)]
    if not dedupe: return order[:P["N_NEIGH"]]
    out, seen = [], set()                                  # max one neighbour per historical date
    for j in order:
        d = df.at[j, "date"]
        if d in seen: continue
        seen.add(d); out.append(j)
        if len(out) == P["N_NEIGH"]: break
    return np.array(out)

def option_trade(row, call):
    S = row["entry"]; sig = max(row["sig"]*math.sqrt(252)*P["IV_MULT"], P["IV_FLOOR"])
    nb = len(row["path"]); T0 = (P["DTE"] + 0.0)/252
    prem = bs(S, S, T0, sig, call)
    for hi, lo, cl in row["path"]:   # bar highs/lows; if a bar hits both, assume the stop hit first
        best, worst = (hi, lo) if call else (lo, hi)
        if bs(S*(1+worst), S, T0, sig, call)/prem - 1 <= P["STOP"]: return P["STOP"] - P["COST"]
        if bs(S*(1+best), S, T0, sig, call)/prem - 1 >= P["TP"]: return P["TP"] - P["COST"]
    Texit = T0 - (2/6.5)/252
    return bs(S*(1+row["out"]), S, Texit, sig, call)/prem - 1 - P["COST"]

def run(mode, metric="corr", dedupe=True, tickers=None, verbose=True):
    df, X = load(mode)
    dates = sorted(df["date"].unique())
    start = dates[P["MIN_HIST_DAYS"]]
    q_idx = df.index[(df["date"] >= start) & (df["ticker"].isin(tickers) if tickers else True)]
    recs = []
    for i in q_idx:
        nn = neighbours(X, df, i, metric, dedupe)
        ny = df.loc[nn, "y"].values
        ups = int((ny > 0).sum())
        recs.append(dict(ticker=df.at[i,"ticker"], date=df.at[i,"date"], ups=ups, pred=ny.mean(),
                         out=df.at[i,"out"], mom=np.sign(df.at[i, [c for c in df.columns if c.startswith("i") and c[1:].isdigit()][-1]]),
                         row=i))
    R = pd.DataFrame(recs)
    R["dir"] = np.where(R.ups >= P["AGREE"], 1, np.where(R.ups <= P["N_NEIGH"]-P["AGREE"], -1, 0))
    T = R[R.dir != 0].copy()
    T["hit"] = np.sign(T.out) == T.dir
    T["opt"] = [option_trade(df.loc[r.row], r.dir == 1) for r in T.itertuples()]
    return df, R, T

def summary(R, T, label):
    n = len(T); h = int(T.hit.sum()) if n else 0
    base_up = (R.out > 0).mean()
    p = binomtest(h, n, 0.5).pvalue if n else float("nan")
    ic = spearmanr(R.pred, R.out).correlation
    mom_hit = (np.sign(R.out) == R.mom).mean()
    return dict(set=label, queries=len(R), trades=n, hit=round(h/n,3) if n else None, p_vs_50=round(p,3),
                base_up_rate=round(base_up,3), momentum_hit=round(mom_hit,3), rank_IC=round(ic,3),
                opt_mean=round(T.opt.mean(),3) if n else None, opt_win=round((T.opt>0).mean(),3) if n else None,
                calls=int((T.dir==1).sum()), puts=int((T.dir==-1).sum()))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--mode", default="1h")
    a = ap.parse_args()
    P["MIN_HIST_DAYS"] = 20 if a.mode == "5m" else 120   # a5m (Alpaca, ~2y) uses the same 120-day warm-up as 1h
    out = []
    for metric in ["corr", "euclid"]:
        for dedupe in [True, False]:
            df, R, T = run(a.mode, metric, dedupe)
            tag = f"{a.mode}/{metric}/{'1perDate' if dedupe else 'anyDate'}"
            out.append(summary(R, T, tag + " ALL"))
            out.append(summary(R[R.ticker=="NVDA"], T[T.ticker=="NVDA"], tag + " NVDA"))
            T.drop(columns=["row"]).to_csv(f"{HERE}/results/trades_{a.mode}_{metric}_{int(dedupe)}.csv", index=False)
    S = pd.DataFrame(out); pd.set_option("display.width", 250); print(S.to_string(index=False))
    S.to_csv(f"{HERE}/results/summary_{a.mode}.csv", index=False)

"""
First-15-minute momentum test on Alpaca 5-min bars (run fetch_alpaca.py first).

Rule: at 09:45 ET buy an ATM call if 09:30 open -> 09:45 price is up, a put if down
(or the opposite with --fade). Exit at +50% take-profit or -30% stop, checked bar by
bar through a Black-Scholes model with time decay; otherwise close at 11:30 ET.

Stop fill: if a bar OPENS beyond the stop (gap), fill at that bar's open value;
if the stop is touched inside a bar, fill at -30%. If a bar touches both stop and
target, the stop is assumed first. Same option assumptions as backtest.py
(2 trading days to expiry, IV = 1.15x trailing 20d realized vol, min 25%, 2.5% cost).

Filters reported:
  size : |first-15-min move| / daily vol in the top third, threshold taken
         walk-forward from all earlier dates (no lookahead)
  vwap : 09:45 price on the trade's side of the 09:30-09:45 VWAP

Candle-count mode (python momentum.py --candles; needs fetch_alpaca.py --tf 1Min):
  count the 15 one-minute candles 09:30-09:44; if at least N closed up (close > open)
  buy a call at 09:45, if at least N closed down buy a put, else no trade.
  N = 9, 11 (i.e. more than 10) and 12. Days missing any of the 15 candles are skipped.

Usage:  python momentum.py [--candles] [--liquid]
"""
import sys
import glob, os, math
import numpy as np, pandas as pd
from scipy.stats import norm, binomtest, ttest_1samp

HERE = os.path.dirname(os.path.abspath(__file__))
LIQ = "--liquid" in sys.argv                     # high option-volume universe (fetch_alpaca.py --universe liquid)
DATA = os.path.join(HERE, "data_liquid" if LIQ else "data")
SFX = "_liquid" if LIQ else ""
if "--data" in sys.argv:                          # e.g. --data data_tsla_oos (results get suffix _tsla_oos)
    _d = sys.argv[sys.argv.index("--data") + 1]; DATA = os.path.join(HERE, _d); SFX = "_" + _d.replace("data_", "")
TP, STOP, COST, DTE, IV_MULT, IV_FLOOR = 0.50, -0.30, 0.025, 2, 1.15, 0.25
BAR_YR = (5 / 60 / 6.5) / 252          # one 5-min bar in years

def bs(S, K, T, sig, call):
    if T <= 0: return max(S-K, 0) if call else max(K-S, 0)
    d1 = (math.log(S/K) + 0.5*sig*sig*T)/(sig*math.sqrt(T)); d2 = d1 - sig*math.sqrt(T)
    return S*norm.cdf(d1)-K*norm.cdf(d2) if call else K*norm.cdf(-d2)-S*norm.cdf(-d1)

def load():
    rows = []
    for f in sorted(glob.glob(f"{DATA}/*_a5m.csv")):
        t = os.path.basename(f).split("_")[0]
        d = pd.read_csv(f"{DATA}/{t}_1d.csv", index_col=0, parse_dates=True); d.index = pd.to_datetime(d.index).date
        sig = d["Close"].pct_change().rolling(20).std().shift(1)
        ib = pd.read_csv(f, index_col=0)
        ib.index = pd.to_datetime(ib.index, utc=True).tz_convert("America/New_York")
        ib["date"], ib["hm"] = ib.index.date, ib.index.strftime("%H:%M")
        for day, g in ib.groupby("date"):
            if day not in sig.index or pd.isna(sig[day]): continue
            g = g.set_index("hm")
            first = [h for h in ("09:30", "09:35", "09:40") if h in g.index]
            path = [h for h in g.index if "09:45" <= h <= "11:25"]
            if len(first) < 3 or len(path) < 21: continue
            o, entry = g.loc["09:30", "Open"], g.loc["09:40", "Close"]
            fb = g.loc[first]; tp_ = (fb.High + fb.Low + fb.Close) / 3
            vwap = (tp_ * fb.Volume).sum() / max(fb.Volume.sum(), 1)
            rows.append(dict(ticker=t, date=day, entry=entry, sig=sig[day], m15=entry/o - 1, vwap=vwap,
                             out=g.loc[path[-1], "Close"]/entry - 1,
                             path=g.loc[path, ["Open", "High", "Low", "Close"]].values / entry - 1))
    return pd.DataFrame(rows).sort_values(["date", "ticker"]).reset_index(drop=True)

def trade(r, call):
    S = r.entry; iv = max(r.sig*math.sqrt(252)*IV_MULT, IV_FLOOR); T0 = DTE/252
    prem = bs(S, S, T0, iv, call)
    val = lambda x, k: bs(S*(1+x), S, T0 - k*BAR_YR, iv, call)/prem - 1
    for k, (op, hi, lo, cl) in enumerate(r.path):
        best, worst = (hi, lo) if call else (lo, hi)
        v_open = val(op, k)
        if v_open <= STOP: return v_open - COST, "SL"          # gapped through the stop
        if v_open >= TP:   return v_open - COST, "TP"
        if val(worst, k+1) <= STOP: return STOP - COST, "SL"
        if val(best, k+1) >= TP:    return TP - COST, "TP"
    return val(r.path[-1][3], len(r.path)) - COST, "TIME"

def stats(T, label):
    n = len(T)
    if n == 0: return dict(set=label, trades=0)
    h = int(T.hit.sum())
    return dict(set=label, trades=n, hit=round(h/n, 3), p_hit=round(binomtest(h, n, 0.5).pvalue, 3),
                opt_win=round((T.pnl > 0).mean(), 3), avg_pnl=round(T.pnl.mean(), 4),
                p_pnl=round(ttest_1samp(T.pnl, 0).pvalue, 3),
                tp=round((T.exit == "TP").mean(), 3), sl=round((T.exit == "SL").mean(), 3),
                time=round((T.exit == "TIME").mean(), 3))

def per_ticker(T, keys, name):
    """Per-ticker stats for each variant; p-values are NOT corrected for the number of tickers x variants tried."""
    out = []
    for k, g in T.groupby(keys + ["ticker"]):
        st = stats(g, "/".join(map(str, k))); out.append(st)
    P_ = pd.DataFrame(out); P_.to_csv(f"{HERE}/results/{name}{SFX}_per_ticker.csv", index=False); return P_

def candles():
    rows = []
    for f in sorted(glob.glob(f"{DATA}/*_a1m.csv")):
        t = os.path.basename(f).split("_")[0]
        m = pd.read_csv(f, index_col=0)
        m.index = pd.to_datetime(m.index, utc=True).tz_convert("America/New_York")
        m["date"] = m.index.date
        m["u"], m["d"] = (m.Close > m.Open).astype(int), (m.Close < m.Open).astype(int)
        g = m.groupby("date").agg(n=("u", "size"), up=("u", "sum"), dn=("d", "sum")).reset_index()
        g["ticker"] = t; rows.append(g)
    return pd.concat(rows)

def run_candles():
    df = load().merge(candles(), on=["ticker", "date"], how="inner")
    df = df[df.n == 15].reset_index(drop=True)
    out, allT = [], []
    for N in [9, 11, 12]:
        sig_ = np.where(df.up >= N, 1, np.where(df.dn >= N, -1, 0))
        for mode in ["follow", "fade"]:
            T = df.assign(dir=sig_ * (1 if mode == "follow" else -1))[sig_ != 0].copy()
            T["hit"] = np.sign(T.out) == T.dir
            res = [trade(r, r.dir == 1) for r in T.itertuples()]
            T["pnl"], T["exit"] = [x[0] for x in res], [x[1] for x in res]
            T["mode"], T["N"] = mode, N
            for who in ["ALL", "NVDA"]:
                base = df if who == "ALL" else df[df.ticker == "NVDA"]
                st = stats(T if who == "ALL" else T[T.ticker == "NVDA"], f"candles>={N}/{mode} {who}")
                st["eligible_days"] = len(base); st["fire_rate"] = round(st["trades"] / len(base), 3) if len(base) else None
                out.append(st)
            allT.append(T)
    S = pd.DataFrame(out); pd.set_option("display.width", 250); print(S.to_string(index=False))
    print("tested", df.date.min(), "->", df.date.max(), df.date.nunique(), "days;", "up/down candle split",
          round(df.up.sum()/(df.up.sum()+df.dn.sum()), 3))
    S.to_csv(f"{HERE}/results/summary_candles{SFX}.csv", index=False)
    pd.concat(allT).drop(columns=["path"]).to_csv(f"{HERE}/results/trades_candles{SFX}.csv", index=False)
    per_ticker(pd.concat(allT), ["N", "mode"], "candles")

if __name__ == "__main__" and "--candles" in sys.argv:
    run_candles()
elif __name__ == "__main__":
    df = load()
    df = df[df.m15 != 0].reset_index(drop=True)
    df["z"] = (df.m15 / df.sig).abs()
    # walk-forward top-third threshold: 67th pct of |z| over all strictly earlier dates
    dates = sorted(df.date.unique()); thr = {}
    for d in dates:
        past = df.z[df.date < d]
        thr[d] = past.quantile(2/3) if len(past) >= 500 else np.nan
    df["big"] = df.z > df.date.map(thr)
    df = df[df.date.map(thr).notna()].reset_index(drop=True)   # same sample for every variant
    out, allT = [], []
    for mode in ["follow", "fade"]:
        d = np.sign(df.m15) * (1 if mode == "follow" else -1)
        T = df.assign(dir=d)
        T["hit"] = np.sign(T.out) == T.dir
        res = [trade(r, r.dir == 1) for r in T.itertuples()]
        T["pnl"], T["exit"] = [x[0] for x in res], [x[1] for x in res]
        T["vwap_ok"] = np.sign(T.entry - T.vwap) == np.sign(T.m15)   # price on the momentum side of VWAP
        T["mode"] = mode
        for filt, m in [("all", T.index == T.index), ("size", T.big), ("vwap", T.vwap_ok), ("size+vwap", T.big & T.vwap_ok)]:
            for who in ["ALL", "NVDA"]:
                s = T[m & ((T.ticker == "NVDA") if who == "NVDA" else True)]
                out.append(stats(s, f"{mode}/{filt} {who}"))
        allT.append(T)
    S = pd.DataFrame(out); pd.set_option("display.width", 250); print(S.to_string(index=False))
    print("tested", df.date.min(), "->", df.date.max(), df.date.nunique(), "days")
    S.to_csv(f"{HERE}/results/summary_momentum{SFX}.csv", index=False)
    pd.concat(allT).drop(columns=["path"]).to_csv(f"{HERE}/results/trades_momentum{SFX}.csv", index=False)
    A = pd.concat(allT); A["filt"] = "all"
    B = A[A.big].assign(filt="size"); C = A[A.vwap_ok].assign(filt="vwap"); D = A[A.big & A.vwap_ok].assign(filt="size+vwap")
    per_ticker(pd.concat([A, B, C, D]), ["mode", "filt"], "momentum")

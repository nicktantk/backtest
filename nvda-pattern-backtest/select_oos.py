"""
Clean selection test: pick the best ticker + rule using 2016-2023 only, freeze, test on 2024-2026.

Universe: 22 high option-volume names + 18 semis (38 unique), Alpaca SIP bars in data_full/
(fetch_alpaca.py --tickers ... --start 2015-12-01 --out data_full --tf 1Day|5Min|1Min).
Rules (14): first-15-min follow/fade x {no filter, size, VWAP, size+VWAP}, and 1-min candle
count 9+/11+/12+ of 15 follow/fade. Exit: original bracket +50% / -30% / 11:30 for all.
Selection: in-sample avg option P&L per trade, minimum 30 in-sample trades.

Usage:  python select_oos.py
"""
import os, sys, numpy as np, pandas as pd
from scipy.stats import ttest_1samp, binomtest
import momentum as mo, tsla_bracket as tb

HERE = os.path.dirname(os.path.abspath(__file__))
mo.DATA = os.path.join(HERE, "data_full")
CUT = pd.Timestamp("2024-01-01").date()
MIN_TRADES = 30

def pnl(r, call):
    op = tb.option_paths(r, call)
    return tb.simulate(op, 0.50, -0.30, len(r.path) - 1, None)[0]

if __name__ == "__main__":
    cache = f"{HERE}/data_full/_days.pkl"
    if os.path.exists(cache) and "--fresh" not in sys.argv:
        df = pd.read_pickle(cache)
    else:
        df = mo.load().merge(mo.candles(), on=["ticker", "date"], how="left")
        df["pnl_call"] = [pnl(r, True) for r in df.itertuples()]
        df["pnl_put"] = [pnl(r, False) for r in df.itertuples()]
        df.drop(columns=["path"]).to_pickle(cache); df = df.drop(columns=["path"])
    df = df[df.m15 != 0].reset_index(drop=True)
    df["z"] = (df.m15 / df.sig).abs()
    # walk-forward top-third size threshold, pooled over all tickers, earlier dates only
    dates = np.array(sorted(df.date.unique())); zs = df.groupby("date").z.apply(np.array)
    thr, hist = {}, np.array([])
    for d in dates:
        thr[d] = np.quantile(hist, 2/3) if len(hist) >= 500 else np.nan
        hist = np.concatenate([hist, zs[d]])
    df["big"] = df.z > df.date.map(thr)
    df["vwap_ok"] = np.sign(df.entry - df.vwap) == np.sign(df.m15)
    ok15 = df.n == 15
    rules = {}
    for mode, s in [("follow", 1), ("fade", -1)]:
        d15 = np.sign(df.m15) * s
        for filt, m in [("all", df.date.map(thr).notna()), ("size", df.big), ("vwap", df.vwap_ok & df.date.map(thr).notna()), ("size+vwap", df.big & df.vwap_ok)]:
            rules[f"15min {mode} {filt}"] = (m, d15)
        for N in [9, 11, 12]:
            dc = np.where(df.up >= N, 1, np.where(df.dn >= N, -1, 0)) * s
            rules[f"candles {N}+ {mode}"] = (ok15 & (dc != 0), pd.Series(dc, index=df.index))
    trades = []
    for name, (m, d) in rules.items():
        t = df.loc[m, ["ticker", "date", "out", "pnl_call", "pnl_put"]].copy(); t["dir"] = d[m].values; t["rule"] = name
        t = t[t.dir != 0]; t["pnl"] = np.where(t.dir > 0, t.pnl_call, t.pnl_put); t["hit"] = np.sign(t.out) == t.dir
        trades.append(t[["ticker", "date", "rule", "dir", "hit", "pnl"]])
    T = pd.concat(trades); T["oos"] = T.date >= CUT
    T.to_csv(f"{HERE}/results/select_trades.csv", index=False)

    def agg(g):
        return pd.Series(dict(n=len(g), hit=g.hit.mean(), avg=g.pnl.mean(),
                              t=g.pnl.mean() / (g.pnl.std(ddof=1) / np.sqrt(len(g))) if len(g) > 2 else np.nan))
    I = T[~T.oos].groupby(["ticker", "rule"]).apply(agg).add_prefix("is_")
    O = T[T.oos].groupby(["ticker", "rule"]).apply(agg).add_prefix("oos_")
    R = I.join(O, how="left").reset_index()
    R = R[R.is_n >= MIN_TRADES].sort_values("is_avg", ascending=False).reset_index(drop=True)
    R["is_rank"] = R.index + 1
    R.round(4).to_csv(f"{HERE}/results/select_ranking.csv", index=False)
    pd.set_option("display.width", 250)
    print("combos with >=30 in-sample trades:", len(R), "| in-sample start", T.date.min(), "| oos", T[T.oos].date.min(), "->", T.date.max())
    print(R.head(15).round(3).to_string(index=False))
    print("\nTSLA rows:"); print(R[R.ticker == "TSLA"].round(3).to_string(index=False))
    # how did the in-sample top decile do OOS vs the rest?
    R["bucket"] = pd.qcut(R.is_rank, 10, labels=False)
    print("\nOOS avg P&L by in-sample decile (0 = best):"); print(R.groupby("bucket").apply(lambda g: pd.Series(dict(is_avg=g.is_avg.mean(), oos_avg=g.oos_avg.mean()))).round(4).to_string())
    print("rank corr IS vs OOS avg:", round(R[["is_avg", "oos_avg"]].corr(method="spearman").iloc[0, 1], 3))
    # by t-stat as an alternative selection
    Rt = R.sort_values("is_t", ascending=False).head(5)
    print("\nTop 5 by in-sample t-stat:"); print(Rt.round(3).to_string(index=False))

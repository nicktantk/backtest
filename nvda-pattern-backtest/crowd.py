"""
Does the TSLA candle rule carry over to other retail / short-dated-options "crowd" names (MSTR, PLTR)?

Frozen rule, no retuning: at 09:45 ET, if more than 10 (11+) of the 15 one-minute candles 09:30-09:44
closed up -> buy an ATM call; 11+ closed down -> buy an ATM put. Exit +50% / -30% (gap-through fills at
the bar open) / else 11:30 ET. Option model exactly as momentum.py (Black-Scholes, 2 trading days to
expiry, IV = 1.15x trailing 20-day realized vol, min 25%, 2.5% round-trip cost). 9+ and 12+ for reference.
TSLA is re-run through the same code and data pull so the comparison is like for like.

Data:  python fetch_alpaca.py --tickers MSTR,PLTR,TSLA --start 2015-12-01 --out data_crowd --tf 1Day|5Min|1Min
Usage: python crowd.py      -> results/crowd_*.csv, charts/crowd_vs_tsla.png
"""
import os, numpy as np, pandas as pd, matplotlib
from scipy.stats import binomtest, ttest_1samp
matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
import momentum as mo

HERE = os.path.dirname(os.path.abspath(__file__))
mo.DATA = os.path.join(HERE, "data_crowd")
TICKERS = ["TSLA", "MSTR", "PLTR"]

def stats(g):
    n = len(g); h = int(g.hit.sum())
    return pd.Series(dict(trades=n, hit=h / n if n else np.nan,
                          p_hit=binomtest(h, n, 0.5).pvalue if n else np.nan,
                          avg_pnl=g.pnl.mean() if n else np.nan,
                          p_pnl=ttest_1samp(g.pnl, 0).pvalue if n > 2 else np.nan,
                          usd_1000=1000 * g.pnl.sum()))

if __name__ == "__main__":
    df = mo.load().merge(mo.candles(), on=["ticker", "date"], how="inner")
    df = df[df.n == 15].reset_index(drop=True)              # days missing any of the 15 candles are skipped
    days = df.groupby("ticker").date.agg(["size", "min", "max"]); print(days)
    T = []
    for N in [9, 11, 12]:
        d = np.where(df.up >= N, 1, np.where(df.dn >= N, -1, 0))
        t = df.assign(dir=d)[d != 0].copy()
        t["hit"] = np.sign(t.out) == t.dir
        res = [mo.trade(r, r.dir == 1) for r in t.itertuples()]
        t["pnl"], t["exit"], t["N"] = [x[0] for x in res], [x[1] for x in res], N
        T.append(t.drop(columns=["path"]))
    T = pd.concat(T); T["year"] = pd.to_datetime(T.date).dt.year
    T.to_csv(f"{HERE}/results/crowd_trades.csv", index=False)
    S = T.groupby(["N", "ticker"]).apply(stats).reset_index()
    S.round(4).to_csv(f"{HERE}/results/crowd_summary.csv", index=False)
    Y = T.groupby(["N", "ticker", "year"]).apply(stats).reset_index()
    Y.round(4).to_csv(f"{HERE}/results/crowd_by_year.csv", index=False)
    pd.set_option("display.width", 250); print(S.round(3).to_string(index=False))
    print(Y[Y.N == 11].round(3).to_string(index=False))

    # chart: cumulative $ P&L at $1,000 premium per trade, 11+ rule
    BG, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e1e0d9"
    COL = dict(TSLA="#2a78d6", MSTR="#d97a1c", PLTR="#7a4fc2")
    plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2})
    fig, ax = plt.subplots(figsize=(11, 5.4), facecolor=BG); ax.set_facecolor(BG)
    ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
    for s in ("top", "right"): ax.spines[s].set_visible(False)
    E = T[T.N == 11].sort_values("date")
    for tk in TICKERS:
        g = E[E.ticker == tk]; x = pd.to_datetime(g.date); c = (1000 * g.pnl).cumsum()
        r = S[(S.N == 11) & (S.ticker == tk)].iloc[0]
        ax.plot(x, c, color=COL[tk], lw=2, drawstyle="steps-post",
                label=f"{tk}: {int(r.trades)} trades, {r.hit:.0%} hit, {r.avg_pnl:+.1%}/trade, {'-' if r.usd_1000 < 0 else '+'}${abs(r.usd_1000):,.0f}")
        ax.text(x.iloc[-1] + pd.Timedelta(days=20), c.iloc[-1], tk, color=COL[tk], va="center", fontsize=10, fontweight="bold")
    ax.axhline(0, color=INK2, lw=0.8)
    ax.set_ylabel("Cumulative P&L ($)"); ax.legend(loc="upper left", frameon=False)
    ax.set_title("Same frozen rule on TSLA, MSTR and PLTR | 11+ of first 15 one-min candles, follow | +50% / -30% / 11:30 | $1,000 per trade",
                 loc="left", color=INK, fontsize=11, pad=10)
    ax.xaxis.set_major_locator(mdates.YearLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.text(0.01, 0.005, "Option P&L modelled with Black-Scholes (2-day ATM, IV = 1.15x 20-day realized vol, min 25%), 2.5% round-trip cost. Alpaca SIP bars. "
             "MSTR before 2021 mostly skipped (too thinly traded to print all 15 one-min candles).", color=INK2, fontsize=7.5)
    fig.savefig(f"{HERE}/charts/crowd_vs_tsla.png", dpi=200, bbox_inches="tight", facecolor=BG)

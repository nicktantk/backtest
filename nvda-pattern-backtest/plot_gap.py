"""Gap + volume rule (frozen on 2016-23) and its combination with the TSLA candle rule. $1,000 premium per trade.
Combined = at most one trade a day: the gap pick, or TSLA when TSLA fires (TSLA wins ties).
Run gap_scan.py run and plot_tsla_pnl.py first. Writes charts/gap_combined.png and results/gap_combined_summary.csv."""
import os, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
HERE = os.path.dirname(os.path.abspath(__file__))
G = pd.read_csv(f"{HERE}/results/gap_trades.csv", parse_dates=["date"])[["date", "ticker", "pnl"]].assign(rule="gap")
S = pd.read_csv(f"{HERE}/results/tsla_trades_baseline.csv", parse_dates=["date"]).rename(columns={"ret": "pnl"})[["date", "pnl"]].assign(ticker="TSLA", rule="tsla")
S = S[S.date >= G.date.min()]
C = pd.concat([S, G]).sort_values(["date", "rule"], ascending=[True, False]).groupby("date").head(1)   # 'tsla' sorts after 'gap' -> desc puts tsla first
cal = pd.read_pickle(f"{HERE}/data_gap/daily.pkl").query("ticker == 'AAPL'").date
cal = pd.to_datetime(pd.Series(sorted(cal))); cal = cal[cal >= G.date.min()]
rows = []
for per, lo, hi in [("2016-23", "2016-01-01", "2023-12-31"), ("2024-26", "2024-01-01", "2026-12-31")]:
    days = ((cal >= lo) & (cal <= hi)).sum(); months = days / 21
    for name, X in [("Gap + volume (top 1/day)", G), ("TSLA candles 11+", S), ("Combined, max 1 trade/day", C)]:
        x = X[(X.date >= lo) & (X.date <= hi)]
        rows.append(dict(period=per, rule=name, trades=len(x), per_month=round(len(x) / months, 1), pct_days_traded=round(x.date.nunique() / days, 3),
                         win=round((x.pnl > 0).mean(), 3), avg=round(x.pnl.mean(), 4), dollars=round(1000 * x.pnl.sum())))
    both = set(G[(G.date >= lo) & (G.date <= hi)].date) & set(S[(S.date >= lo) & (S.date <= hi)].date)
    rows.append(dict(period=per, rule="days both fire", trades=len(both)))
R = pd.DataFrame(rows); print(R.to_string(index=False)); R.to_csv(f"{HERE}/results/gap_combined_summary.csv", index=False)

BG, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e1e0d9"
COL = {"Gap + volume (top 1/day)": "#2a78d6", "TSLA candles 11+": "#eb6834", "Combined, max 1 trade/day": "#1baf7a"}
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2})
fig, a = plt.subplots(figsize=(11, 5.6), facecolor=BG); a.set_facecolor(BG)
a.grid(axis="y", color=GRID, lw=0.8); a.set_axisbelow(True)
for s in ("top", "right"): a.spines[s].set_visible(False)
a.axvspan(pd.Timestamp("2024-01-01"), pd.Timestamp("2026-12-15"), color="#f0efec", zorder=0)
a.axvline(pd.Timestamp("2024-01-01"), color=INK2, lw=1, ls="--")
ends = []
for name, X in [("Gap + volume (top 1/day)", G), ("TSLA candles 11+", S), ("Combined, max 1 trade/day", C)]:
    y = (1000 * X.pnl).cumsum()
    a.plot(X.date, y, color=COL[name], lw=2, drawstyle="steps-post", label=name); ends.append((y.iloc[-1], name))
a.axhline(0, color=INK2, lw=0.8)
ends.sort(); last = -1e9
for v, n in ends:
    v2 = max(v, last + 2500); last = v2
    a.text(pd.Timestamp("2026-12-20"), v2, f"{1000 * 0 + v:+,.0f}", color=INK, fontsize=9, va="center")
a.text(pd.Timestamp("2024-01-20"), a.get_ylim()[1] * 0.93, "Out of sample\n(thresholds frozen)", color=INK2, fontsize=9, va="top")
a.set_xlim(pd.Timestamp("2016-01-01"), pd.Timestamp("2027-06-01"))
a.set_ylabel("Cumulative P&L ($)")
a.set_title("Gap >= 7% + heavy opening volume, top pick per day, vs TSLA candle rule ($1,000 premium per trade)", loc="left", color=INK, fontsize=11.5, pad=10)
a.legend(loc="upper left", frameon=False, fontsize=9)
a.xaxis.set_major_locator(mdates.YearLocator()); a.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
fig.text(0.01, -0.02, "Bracket +50% / -30% / exit 11:30. Option P&L modelled with Black-Scholes (2-day ATM, IV = 1.15x 20-day realized vol, min 25%), 2.5% cost. Gap-day options are likely pricier than this model.", color=INK2, fontsize=8)
fig.savefig(f"{HERE}/charts/gap_combined.png", dpi=200, bbox_inches="tight", facecolor=BG)

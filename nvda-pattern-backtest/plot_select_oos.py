"""Out-of-sample (2024-01 to 2026-11) cumulative P&L of the top 5 ticker+rule picks chosen on 2016-2023.
$1,000 of premium per trade, original bracket. Run select_oos.py first. Writes charts/select_oos.png."""
import os, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
HERE = os.path.dirname(os.path.abspath(__file__))
R = pd.read_csv(f"{HERE}/results/select_ranking.csv").head(5)
T = pd.read_csv(f"{HERE}/results/select_trades.csv", parse_dates=["date"]); T = T[T.oos]
BG, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e1e0d9"
COL = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2})
fig, a = plt.subplots(figsize=(11, 5.6), facecolor=BG); a.set_facecolor(BG)
a.grid(axis="y", color=GRID, lw=0.8); a.set_axisbelow(True)
for s in ("top", "right"): a.spines[s].set_visible(False)
ends = []
for i, r in R.iterrows():
    t = T[(T.ticker == r.ticker) & (T.rule == r.rule)].sort_values("date")
    c = (1000 * t.pnl).cumsum()
    x = pd.concat([pd.Series([pd.Timestamp("2024-01-02")]), t.date]); y = pd.concat([pd.Series([0.0]), c])
    lab = f"#{i+1} {r.ticker} {r.rule} (in-sample {r.is_avg:+.1%}/trade)"
    a.plot(x, y, color=COL[i], lw=2, drawstyle="steps-post", label=lab)
    ends.append((y.iloc[-1], f"{r.ticker} {y.iloc[-1]:+,.0f}", COL[i]))
a.axhline(0, color=INK2, lw=0.8)
# direct labels at the right edge, nudged apart
ends.sort(); last = -1e9
for v, txt, c in ends:
    v2 = max(v, last + 480); last = v2
    a.text(pd.Timestamp("2026-11-25"), v2, txt, color=INK, fontsize=9, va="center")
a.set_xlim(pd.Timestamp("2024-01-01"), pd.Timestamp("2027-02-15"))
a.set_ylabel("Cumulative P&L, out of sample ($)")
a.set_title("Top 5 ticker + rule picks from 2016-2023, frozen and traded Jan 2024 - Nov 2026 ($1,000 premium per trade)", loc="left", color=INK, fontsize=11.5, pad=10)
a.legend(loc="upper center", bbox_to_anchor=(0.45, -0.09), ncol=2, frameon=False, fontsize=9)
a.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7])); a.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
fig.text(0.01, -0.12, "Bracket +50% / -30% / exit 11:30. Option P&L modelled with Black-Scholes (2-day ATM, IV = 1.15x 20-day realized vol, min 25%), 2.5% cost.", color=INK2, fontsize=8)
fig.savefig(f"{HERE}/charts/select_oos.png", dpi=200, bbox_inches="tight", facecolor=BG)

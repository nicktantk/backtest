"""Per-trade and cumulative P&L of the TSLA candle rule with the original bracket (+50% / -30% / 11:30).
Fixed $1,000 of premium per trade (no compounding). Writes charts/tsla_pnl.png and results/tsla_trades_baseline.csv."""
import os, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
import tsla_bracket as tb
HERE = os.path.dirname(os.path.abspath(__file__))
D = tb.load(); D = D[D.n1 == 15]; S = D[(D.up >= 11) | (D.dn >= 11)].copy(); S["call"] = S.up >= 11
S["op"] = [tb.option_paths(r, r.call) for r in S.itertuples()]
S["exit_idx"] = [{ex: max(j for j, h in enumerate(hm) if h < ex) if ex != "15:45" else len(hm)-1 for ex in tb.EXITS} for hm in S.hm]
p, ex = tb.score(S, (0.50, -0.30, "11:30", None))
T = pd.DataFrame(dict(date=pd.to_datetime(S.date.values), side=np.where(S.call, "call", "put"), ret=p, exit=ex))
T["usd"] = 1000 * T.ret; T["cum"] = T.usd.cumsum()
T.to_csv(f"{HERE}/results/tsla_trades_baseline.csv", index=False)

BG, INK, INK2, GRID, POS, NEG = "#fcfcfb", "#0b0b0b", "#52514e", "#e1e0d9", "#2a78d6", "#d03b3b"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2})
fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 6.6), sharex=True, gridspec_kw=dict(height_ratios=[1, 1.25], hspace=0.12), facecolor=BG)
disc = pd.Timestamp("2024-10-21")
for a in (a1, a2):
    a.set_facecolor(BG); a.grid(axis="y", color=GRID, lw=0.8); a.set_axisbelow(True)
    for s in ("top", "right"): a.spines[s].set_visible(False)
    a.axvspan(disc, T.date.max() + pd.Timedelta(days=30), color="#f0efec", zorder=0)
    a.axvline(disc, color=INK2, lw=1, ls="--")
a1.bar(T.date, T.usd, width=12, color=np.where(T.usd >= 0, POS, NEG))
a1.axhline(0, color=INK2, lw=0.8)
a1.set_ylabel("P&L per trade ($)"); a1.set_ylim(-420, 620)
a1.set_title("TSLA: 11+ of first 15 one-min candles, follow | +50% / -30% / exit 11:30 | $1,000 premium per trade",
             loc="left", color=INK, fontsize=11.5, pad=10)
a2.plot(T.date, T.cum, color=POS, lw=2, drawstyle="steps-post")
a2.axhline(0, color=INK2, lw=0.8)
a2.set_ylabel("Cumulative P&L ($)")
a2.set_ylim(-500, T.cum.max()*1.15)
a2.text(T.date.iloc[-1], T.cum.max()*1.08, f"${T.cum.iloc[-1]:,.0f} after {len(T)} trades", ha="right", color=INK, fontsize=10, bbox=dict(fc="#f0efec", ec="none", pad=1))
pre = T[T.date < disc]
a2.annotate(f"${pre.cum.iloc[-1]:,.0f} after {len(pre)} trades\n(untouched by the search)", (pre.date.iloc[-1], pre.cum.iloc[-1]),
            xytext=(-10, 18), textcoords="offset points", ha="right", color=INK2, fontsize=9)
a2.text(disc + pd.Timedelta(days=25), 300, "Period the rule\nwas found in", color=INK2, fontsize=9, va="bottom")
a2.xaxis.set_major_locator(mdates.YearLocator()); a2.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
from matplotlib.patches import Patch
a1.legend(handles=[Patch(color=POS, label="Gain"), Patch(color=NEG, label="Loss")], loc="lower left", frameon=False, ncol=2)
fig.text(0.01, 0.005, "Option P&L modelled with Black-Scholes (2-day ATM, IV = 1.15x 20-day realized vol, min 25%), 2.5% round-trip cost. Alpaca SIP bars.",
         color=INK2, fontsize=8)
fig.savefig(f"{HERE}/charts/tsla_pnl.png", dpi=200, bbox_inches="tight", facecolor=BG)
print(len(T), T.cum.iloc[-1], pre.cum.iloc[-1], T.usd.min(), T.usd.max(), (T.groupby(T.date.dt.year).usd.sum()).round(0).to_dict())

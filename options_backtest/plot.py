import pandas as pd, numpy as np, matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
import analyze as A
from data import TICKERS, ETFS
from full import full
stocks = [t for t in TICKERS if t not in ETFS]
def bh(tk):
    r = pd.DataFrame({t: A.P[t].Close for t in tk}).pct_change().mean(axis=1).dropna(); return r
panels = [
 ('Semiconductor stocks (17 names)', [('Buy and hold, equal weight', bh(stocks), '#8a8984'),
     ('Cash-secured puts, skip earnings', full('cash_secured_put_noearn', stocks), '#2a78d6'),
     ('Covered calls', A.port('covered_call', stocks), '#eb6834')]),
 ('SPY', [('Buy and hold SPY', bh(['SPY']), '#8a8984'),
     ('Collar', A.port('collar', ['SPY']), '#2a78d6'),
     ('Iron condor, 1/3 of max loss', A.port('iron_condor', ['SPY']) / 3, '#1baf7a')]),
]
fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), dpi=150)
for ax, (title, series, ) in zip(axes, [(p[0], p[1]) for p in panels]):
    for lab, r, c in series:
        r = r[r.index >= '2016-04-01']; eq = (1 + r).cumprod()
        ax.plot(eq.index, eq.values, color=c, lw=2, label=lab)
        ax.annotate(f'{eq.iloc[-1]:.1f}x', (eq.index[-1], eq.iloc[-1]), xytext=(4, 0), textcoords='offset points', fontsize=8, color='#3d3d3a', va='center')
    ax.set_yscale('log'); from matplotlib.ticker import FuncFormatter, LogLocator; ax.yaxis.set_major_locator(LogLocator(subs=(1, 2, 5))); ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, p: '')); ax.yaxis.set_major_formatter(FuncFormatter(lambda v, p: f'{v:g}x')); ax.axvline(pd.Timestamp('2022-01-01'), color='#c3c2b7', lw=1, ls='--')
    ax.text(pd.Timestamp('2022-02-01'), ax.get_ylim()[1] * 0.85, 'out-of-sample →', fontsize=8, color='#6b6a64')
    ax.set_title(title, fontsize=11, loc='left', color='#1f1f1e')
    ax.grid(axis='y', color='#ecebe6', lw=0.8); [ax.spines[s].set_visible(False) for s in ['top', 'right']]
    ax.tick_params(colors='#6b6a64', labelsize=8); ax.set_ylabel('Growth of $1 (log)', fontsize=8, color='#6b6a64')
    ax.legend(fontsize=8, frameon=False, loc='upper left')
fig.suptitle('Modelled option strategies vs buy and hold, Apr 2016 – Nov 2026 (Black-Scholes prices, not real quotes)', fontsize=10, x=0.01, ha='left', color='#3d3d3a')
fig.tight_layout(); fig.savefig('shortlist_equity.png')

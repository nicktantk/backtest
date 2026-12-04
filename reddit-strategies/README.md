# r/algotrading strategies, backtested (stocks/ETFs only, no options)

**Bottom line:** the one family that held up under every test is **short-term mean reversion on QQQ**
("buy a sharp dip at the close, sell on the first bounce"). The best version to paper trade is the
**QQQ Turnaround** rule, ideally paired 50/50 with a 200-day trend filter on QQQ.

## Source note
Reddit (old.reddit, the JSON API and archive mirrors) is blocked from this research environment, so posts
could not be read live. The candidates below are the strategy families that recur most in r/algotrading's
top threads and "what actually works" discussions: Connors RSI(2), IBS (internal bar strength),
the QQQ "lower band + IBS" turnaround rule, 200-day SMA trend filters (incl. the leveraged TQQQ-200SMA variant),
and Antonacci dual momentum (GEM). Fixed textbook parameters were used, never optimised.

## Method
- Daily adjusted prices (Yahoo) 1993-2026. Main window 2003-2026; in-sample 2003-2014, out-of-sample 2015-2026;
  extra pre-sample check 1994/2000-2002 (dot-com crash).
- Costs 5 bp per side (commission + slippage), plus cost sweep 0-15 bp. Idle cash earns 13-week T-bill.
- Two fill models: market-on-close (signal computed just before close) and the conservative next-day open.
- Robustness: parameter grids, other ETFs (SPY, IWM, VTI, EFA, TLT, GLD, DBC), year-by-year results, trade-level t-stat.

## Ranked shortlist

| # | Strategy | CAGR 2000-26 | Sharpe | Max DD | OOS 2015-26 CAGR / Sharpe / DD | Verdict |
|---|---|---|---|---|---|---|
| 1 | **Combo: 50% QQQ Turnaround + 50% QQQ Trend200** | 11.2% | 0.71 (0.86 since 2003) | -24.6% | 12.5% / 0.85 / -15.8% | **Paper trade.** Best risk-adjusted, smooth, invested ~50% of time |
| 2 | **QQQ Turnaround** (alone) | 13.6% | 0.74 | -24.6% | 11.0% / 0.69 / -15.2% | **Paper trade.** Up 26 of 27 years, incl. 2000-02, 2008, 2022 |
| 3 | IBS QQQ (IBS<0.2 in, >0.8 out) | 12.4% | 0.59 | -54.9% | 16.2% / 0.91 / -15.7% | Watch only. Strong since 2003 but -55% in 2000-02, needs exact closing fills, cost-sensitive |
| - | Buy & hold QQQ (benchmark) | 8.4% | 0.36 | -83.0% | 17.9% / 0.76 / -35.1% | |
| - | Trend200 QQQ alone | 7.7% | 0.41 | -55.8% | 13.3% / 0.71 / -22.3% | Cuts drawdowns, no extra return |
| x | Connors RSI(2) SPY/QQQ | ~5% | ~0.5 | -15% | ~5.7% / 0.5 | Reject: in market only 11%, too little return |
| x | GEM dual momentum | 9.6% (2003+) | 0.56 | -33.7% | 7.4% / 0.40 / -33.7% | Reject: decayed out of sample |
| x | 3x QQQ + 200SMA (TQQQ meme) | 21.8% (2003+) | 0.62 | -63.6% | 28.0% / 0.71 / -56.5% | Reject: -64% drawdowns; would have wiped out pre-2003 |

## The recommended rule (QQQ Turnaround)
Daily, near the close (around 15:55 ET):
- `band = highest High of last 10 days - 2.5 x average(High - Low, 25 days)`
- `IBS = (Close - Low) / (High - Low)`
- **Buy** QQQ at the close if `Close < band` **and** `IBS < 0.3`.
- **Sell** at the close on the first day `Close > yesterday's High`.
Trend sleeve: hold QQQ while Close > 200-day SMA, else T-bills (checked at the close).

Trade stats (2000-2026): 353 trades, 70.5% winners, +0.96% avg net, median hold 3 days, max 14 days,
trade t-stat 5.8. Next-open fills still give 13.8% CAGR / Sharpe 0.74 since 2000.

## Caveats (read these)
- The turnaround rule was popularised online around 2023, so 2015-2026 is not fully "unseen"; the strongest
  evidence is that it also worked in 2000-02 and on SPY with the same parameters (and the related IBS rule works on VTI/EFA/IWM).
- No stop loss: worst single trade -18% (Sept 2001). Size positions so a -20% trade is survivable.
- Works on equity indices, not on bonds/commodities (TLT, GLD, DBC were flat or negative) - consistent with
  the known short-term reversal effect in index ETFs. If that effect weakens, so will this.
- Long-only; it lags buy-and-hold QQQ in strong bull years (e.g. 2019, 2023). The payoff is the far smaller drawdowns.
- Tax: ~12 short-term round trips/year; best in a tax-advantaged account.

Files: `bt.py` (engine + signals), `run.py`, `robust.py`, `combo.py`, `results_*.csv`, `turnaround_qqq_trades.csv`, `equity.png`.

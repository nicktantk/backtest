# Options strategy backtest: semis universe, SOXX, QQQ, SPY

**Verdict: no strategy here beats simply holding the underlying on risk-adjusted terms by much, and every
long-premium, bearish, neutral-on-single-stock and calendar strategy lost money.** Four plays look like
reasonable *mid-risk* ways to hold exposure, roughly matching buy-and-hold Sharpe with a half to two
thirds of the drawdown: cash-secured puts on the semis that skip earnings, covered calls on semis, a SPY
collar, and a small SPY iron condor. The first three still make most of their money from the stocks going up;
the SPY iron condor depends entirely on the implied-vol premium, which this model only approximates.

**Important: no historical option quotes were used.** Every option price is a Black-Scholes value from an
implied-volatility proxy, so these are modelled results. Treat them as a ranking of ideas to paper-trade on
real quotes, not as expected returns.

## Setup

- **Universe:** the project's 17 semiconductor stocks (ADI AMAT AMD ARM AVGO INTC KLAC LRCX MPWR MRVL MU
  NVDA ON QCOM SMCI TSM TXN) plus SOXX, QQQ and SPY. Daily bars from yfinance, April 2016 to 20 Nov 2026
  (ARM from Sep 2023), because the project's own 1d files only start in Nov 2021.
- **In-sample 2016-2021, out-of-sample 2022 to Nov 2026.** All rules and parameters were fixed up front
  (standard practitioner settings, no grid search), so the out-of-sample period is a check on the idea,
  not on tuned parameters.
- **Entries** every 5 trading days at the close, each a separate position; positions overlap.
- **Option prices:** Black-Scholes on the daily close with a volatility skew (OTM puts priced richer).
  Two IV assumptions:
  - **A, "market premium" (main):** the stock's blended realized vol (half 20-day, half 1-year) times
    the market's implied-over-realized ratio that day (VXN vs QQQ realized; VIX for SPY). For QQQ and SPY this
    is the real VXN and VIX. On average it gives IV about 11% above realized vol.
  - **B, "no premium" (stress test):** options priced at realized vol, so sellers get no volatility premium.
- **Costs:** half the bid-ask spread on every leg at entry and exit (1% of the option price for SPY/QQQ,
  2% for NVDA/AMD/TSM/MU/INTC/AVGO/SMCI/ARM/QCOM, 4% for the rest, with a $0.025 floor scaled to a
  $150 share price) plus $0.65 per contract. Options that expire in the money settle at intrinsic.
- **Earnings skip:** earnings days are approximated from volume spikes (about 4 a year per stock);
  the `_noearn` variants skip any trade whose holding window contains one.
- **Return on capital:** max loss for defined-risk trades, strike for cash-secured puts, cash outlay for
  stock-plus-option trades, 20% of notional for the naked strangle, premium paid for long options.

## All strategies (pooled over all 20 tickers, assumption A)

Return is per trade on capital at risk. "No premium" is the out-of-sample mean under assumption B.

| Strategy | OOS trades | OOS win | IS mean | OOS mean | OOS worst 5% avg | OOS mean, no premium |
|---|---|---|---|---|---|---|
| Long call, 50 delta, 45 DTE, +100%/-50%/21 DTE exits | 4633 | 36% | +5.8% | +0.9% | -72% | +0.8% |
| Long put, same | 4633 | 29% | -20.8% | -13.2% | -71% | -11.3% |
| Long straddle, ATM | 4633 | 31% | -8.6% | -6.5% | -50% | -2.6% |
| Bull call debit spread 50/25 delta | 4633 | 39% | -1.0% | -7.9% | -74% | -10.9% |
| Bear put debit spread 50/25 delta | 4633 | 34% | -26.1% | -17.7% | -73% | -14.2% |
| Cash-secured put, 30 delta, 45 DTE, 50% take-profit, out at 21 DTE | 4633 | 78% | +0.8% | +0.7% | -13% | +0.4% |
| Covered call, 30 delta, 35 DTE, to expiry | 4654 | 64% | +3.0% | +2.5% | -23% | +2.1% |
| Collar: stock + short 30d call + long 20d put, 35 DTE | 4654 | 57% | +2.0% | +1.1% | -16% | +1.0% |
| Bull put spread 30/15 delta, 50% TP, 2x credit stop | 4633 | 71% | +2.5% | -0.1% | -76% | -2.0% |
| Bear call spread 30/15 delta | 4633 | 66% | -6.9% | -5.1% | -71% | -4.9% |
| Iron condor 20/10 delta | 4633 | 60% | -2.7% | -3.9% | -78% | -6.5% |
| Short strangle 20 delta (undefined risk) | 4633 | 71% | +0.7% | -0.1% | -56% | -1.6% |
| Call calendar ATM 30/60 DTE | 4673 | 34% | -18.1% | -20.4% | -112% | -26.5% |
| Bull put spread, only above 200-day average | 3047 | 72% | +2.2% | +0.7% | -72% | -0.9% |
| Cash-secured put, only above 200-day average | 3047 | 79% | +0.7% | +0.7% | -12% | +0.5% |
| Bull put spread, skip earnings | 3613 | 72% | +3.2% | +0.7% | -71% | -1.1% |
| Iron condor, skip earnings | 3613 | 64% | -0.3% | -1.6% | -69% | -3.7% |
| Cash-secured put, skip earnings | 3613 | 79% | +0.9% | +0.9% | -11% | +0.6% |

Per-universe splits (semis stocks only, SOXX, QQQ, SPY) are in `results/summary_iv_*.csv`.

## Shortlist (portfolio level)

CAGR, Sharpe and max drawdown of a portfolio running the strategy on every ticker in the group with equal
capital. Buy-and-hold rows are the comparison.

| Play | IS CAGR | IS Sharpe | IS max DD | OOS CAGR | OOS Sharpe | OOS max DD | OOS Sharpe, no premium |
|---|---|---|---|---|---|---|---|
| **Cash-secured puts on semis stocks, skip earnings** (fully deployed) | 18% | 1.10 | -26% | 12% | 0.71 | -19% | 0.86* |
| **Covered calls on semis stocks** | 36% | 1.42 | -32% | 22% | 0.83 | -33% | 0.73 |
| Buy and hold semis stocks, equal weight | 42% | 1.30 | -36% | 26% | 0.77 | -42% | |
| **SPY collar** | 14% | 1.70 | -11% | 7% | 0.83 | -18% | 0.78 |
| **SPY iron condor 20/10 delta, 1/3 of account in max loss** | 9% | 0.61 | -33% | 7% | 0.49 | -20% | -0.50 |
| SPY short strangle (reference; undefined risk, not mid-risk) | 14% | 0.93 | -30% | 15% | 0.86 | -25% | 0.25 |
| Buy and hold SPY | 16% | 0.90 | -34% | 8% | 0.53 | -25% | |
| Bull put spreads, QQQ+SPY, trend filter (1/3) | 18% | 1.03 | -22% | 5% | 0.33 | -23% | -0.10 |
| Bull put spreads, semis, skip earnings (1/3) | 10% | 0.75 | -21% | 1% | 0.12 | -28% | -0.20 |
| Iron condors, semis, skip earnings (1/3) | -1% | -0.01 | -32% | -6% | -0.52 | -33% | |

\* measured on reserved capital (positions close early, so only ~38% of the reserved cash is in use on
average); the fully deployed row reinvests in every open position.

Calendar years (assumption A): cash-secured puts on semis lost 14% in 2022 vs -29% for the stocks;
covered calls lost 23%; the SPY collar lost 15% vs -20% for SPY; the SPY iron condor lost 16% in 2018 and
8% in 2020 and 1% in 2022. See `results/shortlist_by_year.csv`.

![equity curves](charts/shortlist_equity.png)

## What to trust and what not to

- **Cash-secured puts and covered calls** survive the "no premium" stress test, so they don't depend on the
  IV model. That's because they are mostly long the stock: semis rose about 26% a year out of sample, and these
  strategies collected part of that with less volatility. In a long semis bear market they will lose money.
  The cash-secured put figures leave out interest on the cash collateral (a few percent a year).
- **The SPY iron condor and strangle** make money only because SPY options are priced above realized vol.
  For SPY the model uses the real VIX, so this is the most grounded premium estimate here, but skew and the
  wing prices are modelled, and wings are where the model is weakest. Under "no premium" they lose.
- **Iron condors and strangles on single semis lose** under both assumptions: single-stock jumps are bigger than
  the premium the proxy gives. Real single-stock IV includes an earnings bump the proxy lacks, but skipping
  earnings didn't fix it either.
- **Calendars can't be judged here.** The proxy has a flat term structure, so the model sees only costs and decay.
  Real calendar results depend on term-structure changes this data can't show.
- **Long calls, puts, straddles and debit spreads** lost money out of sample on average, consistent with the
  earlier finding that short-term direction isn't predictable in this universe. The long-call result is just
  NVDA-style drift with large variance.
- Per-trade t-statistics in the CSVs overstate significance because trades overlap (entries every 5 days,
  holding ~2-4 weeks) and the semis move together.
- Daily closes only: no intraday stops, no early assignment, continuous strikes (no strike rounding), no dividends
  on covered-call stock legs, and today's live IVs are well below the proxy for AMD, MU and SOXX (checked
  against IBKR on 23 Nov 2026), so current-regime premiums may be overstated.

## Reproduce

```
pip install yfinance scipy pandas matplotlib
python fetch.py            # raw.pkl
python data.py             # panel.pkl (IV proxies, earnings flags)
python run_all.py iv       # assumption A
python run_all.py iv_b     # assumption B
python analyze.py iv; python shortlist.py iv; python plot.py
```

# Intraday trend rides with single-leg options

**Verdict: no edge.** None of the intraday rules tested makes money with options after realistic costs, in-sample
(2016-2021) or out of sample (2022 to Nov 2026). Every rule has the payoff shape asked for (win rate 32-37%,
average win 1.2-1.8x the average loss), but the stock barely moves in the trade's favour (0-9 basis points by
12:30), and the option spread alone costs more than that. The best rules do about as well as a coin-flip
direction with the same stop. **Real historical option prices (Alpaca, Feb 2024 onward) confirm the model**:
real ATM premiums matched the model (median ratio 0.97-1.00) and real P&L was as bad or worse.

**The paper-tested gap rule (gap 7%, heavy volume, +50%/-30%, 11:30) also loses on real option prices:**
-12.5% per trade on 185 trades in 2024-2026 (28% win, t = -5.2), and -6.6% even with zero spread. Its
backtest figure (+8.9% per trade) came from modelled option prices.

Plan and hypotheses: [PLAN.md](PLAN.md).

## Setup
- Rules: enter after the open, stop on the stock, flat by 12:30 ET (3 hours). Exits compared: hold to 12:30,
  breakeven after +1R, trailing 1R / 2R, +2R target, +3R target with breakeven.
- Data: Alpaca SIP 5-minute bars, 92,468 ticker-days, Jan 2016 to Nov 2026: every day with a 2%+ gap among the
  top 300 stocks by dollar volume (price >= $10), plus every day for SPY QQQ IWM TSLA NVDA AAPL AMD META AMZN MSFT.
  Downloaded by `.github/workflows/intraday-data.yml` (read-only); parquet files on the `intraday-data` branch.
- Options: ATM call/put, 2 trading days to expiry, Black-Scholes with IV = blended 20/60-day realized vol
  (x1.3 on 4%+ gap days); half-spread 1% (SPY/QQQ/IWM), 2% (mega-caps), 3.5% (others) on entry and exit.
- Tuning on 2016-2021 only; 2022-2026 held out. 336 combinations of signal x exit x filter (`results/grid.csv`).

## Main results (hold to 12:30; other exits change expectancy by under 1 point)

| Rule | Period | Trades/day | Win | Avg win | Avg loss | Payoff | Per trade | Stock move |
|---|---|---|---|---|---|---|---|---|
| 15-min opening-range breakout, liquid names | 2016-21 | 10.6 | 37% | +32% | -24% | 1.35 | -3.2% | +4.5 bp |
| | 2022-26 | 12.4 | 37% | +32% | -25% | 1.30 | **-4.0%** | +2.9 bp |
| 30-min opening-range breakout, liquid names | 2022-26 | 11.7 | 37% | +28% | -23% | 1.22 | -3.9% | +4.6 bp |
| First 5-min candle, 25% ATR stop, liquid names | 2022-26 | 10.1 | 32% | +39% | -23% | 1.68 | -3.5% | +0.9 bp |
| 15-min ORB, stocks in play (5-min vol 3x+, gap 2%+, top 20) | 2022-26 | 13.4 | 36% | +39% | -30% | 1.31 | -5.0% | +3.7 bp |
| Gap and go 3%+, top 3 by opening volume (best in-sample) | 2016-21 | 2.1 | 35% | +63% | -35% | 1.80 | +0.2% | +2.0 bp |
| | 2022-26 | 2.4 | 37% | +55% | -34% | 1.61 | **-1.0%** | +7.2 bp |
| Control: coin-flip direction, same stop | 2022-26 | 12.7 | 24% | +37% | -17% | 2.22 | -4.0% | 0.0 bp |

- Rules with a stop of 10% of daily ATR (first candle 10%, 5-min ORB) lose 6-10% per trade, but 5-minute bars
  can't tell whether a stop that tight was hit before the entry, so they are scored conservatively. They would
  need 1-minute bars to judge fairly; their stock move is negative either way.
- A market filter (trade only in SPY's first-15-minute direction) did not help (`spyfilter.py`).

## Real option prices (`validate.py`, `val_analyze.py`, `val_gap7.py`)
Alpaca historical 1-minute option bars for the first expiry at least 2 trading days out, strike nearest the
stock price at entry; entry and exit at the 1-minute bar VWAP plus/minus the half-spread above.

| Trades (Feb 2024 to Nov 2026) | Matched | Model per trade | Real per trade | Real, no spread | Real win | Real vs model premium |
|---|---|---|---|---|---|---|
| Gap and go, top 3 | 895 | -11.8% | **-15.2%** | -9.7% | 27% | 1.00 |
| 15-min ORB, liquid names (sample) | 543 | -6.8% | **-5.2%** | -1.8% | 33% | 0.97 |
| Coin-flip control, liquid names (sample) | 551 | -6.4% | **-5.9%** | -2.6% | 25% | 1.00 |
| Paper-test gap rule (7%, 0.30 volume, +50/-30, 11:30) | 185 | | **-12.5%** | -6.6% | 28% | |

About a quarter of trades had no option prints near entry or exit and were left out (mostly less liquid names).
Bar VWAPs are trade prices, not quotes, so the "no spread" column is the floor of what costs could be.

## What it means
- Short-dated options only pay when the stock moves more than the option already prices in. After the open, the
  first-15/30-minute direction of liquid US stocks carries almost no information about the next 2-3 hours
  (0-9 bp of drift), so trend-riding entries are close to random and pay the spread every time.
- The multi-day version (breakouts and gaps held for weeks with trailing stops, `../trend` work in this thread)
  had the same payoff shape and also failed to beat random entries; only bull-market drift in calls made money.

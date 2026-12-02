# Intraday trend rides with single-leg options: plan

Rules fixed by Nicholas: enter after the open, hold at most until 12:30 ET (3 hours), hard stop on the
stock, flat at 12:30 regardless. Goal: a low win rate is fine if average wins clearly beat average losses.

## Hypotheses (each tested against a no-signal control)
- **H1 Opening-range breakout on "stocks in play".** Names with abnormal opening volume (first 5-min
  volume >= k x a normal 5-min bar) that break their 5/15/30-minute opening range keep going for the
  morning. Stop at the other side of the range, the range midpoint, or 10% of the daily ATR.
- **H2 First-candle direction (Zarattini/Aziz-style).** The first 5-minute candle's direction, entered on a
  stop order beyond its high/low, with a tight ATR stop, on the top-N relative-volume names.
- **H3 Gap and go.** Gaps of 3%+ whose first 15 minutes extend the gap continue to 12:30.
- **Exits** compared on every entry: hold to 12:30, breakeven after +1R, trailing 1R/2R, fixed +2R
  target, +3R target with breakeven. Trend-riding means the payoff ratio should rise as targets are removed.

## Data and costs
- Alpaca SIP 5-minute bars 2016-2026 on gap days (|gap| >= 2%, top 300 by dollar volume, price >= $10) and
  every day for SPY QQQ IWM TSLA NVDA AAPL AMD META AMZN MSFT.
- Options: ATM call/put, 2 trading days to expiry (and 0-DTE / 5-DTE variants), Black-Scholes with
  IV = blended 20/60-day realized vol (about the level of live IBKR ATM IV, checked 28 Nov), x1.3 on 4%+ gap days.
  Half-spread per side: 1% SPY/QQQ/IWM, 2% mega-cap single names, 3.5% others. Stress: IV x1.25.
- **In-sample 2016-2021 (all tuning), out-of-sample 2022-Nov 2026 (run once on frozen settings).**
- Report: trades/day, win rate, avg win, avg loss, payoff ratio, expectancy per trade, profit factor,
  t-stat, max drawdown of a fixed-fraction account.

# Multi-day trend rides with single-leg options (set aside)

Breakouts (50/252-day highs, with/without volume and market-regime filters) and volume gaps on 741 liquid US
names, 2008-2026, bought as 60- or 80-delta calls/puts (90-120 DTE, rolled at 30-45 DTE) and held with trailing
exits (20-day low, 3x/5x ATR chandelier, 50-day average). Black-Scholes on an IV proxy at three levels
(fair = ~live IBKR IV, proxy, rich). In-sample 2008-2017, out-of-sample 2018-2026. Results: `grid2.csv`.

- The payoff shape was right (about 30% wins, average win 2-2.5x the average loss), but **calls on random days in
  the same names with the same exits did as well or better** (e.g. fair IV, 5x ATR exit: random calls in an SPY
  uptrend +19.6% per trade in-sample vs +16.4% for 52-week breakouts). The profit is bull-market drift plus
  leverage, not the signal. Every put variant lost money (-7% to -33% per trade).
- Survivorship: yfinance lacks ~250 delisted names, which flatters calls and hurts puts.

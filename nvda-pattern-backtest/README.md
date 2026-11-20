# NVDA pattern-match backtest

**Verdict: no edge.** Nearest-neighbour pattern matching across 18 semis does not predict the open+15m to open+2h direction better than a coin flip, and the -30%/+50% option bracket loses about 5% of premium per trade after costs.

## Results (corr matching, max 1 neighbour per historical date, signal = 7+ of 10 agree)

| Test | Trades | Direction hit | Option win rate | Avg option P&L/trade |
|---|---|---|---|---|
| Hourly, 2 years, all 18 tickers | 3,852 | 50.2% | 34.1% | -5.3% |
| Hourly, 2 years, NVDA only | 215 | 52.1% | 34.4% | -4.4% |
| 5-min, 60 days, all tickers | 229 | 47.6% | 36.7% | -4.3% |
| 5-min, 60 days, NVDA only | 9 | 55.6% | 55.6% | +15.6% (too few trades to mean anything) |

Rank correlation between the neighbours' average outcome and the actual move was 0.00 to 0.05 everywhere. Raising the bar to 8/10 changed nothing (50.1% hit). 9/10 hit 56.6% on 251 hourly trades but was still -5% on options, and it is one slice out of many tried, so treat it as noise. Euclidean matching and allowing several neighbours from the same date gave the same picture (results/summary_*.csv).

## How it works
- Pattern = last 10 daily returns + overnight gap + today's first 15 min (5m mode) or first hour (1h mode), each divided by the stock's trailing 20-day volatility so AMD, SOXX and NVDA are comparable.
- Neighbours come only from dates strictly before the query date (no lookahead, no same-day peers).
- Outcome: 5m mode = 09:45 to 11:30 ET exactly as you trade. 1h mode = 10:30 to 12:30 ET (yfinance only has hourly bars for 2 years, so entry is 45 min later).
- Option P&L: Black-Scholes ATM option, 2 trading days to expiry, IV = 1.15x realized vol (min 25%), stop/target checked on each bar's high/low (stop assumed first if both hit, stop assumed to fill at exactly -30%), 2.5% round-trip cost.

## Limits
- yfinance gives only ~60 days of 5-min bars, so the exact-timing test is small. Hourly data covers 2 years.
- The option model ignores the IV skew and intraday IV changes. Fills at the exact stop are optimistic.

## Run it
    pip install yfinance pandas numpy scipy
    python fetch_data.py            # refresh data into ./data
    python backtest.py --mode 1h    # ~2.5 min
    python backtest.py --mode 5m    # ~15 s

    # exact 09:45 -> 11:30 timing over ~2 years (free Alpaca account; keys in env vars ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY)
    python fetch_alpaca.py          # writes data/*_a5m.csv
    python backtest.py --mode a5m
Parameters (neighbours, agreement threshold, bracket, DTE, costs) are in the `P` dict at the top of backtest.py.

# TSLA opening-candle rule: paper forward test

Forward test of the one rule that survived the backtest (`nvda-pattern-backtest`, PR #2): TSLA, 1-minute candle count 11+ of 15, follow. **Alpaca paper account only**; the script hard-codes `paper-api.alpaca.markets`.

## What it does each US trading day
1. **~09:13 ET** GitHub Actions starts the job (two UTC schedules so DST is handled; the script ignores the run that lands outside 08:30-09:44 ET, and Alpaca's calendar skips holidays).
2. **09:45 ET** counts the 15 one-minute TSLA candles 09:30-09:44 (IEX feed, see limits).
   - 11+ up: buy 1 call. 11+ down: buy 1 put. Otherwise no order.
   - 9+ and 12+ are logged as shadow signals with no orders.
3. **Contract**: nearest expiry at least 2 trading days out (the backtest modelled 2 trading days), strike with delta closest to 0.50.
4. **Entry**: limit buy at the mid, raised toward the ask once a minute (mid, +25%, +50% of the half-spread, ask); no fill by 09:50 means no trade.
5. **Exit**: the job polls the option quote every 10 s. Mid at +50% of the fill: sell (take profit). Mid at -30%: sell (stop). Otherwise sell at 11:30 ET. Exits are market orders, with a limit-at-bid fallback. Alpaca has no bracket orders for options, so this has to run in code.
6. **Next morning** the job back-fills each earlier day: SIP candle count (to check the IEX signal), the backtest's own Black-Scholes model P&L for that day, the modelled premium vs the real 09:45 mid and fill, and a shadow P&L from 1-minute option bars for every signal (9+/11+/12+).

## Log
Committed by the job to the **`forward-test-log`** branch, `forward_test/log/`:
- `days.csv` / `days.jsonl`: one row per trading day (counts, signals, contract, quotes, fills, exit reason, live / model / bar P&L, real vs modelled cost ratios)
- `quotes/YYYY-MM-DD.csv`: every quote polled while a trade was open
- `orders.jsonl`: raw Alpaca order responses

`python forward_test/tsla_forward.py summary [--since 2026-11-23]` prints the running tally.

## Setup (once)
1. Repo **Settings > Secrets and variables > Actions**: add `ALPACA_API_KEY_ID` and `ALPACA_API_SECRET_KEY` (paper keys).
2. Merge to `main` (GitHub only runs scheduled workflows from the default branch).
3. **Actions > TSLA forward test > Run workflow** with `check`: prints the paper account's options level. It must be 2 or higher; if not, enable options trading on the paper account in the Alpaca dashboard.

## Limits
- **Signal feed**: Alpaca's free plan only gives real-time IEX bars; the backtest used SIP. Over May-Nov 2026 the IEX and SIP 11+ signals agreed on 130 of 141 days (IEX fired 17 times, SIP 20). The next-day SIP recount is logged so the gap can be measured. Matching the backtest exactly needs Alpaca's paid SIP plan (`ALPACA_STOCK_FEED=sip`).
- **Option quotes**: the free `indicative` options feed, not real-time OPRA. Paper fills are Alpaca's simulation, so slippage is optimistic compared with a live account.
- **Timing**: GitHub's scheduler can start jobs late; the job starts ~32 min early to absorb that. A run that starts after 09:50 ET logs the signal but does not trade.
- **Actions minutes**: ~33 min per normal day, ~2.3 h on a trade day: roughly 900-1,000 minutes/month, within the 2,000 free minutes for a private repo.

# Paper forward test: TSLA candle rule + gap rule

Forward test of the two rules that held up in the backtest (`nvda-pattern-backtest`, PR #2). **Alpaca paper account only**: the script hard-codes `paper-api.alpaca.markets`. Code: `forward.py`. Scheduler: `.github/workflows/tsla-forward.yml`.

## The rules
**TSLA candle count.** At 09:45 ET count the 15 one-minute TSLA candles 09:30-09:44 (close above open = up, below = down). 11+ up: buy 1 call. 11+ down: buy 1 put. 9+ and 12+ are logged as shadow signals with no orders.

**Gap + heavy opening volume** (frozen from `gap_scan.py`: gap 7%, volume 0.30).
- Universe: the top 300 stocks of `gap_pool.txt` by 20-day average dollar volume as of the prior close, with a prior close of $10 or more. The pool is S&P 500 members since 2016 plus about 100 high option-volume names, the same pool the backtest used.
- **Gap:** today's official open versus the prior close is 7% or more, up or down.
- **Volume:** the stock's volume from 09:30:00 to 09:44:59 is at least **0.30 times its average full-day volume over the previous 20 trading days**. A normal first 15 minutes is about 4-9% of a day's volume, depending on the stock, so this is roughly 3-7x the stock's normal first 15 minutes. The rule does not compare against the stock's own first-15-minute average, but the log records that ratio as `x_normal`.
- **Direction:** the 09:30 to 09:45 move is in the same direction as the gap.
- **Pick:** rank by |gap| x volume ratio and trade only the top name. If it has no usable options, the next name is used, and the log says so.

**One trade a day.** When both rules fire, TSLA takes the day, as in the backtest. The other signal is logged as a shadow.

**Option and exits (both rules).**
- Contract: nearest expiry at least 2 trading days out (the backtest modelled 2 trading days), with delta closest to 0.50.
- Entry: limit buy at the mid, raised toward the ask once a minute. No fill by 09:50 means no trade.
- Exit: the job polls the option quote every 10 s. It sells at +50% or -30% on the mid versus the fill, otherwise at 11:30 ET. Alpaca has no bracket orders for options, so this runs in code.

## Daily timeline
- **~09:15 ET:** GitHub Actions starts the job. There are two UTC schedules so DST is handled. The script ignores the run that lands outside 08:30-09:44 ET, and Alpaca's calendar skips holidays. The job back-fills earlier days, builds the gap universe and sends a Telegram heartbeat.
- **Mondays:** the heartbeat is followed by the weekly tally on Telegram.
- **09:45-09:47 ET:** signals are computed and Telegram gets the result: which rule fired, which contract, or "no trade today".
- **Entry and exit:** Telegram messages include fill prices and P&L. Errors are sent to Telegram too.
- **Next morning:** each logged day gets the exact SIP recount for both rules, the backtest model's P&L, real versus modelled premium, and a shadow P&L from 1-minute option bars.

## Log
The job commits the log to the **`forward-test-log`** branch, in `forward_test/log/`:
- `days.csv` / `days.jsonl`: one row per day. `tsla_*` and `gap_*` columns hold signals, contracts, quotes and model/bar P&L. `live_rule`, `entry_*`, `exit_*` and `pnl_live` cover the actual paper trade.
- `quotes/YYYY-MM-DD.csv`: every quote polled while a trade was open.
- `orders.jsonl`: raw Alpaca order responses.

`python forward_test/forward.py summary [--since 2026-11-23]` prints the running tally.

## Setup
1. **Alpaca secrets.** In repo Settings > Secrets and variables > Actions, add `ALPACA_API_KEY_ID` and `ALPACA_API_SECRET_KEY` (paper keys).
2. **Telegram bot.**
   1. In Telegram, message **@BotFather** and send `/newbot`. Pick a name, then a username ending in `bot`. BotFather replies with a token like `123456789:AA...`.
   2. Open a chat with your new bot and send it any message, for example `hi`.
   3. In a browser, open `https://api.telegram.org/bot<TOKEN>/getUpdates`, with your token in place of `<TOKEN>`. Find `"chat":{"id":123456789`; that number is your chat id.
   4. Add the repo secrets `TELEGRAM_BOT_TOKEN` (the token) and `TELEGRAM_CHAT_ID` (the number).
3. **Test.** Go to Actions > Forward test (Alpaca paper) > Run workflow and run `telegram-test`, then `check`. `check` reports the paper account's options level, which must be 2 or higher.

## Limits
- **Free market data.** Alpaca's free plan has real-time IEX data only. SIP data becomes available 15 minutes later.
  - TSLA candles use IEX. Over May-Nov 2026, IEX and SIP gave the same 11+ signal on 130 of 141 days.
  - The gap open comes from the SIP 09:30 bar, fetched at 09:46 once it is 15 minutes old.
  - The gap volume uses IEX volume divided by the stock's IEX share of the 09:30-09:44 window over the last 20 days. That estimate is unbiased but typically off by 30-50% on a given day, so the pick can differ from the backtest's. On 3 replayed backtest trade days, SIP matched all 3 backtest picks; the IEX estimate matched 2.
  - The next-day SIP rescan logs the exact pick, so the gap can be measured.
  - Alpaca's paid SIP plan removes this. Then add the repo Actions variable `ALPACA_STOCK_FEED` = `sip`.
- **Option data and fills.** Option quotes come from the free `indicative` feed, not real-time OPRA. Paper fills are simulated, so they flatter slippage.
- **Actions minutes.** A no-trade day costs about 35 minutes, a trade day about 2.3 hours. With about 10 trade days a month, that is roughly 1,900-2,000 minutes a month, which is at the 2,000-minute free limit for a private repo (GitHub Pro: 3,000).

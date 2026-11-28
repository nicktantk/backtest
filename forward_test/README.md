# Paper forward test: gap + heavy volume rule

Forward test of the gap rule from the backtest (`nvda-pattern-backtest`, PR #2). **Alpaca paper account only**: the script hard-codes `paper-api.alpaca.markets`. Code: `forward.py`. Scheduler: `.github/workflows/tsla-forward.yml`.

## The rule (frozen from `gap_scan.py`: gap 7%, volume 0.30)
- **Universe:** a fixed list of the top 300 stocks of `gap_pool.txt` by listed-option volume (calls + puts, Sep 30 to Nov 24 2026, Alpaca daily option bars), in `optvol_top300.txt`, with prior close $10 or more. It is frozen, not updated daily; `optvol.py rank` rebuilds it. (Before 2026-11-25 the universe was the top 300 of the pool by 20-day dollar volume each day.) Backtest of both universes: `optvol.py backtest`, results in `log/optvol/` on the log branch.
- **Gap:** today's official open is 7% or more above or below the prior close.
- **Volume:** the stock's volume from 09:30:00 to 09:44:59 is at least **0.30 times its average full-day volume over the previous 20 trading days**. A normal first 15 minutes is about 4-9% of a day's volume, depending on the stock, so this is roughly 3-7x the stock's normal first 15 minutes. The log records that ratio as `x_normal`.
- **Direction:** the 09:30 to 09:45 move is in the same direction as the gap.
- **Pick:** rank by |gap| x volume ratio and trade only the top name. If it has no usable options, the next name is used, and the log says so.
- **Trade:** gap up buys calls, gap down buys puts.
- **Size:** whole contracts worth up to **10% of paper account equity** at entry. If one contract costs more than that, the trade is skipped and logged as `skip_size`.
- **Contract:** nearest expiry at least 2 trading days out (the backtest modelled 2 trading days), delta closest to 0.50.
- **Spread filter:** if the option's bid-ask spread is wider than **10% of the mid** at signal time, the trade is skipped and logged as `skip_spread`. (Added after 2026-11-25: HPQ calls were quoted 0.40/1.32, a 107% spread, so a fill near the ask was already -34% on the mid and stopped out at once.)
- **Entry:** limit buy at the mid, raised once a minute to at most mid + 1/4 of the spread (never to the ask). Unfilled orders are cancelled; no fill by 09:50 means no trade.
- **Exit:** the job polls the option quote every 10 s. It sells all contracts at +50% or -30% on the mid versus the actual average fill price (not the signal mid), otherwise at 11:30 ET.

The TSLA candle count (11+ of 15, with 9+ and 12+) is still computed and logged as a **shadow signal with no orders**, so it can be compared later.

## Daily timeline
- **~09:15 ET:** GitHub Actions starts the job. There are two UTC schedules so DST is handled. The script ignores the run that lands outside 08:30-09:44 ET, and Alpaca's calendar skips holidays. The job back-fills earlier days, builds the gap universe and sends a Telegram heartbeat.
- **Mondays:** the heartbeat is followed by the weekly tally on Telegram.
- **09:45-09:47 ET:** signals are computed and Telegram gets the result: the gap pick and contract (or "no trade today"), plus the TSLA shadow count.
- **Entry and exit:** Telegram messages include contracts bought, fill prices, and P&L in % and $. Errors are sent to Telegram too.
- **Next morning:** each logged day gets the exact SIP recount for both signals, the backtest model's P&L, real versus modelled premium, and a shadow P&L from 1-minute option bars.

## Log
The job commits the log to the **`forward-test-log`** branch, in `forward_test/log/`:
- `days.csv` / `days.jsonl`: one row per day. `tsla_*` and `gap_*` columns hold signals, contracts, quotes and model/bar P&L. `qty`, `budget`, `entry_*`, `exit_*`, `pnl_live` (%) and `pnl_usd` cover the actual paper trade.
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
- **Actions minutes.** A no-trade day costs about 35 minutes, a trade day about 2.3 hours. With about 8-9 trade days a month, that is roughly 1,800-1,900 minutes a month, which is at the 2,000-minute free limit for a private repo (GitHub Pro: 3,000).

# Crypto execution test (24/7)

`crypto.py` trades BTC/USD, ETH/USD and SOL/USD on the same Alpaca **paper** account, around the clock, so
the order code gets exercised many times a day instead of once every few gap days. It is a test harness,
not a strategy: with Alpaca's crypto fees (about 0.25% a side) it is expected to lose a little.

The order steps live in `execution.py` and are meant to be shared with `forward.py`:
- **Spread check:** skip if (ask - bid) / mid at signal time is over the limit (0.20% for crypto; the options
  test uses 10%). A spread that widens during entry waits 15 s and does not chase.
- **Entry:** limit at the mid, then mid + 1/4 and mid + 1/2 of the half-spread, re-quoted each step, never above
  mid + 1/4 of the signal spread. Unfilled remainders are cancelled.
- **Exits:** take-profit and stop are set from the **actual fill**, polled on the mid, plus a time exit. The exit
  ladder is market, then limit at the bid, then limit at bid x 0.95.
- **Checks after every trade:** nothing this test bought is still held, no open orders of its own remain, and
  TP/SL exits filled on the right side of entry. Anything off is logged in `anomalies.jsonl` and sent to Telegram.
- **Safety:** every order carries `client_order_id` `ctest-...`. The test only cancels its own orders, and an
  exit only sells what its own buy added on top of what was already held, so coins you hold yourself are never sold.
  A trade left open by a crashed run is recorded in `open_trade.json` and sold at the next session start.

Signal (jump rule, the crypto version of the gap + heavy volume rule; crypto never closes, so there is no
overnight gap): on BTC, ETH, SOL, XRP, DOGE, AVAX, LINK and LTC, the last 15 minutes moved at least 3x that coin's
normal 15-minute move over the prior 24h (and at least 0.6%), on at least 3x its normal 15-minute volume, and the
last 5 minutes keep going the same way. Top 1 by |sigma| x volume. Up jumps are bought; down jumps are only logged
and sent to Telegram, since Alpaca crypto is spot and can't be shorted. One trade per coin per hour. $200 a trade,
TP +1.0%, SL -0.6% (the gap rule's +50/-30 shape), sold after 45 minutes. `python crypto.py scan-history 7` counts
how often the rule would have fired in the last 7 days. Set `CRYPTO_FORCE_AFTER_MIN` to add forced test trades.

Logs (branch `crypto-log`, folder `forward_test/log/crypto`): `trades.jsonl` (one line per attempt, with every
entry step), `orders.jsonl` (every submit, reject and final state), `quotes.jsonl`, `anomalies.jsonl`, `sessions.jsonl`.

Run it:
- **GitHub Actions:** Actions > Crypto execution test > Run workflow, `session` with a length in minutes. Each
  session costs its length plus about a minute of Actions time.
- **Your own computer (free, truly 24/7):** `pip install requests`, set `ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY`
  (and the Telegram pair if wanted), then `cd forward_test && python crypto.py loop`. `python crypto.py summary` prints the tally.

Limits: crypto is spot only, so this does not test option-chain selection, option tick sizes or option spreads.
Crypto quotes are much tighter than gap-day options, so the spread-skip path rarely fires here.

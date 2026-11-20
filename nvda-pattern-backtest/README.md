# NVDA pattern-match backtest

**Verdict: mostly no edge, with two leads.** The gap + heavy volume rule (top pick per day) was positive in tuning and stronger on unseen 2024-26 data, and the TSLA candle rule held up out of sample; both still need real option quotes, because the option model likely underprices gap-day options. Otherwise, neither your original first-15-minute momentum rule (or its fade, with size and VWAP filters), nor the 1-minute candle count, nor nearest-neighbour pattern matching across 18 semis predicts the 09:45 to 11:30 ET direction better than a coin flip, and the -30%/+50% option bracket loses about 2-7% of premium per trade after costs. The ~2-year exact-timing test on Alpaca SIP 5-min bars confirms it.

## Exact 09:45 -> 11:30 ET, ~2 years of Alpaca 5-min bars (`--mode a5m`)

Bars 2024-10-21 to 2026-11-19 (SIP feed); after the 120-day warm-up, 403 trading days are tested (2025-04-15 to 2026-11-19), 7,188 ticker-days. Walk-forward: neighbours come only from earlier dates.

| Set (corr, 1 neighbour per date, 7+/10 agree) | Trades | Direction hit | p vs 50% | Option win rate | Avg option P&L/trade |
|---|---|---|---|---|---|
| All 18 tickers | 2,405 | 49.8% | 0.87 | 35.6% | -4.7% |
| NVDA only | 136 | 51.5% | 0.80 | 37.5% | -2.5% |

- Rank correlation between predicted and actual move: -0.003 (all), 0.009 (NVDA).
- Stricter agreement doesn't help: 8/10 hit 50.3% on 732 trades (p=0.91, -4.8%/trade); 9/10 hit 52.9% on 140 trades (p=0.55, -3.9%/trade).
- Euclidean matching and allowing several neighbours per date: 48.8% to 50.0% hit, -1.9% to -4.6%/trade, no p-value below 0.55. Full table in results/summary_a5m.csv.
- For scale: "always trade the first 15 minutes' direction" hit 49.5%, and 50.7% of ticker-days went up.

## First-15-minute momentum (`python momentum.py`)

Your original rule: at 09:45 ET buy an ATM call if the stock is up from the 09:30 open, a put if down; exit at +50% / -30% (checked bar by bar, a gap through the stop fills at that bar's open, not at -30%), otherwise close at 11:30 ET. Same Alpaca bars, 495 tested days (2024-11-29 to 2026-11-19), same option model with time decay, 2.5% cost.

| Variant | Set | Trades | Direction hit | p (hit) | Option win | Avg P&L/trade | TP / SL / time exit |
|---|---|---|---|---|---|---|---|
| Follow, no filter | All | 8,813 | 49.6% | 0.44 | 37.2% | -4.2% | 19% / 39% / 43% |
| Follow, no filter | NVDA | 495 | 47.7% | 0.32 | 33.1% | -6.7% | 17% / 44% / 39% |
| Follow, big move (top third) | All | 3,091 | 50.5% | 0.59 | 39.2% | -2.9% | 23% / 43% / 34% |
| Follow, big move (top third) | NVDA | 162 | 52.5% | 0.58 | 38.9% | -2.5% | 24% / 43% / 33% |
| Follow, VWAP agrees | All | 7,039 | 49.5% | 0.43 | 37.2% | -4.3% | 19% / 39% / 43% |
| Follow, VWAP agrees | NVDA | 387 | 47.8% | 0.42 | 33.9% | -6.2% | 18% / 43% / 40% |
| Follow, big move + VWAP | All | 2,924 | 50.8% | 0.39 | 39.3% | -2.9% | 23% / 43% / 34% |
| Follow, big move + VWAP | NVDA | 157 | 52.2% | 0.63 | 38.9% | -2.5% | 24% / 43% / 34% |
| Fade, no filter | All | 8,813 | 50.2% | 0.77 | 37.3% | -4.6% | 18% / 39% / 43% |
| Fade, no filter | NVDA | 495 | 51.9% | 0.42 | 40.8% | -2.2% | 21% / 37% / 42% |

Every follow and fade variant hits 47% to 52.5% and none is significant (lowest p = 0.24). All-ticker average P&L is negative in every variant (p < 0.001 that it is below zero). Full table incl. fade + filters: results/summary_momentum.csv. The size threshold is set walk-forward from earlier dates only.

## One-minute candle count (`python momentum.py --candles`)

Count the 15 one-minute candles from 09:30 to 09:44. If more than 10 closed up, buy a call at 09:45; if more than 10 closed down, buy a put; otherwise no trade. Same bracket and 11:30 exit as above. 523 days (2024-10-21 to 2026-11-19, Alpaca SIP 1-min bars); days missing any of the 15 candles are skipped; flat candles count as neither.

| Rule | Set | Signal fires | Trades | Direction hit | p (hit) | Option win | Avg P&L/trade | TP / SL / time exit |
|---|---|---|---|---|---|---|---|---|
| 9+ of 15 | All | 58% of days | 5,219 | 50.2% | 0.76 | 37.2% | -4.4% | 18% / 39% / 43% |
| 9+ of 15 | NVDA | 59% | 309 | 50.8% | 0.82 | 36.2% | -4.4% | 19% / 40% / 42% |
| 11+ of 15 (more than 10) | All | 11% | 1,027 | 51.0% | 0.53 | 37.8% | -4.1% | 20% / 41% / 40% |
| 11+ of 15 (more than 10) | NVDA | 11% | 55 | 58.2% | 0.28 | 43.6% | +1.7% | 27% / 36% / 36% |
| 12+ of 15 | All | 3% | 309 | 50.5% | 0.91 | 37.2% | -4.3% | 22% / 43% / 35% |
| 12+ of 15 | NVDA | 3% | 17 | 64.7% | 0.33 | 47.1% | +0.5% | 29% / 41% / 29% |

Fading the signal is no better (48.6% to 49.5% hit across all tickers, -3.9% to -4.6% per trade). NVDA's small positive numbers are 55 and 17 trades with p = 0.28 and 0.33; the same rule on all 18 tickers is at 51% and loses money, so this is very likely luck. Full table: results/summary_candles.csv.

## $10,000 account: how much per trade? (`python sizing_sim.py`)

Same trades, $10,000 start, a fixed fraction of the current account per trade (whole contracts, compounding). Gap rule alone vs gap + TSLA. Monte Carlo: 4,000 one-year paths resampled from 2024-26 trade days; "dip below $6k" = touched $6,000 at any point.

| Per trade | Median year-end, modelled | ... gap options 1.5x | ... gap options 2x | Chance of dipping below $6k (1.5x) | Typical worst drawdown (1.5x) |
|---|---|---|---|---|---|
| 5% | $13,300 | $11,200 | $10,300 | 0% | -9% |
| **10%** | **$20,200** | **$13,300** | **$10,700** | **1%** | **-21%** |
| 15% | $29,700 | $14,800 | $11,100 | 7% | -32% |
| 20% | $40,100 | $15,800 | $10,900 | 20% | -42% |
| 30% | $67,500 | $17,000 | $9,200 | 41% | -59% |
| 50% | $117,900 | $13,500 | $5,100 | 69% | -82% |
| 100% | $37,900 | $950 | $400 | 94% | -99% |

(Gap rule alone; gap + TSLA is within a few % at every size, see results/sizing_montecarlo.csv.) On the 2016-23 trade pool the best size was 15-20% at modelled prices (median ~$12-13k) and 5-10% at 2x (roughly break-even).

- **10% per trade** is the robust choice: it makes money at all three option-price levels in 2024-26 and rarely touches the $6k floor. 15-20% earns more only if gap-day options are as cheap as modelled.
- **Dropping the TSLA rule costs almost nothing.** Gap-only was slightly better at modelled prices (median $20.2k vs $20.4k at 10%, $40.1k vs $39.9k at 20%) and slightly worse when gap options are pricier ($13.3k vs $13.7k at 10%, 1.5x). Results: results/sizing_by_year.csv, sizing_montecarlo.csv.

## $1,000 account, all-in with compounding (`python account_sim.py`)

Combined portfolio as the paper test runs it: each day the TSLA candle rule if it fires, otherwise the gap + volume top pick, at most one trade. Every trade buys as many whole contracts as the account can afford (real unadjusted share prices, split history from Yahoo; dividends ignored); if one contract costs more than the account, the trade is skipped. Each calendar year restarts at $1,000. Gap-trade options are also re-priced at 1.5x and 2x the modelled IV.

| Year | End, modelled prices | End, gap options 1.5x | End, gap options 2x | Trades / skipped (modelled) | Max drawdown | Worst losing streak |
|---|---|---|---|---|---|---|
| 2016 | $243 | $1,755 | $147 | 61 / 5 | -96% | 4 |
| 2017 | $71 | $65 | $32 | 39 / 21 | -98% | 6 |
| 2018 | $126 | $213 | $67 | 65 / 14 | -92% | 5 |
| 2019 | $344 | $115 | $169 | 71 / 10 | -91% | 5 |
| 2020 | $84 | $134 | $170 | 31 / 64 | -97% | 5 |
| 2021 | $180 | $270 | $104 | 75 / 30 | -98% | 6 |
| 2022 | $214 | $145 | $65 | 95 / 22 | -96% | 7 |
| 2023 | $100 | $133 | $236 | 46 / 76 | -93% | 6 |
| 2024 (out of sample) | $52,918 | $914 | $266 | 123 / 3 | -97% | 5 |
| 2025 (out of sample) | $2,668 | $94 | $121 | 106 / 18 | -88% | 5 |
| 2026 (out of sample) | $105 | $209 | $276 | 41 / 72 | -97% | 4 |

Monte Carlo (10,000 one-year paths resampled from each period's trade days, results/account_montecarlo.csv):

| Trade pool | Option cost | Median end | 10th pct | 90th pct | Chance of dipping below $600 | Chance of ending below $1,000 |
|---|---|---|---|---|---|---|
| 2016-23 | modelled | $109 | $29 | $2,222 | 96% | 85% |
| 2024-26 | modelled | $1,589 | $81 | $272,587 | 81% | 45% |
| 2024-26 | 1.5x | $241 | $65 | $6,531 | 94% | 75% |
| 2024-26 | 2x | $175 | $76 | $1,862 | 96% | 85% |

**All-in sizing destroys the edge.** A win is about +47% and a loss about -32%; with roughly even odds, all-in compounding shrinks the account (1.475 x 0.675 = 0.996 per win/loss pair, before the losing streaks). Average log growth per trade is negative in every case except 2024-26 at modelled prices (+0.3%). Every single year dipped below $600 at some point, and 9 of 11 years ended below $1,000; 2024 ended at $52,918 on a lucky run. At a fixed 10% of the account per trade the same trades would have grown about 1.2x a year in 2016-23 and 2.3x in 2024-26 (1.5x a year at 1.5x option cost), but a $1,000 account can't do that with whole contracts: the median contract costs ~$160 for gap trades and ~$600 for TSLA. Results: results/account_by_year.csv, account_trades.csv.

## Gap + heavy opening volume, top pick per day (`python gap_scan.py fetch|run`, `python plot_gap.py`)

**Universe:** every stock that was in the S&P 500 at any time since 2016 (including later-removed names, from github.com/fja05680/sp500) plus ~100 high option-volume non-S&P names (universe/extra_tickers.txt); 799 had Alpaca data. Each day the tradable set is the top 300 of that pool by 20-day dollar volume as of the prior close, prior close >= $10. This limits survivorship bias but doesn't remove it: names that were never in the S&P 500 and later delisted are missing, and so are ETFs.

**Rule at 09:45:** opening gap >= G vs prior close; first-15-min volume >= R x the stock's 20-day average *daily* volume (a normal first 15 minutes is roughly 8-10% of a day, so R = 0.30 is ~3x normal); the first 15 minutes move the same way as the gap. Rank by |gap| x relative volume and take only the top name each day. Same option model and +50% / -30% / 11:30 bracket.

**Tuning on 2016-2023 only:** G in {3, 4, 5, 7%}, R in {0.10, 0.15, 0.20, 0.30, 0.40}, requiring >= 4 trades a month. All 20 settings were positive in-sample (+1.0% to +3.7% per trade). Best: **G = 7%, R = 0.30**, frozen and run once on 2024-2026.

| Set | Trades | Per month | Direction hit (11:30) | Option win | Avg P&L/trade | p |
|---|---|---|---|---|---|---|
| Gap rule, 2016-23 (tuning) | 591 | 6.2 | 50.9% | 45.2% | +3.7% | 0.04 |
| **Gap rule, 2024-26 (out of sample)** | **293** | **8.5** | 50.2% | 51.9% | **+8.9%** | <0.001 |
| First 15 min reverses the gap, 2016-23 | 594 | 6.3 | 46.3% | 41.8% | +0.6% | 0.72 |
| First 15 min reverses the gap, 2024-26 | 298 | 8.6 | 49.3% | 38.3% | -2.1% | 0.34 |

Checks on the out-of-sample picks:
- **Direction matters:** the same picks traded the other way lost 6.5% per trade (2016-23: -0.4%). The stock moved +0.24% on average in the trade's favour by 11:30, but the gain comes mostly from hitting the +50% target early; by 11:30 it's a coin flip (50.2%).
- **Option pricing is the big risk.** The model prices options at 1.15x the stock's last-20-day volatility, but on a 7%+ news gap real options are usually much pricier. Re-priced at 1.5x the normal IV it falls to +3.9% per trade, and at 2x to +1.4%. Real quotes would decide this.
- Taking every 3%+ gap in the universe instead of the top pick loses money (-3.4% per trade in 2024-26), so the ranking and filters are doing the work.

**Combined with the TSLA candle rule** (max one trade a day; TSLA takes the day when both fire, which happened on 39 days in 2024-26):

| Period | Rule | Trades | Per month | Days with a trade | Avg/trade | $ at $1,000/trade |
|---|---|---|---|---|---|---|
| 2024-26 | Gap rule | 293 | 8.5 | 40% | +8.9% | +$26,044 |
| 2024-26 | TSLA 11+ | 93 | 2.7 | 13% | +9.0% | +$8,357 |
| 2024-26 | Combined | 347 | 10.1 | 48% | +8.3% | +$28,754 |
| 2016-23 | Combined | 690 | 7.3 | 35% | +3.7% | +$25,200 |

![Gap rule and TSLA](charts/gap_combined.png)

Results: results/gap_grid_insample.csv, gap_summary.csv, gap_trades.csv, gap_combined_summary.csv, gap_frozen.json.

## Clean selection test: pick on 2016-2023, trade 2024-2026 (`python select_oos.py`)

All 38 tickers (22 high option-volume names + 18 semis), 14 rules (first-15-min follow/fade x no filter/size/VWAP/size+VWAP, candle count 9+/11+/12+ follow/fade), original +50% / -30% / 11:30 bracket. Ranked by average option P&L per trade on 2016-2023 only (minimum 30 trades; 494 combinations qualified), then frozen and traded Jan 2024 to Nov 2026. Data: Alpaca SIP from 2016 (or the listing date).

| In-sample rank | Pick | 2016-23 trades | 2016-23 avg/trade | 2024-26 trades | 2024-26 hit | 2024-26 avg/trade | 2024-26 $ ($1,000/trade) |
|---|---|---|---|---|---|---|---|
| 1 | TSLA candles 12+ follow | 35 | +13.2% | 31 | 54.8% | +5.1% | +$1,566 |
| 2 | NVDA candles 12+ follow | 31 | +9.8% | 22 | 54.5% | -6.8% | -$1,497 |
| 3 | SMCI candles 11+ follow | 33 | +7.9% | 77 | 53.2% | -5.6% | -$4,320 |
| 4 | ARM candles 9+ follow | 34 | +6.5% | 456 | 51.8% | -2.3% | -$10,509 |
| 5 | AMZN candles 12+ follow | 43 | +6.0% | 25 | 48.0% | -5.0% | -$1,247 |

![Top 5 out of sample](charts/select_oos.png)

- The top pick was TSLA, so TSLA would have been chosen without hindsight, and it stayed positive out of sample (+5.1% per trade, but only 31 trades, t = 0.85). TSLA 11+ (the rule found earlier) ranked 8th in-sample and made +9.0% per trade on 93 trades out of sample (t = 2.7).
- The other four picks all lost money. Together the top 5 lost about $16,000 on $611,000 of premium (-2.6% per trade), no better than the average combination.
- The best tenth of combinations in-sample averaged -2.9% per trade out of sample, about the same as the next two tenths. Rank correlation between in-sample and out-of-sample P&L was 0.23, driven mostly by the bad end (fades and low-volatility names stay bad), not by winners staying winners.
- ARM only listed in Sep 2023, so its in-sample record was 34 trades over four months.

Full ranking: results/select_ranking.csv (the 33 MB trade list, results/select_trades.csv, is regenerated by the script and not committed).

## High option-volume names (`--liquid`)

Same two opening-move tests on 22 names with heavy option volume: SPY, QQQ, IWM, TSLA, AAPL, META, AMZN, MSFT, GOOGL, NFLX, PLTR, COIN, MSTR, HOOD, SOFI, BAC, JPM, XOM, UBER, BABA, NVDA, AMD. Alpaca SIP daily, 5-min and 1-min bars, ~2 years (500 days for the 15-min test, 523 for the candle count).

| Rule | Trades | Direction hit | p (hit) | Option win | Avg P&L/trade | TP / SL / time exit |
|---|---|---|---|---|---|---|
| Follow first 15 min | 10,975 | 49.8% | 0.65 | 37.7% | -4.0% | 19% / 38% / 44% |
| Follow, big move + VWAP | 3,716 | 48.5% | 0.07 | 38.1% | -3.7% | 23% / 44% / 33% |
| Fade first 15 min | 10,975 | 50.0% | 1.00 | 37.1% | -4.3% | 18% / 38% / 44% |
| Fade, big move + VWAP | 3,716 | 51.3% | 0.13 | 39.7% | -2.4% | 23% / 42% / 35% |
| Candles 9+ of 15, follow | 6,603 | 51.2% | 0.05 | 38.7% | -3.3% | 20% / 38% / 43% |
| Candles 11+ of 15, follow | 1,295 | 52.5% | 0.08 | 40.4% | -1.9% | 22% / 38% / 40% |
| Candles 12+ of 15, follow | 403 | 50.9% | 0.77 | 38.7% | -3.3% | 23% / 43% / 33% |
| Candles 11+ of 15, fade | 1,295 | 47.5% | 0.08 | 34.9% | -5.3% | 18% / 41% / 41% |

The candle count leans slightly toward continuation in this universe (51-52.5% hit), but not enough to pay for the option bracket and costs: every all-ticker row loses money.

**Per ticker** (results/*_liquid_per_ticker.csv): 308 ticker x rule combinations were tested. Only two were positive with p < 0.05, about what chance alone produces:
- TSLA, candles 11+ of 15, follow: 60 trades, 66.7% hit, +12.4% per trade (p = 0.003). It held in both halves of the period (2025: 61% hit, +12.6%; 2026: 69%, +14.0%), but the 9+ version was flat (-0.5%) and 12+ had only 16 trades. With ~300 tries, a p of 0.003 is not convincing (Bonferroni-adjusted p ~ 0.9). Worth paper trading forward, not trading on.
- META, fade big move + VWAP: 176 trades, 54.5% hit, +5.4% per trade (p = 0.04). Same caveat.

### TSLA out-of-sample check (2016 to Oct 2024)

The TSLA candle result above was picked out of ~300 tries, so it was re-tested, frozen and unchanged, on TSLA's earlier history that played no part in finding it: Alpaca SIP bars from 2016-02-03 to 2024-10-18 (2,189 days). Run: `python fetch_alpaca.py --tickers TSLA --start 2015-12-01 --end 2024-10-20 --out data_tsla_oos --tf 1Day|5Min|1Min`, then `python momentum.py --candles --data data_tsla_oos`.

| Rule (follow) | Trades | Direction hit | p (hit) | Option win | Avg P&L/trade | p (P&L) | Years with positive avg P&L |
|---|---|---|---|---|---|---|---|
| 9+ of 15 | 1,066 | 49.4% | 0.74 | 40.4% | -1.6% | 0.10 | 2 of 9 |
| 11+ of 15 (the TSLA rule) | 181 | 54.1% | 0.30 | 47.5% | +4.1% | 0.11 | 7 of 9 |
| 12+ of 15 | 50 | 62.0% | 0.12 | 52.0% | +9.7% | 0.05 | 6 of 8 |

The rule held up in direction (positive) but at about a third of the strength found in 2024-26 (+4.1% vs +12.4% per trade, 54% vs 67% hit), and on its own it is not statistically significant. The median trade lost 3.4%; the average is positive because a +50% target win is bigger than a -30% stop loss and 33% of trades hit the target vs 37% the stop. Fading it lost 7.8% per trade. Pooling both periods (241 trades): 57.3% hit (p = 0.03), +6.1% per trade (p = 0.005). Read this as a possible small effect in TSLA specifically, not a proven one: the option model uses an IV proxy, and real TSLA option prices on strong-trend mornings are likely richer than modelled, which would eat into a +4% edge. The next step would be paper trading with real option quotes.

### TSLA P&L chart (`python plot_tsla_pnl.py`)

![TSLA P&L](charts/tsla_pnl.png)

Original bracket, $1,000 of premium per trade, no compounding: +$14,345 over 240 trades (2016-02 to 2026-11), of which +$6,888 over 180 trades before the period the rule was found in. 2016-2022 was roughly flat (about +$2,100 over 7 years); most of the gain is 2023 onward. Worst drawdown about -$2,800 (late 2023 to early 2024).

### TSLA: tuning the bracket, calls vs puts (`python tsla_bracket.py`)

Same frozen TSLA signal (11+ of 15 one-minute candles), 2016-02 to 2026-11, 240 signal days (117 calls, 123 puts). Exits were grid-searched separately for calls and puts over 400 combinations each: take-profit +30/50/75/100%/none, stop -20/30/40/50%/none, time exit 11:30/12:30/14:00/15:45, and a trailing stop that gives back 20/30/50% from the peak or none. The best setting on 2016-2022 was then scored on 2023-2026.

**Do down moves trend longer?** Not in the morning. After a down signal, TSLA moved a further 0.06% in the put's favour by 11:30, vs 0.42% for up signals. Down days do keep drifting into the close (0.32% by 15:45), but slowly and unevenly.

| Side | Exit rule | 2016-22 (tuning) | 2023 to Oct 2024 | Oct 2024 to Nov 2026 |
|---|---|---|---|---|
| Calls | Baseline +50% / -30% / 11:30 | +3.1% (52) | +8.0% (32) | +13.8% (33) |
| Calls | Tuned: +100% / -30% / 11:30 | +7.3% (52) | +8.8% (32) | +12.8% (33) |
| Puts | Baseline +50% / -30% / 11:30 | +0.8% (61) | +6.3% (35) | +10.8% (27) |
| Puts | Tuned: +50% / -40% / 12:30, 50% trail | +2.7% (61) | +5.1% (35) | +10.9% (27) |
| Puts | Let it ride: no target, -30%, hold to 15:45 | -8.2% (61) | -8.7% (35) | +6.2% (27) |
| Puts | No target, -40%, 30% trail, 15:45 | -0.2% (61) | +0.2% (35) | +6.7% (27) |

Avg option P&L per trade (trades in brackets). Tuning didn't beat the baseline on unseen data: calls +10.9% vs +10.9%, puts +7.6% vs +8.3% on 2023-26. Letting puts ride longer made them worse in every period except the most recent, because extra hours of time decay and chop cost more than the late drift adds. The Oct 2024-Nov 2026 column is the period the TSLA rule was found in, so it is not out-of-sample for the signal. More variants: results/tsla_bracket_variants.csv, full grids: results/tsla_bracket_grid_*.csv.

## Earlier tests (yfinance)

### Results (corr matching, max 1 neighbour per historical date, signal = 7+ of 10 agree)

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
- yfinance gives only ~60 days of 5-min bars; the Alpaca run above covers the exact timing over ~19 months of tested days.
- The option model ignores the IV skew and intraday IV changes. Fills at the exact stop are optimistic.

## Run it
    pip install yfinance pandas numpy scipy
    python fetch_data.py            # refresh data into ./data
    python backtest.py --mode 1h    # ~2.5 min
    python backtest.py --mode 5m    # ~15 s

    # exact 09:45 -> 11:30 timing over ~2 years (free Alpaca account; keys in env vars ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY)
    python fetch_alpaca.py          # writes data/*_a5m.csv
    python backtest.py --mode a5m
    python momentum.py              # first-15-min momentum / fade with the bracket
    python fetch_alpaca.py --tf 1Min && python momentum.py --candles   # 1-min candle count
    # high option-volume names: fetch --universe liquid with --tf 1Day, 5Min and 1Min, then
    python momentum.py --liquid; python momentum.py --liquid --candles
    python tsla_bracket.py          # TSLA exit tuning (needs data_tsla_oos/ and data_liquid/)
    python select_oos.py; python plot_select_oos.py   # pick on 2016-23, test 2024-26 (needs data_full/)
    python gap_scan.py fetch; python gap_scan.py run; python plot_gap.py   # gap + volume rule
    python account_sim.py           # $1,000 all-in compounding account
    python sizing_sim.py            # $10k account, position-size comparison
Parameters (neighbours, agreement threshold, bracket, DTE, costs) are in the `P` dict at the top of backtest.py.

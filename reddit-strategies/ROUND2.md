# Round 2: real r/algotrading posts, hunting for high Sharpe

**Bottom line:** none of the strategies people post with Sharpe above 1 holds up on 20+ years of data after costs.
The best honest result is still **QQQ Turnaround + QQQ 200-day trend, 50/50**: Sharpe **0.85 out of sample**
(2015-2026), 12.5% CAGR, -16% max drawdown. Spreading one strategy across "uncorrelated" ETFs made things *worse*,
and stacking extra strategies on QQQ cut volatility but did not raise Sharpe.

## How the posts were read
Reddit itself is blocked here; the **Arctic Shift** archive (arctic-shift.photon-reddit.com) works and returns
full post text. PullPush also works but is flaky. I searched titles for "mean reversion" and "sharpe" and read the
top-scoring strategy posts in full. Other title searches (pairs, momentum, portfolio) timed out at the archive.

| Post (score) | Claim | What the post actually shows |
|---|---|---|
| Found a simple mean reversion setup, 70% win, invested 20% (171) | Turnaround rule on SPY/QQQ | Sharpe 0.42-0.67, no OOS. Same rule I tested |
| A Mean Reversion Strategy with 2.11 Sharpe (137) | Same Turnaround rule + undefined "dynamic stop" | Headline Sharpe uses an exit not given in the post; no costs |
| Surviving 2008 and 2022 with 10% DD (72) | Bollinger lower band + SMA200, SPY/QQQ/DIA/IWM | Tuned in-sample over several iterations; Sharpe 0.80 |
| Regime-based overnight MR, Sharpe 3.51 (133) | Leveraged ETFs held overnight | 3 months live, 85 trades, tickers not disclosed |
| 2 yrs building, 3 months live, Sharpe 3.73 (125) | Crypto MR + ML filter | 1.5-yr backtest, rules secret, internal inconsistencies |
| ORB for Stocks in Play, Sharpe 1-2.5, ~0 beta (42) | Intraday opening-range breakout | Poster's own replication was "rubbish"; our earlier intraday study found +4.5 bp/trade before costs |
| Built and backtested the Sharpe-ratio strategy (186) | Hold top-5 DJIA stocks by 12m Sharpe | Lost to the index |
| Algo trading is incredibly hard (200) | QuantConnect Alpha Market post-mortem | Most crowdsourced alphas had negative live Sharpe |

Pattern: every Sharpe > 2 claim is crypto, leveraged, a few months long, or hides the rules.

## Backtests (daily, 2003-2026, 5 bp/side for US ETFs, 10 bp for country/sector ETFs, cash earns T-bills)
In-sample 2003-2014 is used for every choice (basket picks, weights); 2015-2026 is out of sample.

| Approach | Full Sharpe | OOS CAGR | OOS Sharpe | OOS Max DD | Verdict |
|---|---|---|---|---|---|
| **B2: QQQ Turnaround + Trend200, 50/50** | 0.86 | 12.5% | **0.85** | -16% | Best. Paper trade |
| B1: QQQ 4-strategy mix (Turnaround, Trend200, turn-of-month, RSI2; in-sample inverse-vol weights) | 0.79 | 8.1% | 0.76 | **-8%** | Smoothest (8% vol); lower return |
| A3: Turnaround on SPY QQQ DIA XLK SMH XLY | 0.69 | 11.1% | 0.67 | -20% | Basket chosen with hindsight, so OOS is not clean |
| A2: Turnaround on 12 ETFs picked by in-sample Sharpe | 0.53 | 5.6% | 0.31 | -21% | Fails OOS |
| A1: Turnaround on all 33 country/sector/US ETFs | 0.51 | 5.4% | 0.28 | -35% | Fails OOS |
| Cross-asset trend (TSMOM), 16 ETFs incl. bonds, gold, commodities, FX | 0.46 | 3.7% | 0.26 | -14% | Fails OOS (worked 2008-14 only) |
| Buy & hold QQQ | 0.70 | 17.9% | 0.76 | -35% | Benchmark |

### Why "one strategy on uncorrelated stocks" failed
- The Turnaround rule had in-sample Sharpe 0.4-0.9 on almost every equity ETF, but out of sample it collapsed outside
  US large-cap/tech (EFA -0.16, EWS -0.44, EWH -0.36, XLE -0.22, FXI -0.08).
- Equity dip-buy signals fire on the same sell-off days, so sleeve returns correlate ~0.5. They are not uncorrelated.
- On bonds, gold and commodities the rule does not work at all (round 1).

### Why "uncorrelated strategies on one stock" helps only a little
Strategy correlations on QQQ are 0.15-0.5 (Turnaround vs Trend 0.30), so mixing smooths the curve,
but the weaker parts (turn-of-month Sharpe 0.3, RSI2 0.45, overnight 0.4) dilute the return.

## Honest ceiling
For a long-only, unleveraged daily ETF strategy, a Sharpe of about 0.85-0.9 after costs is what survives.
Higher Sharpe on Reddit comes from short samples, leverage, crypto, intraday fills that ignore costs, or rules that
are not disclosed. B1 at 8% vol could be run at 1.5x to match B2's risk, but I would not add leverage before
3-6 months of paper trading confirms live fills.

Files: `multi.py` (33-ETF test), `single.py` (strategies on one ticker), `tsmom.py`, `final.py`, `round2_by_year.csv`, `round2_equity.png`.

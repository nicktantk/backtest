"""
Fixed gap-rule universe: the top 300 stocks of gap_pool.txt by listed-option volume.

  python forward_test/optvol.py rank       # writes forward_test/log/optvol/optvol_all.csv and optvol_top300.txt
  python forward_test/optvol.py backtest   # gap backtest, dollar-volume universe vs the option-volume list

rank: total option volume (all calls + puts) per underlying over the last WINDOW trading days, from Alpaca
daily option bars (history starts Feb 2024). Contracts counted: every contract, live or expired, that
expires between the window start and window end + 45 days. That is where nearly all volume trades, and it
keeps the request count down. The list is built once and frozen (forward_test/optvol_top300.txt); it is not
updated day to day.

backtest: the frozen gap rule (gap >= 7%, rvol >= 0.30, 09:30->09:45 move agrees, top 1 per day by
|gap| x rvol, ATM 2-day option, +50% / -30% / 11:30), same option model as the original backtest
(gap_scan.py + tsla_bracket.py in nvda-pattern-backtest), run on the same SIP data for two universes:
  dv : top 300 of the pool by 20-day dollar volume each day, prior close >= $10 (the original)
  ov : the fixed option-volume top 300, prior close >= $10 (the new one)
Caveat: the option-volume list is from late 2026, so applying it to 2016-2023 picks names with hindsight.
2024-2026 is the fairer comparison.
"""
import csv, json, math, os, re, sys, time
from datetime import date, timedelta, time as dtime
import forward as F

OUT = os.path.join(F.LOG, "optvol")
WINDOW, EXP_PAD, TOP = 40, 45, 300


def rank():
    os.makedirs(OUT, exist_ok=True)
    today = F.now_et().date()
    days = [x for x in F.trading_days(today - timedelta(days=90), today) if x < today][-WINDOW:]
    w0, w1 = days[0], days[-1]
    pool = F.load_pool()
    F.log(f"pool {len(pool)}, window {w0} to {w1}")
    vol, ncon = {s: 0 for s in pool}, {s: 0 for s in pool}
    bad_batches = 0
    for i in range(0, len(pool), 50):
        und = pool[i:i + 50]; con = {}
        for status in ("active", "inactive"):
            tok = None
            while True:
                p = dict(underlying_symbols=",".join(und), status=status, limit=10000,
                         expiration_date_gte=str(w0), expiration_date_lte=str(w1 + timedelta(days=EXP_PAD)))
                if tok: p["page_token"] = tok
                try:
                    r = F.trade("GET", "/v2/options/contracts", params=p)
                except RuntimeError as e:          # delisted pool names: drop them and retry
                    if "invalid underlying symbols:" not in str(e): raise
                    bad = set(str(e).split("invalid underlying symbols:")[1].split('"')[0].strip().split(","))
                    und = [u for u in und if u not in bad]
                    if not und: break
                    continue
                for c in r.get("option_contracts") or []: con[c["symbol"]] = c["underlying_symbol"]
                tok = r.get("next_page_token")
                if not tok: break
        syms = [c for c in con if re.fullmatch(r"[A-Z]{1,5}\d{6,7}[CP]\d{8}", c)]   # drops adjusted (post-split) contracts like 1COIN...
        for j in range(0, len(syms), 100):
            tok = None
            while True:
                p = dict(symbols=",".join(syms[j:j + 100]), timeframe="1Day", limit=10000,
                         start=F.iso(F.at_et(w0, dtime(0))), end=F.iso(F.at_et(w1, dtime(20))))   # free plan: no data newer than 15 min
                if tok: p["page_token"] = tok
                try: r = F.data("/v1beta1/options/bars", params=p)
                except RuntimeError as e:          # one bad symbol must not kill a 50-minute run
                    F.log("skipped bars batch:", str(e)[:200]); bad_batches += 1; break
                for k, bars in (r.get("bars") or {}).items():
                    u = con.get(k)
                    if u in vol: vol[u] += sum(b["v"] for b in bars if w0 <= F.et_day(b["t"]) <= w1)
                tok = r.get("next_page_token"); time.sleep(0.3)
                if not tok: break
        for c, u in con.items():
            if u in ncon: ncon[u] += 1
        F.log(f"{i + len(und)}/{len(pool)} underlyings, {len(syms)} contracts in batch")
    ranked = sorted(pool, key=lambda s: -vol[s])
    with open(f"{OUT}/optvol_all.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["rank", "symbol", "option_volume", "avg_daily_option_volume", "contracts"])
        for n, s in enumerate(ranked, 1): w.writerow([n, s, vol[s], round(vol[s] / len(days)), ncon[s]])
    with open(f"{OUT}/optvol_top300.txt", "w") as f:
        f.write(f"# Top {TOP} of gap_pool.txt by total listed-option volume (calls + puts), {w0} to {w1} "
                f"({len(days)} sessions), Alpaca daily option bars. Frozen; built by optvol.py rank.\n")
        f.write("\n".join(ranked[:TOP]) + "\n")
    F.log("skipped bars batches:", bad_batches)
    F.log("top 20:", ", ".join(f"{s} {vol[s] / len(days):,.0f}/day" for s in ranked[:20]))


# ---------------------------------------------------------------- backtest (same model as tsla_bracket.py)
COST, DTE, IV_MULT, IV_FLOOR = 0.025, 2, 1.15, 0.25
BAR_YR = (5 / 60 / 6.5) / 252
GAP, RVOL, MINPX = 0.07, 0.30, 10.0
CUT = date(2024, 1, 1)


def backtest():
    import numpy as np, pandas as pd
    from scipy.special import ndtr
    from scipy.stats import ttest_1samp, binomtest

    def bs(S, K, T, sig, call):
        T = np.maximum(T, 1e-9); sq = sig * np.sqrt(T)
        d1 = (np.log(S / K) + 0.5 * sig * sig * T) / sq; d2 = d1 - sq
        return S * ndtr(d1) - K * ndtr(d2) if call else K * ndtr(-d2) - S * ndtr(-d1)

    def option_paths(entry, sig, path, call):
        S = entry; iv = max(sig * math.sqrt(252) * IV_MULT, IV_FLOOR); T0 = DTE / 252
        prem = bs(S, S, T0, iv, call); k = np.arange(len(path)); p = path
        best, worst = (p[:, 1], p[:, 2]) if call else (p[:, 2], p[:, 1])
        f = lambda x, T: bs(S * (1 + x), S, T, iv, call) / prem - 1
        return f(p[:, 0], T0 - k * BAR_YR), f(best, T0 - (k + 1) * BAR_YR), f(worst, T0 - (k + 1) * BAR_YR), f(p[:, 3], T0 - (k + 1) * BAR_YR)

    def simulate(op, tp, sl, exit_i):
        vo, vb, vw, vc = op
        for k in range(exit_i + 1):
            if vo[k] <= sl: return vo[k] - COST
            if vo[k] >= tp: return vo[k] - COST
            if vw[k] <= sl: return sl - COST
            if vb[k] >= tp: return tp - COST
        return vc[exit_i] - COST

    os.makedirs(OUT, exist_ok=True)
    top = [l.strip() for l in open(os.path.join(F.HERE, "optvol_top300.txt")) if l.strip() and not l.startswith("#")]
    pool = sorted(set(F.load_pool()) | set(top))
    rows = []
    for i in range(0, len(pool), 100):
        b = F.bars_multi(pool[i:i + 100], "1Day", F.at_et(date(2015, 11, 1), dtime(0)), F.now_et() - timedelta(hours=1), "sip", "all")
        for k, v in b.items():
            d = pd.DataFrame(v); d["ticker"] = k; rows.append(d)
        F.log("daily bars", i + 100, "/", len(pool))
    D = pd.concat(rows).rename(columns=dict(o="Open", c="Close", v="Volume"))
    D["date"] = pd.to_datetime(D.t).dt.tz_convert("America/New_York").dt.date
    D = D[["ticker", "date", "Open", "Close", "Volume"]]
    D = D.sort_values(["ticker", "date"]); g = D.groupby("ticker")
    D["pc"] = g.Close.shift(1); D["gap"] = D.Open / D.pc - 1
    D["dv20"] = (D.Close * D.Volume).groupby(D.ticker).transform(lambda x: x.rolling(20).mean().shift(1))
    D["v20"] = g.Volume.transform(lambda x: x.rolling(20).mean().shift(1))
    D["sig"] = g.Close.transform(lambda x: x.pct_change().rolling(20).std().shift(1))
    D = D.dropna(subset=["pc", "dv20", "sig"])
    D["rank"] = D.groupby("date").dv20.rank(ascending=False)
    D["dv"] = (D["rank"] <= 300) & (D.pc >= MINPX)
    D["ov"] = D.ticker.isin(set(top)) & (D.pc >= MINPX)
    C = D[(D.dv | D.ov) & (D.gap.abs() >= GAP) & (D.date < F.now_et().date())]   # today: SIP not 15 min old yet
    F.log(f"candidates {len(C)} on {C.date.nunique()} days")
    rows = []
    for n, (day, gr) in enumerate(C.groupby("date")):
        b = F.bars_multi(list(gr.ticker), "5Min", F.at_et(day, dtime(9, 30)), F.at_et(day, dtime(11, 30)), "sip", "all")
        for r in gr.itertuples():
            v = b.get(r.ticker)
            if not v: continue
            x = pd.DataFrame(v); x.index = pd.to_datetime(x.t).dt.tz_convert("America/New_York").dt.strftime("%H:%M")
            if not {"09:30", "09:35", "09:40"} <= set(x.index): continue
            path = x.loc[[h for h in x.index if "09:45" <= h <= "11:25"]]
            if len(path) < 18: continue
            o, entry = x.loc["09:30", "o"], x.loc["09:40", "c"]
            m15 = entry / o - 1; dirn = 1 if r.gap > 0 else -1
            P = path[["o", "h", "l", "c"]].values / entry - 1
            pnl = float(simulate(option_paths(entry, r.sig, P, dirn > 0), 0.50, -0.30, len(P) - 1))
            rows.append(dict(ticker=r.ticker, date=day, gap=r.gap, m15=m15, rvol=x.loc[["09:30", "09:35", "09:40"], "v"].sum() / r.v20,
                             dv=r.dv, ov=r.ov, agree=(m15 > 0) == (dirn > 0), pnl=pnl, hit=(path.c.iloc[-1] / entry - 1) * dirn > 0))
        if n % 200 == 0: F.log("intraday days", n)
    B = pd.DataFrame(rows); B.to_csv(f"{OUT}/candidates.csv", index=False)
    out, trades = [], []
    for uni in ("dv", "ov"):
        s = B[B[uni] & (B.gap.abs() >= GAP) & (B.rvol >= RVOL) & B.agree].copy()
        s["score"] = s.gap.abs() * s.rvol
        t = s.sort_values("score", ascending=False).groupby("date").head(1).sort_values("date")
        trades.append(t.assign(universe=uni))
        for per, X in (("2016-23", t[t.date < CUT]), ("2024-26", t[t.date >= CUT])):
            months = ((date(2023, 12, 31) - date(2016, 1, 1)).days if per == "2016-23" else (B.date.max() - CUT).days) / 30.44
            n = len(X)
            out.append(dict(universe=uni, period=per, trades=n, per_month=round(n / months, 1),
                            win=round((X.pnl > 0).mean(), 3), avg=round(X.pnl.mean(), 4),
                            p_avg=round(ttest_1samp(X.pnl, 0).pvalue, 3) if n > 2 else None,
                            hit=round(X.hit.mean(), 3), sum_pnl=round(X.pnl.sum(), 2)))
    R = pd.DataFrame(out); print(R.to_string(index=False))
    R.to_csv(f"{OUT}/backtest_summary.csv", index=False)
    pd.concat(trades).to_csv(f"{OUT}/backtest_trades.csv", index=False)
    T = pd.concat(trades)
    same = T.pivot_table(index="date", columns="universe", values="ticker", aggfunc="first")
    print("days both trade:", int(same.notna().all(axis=1).sum()), "same pick:", int((same.dv == same.ov).sum()))


if __name__ == "__main__":
    {"rank": rank, "backtest": backtest}[sys.argv[1]]()

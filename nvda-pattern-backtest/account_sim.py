"""
$1,000 account, all-in each trade with compounding, whole option contracts only.

Each day at most one trade: the TSLA candle rule (11+ of 15) if it fires and one contract is
affordable, otherwise the gap + volume top pick if affordable, otherwise nothing.
Contract cost uses REAL (unadjusted) share prices: modelled ATM 2-day premium x 100.
Gap trades are also re-run with option prices at 1.5x and 2x the modelled IV (cost and P&L both).
Each calendar year starts fresh at $1,000. Also a Monte Carlo: 10,000 one-year paths resampled
from the 2016-23 and 2024-26 trade pools.

Needs: results/gap_trades.csv (gap_scan.py run), data_gap/daily.pkl, data_tsla_oos/ + data_liquid/.
Usage: python account_sim.py
"""
import os, math, numpy as np, pandas as pd
import tsla_bracket as tb, gap_scan as gs
HERE = os.path.dirname(os.path.abspath(__file__))
START, FLOOR = 1000.0, 600.0

def tsla_trades():
    D = tb.load(); D = D[D.n1 == 15]; S = D[(D.up >= 11) | (D.dn >= 11)].copy(); S["call"] = S.up >= 11
    S["pnl"] = [tb.simulate(tb.option_paths(r, r.call), 0.5, -0.3, len(r.path) - 1, None)[0] for r in S.itertuples()]
    return pd.DataFrame(dict(date=S.date, ticker="TSLA", call=S.call, entry=S.entry, sig=S.sig, pnl=S.pnl, p15=S.pnl, p20=S.pnl))

def raw_factor(tickers):
    """Split factor (raw price / split-adjusted price) per trade day, from Yahoo split history.
    Dividend adjustment is ignored (a few % at most)."""
    import yfinance as yf
    f = f"{HERE}/data_gap/splits.pkl"
    if not os.path.exists(f):
        sp = {}
        for t in sorted(tickers):
            try: x = yf.Ticker(t).splits; sp[t] = [(d.date(), float(v)) for d, v in x.items() if v > 0]
            except Exception: sp[t] = []
        pd.to_pickle(sp, f)
    sp = pd.read_pickle(f)
    def factor(t, d):
        return float(np.prod([v for sd, v in sp.get(t, []) if sd > d])) if sp.get(t) else 1.0
    return factor

def _unused_alpaca_raw(tickers):
    f = f"{HERE}/data_gap/daily_raw.pkl"
    if not os.path.exists(f):
        s = gs.session(); rows = []
        tl = sorted(tickers)
        for i in range(0, len(tl), 100):
            b = gs.get_multi(s, [x.replace("-", ".") for x in tl[i:i+100]], "1Day", "2015-12-01", "2026-11-20T00:00:00Z", adj="raw")
            for k, v in b.items():
                d = pd.DataFrame(v)[["t", "o"]]; d["ticker"] = k.replace(".", "-"); rows.append(d)
        R = pd.concat(rows); R["date"] = pd.to_datetime(R.t).dt.tz_convert("America/New_York").dt.date
        R.rename(columns={"o": "raw_open"})[["ticker", "date", "raw_open"]].to_pickle(f)
    R = pd.read_pickle(f)
    A = pd.read_pickle(f"{HERE}/data_gap/daily.pkl")[["ticker", "date", "Open"]]
    M = R.merge(A, on=["ticker", "date"]); M["factor"] = M.raw_open / M.Open
    return M[["ticker", "date", "factor"]]

def contract_cost(r, k):
    S = r.entry * r.factor; iv = max(r.sig * k * math.sqrt(252) * tb.IV_MULT, tb.IV_FLOOR)
    return 100 * tb.bs(S, S, tb.DTE / 252, iv, r.call)

def build():
    G = pd.read_csv(f"{HERE}/results/gap_trades.csv", parse_dates=["date"]); G["date"] = G.date.dt.date; G["call"] = G.dir > 0
    T = tsla_trades()
    X = pd.concat([T.assign(rule="tsla"), G.rename(columns={"pnl_iv1.5": "p15", "pnl_iv2.0": "p20"})[["date", "ticker", "call", "entry", "sig", "pnl", "p15", "p20"]].assign(rule="gap")])
    fac = raw_factor(set(X.ticker))
    X["factor"] = [fac(t, d) for t, d in zip(X.ticker, X.date)]
    for k in (1.0, 1.5, 2.0):
        X[{1.0: "c10", 1.5: "c15", 2.0: "c20"}[k]] = [contract_cost(r, k if r.rule == "gap" else 1.0) for r in X.itertuples()]
    return X.sort_values(["date", "rule"], ascending=[True, False]).reset_index(drop=True)   # tsla before gap

def pick_pnl(r, k):
    return {1.0: r.pnl, 1.5: r.p15, 2.0: r.p20}[k]

def run_year(X, k):
    bal, peak, mdd, streak, worst_streak, n, skipped, hit_floor, path = START, START, 0.0, 0, 0, 0, 0, False, []
    for day, g in X.groupby("date", sort=True):
        took = False
        for r in g.itertuples():
            c = getattr(r, {1.0: "c10", 1.5: "c15", 2.0: "c20"}[k]); q = int(bal // c) if c > 0 else 0
            if q < 1: skipped += 1; continue
            p = pick_pnl(r, k)
            bal += q * c * p; n += 1; took = True
            streak = streak + 1 if p < 0 else 0; worst_streak = max(worst_streak, streak)
            break
        peak = max(peak, bal); mdd = min(mdd, bal / peak - 1); hit_floor |= bal < FLOOR
        path.append((day, bal))
    return dict(end=bal, trades=n, skipped=skipped, max_dd=mdd, worst_streak=worst_streak, below_600=hit_floor), path

if __name__ == "__main__":
    X = build(); X.to_csv(f"{HERE}/results/account_trades.csv", index=False)
    rows, paths = [], {}
    for k in (1.0, 1.5, 2.0):
        for y in range(2016, 2027):
            st, p = run_year(X[pd.to_datetime(X.date).dt.year == y], k)
            rows.append(dict(gap_option_cost=f"{k}x", year=y, **st)); paths[(k, y)] = p
    R = pd.DataFrame(rows); R["end"] = R.end.round(0); R["max_dd"] = R.max_dd.round(3)
    pd.set_option("display.width", 200); print(R.to_string(index=False)); R.to_csv(f"{HERE}/results/account_by_year.csv", index=False)
    # Monte Carlo: one-year paths resampled day by day from each period's trading days
    rng = np.random.default_rng(0); mc = []
    for per, lo, hi in [("2016-23", 2016, 2023), ("2024-26", 2024, 2026)]:
        Y = X[(pd.to_datetime(X.date).dt.year >= lo) & (pd.to_datetime(X.date).dt.year <= hi)]
        days = list(Y.groupby("date")); ndays = round(len(days) / (hi - lo + 1 if hi < 2026 else 2.9))
        for k in (1.0, 1.5, 2.0):
            ends, floors = [], []
            for _ in range(10000):
                idx = rng.integers(0, len(days), ndays); bal = START; low = START
                for i in idx:
                    g = days[i][1]
                    for r in g.itertuples():
                        c = getattr(r, {1.0: "c10", 1.5: "c15", 2.0: "c20"}[k]); q = int(bal // c)
                        if q < 1: continue
                        p = pick_pnl(r, k)
                        bal += q * c * p; break
                    low = min(low, bal)
                ends.append(bal); floors.append(low < FLOOR)
            e = np.array(ends)
            mc.append(dict(pool=per, gap_option_cost=f"{k}x", trade_days_per_year=ndays, median_end=round(np.median(e)), p10_end=round(np.percentile(e, 10)),
                           p90_end=round(np.percentile(e, 90)), chance_below_600=round(np.mean(floors), 3), chance_lose_money=round(np.mean(e < START), 3)))
    M = pd.DataFrame(mc); print(M.to_string(index=False)); M.to_csv(f"{HERE}/results/account_montecarlo.csv", index=False)
    pd.to_pickle(paths, f"{HERE}/data_gap/account_paths.pkl")

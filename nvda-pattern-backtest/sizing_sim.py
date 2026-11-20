"""
$10,000 account: compare position sizes (fraction of current account per trade), whole contracts,
compounding. Portfolios: gap rule alone, and gap rule + TSLA candle rule (TSLA first, max 1 trade/day).
Gap-trade option prices at modelled, 1.5x and 2x IV. Uses results/account_trades.csv (account_sim.py).

Per year (fresh $10k each Jan) and a Monte Carlo of 10,000 one-year paths resampled from the
2024-26 trade days (and 2016-23 for comparison).
Usage: python sizing_sim.py
"""
import os, numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
START, FLOOR = 10000.0, 6000.0
FRACS = [0.05, 0.10, 0.15, 0.20, 0.30, 0.50, 1.00]
COST = {1.0: ("c10", "pnl"), 1.5: ("c15", "p15"), 2.0: ("c20", "p20")}

def days_arrays(X, k):
    """list of per-day candidate arrays [(cost, pnl), ...] in priority order"""
    c, p = COST[k]
    return [g[[c, p]].values for _, g in X.groupby("date", sort=True)]

def run(days, frac, rng=None, n=None):
    bal, peak, mdd, low, trades, skipped = START, START, 0.0, START, 0, 0
    seq = days if rng is None else [days[i] for i in rng.integers(0, len(days), n)]
    for d in seq:
        for cost, pnl in d:
            q = int(bal * frac // cost)
            if q < 1: skipped += 1; continue
            bal += q * cost * pnl; trades += 1; break
        peak = max(peak, bal); mdd = min(mdd, bal / peak - 1); low = min(low, bal)
    return bal, mdd, low, trades, skipped

if __name__ == "__main__":
    X = pd.read_csv(f"{HERE}/results/account_trades.csv", parse_dates=["date"])
    X = X.sort_values(["date", "rule"], ascending=[True, False])
    ports = {"gap only": X[X.rule == "gap"], "gap + TSLA": X}
    yr, mc = [], []
    rng = np.random.default_rng(0)
    for pname, P in ports.items():
        for k in (1.0, 1.5, 2.0):
            for f in FRACS:
                for y in range(2016, 2027):
                    b, dd, low, t, s = run(days_arrays(P[P.date.dt.year == y], k), f)
                    yr.append(dict(portfolio=pname, option_cost=f"{k}x", frac=f, year=y, end=round(b), max_dd=round(dd, 3), low=round(low), trades=t, skipped=s))
                for per, lo, hi, yrs in [("2016-23", 2016, 2023, 8.0), ("2024-26", 2024, 2026, 2.9)]:
                    D = days_arrays(P[(P.date.dt.year >= lo) & (P.date.dt.year <= hi)], k)
                    n = round(len(D) / yrs)
                    res = np.array([run(D, f, rng, n)[:3] for _ in range(4000)])
                    e = res[:, 0]
                    mc.append(dict(portfolio=pname, pool=per, option_cost=f"{k}x", frac=f, trade_days_per_year=n,
                                   median_end=round(np.median(e)), p10=round(np.percentile(e, 10)), p90=round(np.percentile(e, 90)),
                                   median_max_dd=round(np.median(res[:, 1]), 3), chance_below_6k=round(np.mean(res[:, 2] < FLOOR), 3),
                                   chance_loss=round(np.mean(e < START), 3)))
            print(pname, k, "done", flush=True)
    Y = pd.DataFrame(yr); M = pd.DataFrame(mc)
    Y.to_csv(f"{HERE}/results/sizing_by_year.csv", index=False); M.to_csv(f"{HERE}/results/sizing_montecarlo.csv", index=False)
    pd.set_option("display.width", 250)
    print(M[M.pool == "2024-26"].to_string(index=False))
    print(M[M.pool == "2016-23"].to_string(index=False))

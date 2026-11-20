"""
TSLA candle rule with tuned exits, calls and puts tuned separately.

Signal (frozen): more than 10 of the 15 one-minute candles 09:30-09:44 closed up -> buy ATM call
at 09:45; more than 10 closed down -> buy ATM put. Option model as in momentum.py
(Black-Scholes, 2 trading days to expiry, IV = 1.15x trailing 20d vol, min 25%, 2.5% cost,
time decay bar by bar, gap-through stops fill at the bar open).

Exit grid, per side: take-profit x stop x time exit x trailing stop.
Tuned on 2016-2022 (train), then the chosen settings are scored once on 2023-2026 (validation).

Data: data_tsla_oos/ (2016 -> Oct 2024) and data_liquid/ (Oct 2024 -> Nov 2026), both from
fetch_alpaca.py. Usage:  python tsla_bracket.py
"""
import os, math, itertools
import numpy as np, pandas as pd
from scipy.special import ndtr
from scipy.stats import ttest_1samp, binomtest

HERE = os.path.dirname(os.path.abspath(__file__))
COST, DTE, IV_MULT, IV_FLOOR = 0.025, 2, 1.15, 0.25
BAR_YR = (5 / 60 / 6.5) / 252
EXITS = ["11:30", "12:30", "14:00", "15:45"]
TPS = [0.30, 0.50, 0.75, 1.00, np.inf]
SLS = [-0.20, -0.30, -0.40, -0.50, -np.inf]
TRAILS = [None, 0.20, 0.30, 0.50]          # give back this much of the option premium from its peak
SPLIT = pd.Timestamp("2023-01-01").date()

def bs(S, K, T, sig, call):
    T = np.maximum(T, 1e-9); sq = sig*np.sqrt(T)
    d1 = (np.log(S/K) + 0.5*sig*sig*T)/sq; d2 = d1 - sq
    return S*ndtr(d1) - K*ndtr(d2) if call else K*ndtr(-d2) - S*ndtr(-d1)

def read(folder):
    d = pd.read_csv(f"{HERE}/{folder}/TSLA_1d.csv", index_col=0, parse_dates=True); d.index = d.index.date
    b = pd.read_csv(f"{HERE}/{folder}/TSLA_a5m.csv", index_col=0)
    m = pd.read_csv(f"{HERE}/{folder}/TSLA_a1m.csv", index_col=0)
    for x in (b, m):
        x.index = pd.to_datetime(x.index, utc=True).tz_convert("America/New_York")
    return d, b, m

def load():
    parts = [read("data_tsla_oos"), read("data_liquid")]
    d = pd.concat([p[0] for p in parts]); d = d[~d.index.duplicated()].sort_index()
    b = pd.concat([p[1] for p in parts]); b = b[~b.index.duplicated()].sort_index()
    m = pd.concat([p[2] for p in parts]); m = m[~m.index.duplicated()].sort_index()
    sig = d["Close"].pct_change().rolling(20).std().shift(1)
    m["date"] = m.index.date
    cnt = m.groupby("date").apply(lambda g: pd.Series(dict(n=len(g), up=(g.Close > g.Open).sum(), dn=(g.Close < g.Open).sum())))
    b["date"], b["hm"] = b.index.date, b.index.strftime("%H:%M")
    rows = []
    for day, g in b.groupby("date"):
        if day not in sig.index or pd.isna(sig[day]) or day not in cnt.index: continue
        g = g.set_index("hm")
        if "09:30" not in g.index or "09:40" not in g.index: continue
        path = g.loc[[h for h in g.index if "09:45" <= h <= "15:40"], ["Open", "High", "Low", "Close"]]
        if len(path) < 70: continue                       # skip half days / gaps
        o, entry = g.loc["09:30", "Open"], g.loc["09:40", "Close"]
        c = cnt.loc[day]
        rows.append(dict(date=day, entry=entry, sig=sig[day], m15=entry/o - 1, n1=c.n, up=c.up, dn=c.dn,
                         hm=list(path.index), path=path.values/entry - 1))
    return pd.DataFrame(rows)

def option_paths(r, call):
    """Option return at each bar's open / best / worst / close, with decay."""
    S = r.entry; iv = max(r.sig*math.sqrt(252)*IV_MULT, IV_FLOOR); T0 = DTE/252
    prem = bs(S, S, T0, iv, call)
    k = np.arange(len(r.path))
    p = r.path; best, worst = (p[:, 1], p[:, 2]) if call else (p[:, 2], p[:, 1])
    f = lambda x, T: bs(S*(1+x), S, T, iv, call)/prem - 1
    return f(p[:, 0], T0 - k*BAR_YR), f(best, T0 - (k+1)*BAR_YR), f(worst, T0 - (k+1)*BAR_YR), f(p[:, 3], T0 - (k+1)*BAR_YR)

def simulate(op, tp, sl, exit_i, trail):
    vo, vb, vw, vc = op
    peak = 0.0
    for k in range(exit_i + 1):
        stop = sl if trail is None else max(sl, peak - trail)
        if vo[k] <= stop: return vo[k] - COST, "SL"
        if vo[k] >= tp:   return vo[k] - COST, "TP"
        if vw[k] <= stop: return stop - COST, "SL"
        if vb[k] >= tp:   return tp - COST, "TP"
        peak = max(peak, vb[k])
    return vc[exit_i] - COST, "TIME"

def score(T, cfg):
    tp, sl, ex, trail = cfg
    res = [simulate(r.op, tp, sl, r.exit_idx[ex], trail) for r in T.itertuples()]
    return np.array([x[0] for x in res]), [x[1] for x in res]

def fmt(c):
    tp, sl, ex, tr = c
    return f"TP {'none' if np.isinf(tp) else f'+{tp:.0%}'} / SL {'none' if np.isinf(sl) else f'{sl:.0%}'} / exit {ex} / trail {'none' if tr is None else f'{tr:.0%}'}"

def summ(p, ex, label):
    n = len(p)
    return dict(set=label, trades=n, win=round((p > 0).mean(), 3), avg_pnl=round(p.mean(), 4), median=round(np.median(p), 4),
                p_pnl=round(ttest_1samp(p, 0).pvalue, 3) if n > 2 else None,
                tp=round(np.mean([e == "TP" for e in ex]), 2), sl=round(np.mean([e == "SL" for e in ex]), 2))

if __name__ == "__main__":
    D = load()
    D = D[D.n1 == 15].reset_index(drop=True)
    print("days", len(D), D.date.min(), "->", D.date.max())

    # 1) do down moves trend longer than up moves? (all days + signal days, 09:45 -> exit, vol-scaled)
    trend = []
    for name, mask in [("all days, first 15 min up", D.m15 > 0), ("all days, first 15 min down", D.m15 < 0),
                       ("signal: 11+ up candles", D.up >= 11), ("signal: 11+ down candles", D.dn >= 11)]:
        sub = D[mask]; dirn = np.sign(sub.m15.values) if "all" in name else (1 if "up" in name else -1)
        row = dict(set=name, days=len(sub))
        for ex in EXITS:
            mv = np.array([p[[j for j, h in enumerate(hm) if h < ex][-1] if ex != "15:45" else -1, 3] for p, hm in zip(sub.path, sub.hm)]) * dirn
            row[f"cont_{ex}"] = round((mv > 0).mean(), 3)
            row[f"move_{ex}_bp"] = round(mv.mean()*1e4, 1)
        trend.append(row)
    TR = pd.DataFrame(trend); print(TR.to_string(index=False)); TR.to_csv(f"{HERE}/results/tsla_trend_by_side.csv", index=False)

    # 2) grid, calls and puts separately, train 2016-2022 -> validate 2023-2026
    S = D[(D.up >= 11) | (D.dn >= 11)].copy()
    S["call"] = S.up >= 11
    S["op"] = [option_paths(r, r.call) for r in S.itertuples()]
    S["exit_idx"] = [{ex: max(j for j, h in enumerate(hm) if h < ex) if ex != "15:45" else len(hm)-1 for ex in EXITS} for hm in S.hm]
    grid = list(itertools.product(TPS, SLS, EXITS, TRAILS))
    base = (0.50, -0.30, "11:30", None)
    out, chosen = [], {}
    for side, m in [("calls", S.call), ("puts", ~S.call)]:
        tr, va = S[m & (S.date < SPLIT)], S[m & (S.date >= SPLIT)]
        G = []
        for cfg in grid:
            p, _ = score(tr, cfg); G.append(dict(side=side, cfg=fmt(cfg), train_avg=p.mean(), train_win=(p > 0).mean(), _c=cfg))
        G = pd.DataFrame(G).sort_values("train_avg", ascending=False)
        G.drop(columns="_c").round(4).to_csv(f"{HERE}/results/tsla_bracket_grid_{side}.csv", index=False)
        best = G.iloc[0]._c; chosen[side] = best
        # also how many of the top-20 train configs stay positive on validation
        top = [score(va, c)[0].mean() for c in G._c.iloc[:20]]
        print(side, "train n", len(tr), "val n", len(va), "| top-20 train configs positive on validation:", sum(x > 0 for x in top), "/ 20")
        for lab, cfg in [("baseline +50/-30/11:30", base), ("tuned: " + fmt(best), best)]:
            for per, T in [("train 2016-22", tr), ("validation 2023-26", va)]:
                p, ex = score(T, cfg); out.append(summ(p, ex, f"{side} | {lab} | {per}"))
    R = pd.DataFrame(out); pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 120)
    print(R.to_string(index=False)); R.to_csv(f"{HERE}/results/tsla_bracket_summary.csv", index=False)

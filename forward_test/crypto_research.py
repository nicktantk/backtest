"""
Event study for the crypto jump rule on Alpaca 1-minute bars (no keys needed for crypto data, but they are used
if set). Answers: after a 15-minute jump on heavy volume, does price keep going (momentum) or snap back
(reversal), and does that hold out of sample?

  python crypto_research.py [days=60] [out_dir=log/research]

For each coin: r15 = close / close 15 min earlier - 1; sd = std of non-overlapping 15-min returns over the
prior 24h; rvol = last-15-min volume / average 15-min volume over the prior 24h; m5 = last-5-min move.
Event: |r15| >= max(k*sd, 0.6%) and rvol >= v (and, for 'cont', m5 has the jump's sign), at most 1 per coin
per hour. Entry at the NEXT bar's open (you can't trade the bar that triggered it). Forward returns at 5, 15,
45 and 120 min, signed in the jump's direction (positive = momentum). Bracket P&L uses the live rule's
TP +1.0% / SL -0.6% / 45 min on bar highs and lows, stop first when a bar touches both.
Costs: 0.15% fee each side (Alpaca's paper buy fee seen in the coin) + 1 bp half-spread each side = 0.32% a round trip.
Split: the first 2/3 of days is in-sample (IS), the last 1/3 is out-of-sample (OOS). Variants are picked on IS only.
"""
import json, os, sys, time
from datetime import datetime, timedelta, timezone
import numpy as np, pandas as pd, requests

SYMS = ["BTC/USD", "ETH/USD", "SOL/USD", "XRP/USD", "DOGE/USD", "AVAX/USD", "LINK/USD", "LTC/USD"]
COST = 2 * (0.0015 + 0.0001)
TP, SL, HOLD = 0.010, -0.006, 45
H = (5, 15, 45, 120)
S = requests.Session()
k, s_ = os.environ.get("ALPACA_API_KEY_ID", "").strip(), os.environ.get("ALPACA_API_SECRET_KEY", "").strip()
if k: S.headers.update({"APCA-API-KEY-ID": k, "APCA-API-SECRET-KEY": s_})


def fetch(sym, start, end):
    out, tok = [], None
    while True:
        p = {"symbols": sym, "timeframe": "1Min", "limit": 10000, "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "end": end.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if tok: p["page_token"] = tok
        for i in range(5):
            r = S.get("https://data.alpaca.markets/v1beta3/crypto/us/bars", params=p, timeout=60)
            if r.status_code == 200: break
            time.sleep(3 * (i + 1))
        r.raise_for_status(); j = r.json()
        out += (j.get("bars") or {}).get(sym) or []
        tok = j.get("next_page_token")
        if not tok: break
    df = pd.DataFrame(out)
    df["t"] = pd.to_datetime(df["t"], utc=True)
    df = df.set_index("t")[["o", "h", "l", "c", "v"]].astype(float)
    full = pd.date_range(df.index[0], df.index[-1], freq="1min")      # crypto bars are missing in quiet minutes
    df = df.reindex(full)
    df["v"] = df["v"].fillna(0); df["c"] = df["c"].ffill()
    for c in ("o", "h", "l"): df[c] = df[c].fillna(df["c"])
    return df


def features(df):
    c, v = df["c"], df["v"]
    f = pd.DataFrame(index=df.index)
    f["r15"] = c / c.shift(15) - 1
    f["m5"] = c / c.shift(5) - 1
    f["v15"] = v.rolling(15).sum()
    nonov = f["r15"].shift(15)                                         # 15-min returns ending before the window
    f["sd"] = nonov.rolling(1440).std() * 1.0                          # rolling over all offsets ~ std of 15-min returns
    f["av15"] = f["v15"].shift(15).rolling(1440).mean()
    f["rvol"] = f["v15"] / f["av15"]
    f["sig"] = f["r15"] / f["sd"]
    o = df["o"].shift(-1)                                              # entry at next bar's open
    for h in H: f[f"fwd{h}"] = c.shift(-h) / o - 1
    f["entry"] = o
    return f


def bracket(df, i, d):
    """Long-only live rule is d=+1; for d=-1 the mirror (short) is reported as a hypothetical."""
    e = df["o"].iat[i + 1]
    hi, lo, cl = df["h"].values, df["l"].values, df["c"].values
    for j in range(i + 1, min(i + 1 + HOLD, len(df))):
        best = (hi[j] / e - 1) if d > 0 else (1 - lo[j] / e)
        worst = (lo[j] / e - 1) if d > 0 else -(hi[j] / e - 1)
        if worst <= SL: return SL, "SL"
        if best >= TP: return TP, "TP"
    j = min(i + HOLD, len(df) - 1)
    return (cl[j] / e - 1) * d, "TIME"


def events(df, f, k, v, cont, cool=60):
    ok = (f["r15"].abs() >= np.maximum(k * f["sd"], 0.006)) & (f["rvol"] >= v) & f["sd"].notna()
    if cont: ok &= np.sign(f["m5"]) == np.sign(f["r15"])
    idx, last = [], None
    pos = np.flatnonzero(ok.values)
    for p in pos:
        if p + 1 + max(H) >= len(df): break
        if last is not None and p - last < cool: continue
        idx.append(p); last = p
    return idx


def stats(x):
    x = np.asarray(x, float)
    if len(x) < 2: return dict(n=len(x), mean=float(x.mean()) if len(x) else None, t=None, hit=None)
    return dict(n=len(x), mean=round(float(x.mean()), 5), t=round(float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))), 2),
                hit=round(float((x > 0).mean()), 3))


def main(days=60, out="log/research"):
    os.makedirs(out, exist_ok=True)
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start = end - timedelta(days=days + 1)
    split = end - timedelta(days=days / 3)
    data = {}
    for s in SYMS:
        try:
            df = fetch(s, start, end); data[s] = (df, features(df)); print(s, len(df), "bars", flush=True)
        except Exception as e:
            print(s, "fetch failed", e, flush=True)
    rows = []
    for kk in (2.0, 3.0, 4.0):
        for vv in (2.0, 3.0, 5.0):
            for cont in (False, True):
                ev = []
                for s, (df, f) in data.items():
                    for p in events(df, f, kk, vv, cont):
                        d = 1 if f["r15"].iat[p] > 0 else -1
                        b, why = bracket(df, p, d)
                        r = dict(sym=s, t=df.index[p], dir=d, sig=f["sig"].iat[p], rvol=f["rvol"].iat[p],
                                 oos=df.index[p] >= split, bracket=b, exit=why)
                        for h in H: r[f"fwd{h}"] = f[f"fwd{h}"].iat[p] * d        # + = continues in jump direction
                        ev.append(r)
                E = pd.DataFrame(ev)
                for d in (1, -1):
                    for part in ("IS", "OOS"):
                        sub = E[(E["dir"] == d) & (E["oos"] == (part == "OOS"))] if len(E) else E
                        row = dict(k=kk, rvol=vv, cont=cont, dir="up" if d > 0 else "down", part=part, n=len(sub),
                                   per_day=round(len(sub) / (days * (2 / 3 if part == "IS" else 1 / 3)), 2))
                        for h in H:
                            st = stats(sub[f"fwd{h}"]) if len(sub) else {}
                            row[f"fwd{h}_mean"] = st.get("mean"); row[f"fwd{h}_t"] = st.get("t")
                        bs = stats(sub["bracket"] - COST) if len(sub) else {}
                        row.update(bracket_net_mean=bs.get("mean"), bracket_net_t=bs.get("t"), bracket_hit=bs.get("hit"))
                        rows.append(row)
                if (kk, vv, cont) == (3.0, 3.0, True) and len(E):
                    E.to_csv(os.path.join(out, "events_live_rule.csv"), index=False)
    R = pd.DataFrame(rows)
    R.to_csv(os.path.join(out, "grid.csv"), index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    cols = ["k", "rvol", "cont", "dir", "part", "n", "per_day", "fwd5_mean", "fwd15_mean", "fwd45_mean", "fwd45_t",
            "fwd120_mean", "fwd120_t", "bracket_net_mean", "bracket_net_t", "bracket_hit"]
    txt = f"Crypto jump event study, {days} days to {end:%Y-%m-%d %H:%M} UTC, OOS from {split:%Y-%m-%d %H:%M}\n" \
          f"fwd = return from next-bar open in the jump's direction (+ = momentum, - = reversal), before costs.\n" \
          f"bracket_net = live TP/SL/45-min rule after {COST:.2%} round-trip cost (down rows = hypothetical short).\n\n" \
          + R[cols].to_string(index=False)
    open(os.path.join(out, "summary.txt"), "w").write(txt)
    print(txt)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 60, sys.argv[2] if len(sys.argv) > 2 else "log/research")

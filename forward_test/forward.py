"""
Paper forward test of the gap + heavy volume rule from the backtest (nvda-pattern-backtest, PR #2).

  Gap rule (gap_scan.py, frozen gap >= 7%, rvol >= 0.30): universe = the fixed top 300 stocks by
    option volume (optvol_top300.txt, built once by optvol.py rank), prior close >= $10.
    gap  = today's open / prior close - 1, |gap| >= 7%
    rvol = 09:30-09:44 volume / average DAILY volume of the prior 20 sessions, >= 0.30
           (a normal first 15 min is ~4-9% of a day, so 0.30 is ~3-7x normal)
    the 09:30 -> 09:45 move has the same sign as the gap; rank by |gap| x rvol, top 1.
    Gap up: buy calls; gap down: buy puts.
  Size: whole contracts worth up to 10% of paper account equity; skipped if one contract costs more.
  TSLA candle count (11+ of 15 one-minute candles 09:30-09:44, plus 9+ / 12+) is logged as a shadow
  signal only, with no orders, and evaluated the next morning from option bars.

  Contract: nearest expiry at least 2 trading days out (the backtest modelled 2 trading days),
  delta closest to 0.50. Skipped if the spread is > 10% of the mid. Entry: limit at mid, raised each
  minute to at most mid + 1/4 spread, until 09:50.
  Exit: +50% / -30% on the option mid vs the fill, polled every 10 s, else sell at 11:30 ET.

Commands: cron | run | evaluate | check | summary [--since YYYY-MM-DD] | telegram-test
Env: ALPACA_API_KEY_ID, ALPACA_API_SECRET_KEY (paper), optional TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
     ALPACA_STOCK_FEED (iex default, sip with a paid data plan), ALPACA_OPTIONS_FEED (indicative / opra).
Only ever trades on paper-api.alpaca.markets.
"""
import csv, json, math, os, sys, time, traceback
from datetime import date, datetime, timedelta, time as dtime
from zoneinfo import ZoneInfo
import requests

ET, UTC = ZoneInfo("America/New_York"), ZoneInfo("UTC")
TRADE_URL = "https://paper-api.alpaca.markets"     # PAPER ONLY. Never change to api.alpaca.markets.
DATA_URL = "https://data.alpaca.markets"
assert TRADE_URL == "https://paper-api.alpaca.markets", "this forward test must only run on paper"

TSLA_N, TSLA_SHADOW = 11, (9, 12)
GAP_MIN, RVOL_MIN, TOPN, MINPX = 0.07, 0.30, 300, 10.0
TP, SL = 0.50, -0.30
SIZE_PCT = 0.10                    # each trade buys whole contracts worth up to 10% of paper equity; skipped if 1 contract costs more
EXIT_AT, ENTRY_GIVE_UP, POLL_S = dtime(11, 30), dtime(9, 50), 10
SPREAD_MAX = 0.10          # skip the trade if (ask - bid) / mid is wider than this
ENTRY_STEPS = (0.0, 0.25, 0.5)  # limit = mid + step x half-spread; never pays more than mid + 1/4 of the spread
OPT_FEED = os.environ.get("ALPACA_OPTIONS_FEED", "indicative")
STOCK_FEED = os.environ.get("ALPACA_STOCK_FEED", "iex")
MIN_DTE = 2
MODEL_DTE, IV_MULT, IV_FLOOR, MODEL_COST = 2, 1.15, 0.25, 0.025

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "log")
DAYS = os.path.join(LOG, "days.jsonl")

S = requests.Session()
S.headers.update({"APCA-API-KEY-ID": os.environ.get("ALPACA_API_KEY_ID", "").strip(),     # pasted secrets often
                  "APCA-API-SECRET-KEY": os.environ.get("ALPACA_API_SECRET_KEY", "").strip()})  # end in a newline


# ---------------------------------------------------------------- helpers
def now_et(): return datetime.now(ET)
def at_et(d, t): return datetime.combine(d, t, tzinfo=ET)
def iso(dt): return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
def et_hm(ts): return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ET).strftime("%H:%M")
def et_day(ts): return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ET).date()
def log(*a): print(now_et().strftime("%H:%M:%S"), *a, flush=True)

def tg(text):
    """Telegram message; silently skipped when the bot secrets are not set."""
    tok, chat = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip(), (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    log("TG:", text.replace("\n", " | "))
    if not tok or not chat: return
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          json={"chat_id": chat, "text": text, "disable_web_page_preview": True}, timeout=15)
        log("telegram", r.status_code, "ok" if r.ok else r.text[:200])
    except Exception as e:
        log("telegram failed", e)

def req(method, url, ok404=False, **kw):
    for i in range(5):
        try:
            r = S.request(method, url, timeout=30, **kw)
            if r.status_code == 404 and ok404: return None
            if r.status_code in (429, 500, 502, 503, 504): raise requests.HTTPError(f"{r.status_code} {r.text[:200]}")
            if r.status_code >= 400: raise RuntimeError(f"{method} {url} -> {r.status_code} {r.text[:300]}")
            return r.json() if r.text else {}
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            if i == 4: raise
            log("retry", method, url, e); time.sleep(2 * (i + 1))

def trade(method, path, **kw): return req(method, TRADE_URL + path, **kw)
def data(path, **kw): return req("GET", DATA_URL + path, **kw)

def sleep_until(dt):
    while (s := (dt - now_et()).total_seconds()) > 0: time.sleep(min(s, 30))

def tick_round(px, up, coarse=False):
    """Penny-program options trade in $0.01 under $3 and $0.05 above; others in $0.05 / $0.10 (coarse=True)."""
    tick = (0.05 if px < 3 else 0.10) if coarse else (0.01 if px < 3 else 0.05)
    n = px / tick
    n = math.ceil(n - 1e-9) if up else math.floor(n + 1e-9)
    return round(max(n, 1) * tick, 2)

def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def bs(Sx, K, T, sig, call):
    if T <= 0: return max(Sx - K, 0) if call else max(K - Sx, 0)
    d1 = (math.log(Sx / K) + 0.5 * sig * sig * T) / (sig * math.sqrt(T)); d2 = d1 - sig * math.sqrt(T)
    return Sx * ncdf(d1) - K * ncdf(d2) if call else K * ncdf(-d2) - Sx * ncdf(-d1)

def pct(x): return "n/a" if x is None else f"{x:+.1%}"


# ---------------------------------------------------------------- log store
def load_days():
    if not os.path.exists(DAYS): return {}
    with open(DAYS) as f: return {r["date"]: r for r in (json.loads(l) for l in f if l.strip())}

def save_day(rec):
    os.makedirs(LOG, exist_ok=True)
    days = load_days(); days[rec["date"]] = rec
    with open(DAYS + ".tmp", "w") as f:
        for k in sorted(days): f.write(json.dumps(days[k], default=str) + "\n")
    os.replace(DAYS + ".tmp", DAYS)
    cols = []
    for r in days.values():
        for k, v in r.items():
            if k not in cols and not isinstance(v, (list, dict)): cols.append(k)
    with open(os.path.join(LOG, "days.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore"); w.writeheader()
        for k in sorted(days): w.writerow(days[k])

def quote_log(d, row):
    os.makedirs(os.path.join(LOG, "quotes"), exist_ok=True)
    p = os.path.join(LOG, "quotes", f"{d}.csv"); new = not os.path.exists(p)
    with open(p, "a", newline="") as f:
        w = csv.writer(f)
        if new: w.writerow(["time_et", "symbol", "bid", "ask", "mid", "quote_time", "pnl_mid", "note"])
        w.writerow(row)

def order_log(o, note):
    os.makedirs(LOG, exist_ok=True)
    with open(os.path.join(LOG, "orders.jsonl"), "a") as f:
        f.write(json.dumps({"logged": now_et().isoformat(), "note": note, "order": o}, default=str) + "\n")


# ---------------------------------------------------------------- market data
def calendar(start, end): return trade("GET", "/v2/calendar", params={"start": str(start), "end": str(end)})

def trading_days(start, end):
    return [date.fromisoformat(c["date"]) for c in calendar(start, end)]

def bars_multi(syms, tf, start_dt, end_dt, feed, adjustment="raw"):
    out = {}
    for i in range(0, len(syms), 200):
        tok = None
        while True:
            p = {"symbols": ",".join(syms[i:i + 200]), "timeframe": tf, "start": iso(start_dt), "end": iso(end_dt),
                 "feed": feed, "adjustment": adjustment, "limit": 10000, "sort": "asc"}
            if tok: p["page_token"] = tok
            r = data("/v2/stocks/bars", params=p)
            for k, v in (r.get("bars") or {}).items(): out.setdefault(k, []).extend(v)
            tok = r.get("next_page_token")
            if not tok: break
    return out

def stock_bars(sym, tf, start_dt, end_dt, feed): return bars_multi([sym], tf, start_dt, end_dt, feed).get(sym, [])

def count_candles(bars, d):
    want = {at_et(d, dtime(9, 30)) + timedelta(minutes=i) for i in range(15)}
    got = [b for b in bars if datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(ET) in want]
    return len(got), sum(b["c"] > b["o"] for b in got), sum(b["c"] < b["o"] for b in got)

def opt_quote(sym):
    r = data("/v1beta1/options/quotes/latest", params={"symbols": sym, "feed": OPT_FEED})
    q = (r.get("quotes") or {}).get(sym)
    if not q or not q.get("ap") or not q.get("bp"): return None
    return dict(bid=q["bp"], ask=q["ap"], mid=round((q["bp"] + q["ap"]) / 2, 4), t=q.get("t"))

def stock_mid(sym):
    q = data(f"/v2/stocks/{sym}/quotes/latest", params={"feed": STOCK_FEED}).get("quote") or {}
    return (q.get("ap", 0) + q.get("bp", 0)) / 2 if q.get("ap") and q.get("bp") else None

def pick_contract(d, underlying, call, spot):
    min_exp = [x for x in trading_days(d, d + timedelta(days=14)) if x > d][MIN_DTE - 1]
    typ = "call" if call else "put"
    lo, hi = round(spot * 0.92, 2), round(spot * 1.08, 2)
    cons = (trade("GET", "/v2/options/contracts", params={
        "underlying_symbols": underlying, "type": typ, "expiration_date_gte": str(min_exp),
        "expiration_date_lte": str(min_exp + timedelta(days=35)), "strike_price_gte": lo, "strike_price_lte": hi,
        "limit": 1000, "status": "active"}) or {}).get("option_contracts") or []
    if not cons: raise RuntimeError(f"no {underlying} {typ} contracts")
    exp = min(c["expiration_date"] for c in cons)
    cons = [c for c in cons if c["expiration_date"] == exp]
    snaps = data(f"/v1beta1/options/snapshots/{underlying}", params={
        "feed": OPT_FEED, "type": typ, "expiration_date": exp, "strike_price_gte": lo, "strike_price_lte": hi,
        "limit": 1000}).get("snapshots") or {}
    best = None
    for c in cons:
        s = snaps.get(c["symbol"]) or {}; q = s.get("latestQuote") or {}
        if not q.get("ap") or not q.get("bp"): continue
        delta = (s.get("greeks") or {}).get("delta"); k = float(c["strike_price"])
        score = abs(abs(delta) - 0.5) if delta is not None else 1 + abs(k - spot) / spot
        if best is None or score < best[0]:
            best = (score, dict(contract=c["symbol"], expiry=exp, strike=k, delta=delta, iv=s.get("impliedVolatility"),
                                bid=q["bp"], ask=q["ap"], mid=round((q["bp"] + q["ap"]) / 2, 4), spot=round(spot, 2)))
    if best is None: raise RuntimeError(f"no {underlying} {typ} contract with a two-sided quote")
    return best[1]


# ---------------------------------------------------------------- gap rule
def load_pool():
    with open(os.path.join(HERE, "gap_pool.txt")) as f:
        return [l.strip().replace("-", ".") for l in f if l.strip() and not l.startswith("#")]

def load_optvol_top():
    """The frozen option-volume universe (optvol_top300.txt, built once by optvol.py rank), or None."""
    f = os.path.join(HERE, "optvol_top300.txt")
    if not os.path.exists(f): return None
    with open(f) as fh: return [l.strip() for l in fh if l.strip() and not l.startswith("#")]

def gap_universe(d):
    """The fixed top 300 stocks by option volume (optvol_top300.txt) with prior close >= $10. Falls back to
    the old universe (top 300 of the pool by 20-day dollar volume) only if that file is missing.
    Returns {sym: dict(pc, v20, dv20)} from SIP daily bars (prior sessions only, so no paid feed needed)."""
    prev = [x for x in trading_days(d - timedelta(days=45), d) if x < d][-20:]
    fixed = load_optvol_top()
    D = bars_multi(fixed or load_pool(), "1Day", at_et(prev[0], dtime(0)), at_et(prev[-1], dtime(23)), "sip", "split")
    rows = {}
    for s, b in D.items():
        b = [x for x in b if et_day(x["t"]) in set(prev)]
        if len(b) < 20 or et_day(b[-1]["t"]) != prev[-1]: continue
        rows[s] = dict(pc=b[-1]["c"], v20=sum(x["v"] for x in b) / 20, dv20=sum(x["c"] * x["v"] for x in b) / 20)
    top = list(rows) if fixed else sorted(rows, key=lambda s: -rows[s]["dv20"])[:TOPN]
    return {s: rows[s] for s in top if rows[s]["pc"] >= MINPX}

def first15_stats(syms, d):
    """Per stock over the prior 20 sessions: average SIP volume in the 09:30-09:44 window, and the IEX share
    of it (used to scale live IEX volume up to a full-market estimate on the free data plan)."""
    prev = [x for x in trading_days(d - timedelta(days=45), d) if x < d][-20:]
    f = {fd: bars_multi(syms, "15Min", at_et(prev[0], dtime(9, 30)), at_et(prev[-1], dtime(9, 45)), fd, "split") for fd in ("iex", "sip")}
    out = {}
    for s in syms:
        v = {fd: [b["v"] for b in f[fd].get(s, []) if et_hm(b["t"]) == "09:30" and et_day(b["t"]) in prev] for fd in f}
        sip = sum(v["sip"]); out[s] = dict(iex_share=sum(v["iex"]) / sip if sip else None,
                                           open15_avg=sip / len(v["sip"]) if v["sip"] else None)
    return out

def gap_scan(d, U, feed=STOCK_FEED):
    """Ranked gap candidates at 09:45.
    gap  = official open (SIP 09:30 1-min bar open; on the free plan it is fetched at 09:46, once it is
           15 min old) / prior close - 1
    m15  = 09:44 1-min close / open - 1, must have the gap's sign
    rvol = 09:30-09:44 volume / 20-day average daily volume. With feed='iex' the IEX volume is divided by
           the stock's IEX share of that window over the prior 20 sessions (an estimate); with 'sip' it is exact.
    x_normal = rvol / (stock's average 09:30-09:44 SIP volume / 20-day average daily volume), i.e. this
           morning's first 15 min vs its own normal first 15 min (logged, not used for the rule)."""
    syms = list(U)
    B = bars_multi(syms, "1Min", at_et(d, dtime(9, 30)), at_et(d, dtime(9, 44, 59)), feed)
    pre = []
    for s, b in B.items():
        b = [x for x in b if "09:30" <= et_hm(x["t"]) <= "09:44"]
        if not b: continue
        o = b[0]["o"]; px, vol = b[-1]["c"], sum(x["v"] for x in b)
        if abs(o / U[s]["pc"] - 1) >= GAP_MIN - 0.02:              # loose pre-filter on the feed's own open
            pre.append(dict(sym=s, open_feed=o, px=px, vol=vol))
    if not pre: return []
    names = [c["sym"] for c in pre]
    if feed == "iex":                                              # official open from SIP once it is 15 min old
        sleep_until(at_et(d, dtime(9, 46, 5)))
        try: so = bars_multi(names, "1Min", at_et(d, dtime(9, 30)), at_et(d, dtime(9, 30, 59)), "sip")
        except Exception as e: so = {}; log("SIP open fetch failed, using IEX open", e)
    else:
        so = {}
    st = first15_stats(names, d); out = []
    for c in pre:
        s = c["sym"]; sb = [x for x in so.get(s, []) if et_hm(x["t"]) == "09:30"]
        c["open"] = sb[0]["o"] if sb else c["open_feed"]
        c["open_src"] = "sip" if (sb or feed == "sip") else "iex"
        c["gap"] = round(c["open"] / U[s]["pc"] - 1, 4); c["m15"] = round(c["px"] / c["open"] - 1, 4)
        sh = 1.0 if feed == "sip" else st[s]["iex_share"]
        c["iex_share"] = None if feed == "sip" or sh is None else round(sh, 4)
        c["rvol"] = round(c["vol"] / sh / U[s]["v20"], 3) if sh else None
        nf = st[s]["open15_avg"] / U[s]["v20"] if st[s]["open15_avg"] else None
        c["normal_open_frac"] = round(nf, 4) if nf else None
        c["x_normal"] = round(c["rvol"] / nf, 2) if nf and c["rvol"] else None
        c["score"] = round(abs(c["gap"]) * c["rvol"], 4) if c["rvol"] else None
        if abs(c["gap"]) >= GAP_MIN and c["m15"] * c["gap"] > 0 and c["rvol"] and c["rvol"] >= RVOL_MIN:
            out.append(c)
    return sorted(out, key=lambda c: -c["score"])


# ---------------------------------------------------------------- orders
def submit(sym, side, typ, limit=None, qty=1):
    body = {"symbol": sym, "qty": str(int(qty)), "side": side, "type": typ, "time_in_force": "day"}
    if limit is not None: body["limit_price"] = f"{limit:.2f}"
    o = trade("POST", "/v2/orders", json=body); order_log(o, f"submit {side} {qty} {typ} {limit}"); return o

def submit_limit(sym, side, px_raw, up, qty=1):
    """Limit order at the finest valid tick; retry on a coarser tick if Alpaca rejects the increment."""
    try:
        px = tick_round(px_raw, up); return submit(sym, side, "limit", px, qty), px
    except RuntimeError as e:
        if "422" not in str(e) and "increment" not in str(e).lower(): raise
        px = tick_round(px_raw, up, coarse=True); return submit(sym, side, "limit", px, qty), px

def get_order(oid): return trade("GET", f"/v2/orders/{oid}")

def cancel(oid):
    try: trade("DELETE", f"/v2/orders/{oid}")
    except Exception as e: log("cancel failed", e)

def wait_fill(oid, secs):
    end = time.time() + secs
    while True:
        o = get_order(oid)
        if o["status"] in ("filled", "canceled", "expired", "rejected") or time.time() >= end: return o
        time.sleep(2)

def settle(o):
    """Wait, cancel what is left, and return (filled qty, avg price) of an order."""
    if o["status"] not in ("filled", "canceled", "expired", "rejected"):
        cancel(o["id"]); time.sleep(1); o = get_order(o["id"])
    q = int(float(o.get("filled_qty") or 0))
    return q, (float(o["filled_avg_price"]) if q else 0.0)

def enter(rec, sym, budget):
    """Buy as many whole contracts as fit in `budget` dollars. Limit at the mid, raised once a minute to at most
    mid + 1/4 of the spread (ENTRY_STEPS); never chases to the ask. Skips the trade if the spread is wider than
    SPREAD_MAX of the mid, or if one contract costs more than the budget. Unfilled orders are cancelled at 09:50."""
    d = date.fromisoformat(rec["date"]); rec["entry_attempts"] = []
    got, cost, step, wide = 0, 0.0, 0, None
    while step < len(ENTRY_STEPS):
        if now_et() >= at_et(d, ENTRY_GIVE_UP): break
        q = opt_quote(sym)
        if not q: time.sleep(5); continue
        spread = (q["ask"] - q["bid"]) / q["mid"] if q["mid"] > 0 else 9.99
        if spread > SPREAD_MAX:
            wide = round(spread, 3)
            if got == 0 and step == 0 and not rec["entry_attempts"]:
                rec.update(status="skip_spread", spread=wide,
                           note=f"spread {q['bid']:.2f}/{q['ask']:.2f} = {spread:.0%} of mid > {SPREAD_MAX:.0%}")
                return False
            time.sleep(15); continue          # widened mid-entry: wait for it to tighten, do not chase
        px_raw = q["mid"] + ENTRY_STEPS[step] * (q["ask"] - q["mid"])
        n = int((budget - cost) // (tick_round(px_raw, up=True) * 100))
        if n < 1:
            if got == 0:
                rec.update(status="skip_size", note=f"1 contract ${tick_round(px_raw, up=True) * 100:,.0f} > budget ${budget:,.0f}")
                return False
            break
        o, px = submit_limit(sym, "buy", px_raw, up=True, qty=n)
        rec["entry_attempts"].append(dict(time=now_et().strftime("%H:%M:%S"), bid=q["bid"], ask=q["ask"],
                                          spread=round(spread, 3), limit=px, qty=n)); save_day(rec)
        f, avg = settle(wait_fill(o["id"], 60))
        got += f; cost += f * avg * 100; step += 1
        if f == n: break
    if got == 0:
        rec["status"] = "no_fill"
        if wide: rec["note"] = f"no fill by 09:50 (spread widened to {wide:.0%})"
        return False
    rec.update(qty=got, entry_fill=round(cost / got / 100, 4), entry_cost=round(cost, 2),
               entry_fill_time=now_et().strftime("%H:%M:%S"))
    return True

def exit_position(rec, sym, reason, trig_mid):
    rec.update(exit_reason=reason, exit_trigger_mid=trig_mid, exit_trigger_time=now_et().strftime("%H:%M:%S"))
    left, value = rec["qty"], 0.0
    for step in ("market", "bid", "bid95"):
        if left <= 0: break
        try:
            if step == "market":
                o = submit(sym, "sell", "market", qty=left)
            else:
                q = opt_quote(sym)
                if not q: continue
                o, _ = submit_limit(sym, "sell", q["bid"] * (0.95 if step == "bid95" else 1), up=False, qty=left)
        except Exception as e:
            log("sell failed", step, e); continue
        f, avg = settle(wait_fill(o["id"], 120))
        left -= f; value += f * avg * 100
    sold = rec["qty"] - left
    if sold:
        rec.update(exit_fill=round(value / sold / 100, 4), exit_fill_time=now_et().strftime("%H:%M:%S"))
        rec["pnl_live"] = round(rec["exit_fill"] / rec["entry_fill"] - 1, 4)
        rec["pnl_usd"] = round(value - rec["entry_fill"] * sold * 100, 2)
    rec["status"] = "closed" if left == 0 else "EXIT_NOT_FILLED_CHECK_ACCOUNT"
    rec["qty_unsold"] = left

def manage(rec, sym, label, budget):
    d = date.fromisoformat(rec["date"])
    rec["status"] = "entering"; save_day(rec)
    if not enter(rec, sym, budget):
        save_day(rec)
        tg(f"{label}: no trade ({rec.get('note') or 'no fill by 09:50'})."); return
    rec["status"] = "open"; save_day(rec); fill = rec["entry_fill"]
    tg(f"BOUGHT {rec['qty']} x {sym} at ${fill:.2f} = ${rec['entry_cost']:,.0f} ({label}, budget ${budget:,.0f} = 10% of equity).\n"
       f"Mid at signal ${rec.get('live_mid_0945')}. Exits: +50% ${fill * 1.5:.2f} / -30% ${fill * 0.7:.2f} / 11:30 ET.")
    try:
        while True:
            t = now_et(); q = opt_quote(sym)
            if t >= at_et(d, EXIT_AT):
                exit_position(rec, sym, "TIME", q["mid"] if q else None); break
            if q:
                pnl = q["mid"] / fill - 1
                quote_log(d, [t.strftime("%H:%M:%S"), sym, q["bid"], q["ask"], q["mid"], q["t"], round(pnl, 4), ""])
                if pnl >= TP: exit_position(rec, sym, "TP", q["mid"]); break
                if pnl <= SL: exit_position(rec, sym, "SL", q["mid"]); break
            time.sleep(POLL_S)
    except Exception:
        rec["note"] = "monitor error: " + traceback.format_exc()[-300:]
        if rec.get("status") == "open":
            try: exit_position(rec, sym, "ERROR", None)
            except Exception: rec["note"] += " | exit failed: " + traceback.format_exc()[-200:]
        raise
    finally:
        save_day(rec)
        if rec.get("exit_fill"):
            tg(f"SOLD {rec['qty'] - rec.get('qty_unsold', 0)} x {sym} at ${rec['exit_fill']:.2f} ({rec['exit_reason']}, {rec['exit_trigger_time']} ET).\n"
               f"P&L {pct(rec['pnl_live'])} = ${rec['pnl_usd']:+,.0f}.")
        if rec.get("status") == "EXIT_NOT_FILLED_CHECK_ACCOUNT":
            tg(f"ERROR: {rec.get('qty_unsold', '?')} x {sym} not sold. Check the paper account.")


# ---------------------------------------------------------------- the trading day
def check():
    a = trade("GET", "/v2/account")
    info = {k: a.get(k) for k in ("status", "options_trading_level", "options_approved_level", "options_buying_power", "buying_power", "trading_blocked")}
    print(json.dumps(info, indent=1))
    ok = int(a.get("options_trading_level") or 0) >= 2
    print("options trading OK" if ok else "OPTIONS NOT ENABLED at level 2+: enable options on the paper account in the Alpaca dashboard")
    tg(f"Forward test check: paper account {a.get('status')}, options level {a.get('options_trading_level')}" + ("" if ok else " (needs 2+)"))
    return a

def run_day():
    d = now_et().date(); ds = d.isoformat()
    old = load_days().get(ds)
    if old and old.get("status") not in (None, "started"):
        log("already ran today:", old["status"]); return
    if not any(x == d for x in trading_days(d, d)):
        log("market closed today"); return
    rec = dict(date=ds, status="started", stock_feed=STOCK_FEED, opt_feed=OPT_FEED, started=now_et().isoformat())
    save_day(rec)
    acct = trade("GET", "/v2/account")
    lvl = int(acct.get("options_trading_level") or 0); rec["options_level"] = lvl
    can_trade = lvl >= 2 and acct.get("status") == "ACTIVE" and not acct.get("trading_blocked")
    try:
        U = gap_universe(d); rec["gap_universe_n"] = len(U)
    except Exception as e:
        U = {}; rec["gap_universe_n"] = 0; tg(f"ERROR building gap universe: {e}")
    save_day(rec)
    tg(f"Forward test running for {d:%a %d %b}. Paper account {acct.get('status')}, options level {lvl}"
       f"{'' if can_trade else ' (CANNOT TRADE OPTIONS)'}. Gap rule only, {SIZE_PCT:.0%} of equity per trade (${SIZE_PCT * float(acct.get('equity') or 0):,.0f} today). Universe {len(U)} names. Signals at 09:45 ET.")

    sleep_until(at_et(d, dtime(9, 45, 3)))
    # ---- TSLA candle count
    bars = []
    for _ in range(12):
        bars = stock_bars("TSLA", "1Min", at_et(d, dtime(9, 30)), at_et(d, dtime(9, 44, 59)), STOCK_FEED)
        if count_candles(bars, d)[0] == 15: break
        time.sleep(5)
    n, up, dn = count_candles(bars, d)
    tdir = 1 if up >= TSLA_SHADOW[0] else (-1 if dn >= TSLA_SHADOW[0] else 0)
    cnt = max(up, dn)
    rec.update(tsla_n=n, tsla_up=up, tsla_dn=dn, tsla_dir=tdir if n == 15 else 0,
               tsla_sig9=int(n == 15 and tdir != 0), tsla_sig11=int(n == 15 and tdir != 0 and cnt >= TSLA_N),
               tsla_sig12=int(n == 15 and tdir != 0 and cnt >= 12))
    # ---- gap scan
    try:
        C = gap_scan(d, U) if U else []
    except Exception as e:
        C = []; rec["gap_error"] = str(e)[:300]; tg(f"ERROR in gap scan: {e}")
    rec["gap_candidates"] = C[:5]; rec["gap_sig"] = int(bool(C))
    if C:
        g = C[0]; rec.update(gap_ticker=g["sym"], gap_gap=g["gap"], gap_rvol=g["rvol"], gap_m15=g["m15"], gap_score=g["score"], gap_dir=1 if g["gap"] > 0 else -1)
    save_day(rec)

    # ---- contracts for every rule that fired (live and shadow), one trade a day: TSLA first
    picks = [("gap", c["sym"], 1 if c["gap"] > 0 else -1) for c in C[:3]]   # top gap name; next one if it has no usable options
    if rec["tsla_sig9"]: picks.append(("tsla", "TSLA", rec["tsla_dir"]))       # shadow only, logged for comparison
    got = set()
    for rule, und, dirn in picks:
        if rule in got: continue
        try:
            spot = stock_mid(und) or (rec["gap_candidates"][0]["px"] if rule == "gap" else bars[-1]["c"])
            k = pick_contract(d, und, dirn == 1, spot)
            for f, v in k.items(): rec[f"{rule}_{f}"] = v
            rec[f"{rule}_underlying"] = und; got.add(rule)
            quote_log(d, [now_et().strftime("%H:%M:%S"), k["contract"], k["bid"], k["ask"], k["mid"], "", "", f"{rule} signal"])
        except Exception as e:
            rec[f"{rule}_contract_error_{und}"] = str(e)[:200]
    live = "gap" if "gap" in got else None
    rec["live_rule"] = live
    lines = [f"09:45 signals {d:%a %d %b}:",
             f"TSLA candles {up} up / {dn} down of {n}" + (f" -> {'call' if tdir > 0 else 'put'} ({'11+' if rec['tsla_sig11'] else '9+'}, shadow only, not traded)" if rec["tsla_sig9"] else " (shadow only)")]
    if C:
        g = C[0]
        lines.append(f"Gap: {g['sym']} gap {g['gap']:+.1%}, first 15 min {g['m15']:+.1%}, opening volume {g['rvol']:.2f}x 20d avg daily "
                     f"({g['x_normal']}x its normal first 15 min)" + (f" -> {'CALL' if g['gap'] > 0 else 'PUT'}" if "gap" in got else " -> no usable options"))
        if rec.get("gap_underlying") and rec["gap_underlying"] != g["sym"]: lines.append(f"  (traded next name {rec['gap_underlying']}: no usable options on {g['sym']})")
    else:
        lines.append("Gap: no stock passed (7%+ gap, 0.30x daily volume in first 15 min, move agrees)")
    if live:
        k = {f: rec.get(f"{live}_{f}") for f in ("contract", "bid", "ask", "mid", "delta")}
        lines.append(f"TRADE: {k['contract']} bid {k['bid']} / ask {k['ask']}, delta {k['delta']}; sizing at {SIZE_PCT:.0%} of equity")
    else:
        lines.append("No trade today.")
    tg("\n".join(lines))

    if not live:
        rec["status"] = "shadow_only" if (rec["tsla_sig9"] or C) else "no_signal"; save_day(rec); return
    if now_et() > at_et(d, ENTRY_GIVE_UP):
        rec.update(status="signal_late_start", note="started too late to enter"); save_day(rec); return
    if not can_trade:
        rec.update(status="signal_not_traded", note=f"account cannot buy options (level {lvl})"); save_day(rec); return
    eq = float(trade("GET", "/v2/account").get("equity") or 0)
    budget = round(SIZE_PCT * eq, 2)
    rec.update(live_contract=rec[f"{live}_contract"], live_underlying=rec[f"{live}_underlying"], live_mid_0945=rec[f"{live}_mid"],
               equity=eq, budget=budget)
    manage(rec, rec["live_contract"], f"gap rule, {rec['live_underlying']}", budget)


# ---------------------------------------------------------------- next-day evaluation
def model_trade(d, sym, direction):
    """Backtest option model on SIP bars: entry 09:40 5-min close, path 09:45-11:25, 2.5% cost."""
    call = direction == 1
    daily = stock_bars(sym, "1Day", at_et(d - timedelta(days=60), dtime(0)), at_et(d - timedelta(days=1), dtime(23)), "sip")
    closes = [b["c"] for b in daily][-21:]
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    m = sum(rets) / len(rets); sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (len(rets) - 1))
    iv = max(sd * math.sqrt(252) * IV_MULT, IV_FLOOR)
    b5 = {et_hm(b["t"]): b for b in stock_bars(sym, "5Min", at_et(d, dtime(9, 30)), at_et(d, dtime(11, 29)), "sip")}
    Sx = b5["09:40"]["c"]; T0 = MODEL_DTE / 252; bar = (5 / 60 / 6.5) / 252
    prem = bs(Sx, Sx, T0, iv, call)
    val = lambda px, k: bs(px, Sx, T0 - k * bar, iv, call) / prem - 1
    path = [b5[h] for h in sorted(b5) if "09:45" <= h <= "11:25"]
    out = None
    for k, b in enumerate(path):
        best, worst = (b["h"], b["l"]) if call else (b["l"], b["h"])
        vo = val(b["o"], k)
        if vo <= SL: out = (vo, "SL"); break
        if vo >= TP: out = (vo, "TP"); break
        if val(worst, k + 1) <= SL: out = (SL, "SL"); break
        if val(best, k + 1) >= TP: out = (TP, "TP"); break
    if out is None: out = (val(path[-1]["c"], len(path)), "TIME")
    return dict(model_iv=round(iv, 4), model_prem_pct=round(prem / Sx, 5), pnl_model=round(out[0] - MODEL_COST, 4), model_exit=out[1])

def bars_trade(d, sym, bid, ask):
    """Option-bar P&L: buy at the 09:45 ask, TP/SL on 1-min bar high/low (stop first), exit less half the
    09:45 spread, time exit at the 11:29 bar close."""
    r = data("/v1beta1/options/bars", params={"symbols": sym, "timeframe": "1Min", "start": iso(at_et(d, dtime(9, 46))),
                                              "end": iso(at_et(d, dtime(11, 29, 59))), "limit": 10000})
    bars = (r.get("bars") or {}).get(sym) or []
    if not bars: return dict(pnl_bars=None, bars_exit="no_bars")
    half = (ask - bid) / 2; tp, sl = ask * (1 + TP) + half, ask * (1 + SL) + half
    for b in bars:
        if b["o"] <= sl or b["o"] >= tp: return dict(pnl_bars=round((b["o"] - half) / ask - 1, 4), bars_exit="SL" if b["o"] <= sl else "TP")
        if b["l"] <= sl: return dict(pnl_bars=SL, bars_exit="SL")
        if b["h"] >= tp: return dict(pnl_bars=TP, bars_exit="TP")
    return dict(pnl_bars=round((bars[-1]["c"] - half) / ask - 1, 4), bars_exit="TIME")

def evaluate():
    today = now_et().date()
    for k, rec in sorted(load_days().items()):
        d = date.fromisoformat(k)
        if d >= today or rec.get("evaluated"): continue
        try:
            n, up, dn = count_candles(stock_bars("TSLA", "1Min", at_et(d, dtime(9, 30)), at_et(d, dtime(9, 44, 59)), "sip"), d)
            rec.update(tsla_n_sip=n, tsla_up_sip=up, tsla_dn_sip=dn, tsla_sig11_sip=int(n == 15 and max(up, dn) >= TSLA_N))
            if rec.get("stock_feed") == "iex" and rec.get("gap_universe_n"):
                U = gap_universe(d); C = gap_scan(d, U, feed="sip")
                rec["gap_ticker_sip"] = C[0]["sym"] if C else None
                rec["gap_rvol_sip"] = next((c["rvol"] for c in C if c["sym"] == rec.get("gap_ticker")), None)
            for rule in ("tsla", "gap"):
                und, dirn = rec.get(f"{rule}_underlying"), rec.get(f"{rule}_dir")
                if not und or not dirn or not rec.get(f"{rule}_contract"): continue
                for f, v in model_trade(d, und, dirn).items(): rec[f"{rule}_{f}"] = v
                if rec.get(f"{rule}_spot"): rec[f"{rule}_mid_vs_model"] = round(rec[f"{rule}_mid"] / rec[f"{rule}_spot"] / rec[f"{rule}_model_prem_pct"], 3)
                for f, v in bars_trade(d, rec[f"{rule}_contract"], rec[f"{rule}_bid"], rec[f"{rule}_ask"]).items(): rec[f"{rule}_{f}"] = v
            if rec.get("entry_fill") and rec.get("live_rule"):
                L = rec["live_rule"]
                rec["fill_vs_model"] = round(rec["entry_fill"] / rec[f"{L}_spot"] / rec[f"{L}_model_prem_pct"], 3)
            rec["evaluated"] = today.isoformat(); save_day(rec); log("evaluated", k)
        except Exception as e:
            log("evaluate failed for", k, e)


# ---------------------------------------------------------------- summary
def summary(since=None, quiet=False):
    days = [r for k, r in sorted(load_days().items()) if not since or k >= since]
    def agg(rows, key):
        v = [r[key] for r in rows if r.get(key) is not None]
        return f"{len(v)} trades, {sum(x > 0 for x in v)} up, avg {sum(v) / len(v):+.1%}" if v else "0 trades"
    L = [f"Days logged: {len(days)}" + (f" ({days[0]['date']} to {days[-1]['date']})" if days else "")]
    live = [r for r in days if r.get("entry_fill")]
    usd = sum(r.get("pnl_usd") or 0 for r in live)
    L.append(f"Gap rule paper trades: {agg(live, 'pnl_live')}, ${usd:+,.0f} total")
    L.append(f"  same trades, backtest model: {agg(live, 'gap_pnl_model')}")
    sk = [r for r in days if r.get("status") == "skip_size"]
    if sk: L.append(f"  skipped (1 contract > 10% of equity): {len(sk)}")
    sp = [r for r in days if r.get("status") == "skip_spread"]
    if sp: L.append(f"  skipped (option spread > {SPREAD_MAX:.0%} of mid): {len(sp)}")
    for lab, key, rule in (("Gap", "gap_sig", "gap"), ("TSLA 9+ (shadow)", "tsla_sig9", "tsla"), ("TSLA 11+ (shadow)", "tsla_sig11", "tsla"), ("TSLA 12+ (shadow)", "tsla_sig12", "tsla")):
        rows = [r for r in days if r.get(key)]
        L.append(f"{lab} signals {len(rows)}: option bars {agg(rows, f'{rule}_pnl_bars')} | model {agg(rows, f'{rule}_pnl_model')}")
    for rule in ("tsla", "gap"):
        rr = [r[f"{rule}_mid_vs_model"] for r in days if r.get(f"{rule}_mid_vs_model")]
        if rr: L.append(f"{rule.upper()} real 09:45 mid / modelled premium: {sum(rr) / len(rr):.2f}x avg over {len(rr)} days")
    fr = [r["fill_vs_model"] for r in days if r.get("fill_vs_model")]
    if fr: L.append(f"Real fill / modelled premium: {sum(fr) / len(fr):.2f}x avg over {len(fr)} fills")
    ag = [r for r in days if r.get("tsla_n_sip") == 15 and r.get("tsla_n") == 15]
    if ag: L.append(f"TSLA signal IEX vs SIP agree: {sum(r['tsla_sig11'] == r['tsla_sig11_sip'] for r in ag)}/{len(ag)} days")
    gg = [r for r in days if "gap_ticker_sip" in r]
    if gg: L.append(f"Gap pick IEX-estimate vs exact SIP agree: {sum(r.get('gap_ticker') == r['gap_ticker_sip'] for r in gg)}/{len(gg)} days")
    bad = [r["date"] for r in days if r.get("status") in ("EXIT_NOT_FILLED_CHECK_ACCOUNT", "started", "entering", "open")]
    if bad: L.append("NEEDS ATTENTION: " + ", ".join(bad))
    text = "\n".join(L)
    if not quiet: print(text)
    return text


# ---------------------------------------------------------------- entry point
def cron():
    """Scheduled twice each weekday (13:15 and 14:15 UTC) so one run starts ~09:15 ET in both EST and EDT.
    Only a run starting 08:30-09:44 ET trades; the other run exits after back-filling evaluations."""
    t = now_et()
    try: evaluate()
    except Exception as e: log("evaluate error", e)
    if not (dtime(8, 30) <= t.time() <= dtime(9, 44, 30)):
        log("outside the 08:30-09:44 ET start window, not trading this run"); return
    if t.weekday() == 0:
        last_mon = (t.date() - timedelta(days=7)).isoformat()
        tg("Weekly tally (previous week):\n" + summary(last_mon, quiet=True) + "\n\nAll time:\n" + summary(quiet=True))
    run_day()

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    try:
        if cmd == "cron": cron()
        elif cmd == "run": run_day()
        elif cmd == "evaluate": evaluate()
        elif cmd == "check": check()
        elif cmd == "telegram-test": tg("Forward test: Telegram alerts are working.")
        elif cmd == "summary": summary(sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else None)
        else: print(__doc__)
    except Exception as e:
        tg(f"ERROR in forward test ({cmd}): {type(e).__name__}: {str(e)[:300]}")
        raise

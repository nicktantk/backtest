"""
Forward test of the TSLA opening-candle rule on Alpaca PAPER trading.

Rule (frozen from the backtest, nvda-pattern-backtest/README.md, PR #2):
  At 09:45 ET count the 15 one-minute TSLA candles 09:30-09:44 (close > open = up,
  close < open = down, flat = neither). If 11+ (more than 10) closed up, buy 1 call;
  if 11+ closed down, buy 1 put; else no trade. Days missing any of the 15 candles
  are skipped, as in the backtest.
  Contract: nearest expiry at least 2 trading days out (the backtest modelled 2 trading
  days to expiry), strike with delta closest to 0.50 (i.e. ATM).
  Entry: limit at mid, stepped toward the ask for up to ~4 minutes, else no fill.
  Exit: +50% take-profit or -30% stop on the option mid vs the fill price, polled every
  ~10 s (Alpaca has no bracket orders for options), else sell at 11:30 ET.
  Shadow signals 9+ and 12+ are logged with no orders and evaluated the next morning
  from 1-minute option bars.

Commands:
  python forward_test/tsla_forward.py cron       # what the scheduled job runs each weekday
  python forward_test/tsla_forward.py run        # live day only (no window checks)
  python forward_test/tsla_forward.py evaluate   # fill in SIP counts, model and shadow P&L for past days
  python forward_test/tsla_forward.py summary [--since YYYY-MM-DD]
  python forward_test/tsla_forward.py check      # account / options permission check, no orders

Env: ALPACA_API_KEY_ID, ALPACA_API_SECRET_KEY (paper keys). This script only ever talks
to paper-api.alpaca.markets and refuses to run against any other trading endpoint.
"""
import csv, json, math, os, sys, time, traceback
from datetime import date, datetime, timedelta, time as dtime
from zoneinfo import ZoneInfo
import requests

ET = ZoneInfo("America/New_York")
TRADE_URL = "https://paper-api.alpaca.markets"     # PAPER ONLY. Never change to api.alpaca.markets.
DATA_URL = "https://data.alpaca.markets"
assert TRADE_URL == "https://paper-api.alpaca.markets", "this forward test must only run on paper"

SYM = "TSLA"
LIVE_N, SHADOW_N = 11, (9, 12)
TP, SL = 0.50, -0.30
EXIT_AT = dtime(11, 30)
ENTRY_GIVE_UP = dtime(9, 50)
POLL_S = 10
OPT_FEED = os.environ.get("ALPACA_OPTIONS_FEED", "indicative")   # free feed; 'opra' needs a paid data plan
STOCK_FEED = os.environ.get("ALPACA_STOCK_FEED", "iex")         # live SIP needs a paid data plan; SIP recount done next day
MIN_DTE_TRADING_DAYS = 2
# backtest option model (momentum.py): BS ATM, 2 trading days, IV = 1.15 x 20d realized vol (floor 25%), 2.5% round-trip cost
MODEL_DTE, IV_MULT, IV_FLOOR, MODEL_COST = 2, 1.15, 0.25, 0.025

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "log")
DAYS = os.path.join(LOG, "days.jsonl")

S = requests.Session()
S.headers.update({"APCA-API-KEY-ID": os.environ.get("ALPACA_API_KEY_ID", ""),
                  "APCA-API-SECRET-KEY": os.environ.get("ALPACA_API_SECRET_KEY", "")})


# ---------------------------------------------------------------- helpers
def now_et():
    return datetime.now(ET)

def at_et(d, t):
    return datetime.combine(d, t, tzinfo=ET)

def iso(dt):
    return dt.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")

def log(*a):
    print(now_et().strftime("%H:%M:%S"), *a, flush=True)

def req(method, url, ok404=False, **kw):
    for i in range(5):
        try:
            r = S.request(method, url, timeout=20, **kw)
            if r.status_code == 404 and ok404:
                return None
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"{r.status_code} {r.text[:200]}")
            if r.status_code >= 400:
                raise RuntimeError(f"{method} {url} -> {r.status_code} {r.text[:300]}")
            return r.json() if r.text else {}
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as e:
            if i == 4:
                raise
            log("retry", method, url, e); time.sleep(2 * (i + 1))

def trade(method, path, **kw): return req(method, TRADE_URL + path, **kw)
def data(path, **kw): return req("GET", DATA_URL + path, **kw)

def sleep_until(dt):
    while True:
        s = (dt - now_et()).total_seconds()
        if s <= 0: return
        time.sleep(min(s, 30))

def tick_round(px, up):
    tick = 0.01 if px < 3 else 0.05          # TSLA is in the penny pilot: $0.01 under $3, $0.05 at/above
    n = px / tick
    n = math.ceil(n - 1e-9) if up else math.floor(n + 1e-9)
    return round(max(n, 1) * tick, 2)

def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def bs(Sx, K, T, sig, call):
    if T <= 0: return max(Sx - K, 0) if call else max(K - Sx, 0)
    d1 = (math.log(Sx / K) + 0.5 * sig * sig * T) / (sig * math.sqrt(T)); d2 = d1 - sig * math.sqrt(T)
    return Sx * ncdf(d1) - K * ncdf(d2) if call else K * ncdf(-d2) - Sx * ncdf(-d1)


# ---------------------------------------------------------------- log store
def load_days():
    if not os.path.exists(DAYS): return {}
    out = {}
    with open(DAYS) as f:
        for line in f:
            if line.strip():
                r = json.loads(line); out[r["date"]] = r
    return out

def save_day(rec):
    os.makedirs(LOG, exist_ok=True)
    days = load_days(); days[rec["date"]] = rec
    with open(DAYS + ".tmp", "w") as f:
        for k in sorted(days): f.write(json.dumps(days[k], default=str) + "\n")
    os.replace(DAYS + ".tmp", DAYS)
    write_csv(days)

CSV_COLS = ["date", "status", "n_iex", "up_iex", "dn_iex", "up_sip", "dn_sip", "n_sip", "dir", "sig9", "sig11", "sig12",
            "sig11_sip", "spot_0945", "contract", "expiry", "strike", "delta", "iv", "bid_0945", "ask_0945", "mid_0945",
            "model_prem", "mid_vs_model", "fill_vs_model", "entry_fill", "entry_fill_time", "exit_reason", "exit_trigger_mid",
            "exit_fill", "exit_fill_time", "pnl_live", "pnl_model", "pnl_bars", "note"]

def write_csv(days):
    with open(os.path.join(LOG, "days.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS, extrasaction="ignore"); w.writeheader()
        for k in sorted(days): w.writerow(days[k])

def quote_log(d, row):
    os.makedirs(os.path.join(LOG, "quotes"), exist_ok=True)
    p = os.path.join(LOG, "quotes", f"{d}.csv"); new = not os.path.exists(p)
    with open(p, "a", newline="") as f:
        w = csv.writer(f)
        if new: w.writerow(["time_et", "symbol", "bid", "ask", "mid", "quote_time", "pnl_mid", "note"])
        w.writerow(row)

def order_log(d, o, note):
    os.makedirs(LOG, exist_ok=True)
    with open(os.path.join(LOG, "orders.jsonl"), "a") as f:
        f.write(json.dumps({"date": str(d), "logged": now_et().isoformat(), "note": note, "order": o}, default=str) + "\n")


# ---------------------------------------------------------------- market data
def calendar(start, end):
    return trade("GET", "/v2/calendar", params={"start": str(start), "end": str(end)})

def trading_days_after(d, n):
    cal = [date.fromisoformat(c["date"]) for c in calendar(d, d + timedelta(days=14))]
    later = [x for x in cal if x > d]
    return later[n - 1]

def stock_bars(start_dt, end_dt, tf, feed):
    out, tok = [], None
    while True:
        p = {"timeframe": tf, "start": iso(start_dt), "end": iso(end_dt), "feed": feed, "adjustment": "raw", "limit": 10000}
        if tok: p["page_token"] = tok
        r = data(f"/v2/stocks/{SYM}/bars", params=p)
        out += r.get("bars") or []; tok = r.get("next_page_token")
        if not tok: return out

def count_candles(bars, d):
    want = {at_et(d, dtime(9, 30)) + timedelta(minutes=i) for i in range(15)}
    got = [b for b in bars if datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(ET) in want]
    up = sum(b["c"] > b["o"] for b in got); dn = sum(b["c"] < b["o"] for b in got)
    return len(got), up, dn

def opt_quote(sym):
    r = data("/v1beta1/options/quotes/latest", params={"symbols": sym, "feed": OPT_FEED})
    q = (r.get("quotes") or {}).get(sym)
    if not q or not q.get("ap") or not q.get("bp"): return None
    return dict(bid=q["bp"], ask=q["ap"], mid=round((q["bp"] + q["ap"]) / 2, 4), t=q.get("t"))

def pick_contract(d, call, spot):
    min_exp = trading_days_after(d, MIN_DTE_TRADING_DAYS)
    typ = "call" if call else "put"
    p = {"underlying_symbols": SYM, "type": typ, "expiration_date_gte": str(min_exp),
         "expiration_date_lte": str(min_exp + timedelta(days=21)), "strike_price_gte": round(spot * 0.93, 2),
         "strike_price_lte": round(spot * 1.07, 2), "limit": 1000, "status": "active"}
    cons = (trade("GET", "/v2/options/contracts", params=p) or {}).get("option_contracts") or []
    if not cons: raise RuntimeError("no option contracts found")
    exp = min(c["expiration_date"] for c in cons)
    cons = [c for c in cons if c["expiration_date"] == exp]
    snaps = data(f"/v1beta1/options/snapshots/{SYM}", params={
        "feed": OPT_FEED, "type": typ, "expiration_date": exp, "strike_price_gte": round(spot * 0.93, 2),
        "strike_price_lte": round(spot * 1.07, 2), "limit": 1000}).get("snapshots") or {}
    best = None
    for c in cons:
        s = snaps.get(c["symbol"]) or {}
        q = s.get("latestQuote") or {}
        if not q.get("ap") or not q.get("bp"): continue
        delta = (s.get("greeks") or {}).get("delta")
        k = float(c["strike_price"])
        score = abs(abs(delta) - 0.5) if delta is not None else 1 + abs(k - spot) / spot
        if best is None or score < best[0]:
            best = (score, dict(contract=c["symbol"], expiry=exp, strike=k, delta=delta,
                                iv=s.get("impliedVolatility"), bid=q["bp"], ask=q["ap"]))
    if best is None: raise RuntimeError("no contract with a two-sided quote")
    return best[1]


# ---------------------------------------------------------------- orders
def submit(sym, side, typ, limit=None):
    body = {"symbol": sym, "qty": "1", "side": side, "type": typ, "time_in_force": "day"}
    if limit is not None: body["limit_price"] = f"{limit:.2f}"
    o = trade("POST", "/v2/orders", json=body); order_log(now_et().date(), o, f"submit {side} {typ} {limit}")
    return o

def get_order(oid): return trade("GET", f"/v2/orders/{oid}")

def cancel(oid):
    try: trade("DELETE", f"/v2/orders/{oid}")
    except Exception as e: log("cancel failed", e)

def wait_fill(oid, secs):
    end = time.time() + secs
    while True:
        o = get_order(oid)
        if o["status"] == "filled" or time.time() >= end or o["status"] in ("canceled", "expired", "rejected"):
            return o
        time.sleep(2)

def enter(rec, sym):
    """Limit buy at mid, then step toward the ask once a minute; give up at 09:50 ET."""
    d = date.fromisoformat(rec["date"])
    steps = [0.0, 0.25, 0.5, 1.0]
    rec["entry_attempts"] = []
    for frac in steps:
        if now_et() >= at_et(d, ENTRY_GIVE_UP): break
        q = opt_quote(sym)
        if not q: time.sleep(5); continue
        px = tick_round(q["mid"] + frac * (q["ask"] - q["mid"]), up=True)
        o = submit(sym, "buy", "limit", px)
        rec["entry_attempts"].append(dict(time=now_et().strftime("%H:%M:%S"), bid=q["bid"], ask=q["ask"], limit=px))
        save_day(rec)
        o = wait_fill(o["id"], 60)
        if o["status"] != "filled":
            cancel(o["id"]); time.sleep(1); o = get_order(o["id"])
        if o["status"] == "filled" or float(o.get("filled_qty") or 0) > 0:
            rec["entry_order"] = o["id"]; rec["entry_fill"] = float(o["filled_avg_price"])
            rec["entry_fill_time"] = o.get("filled_at"); rec["entry_limit"] = px
            return True
    rec["status"] = "no_fill"; return False

def exit_position(rec, sym, reason, trig_mid):
    rec["exit_reason"], rec["exit_trigger_mid"] = reason, trig_mid
    rec["exit_trigger_time"] = now_et().strftime("%H:%M:%S")
    try:
        o = submit(sym, "sell", "market")
    except Exception as e:                     # fall back to a marketable limit at the bid
        log("market sell failed, using limit at bid", e)
        q = opt_quote(sym)
        if not q: raise
        o = submit(sym, "sell", "limit", tick_round(q["bid"], up=False))
    o = wait_fill(o["id"], 120)
    if o["status"] != "filled":
        cancel(o["id"]); time.sleep(1)
        if get_order(o["id"])["status"] == "filled": o = get_order(o["id"])
        else:
            q = opt_quote(sym)
            o = submit(sym, "sell", "limit", tick_round(max(q["bid"] * 0.95, 0.01), up=False)); o = wait_fill(o["id"], 120)
    rec["exit_order"] = o["id"]
    if o["status"] == "filled":
        rec["exit_fill"] = float(o["filled_avg_price"]); rec["exit_fill_time"] = o.get("filled_at")
        rec["pnl_live"] = round(rec["exit_fill"] / rec["entry_fill"] - 1, 4)
        rec["status"] = "closed"
    else:
        rec["status"] = "EXIT_NOT_FILLED_CHECK_ACCOUNT"


# ---------------------------------------------------------------- the trading day
def check():
    a = trade("GET", "/v2/account")
    info = {k: a.get(k) for k in ("status", "options_trading_level", "options_approved_level", "options_buying_power",
                                  "buying_power", "cash", "trading_blocked", "account_blocked")}
    print(json.dumps(info, indent=1))
    lvl = a.get("options_trading_level") or 0
    print("options trading OK for buying calls/puts" if int(lvl) >= 2 else
          "OPTIONS NOT ENABLED at level 2+: enable options trading on the paper account in the Alpaca dashboard")
    return a

def run_day():
    d = now_et().date()
    days = load_days()
    if d.isoformat() in days and days[d.isoformat()].get("status") not in (None, "started"):
        log("already ran today:", days[d.isoformat()]["status"]); return
    cal = calendar(d, d)
    if not cal or cal[0]["date"] != d.isoformat():
        log("market closed today"); return
    rec = dict(date=d.isoformat(), status="started", stock_feed=STOCK_FEED, opt_feed=OPT_FEED, started=now_et().isoformat())
    save_day(rec)
    acct = trade("GET", "/v2/account")
    lvl = int(acct.get("options_trading_level") or 0)
    rec["options_level"] = lvl
    can_trade = lvl >= 2 and acct.get("status") == "ACTIVE" and not acct.get("trading_blocked")

    sleep_until(at_et(d, dtime(9, 45, 3)))
    bars = []
    for _ in range(12):                                  # IEX bars can land a few seconds late
        bars = stock_bars(at_et(d, dtime(9, 30)), at_et(d, dtime(9, 44, 59)), "1Min", STOCK_FEED)
        if count_candles(bars, d)[0] == 15: break
        time.sleep(5)
    n, up, dn = count_candles(bars, d)
    rec.update(n_iex=n, up_iex=up, dn_iex=dn)
    if n != 15:
        rec.update(status="skip_missing_candles", note=f"{n}/15 IEX candles"); save_day(rec); return
    direction = 1 if up >= SHADOW_N[0] else (-1 if dn >= SHADOW_N[0] else 0)
    cnt = max(up, dn)
    rec.update(dir=direction, sig9=int(direction != 0 and cnt >= 9), sig11=int(direction != 0 and cnt >= 11),
               sig12=int(direction != 0 and cnt >= 12))
    if direction == 0:
        rec["status"] = "no_signal"; save_day(rec); return

    spot_q = data(f"/v2/stocks/{SYM}/quotes/latest", params={"feed": STOCK_FEED}).get("quote") or {}
    spot = (spot_q.get("ap", 0) + spot_q.get("bp", 0)) / 2 or bars[-1]["c"]
    rec["spot_0945"] = round(spot, 2)
    c = pick_contract(d, direction == 1, spot)
    mid = round((c["bid"] + c["ask"]) / 2, 4)
    rec.update(contract=c["contract"], expiry=c["expiry"], strike=c["strike"], delta=c["delta"], iv=c["iv"],
               bid_0945=c["bid"], ask_0945=c["ask"], mid_0945=mid, mid_pct_spot=round(mid / spot, 5))
    quote_log(d, [now_et().strftime("%H:%M:%S"), c["contract"], c["bid"], c["ask"], mid, "", "", "signal"])
    if not rec["sig11"]:
        rec["status"] = "shadow_only"; save_day(rec); return
    if now_et() > at_et(d, ENTRY_GIVE_UP):
        rec.update(status="signal_late_start", note="job started too late to enter; no order"); save_day(rec); return
    if not can_trade:
        rec.update(status="signal_not_traded", note=f"account not able to buy options (level {lvl})"); save_day(rec); return

    rec["status"] = "entering"; save_day(rec)
    sym = c["contract"]
    if not enter(rec, sym):
        save_day(rec); return
    rec["status"] = "open"; save_day(rec)
    fill = rec["entry_fill"]
    log("filled", sym, fill)
    try:
        while True:
            t = now_et()
            if t >= at_et(d, EXIT_AT):
                q = opt_quote(sym); exit_position(rec, sym, "TIME", q["mid"] if q else None); break
            q = opt_quote(sym)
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
    log("closed", rec.get("exit_reason"), rec.get("pnl_live"))


# ---------------------------------------------------------------- next-day evaluation
def model_trade(d, direction):
    """The backtest's option model on SIP bars: entry 09:40 5-min close, path 09:45-11:25, 2.5% cost."""
    call = direction == 1
    daily = stock_bars(at_et(d - timedelta(days=60), dtime(0)), at_et(d - timedelta(days=1), dtime(23)), "1Day", "sip")
    closes = [b["c"] for b in daily][-21:]
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
    m = sum(rets) / len(rets); sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (len(rets) - 1))
    iv = max(sd * math.sqrt(252) * IV_MULT, IV_FLOOR)
    b5 = stock_bars(at_et(d, dtime(9, 30)), at_et(d, dtime(11, 29)), "5Min", "sip")
    b5 = {datetime.fromisoformat(b["t"].replace("Z", "+00:00")).astimezone(ET).strftime("%H:%M"): b for b in b5}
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
    return dict(model_iv=round(iv, 4), model_prem=round(prem, 3), model_prem_pct_spot=round(prem / Sx, 5),
                pnl_model=round(out[0] - MODEL_COST, 4), model_exit=out[1])

def bars_trade(rec):
    """Shadow P&L from 1-min option trade bars: buy at the 09:45 ask, TP/SL on bar high/low (stop first),
    exit price less half the 09:45 spread, time exit at the 11:29 bar close."""
    d = date.fromisoformat(rec["date"]); sym = rec["contract"]
    r = data("/v1beta1/options/bars", params={"symbols": sym, "timeframe": "1Min", "start": iso(at_et(d, dtime(9, 46))),
                                              "end": iso(at_et(d, dtime(11, 29, 59))), "limit": 10000})
    bars = (r.get("bars") or {}).get(sym) or []
    if not bars: return dict(pnl_bars=None, bars_exit="no_bars")
    entry = rec["ask_0945"]; half = (rec["ask_0945"] - rec["bid_0945"]) / 2
    tp, sl = entry * (1 + TP) + half, entry * (1 + SL) + half
    for b in bars:
        if b["o"] <= sl: return dict(pnl_bars=round((b["o"] - half) / entry - 1, 4), bars_exit="SL")
        if b["o"] >= tp: return dict(pnl_bars=round((b["o"] - half) / entry - 1, 4), bars_exit="TP")
        if b["l"] <= sl: return dict(pnl_bars=SL, bars_exit="SL")
        if b["h"] >= tp: return dict(pnl_bars=TP, bars_exit="TP")
    return dict(pnl_bars=round((bars[-1]["c"] - half) / entry - 1, 4), bars_exit="TIME", bars_n=len(bars))

def evaluate():
    today = now_et().date()
    for k, rec in sorted(load_days().items()):
        d = date.fromisoformat(k)
        if d >= today or rec.get("evaluated"): continue
        try:
            bars = stock_bars(at_et(d, dtime(9, 30)), at_et(d, dtime(9, 44, 59)), "1Min", "sip")
            n, up, dn = count_candles(bars, d)
            rec.update(n_sip=n, up_sip=up, dn_sip=dn, sig11_sip=int(n == 15 and max(up, dn) >= LIVE_N))
            if rec.get("dir"):
                rec.update(model_trade(d, rec["dir"]))
                if rec.get("model_prem_pct_spot") and rec.get("mid_pct_spot"):
                    rec["mid_vs_model"] = round(rec["mid_pct_spot"] / rec["model_prem_pct_spot"], 3)
                if rec.get("entry_fill") and rec.get("spot_0945") and rec.get("model_prem_pct_spot"):
                    rec["fill_vs_model"] = round(rec["entry_fill"] / rec["spot_0945"] / rec["model_prem_pct_spot"], 3)
                if rec.get("contract"): rec.update(bars_trade(rec))
            rec["evaluated"] = today.isoformat(); save_day(rec); log("evaluated", k)
        except Exception as e:
            log("evaluate failed for", k, e)


# ---------------------------------------------------------------- summary
def summary(since=None):
    days = [r for k, r in sorted(load_days().items()) if not since or k >= since]
    def agg(rows, key):
        v = [r[key] for r in rows if r.get(key) is not None]
        if not v: return "0 trades"
        return f"{len(v)} trades, {sum(x > 0 for x in v)} winners, avg {sum(v) / len(v):+.1%}, total {sum(v):+.1%} of premium"
    print(f"days logged: {len(days)} ({days[0]['date'] if days else '-'} to {days[-1]['date'] if days else '-'})")
    live = [r for r in days if r.get("sig11")]
    print("11+ signals:", len(live), "| filled:", sum(1 for r in live if r.get("entry_fill")))
    print("  live paper P&L:     ", agg(live, "pnl_live"))
    print("  backtest model P&L: ", agg(live, "pnl_model"))
    print("  option-bar P&L:     ", agg(live, "pnl_bars"))
    for N in SHADOW_N:
        rows = [r for r in days if r.get(f"sig{N}")]
        print(f"{N}+ shadow ({len(rows)} signals): bars", agg(rows, "pnl_bars"), "| model", agg(rows, "pnl_model"))
    ratios = [r["mid_vs_model"] for r in days if r.get("mid_vs_model")]
    if ratios: print(f"real 09:45 mid / modelled premium: avg {sum(ratios) / len(ratios):.2f}x over {len(ratios)} days")
    fr = [r["fill_vs_model"] for r in days if r.get("fill_vs_model")]
    if fr: print(f"real fill / modelled premium: avg {sum(fr) / len(fr):.2f}x over {len(fr)} fills")
    agree = [r for r in days if r.get("n_sip") == 15 and r.get("n_iex") == 15]
    if agree: print(f"IEX vs SIP 11+ signal agreement: {sum(r['sig11'] == r['sig11_sip'] for r in agree)}/{len(agree)} days")
    bad = [r["date"] for r in days if r.get("status") in ("EXIT_NOT_FILLED_CHECK_ACCOUNT", "started", "entering", "open")]
    if bad: print("NEEDS ATTENTION:", bad)


# ---------------------------------------------------------------- entry point
def cron():
    """Run by the scheduler twice each weekday (13:15 and 14:15 UTC) so one run lands at ~09:15 ET in both
    EST and EDT. Only the run that starts between 08:30 and 09:44 ET trades; the other exits."""
    t = now_et()
    try: evaluate()
    except Exception as e: log("evaluate error", e)
    if not (dtime(8, 30) <= t.time() <= dtime(9, 44, 30)):
        log("outside the 08:30-09:44 ET start window, not trading this run"); return
    run_day()

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    if cmd == "cron": cron()
    elif cmd == "run": run_day()
    elif cmd == "evaluate": evaluate()
    elif cmd == "check": check()
    elif cmd == "summary": summary(sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else None)
    else: print(__doc__)

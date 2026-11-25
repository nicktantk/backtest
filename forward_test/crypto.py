"""
24/7 crypto paper test of the execution code (PAPER ONLY). Not a strategy: a frequent, simple signal so the
shared order path in execution.py (spread check, limit entry near the mid, TP/SL from the fill, polling exit,
exit ladder, logs, post-trade checks) runs many times a day instead of once every few days.

  Signal (long only, Alpaca crypto is spot): on the last 5 closed 1-minute bars of BTC/USD, ETH/USD or
    SOL/USD, at least 4 closed up and the 5-minute move is >= +0.10%. If no signal has fired for
    FORCE_AFTER_MIN minutes in a session, a "test" trade is taken on BTC/USD so the path still runs.
  Size: fixed $BUDGET notional per trade (small paper size).
  Skip: spread > MAX_SPREAD of the mid at signal time.
  Entry: limit at mid, then mid + 1/4 and mid + 1/2 of the half-spread (so at most mid + 1/4 of the spread),
         re-quoted and repriced every 20 s, unfilled remainder cancelled.
  Exit: TP +0.30% / SL -0.20% on the mid vs the actual fill, polled every 3 s, else time exit after HOLD_MIN.
        Ladder: market, limit at bid, limit at bid x 0.95.
  Checks after every trade: nothing held above dust, no open orders, exit prices on the right side.
  At session start and end: this test's own leftover orders are cancelled and a trade a crashed run left open is
    sold; each is logged as an anomaly. Coins or orders the test did not create are never touched: an exit only
    sells what its own entry added on top of the holding seen just before the buy.

Commands: session [--minutes N] | loop | summary [--since YYYY-MM-DD] | check | flatten
Env: ALPACA_API_KEY_ID, ALPACA_API_SECRET_KEY (paper), optional TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
     CRYPTO_BUDGET, CRYPTO_FORCE_AFTER_MIN.
"""
import json, os, sys, time, traceback, uuid
from datetime import datetime, timedelta
import requests
import execution as X
from execution import now_et, log, trade, data

SYMS = ["BTC/USD", "ETH/USD", "SOL/USD"]
BUDGET = float(os.environ.get("CRYPTO_BUDGET") or 200)
MAX_SPREAD = 0.002                  # 0.20% of mid (options use 10%; crypto majors usually quote far tighter)
N_BARS, N_UP, MIN_MOVE = 5, 4, 0.0010
TP, SL, HOLD_MIN, POLL_S = 0.0030, -0.0020, 8, 3
FORCE_AFTER_MIN = float(os.environ.get("CRYPTO_FORCE_AFTER_MIN") or 10)
COOLDOWN_S = 60
LADDER = (("market", 1.0, 30), ("bid", 1.0, 20), ("bid", 0.95, 20))
EXIT_RESERVE_MIN = 2                # never start a trade that can't finish its exit before the session ends

HERE = os.path.dirname(os.path.abspath(__file__))
LOGDIR = os.path.join(HERE, "log", "crypto")
L = X.Logs(LOGDIR)
A = X.CryptoAdapter()
E = X.Exec(A, L, tag="ctest")                # every order carries client_order_id ctest-...
OPEN = os.path.join(LOGDIR, "open_trade.json")   # a trade still open, so a crashed run can be cleaned up next time


def tg(text):
    tok, chat = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip(), (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    log("TG:", text.replace("\n", " | "))
    if not tok or not chat: return
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          json={"chat_id": chat, "text": text, "disable_web_page_preview": True}, timeout=15)
        log("telegram", r.status_code, "ok" if r.ok else r.text[:200])
    except Exception as e:
        log("telegram failed", e)


def bars(sym, minutes=12):
    end = datetime.now(X.UTC); start = end - timedelta(minutes=minutes)
    r = data("/v1beta3/crypto/us/bars", params={"symbols": sym, "timeframe": "1Min", "limit": 100,
                                                "start": start.strftime("%Y-%m-%dT%H:%M:%SZ")})
    b = (r.get("bars") or {}).get(sym) or []
    cur = end.replace(second=0, microsecond=0)                     # drop the bar still forming
    return [x for x in b if datetime.fromisoformat(x["t"].replace("Z", "+00:00")) < cur]

def signal(sym):
    b = bars(sym)[-N_BARS:]
    if len(b) < N_BARS: return None, dict(n_bars=len(b))
    up = sum(x["c"] > x["o"] for x in b); move = b[-1]["c"] / b[0]["o"] - 1
    info = dict(n_up=up, move_5m=round(move, 6), last_bar=b[-1]["t"])
    return (up >= N_UP and move >= MIN_MOVE), info


def save_trade(rec):
    with open(os.path.join(LOGDIR, "trades.jsonl"), "a") as f: f.write(json.dumps(rec, default=str) + "\n")

def run_trade(sym, kind, info, deadline):
    rec = dict(id=uuid.uuid4().hex[:10], sym=sym, kind=kind, signal_time=now_et().isoformat(timespec="seconds"),
               budget=BUDGET, **info)
    try:
        q = E.spread_check(rec, sym, MAX_SPREAD)
        if not q: return rec
        ok = E.enter(rec, sym, BUDGET, q["mid"], max_spread=MAX_SPREAD)
        if rec.get("qty"): json.dump(rec, open(OPEN, "w"), default=str)       # anything bought is tracked
        if not ok: return rec
        E.brackets(rec, TP, SL)
        end = min(now_et() + timedelta(minutes=HOLD_MIN), deadline)
        reason, trig = E.monitor(rec, sym, end, POLL_S, qlog=lambda r: L.write("quotes", dict(trade_id=rec["id"], **r)))
        E.exit(rec, sym, reason, trig, LADDER)
    except Exception:
        rec["error"] = traceback.format_exc()[-600:]; E.anomaly(rec, "exception", rec["error"][-200:])
        if rec.get("status") == "open":
            try: E.exit(rec, sym, "ERROR", None, LADDER)
            except Exception: rec["error"] += " | exit failed: " + traceback.format_exc()[-300:]
    finally:
        try:
            if rec.get("entry_fill"): E.post_checks(rec, sym)
        except Exception as e: E.anomaly(rec, "post_check_failed", str(e)[:200])
        save_trade(rec)
        if rec.get("status") in ("closed", "skip_spread", "skip_no_quote", "skip_size", "no_fill", "skip_crossed_quote") and os.path.exists(OPEN):
            os.remove(OPEN)
        log("trade", rec.get("status"), sym, kind, rec.get("exit_reason"), rec.get("pnl_pct"), rec.get("anomalies"))
        if rec.get("anomalies"):
            tg(f"Crypto test ANOMALY on {sym} ({kind}): {', '.join(rec['anomalies'])}. Status {rec.get('status')}. Trade id {rec['id']}.")
    return rec


def reconcile(note):
    """Cancel this test's own leftover orders (client_order_id ctest-...) and sell what a crashed earlier
    trade left behind (open_trade.json). Never touches orders or coins that this test did not create.
    Each leftover is an anomaly."""
    found = []
    for o in trade("GET", "/v2/orders", params={"status": "open", "limit": 500}) or []:
        if o.get("asset_class") == "crypto" and E.mine(o):
            found.append(f"open order {o['side']} {o['qty']} {o['symbol']}"); E.cancel(o["id"])
    if os.path.exists(OPEN):
        time.sleep(2)
        rec = json.load(open(OPEN)); sym = rec["sym"]
        found.append(f"unclosed trade {rec['id']} {rec.get('qty_held') or rec.get('qty')} {sym} (status {rec.get('status')})")
        rec.update(kind="cleanup", cleanup_of=rec["id"], id=uuid.uuid4().hex[:10])
        E.exit(rec, sym, "CLEANUP", None, LADDER); save_trade(rec)
        if rec["status"] == "closed": os.remove(OPEN)
    if found:
        L.write("anomalies", dict(kind=f"leftover_{note}", detail="; ".join(found)))
        tg(f"Crypto test ANOMALY: left over at {note}: " + "; ".join(found) + ". Cleaned up.")
    return found


def session(minutes):
    start = now_et(); end = start + timedelta(minutes=minutes)
    acct = trade("GET", "/v2/account")
    if acct.get("crypto_status") not in (None, "ACTIVE"):
        tg(f"Crypto test: paper account crypto_status is {acct.get('crypto_status')}, cannot trade crypto."); return
    left = reconcile("session start")
    trades, last_trade = [], start
    while True:
        t = now_et()
        if t + timedelta(minutes=EXIT_RESERVE_MIN + 2) > end: break     # a trade's hold is cut to fit the session
        fired = None
        for sym in SYMS:
            try: ok, info = signal(sym)
            except Exception as e: log("signal error", sym, e); continue
            if ok: fired = (sym, "signal", info); break
        if not fired and (t - last_trade).total_seconds() >= FORCE_AFTER_MIN * 60:
            fired = (SYMS[0], "test", dict(note=f"no signal for {FORCE_AFTER_MIN:g} min, forced test trade"))
        if fired:
            trades.append(run_trade(*fired, end - timedelta(minutes=EXIT_RESERVE_MIN)))
            last_trade = now_et(); time.sleep(COOLDOWN_S)
        else:
            time.sleep(20)
    left_end = reconcile("session end")
    s = dict(start=start.isoformat(timespec="seconds"), end=now_et().isoformat(timespec="seconds"),
             leftover_start=left, leftover_end=left_end, **tally(trades))
    L.write("sessions", s)
    tg(f"Crypto test session {start:%d %b %H:%M}-{now_et():%H:%M} ET: {fmt_tally(s)}")


def tally(rows):
    st = {}
    for r in rows: st[r.get("status", "?")] = st.get(r.get("status", "?"), 0) + 1
    ex = {}
    for r in rows:
        if r.get("exit_reason"): ex[r["exit_reason"]] = ex.get(r["exit_reason"], 0) + 1
    filled = [r for r in rows if r.get("entry_fill")]
    an = {}
    for r in rows:
        for a in r.get("anomalies") or []: an[a] = an.get(a, 0) + 1
    slip = [r["entry_slip_vs_mid"] for r in filled if r.get("entry_slip_vs_mid") is not None]
    return dict(n=len(rows), statuses=st, exits=ex, anomalies=an, filled=len(filled),
                pnl_usd_net=round(sum(r.get("pnl_usd_net") or 0 for r in filled), 2),
                avg_entry_slip_bps=round(sum(slip) / len(slip) * 1e4, 2) if slip else None,
                signal_trades=sum(r.get("kind") == "signal" for r in rows), test_trades=sum(r.get("kind") == "test" for r in rows))

def fmt_tally(s):
    return (f"{s['n']} attempts ({s['signal_trades']} signal, {s['test_trades']} forced test), {s['filled']} filled. "
            f"Exits {s['exits'] or 'none'}. Statuses {s['statuses'] or 'none'}. "
            f"Avg entry vs mid {s['avg_entry_slip_bps']} bps. Net P&L ${s['pnl_usd_net']:+,.2f}. "
            f"Anomalies: {s['anomalies'] or 'none'}.")

def summary(since=None):
    p = os.path.join(LOGDIR, "trades.jsonl")
    rows = [json.loads(l) for l in open(p)] if os.path.exists(p) else []
    rows = [r for r in rows if r.get("kind") != "cleanup" and (not since or r.get("signal_time", "") >= since)]
    print(fmt_tally(tally(rows)))

def check():
    a = trade("GET", "/v2/account")
    info = {k: a.get(k) for k in ("status", "crypto_status", "equity", "buying_power", "non_marginable_buying_power")}
    for s in SYMS: info[s] = dict(asset=A.asset(s), quote=A.quote(s), signal=signal(s))
    print(json.dumps(info, indent=1, default=str))
    tg(f"Crypto test check: account {a.get('status')}, crypto {a.get('crypto_status')}.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    try:
        if cmd == "session": session(float(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 25)
        elif cmd == "loop":                       # run on your own computer: back-to-back 60-min sessions forever
            while True:
                try: session(60)
                except Exception as e: tg(f"ERROR in crypto test session: {type(e).__name__}: {str(e)[:300]}"); time.sleep(60)
        elif cmd == "summary": summary(sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else None)
        elif cmd == "check": check()
        elif cmd == "flatten": reconcile("manual cleanup")
        else: print(__doc__)
    except Exception as e:
        tg(f"ERROR in crypto test ({cmd}): {type(e).__name__}: {str(e)[:300]}")
        raise

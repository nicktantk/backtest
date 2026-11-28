"""
24/7 crypto paper test of the execution code (PAPER ONLY). Not a strategy: a frequent, simple signal so the
shared order path in execution.py (spread check, limit entry near the mid, TP/SL from the fill, polling exit,
exit ladder, logs, post-trade checks) runs many times a day instead of once every few days.

  Signal (jump rule, the crypto version of the gap + heavy volume rule): on 8 coins, the last 15 minutes moved
    at least 3x that coin's normal 15-minute move (std over the prior 24h) and at least 0.6%, on at least 3x its
    normal 15-minute volume, and the last 5 minutes still move the same way. Rank by |sigma| x volume, top 1.
    Up jump: buy. Down jump: logged and sent to Telegram only, because Alpaca crypto is spot and can't be shorted.
    One trade per coin per hour. CRYPTO_FORCE_AFTER_MIN > 0 adds forced execution-test trades when quiet.
  Size: fixed $BUDGET notional per trade (small paper size).
  Skip: spread > MAX_SPREAD of the mid at signal time.
  Entry: limit at mid, then mid + 1/4 and mid + 1/2 of the half-spread (so at most mid + 1/4 of the spread),
         re-quoted and repriced every 20 s, unfilled remainder cancelled.
  Exit: TP +1.0% / SL -0.6% on the mid vs the actual fill, polled every second, else sold after 45 minutes.
        Ladder: market, limit at bid, limit at bid x 0.95.
  Checks after every trade: nothing held above dust, no open orders, exit prices on the right side.
  At session start and end: this test's own leftover orders are cancelled and a trade a crashed run left open is
    sold; each is logged as an anomaly. Coins or orders the test did not create are never touched: an exit only
    sells what its own entry added on top of the holding seen just before the buy.

Commands: session [--minutes N] | loop | scan-history [days] | summary [--since YYYY-MM-DD] | check | flatten
Env: ALPACA_API_KEY_ID, ALPACA_API_SECRET_KEY (paper), optional TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
     CRYPTO_BUDGET, CRYPTO_FORCE_AFTER_MIN.
"""
import json, os, sys, time, traceback, uuid
from datetime import datetime, timedelta
import requests
import execution as X
from execution import now_et, log, trade, data

SYMS = ["BTC/USD", "ETH/USD", "SOL/USD", "XRP/USD", "DOGE/USD", "AVAX/USD", "LINK/USD", "LTC/USD"]
BUDGET = float(os.environ.get("CRYPTO_BUDGET") or 200)
MAX_SPREAD = 0.002                  # 0.20% of mid (options use 10%; crypto majors usually quote far tighter)
# Jump rule: the crypto version of the gap + heavy volume rule (crypto has no overnight gap, so the "gap" is a
# 15-minute jump that is large for THIS coin, on heavy volume for THIS coin, still moving the same way).
JUMP_SIGMA = float(os.environ.get("CRYPTO_JUMP_SIGMA") or 3.0)   # |15-min move| >= 3x its 15-min std over the prior 24h
JUMP_MIN = 0.006                    # and at least 0.6% in absolute terms
RVOL_MIN = float(os.environ.get("CRYPTO_RVOL_MIN") or 3.0)       # 15-min volume >= 3x its average 15-min volume, prior 24h
TP, SL, HOLD_MIN, POLL_S = 0.010, -0.006, 45, 1   # +1.0% / -0.6% on the mid vs fill, else sell after 45 min (gap rule: +50/-30)
SYM_COOLDOWN_MIN = 60               # one trade per coin per hour, so one jump is not traded twice
FORCE_AFTER_MIN = float(os.environ.get("CRYPTO_FORCE_AFTER_MIN") or 0)   # >0: forced execution-test trade after N quiet min
COOLDOWN_S = 30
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


def _bars(sym, tf, minutes, end=None):
    end = end or datetime.now(X.UTC); start = end - timedelta(minutes=minutes)
    out, tok = [], None
    while True:
        p = {"symbols": sym, "timeframe": tf, "limit": 10000, "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
             "end": end.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if tok: p["page_token"] = tok
        r = data("/v1beta3/crypto/us/bars", params=p)
        out += (r.get("bars") or {}).get(sym) or []
        tok = r.get("next_page_token")
        if not tok: return out

def jump_stats(b1, now):
    """b1: 1-minute bars covering the last ~24h15m. Uses only CLOSED bars (the forming minute is dropped).
    Rolling 15-min windows (non-overlapping, every 15 bars) over the prior 24h give the coin's own normal."""
    cur = now.replace(second=0, microsecond=0)
    b = [x for x in b1 if datetime.fromisoformat(x["t"].replace("Z", "+00:00")) < cur]
    if len(b) < 15 * 40: return None, dict(n_bars=len(b))
    last, prior = b[-15:], b[:-15][-1440:]
    move = last[-1]["c"] / prior[-1]["c"] - 1                          # last close vs close 15 min ago
    vol = sum(x["v"] for x in last)
    chunks = [prior[i:i + 15] for i in range(len(prior) % 15, len(prior), 15)]
    rets = [c[-1]["c"] / c[0]["o"] - 1 for c in chunks]
    m = sum(rets) / len(rets); sd = (sum((r - m) ** 2 for r in rets) / (len(rets) - 1)) ** 0.5
    avgv = sum(sum(x["v"] for x in c) for c in chunks) / len(chunks)
    m5 = last[-1]["c"] / last[-6]["c"] - 1                             # still moving the same way over the last 5 min
    info = dict(move_15m=round(move, 5), sd_15m=round(sd, 5), sigma=round(move / sd, 2) if sd else None,
                rvol=round(vol / avgv, 2) if avgv else None, move_5m=round(m5, 5), last_bar=last[-1]["t"],
                score=round(abs(move / sd) * (vol / avgv), 2) if sd and avgv else None)
    fired = bool(sd and avgv and abs(move) >= max(JUMP_SIGMA * sd, JUMP_MIN) and vol >= RVOL_MIN * avgv and m5 * move > 0)
    info["direction"] = (1 if move > 0 else -1) if fired else 0
    return fired, info

def signal(sym):
    return jump_stats(_bars(sym, "1Min", 24 * 60 + 20), datetime.now(X.UTC))

def scan_history(days):
    """How often the jump rule would have fired over the last N days (signals at most once per coin per hour)."""
    end = datetime.now(X.UTC).replace(second=0, microsecond=0)
    for sym in SYMS:
        b = _bars(sym, "1Min", (days + 1) * 1440, end)
        if not b: print(sym, "no bars"); continue
        idx = {x["t"]: i for i, x in enumerate(b)}
        ups = dns = 0; last = None
        for i in range(1460, len(b)):
            t = datetime.fromisoformat(b[i]["t"].replace("Z", "+00:00")) + timedelta(minutes=1)
            if last and t - last < timedelta(minutes=SYM_COOLDOWN_MIN): continue
            ok, info = jump_stats(b[i - 1460:i + 1], t)
            if ok:
                last = t; ups += info["direction"] > 0; dns += info["direction"] < 0
        print(f"{sym}: {ups} up / {dns} down signals in {days} days ({len(b)} bars)")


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


def session(minutes, report_every_h=6):
    start = now_et(); end = start + timedelta(minutes=minutes)
    acct = trade("GET", "/v2/account")
    if acct.get("crypto_status") not in (None, "ACTIVE"):
        tg(f"Crypto test: paper account crypto_status is {acct.get('crypto_status')}, cannot trade crypto."); return
    left = reconcile("session start")
    tg(f"Crypto jump rule running from {start:%d %b %H:%M} ET on {len(SYMS)} coins, ${BUDGET:,.0f} a trade, long only.")
    trades, last_trade, last_report, sym_last = [], start, start, {}
    while True:
        t = now_et()
        if t + timedelta(minutes=EXIT_RESERVE_MIN + 2) > end: break     # a trade's hold is cut to fit the session
        fired = []
        for sym in SYMS:
            if sym in sym_last and t - sym_last[sym] < timedelta(minutes=SYM_COOLDOWN_MIN): continue
            try: ok, info = signal(sym)
            except Exception as e: log("signal error", sym, str(e)[:200]); continue
            if not ok: continue
            sym_last[sym] = t
            if info["direction"] < 0:          # Alpaca crypto is spot only: a down jump can't be shorted
                L.write("shadow", dict(sym=sym, note="down jump, not traded (no shorting)", **info))
                tg(f"Crypto jump DOWN on {sym}: {info['move_15m']:+.2%} in 15 min ({info['sigma']}x normal), volume {info['rvol']}x. Not traded: spot only, no shorting.")
                continue
            fired.append((sym, info))
        kind = "signal"
        if not fired and FORCE_AFTER_MIN > 0 and (t - last_trade).total_seconds() >= FORCE_AFTER_MIN * 60:
            fired, kind = [(SYMS[0], dict(note=f"no signal for {FORCE_AFTER_MIN:g} min, forced test trade"))], "test"
        if fired:
            sym, info = max(fired, key=lambda f: f[1].get("score") or 0)     # rank like the gap rule: top 1
            tg(f"Crypto jump UP on {sym}: {info.get('move_15m', 0):+.2%} in 15 min ({info.get('sigma')}x normal), volume {info.get('rvol')}x. Buying ${BUDGET:,.0f}." if kind == "signal" else f"Crypto forced test trade on {sym}.")
            r = run_trade(sym, kind, info, end - timedelta(minutes=EXIT_RESERVE_MIN)); trades.append(r)
            if r.get("exit_fill"):
                tg(f"Crypto {sym} {kind}: bought at {r['entry_fill']:.6g}, sold at {r['exit_fill']:.6g} ({r['exit_reason']}). "
                   f"P&L {r['pnl_pct']:+.2%} = ${r.get('pnl_usd_net') or 0:+,.2f} after the coin fee.")
            elif r.get("status", "").startswith("skip") or r.get("status") == "no_fill":
                tg(f"Crypto {sym}: no trade ({r.get('status')}{', ' + r['note'] if r.get('note') else ''}).")
            last_trade = now_et(); time.sleep(COOLDOWN_S)
        else:                                   # the rule uses closed 1-min bars: scan 3 s after each minute closes
            n = now_et(); time.sleep(60 - n.second - n.microsecond / 1e6 + 3)
        if now_et() - last_report >= timedelta(hours=report_every_h):
            tg(f"Crypto jump rule, last {report_every_h}h: {fmt_tally(tally([x for x in trades if x.get('signal_time', '') >= last_report.isoformat()]))}")
            last_report = now_et()
    left_end = reconcile("session end")
    s = dict(start=start.isoformat(timespec="seconds"), end=now_et().isoformat(timespec="seconds"),
             leftover_start=left, leftover_end=left_end, **tally(trades))
    L.write("sessions", s)
    tg(f"Crypto session {start:%d %b %H:%M}-{now_et():%H:%M} ET: {fmt_tally(s)}")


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
    for s in SYMS:
        try: info[s] = dict(asset=A.asset(s), quote=A.quote(s), signal=signal(s))
        except Exception as e: info[s] = f"ERROR {e}"
    print(json.dumps(info, indent=1, default=str))
    tg(f"Crypto test check: account {a.get('status')}, crypto {a.get('crypto_status')}.")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "summary"
    try:
        if cmd == "session": session(float(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 25)
        elif cmd == "loop":                       # run on your own computer: back-to-back 60-min sessions forever
            while True:                       # one long session; it re-checks for leftovers if it ever restarts
                try: session(7 * 24 * 60)
                except Exception as e: tg(f"ERROR in crypto test session: {type(e).__name__}: {str(e)[:300]}"); time.sleep(60)
        elif cmd == "scan-history": scan_history(int(sys.argv[2]) if len(sys.argv) > 2 else 7)
        elif cmd == "summary": summary(sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else None)
        elif cmd == "check": check()
        elif cmd == "flatten": reconcile("manual cleanup")
        else: print(__doc__)
    except Exception as e:
        tg(f"ERROR in crypto test ({cmd}): {type(e).__name__}: {str(e)[:300]}")
        raise

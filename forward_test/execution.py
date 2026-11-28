"""
Shared order execution for the Alpaca paper forward tests (PAPER ONLY).

One code path for: spread check vs the mid at signal time, limit entry near the mid with repricing,
take-profit / stop computed from the ACTUAL fill, quote polling until an exit, an exit ladder, order and
quote logs, and post-trade checks that nothing is left open. The instrument specifics (how to quote, round
prices and quantities, time in force, position lookup) live in an adapter, so options (forward.py) and
crypto (crypto.py) can run the same steps.

Every function returns plain dicts and writes them to the trade record `rec`, so a bug shows up in the log.
"""
import json, math, os, time, uuid
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from datetime import datetime
from zoneinfo import ZoneInfo
import requests

ET, UTC = ZoneInfo("America/New_York"), ZoneInfo("UTC")
TRADE_URL = "https://paper-api.alpaca.markets"     # PAPER ONLY. Never change to api.alpaca.markets.
DATA_URL = "https://data.alpaca.markets"
assert TRADE_URL == "https://paper-api.alpaca.markets", "forward tests must only run on paper"

S = requests.Session()
S.headers.update({"APCA-API-KEY-ID": os.environ.get("ALPACA_API_KEY_ID", "").strip(),
                  "APCA-API-SECRET-KEY": os.environ.get("ALPACA_API_SECRET_KEY", "").strip()})
DONE = ("filled", "canceled", "expired", "rejected")


def now_et(): return datetime.now(ET)
def log(*a): print(now_et().strftime("%m-%d %H:%M:%S"), *a, flush=True)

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


class Logs:
    """Append-only JSONL logs in one folder: orders, quotes, anomalies."""
    def __init__(self, folder): self.dir = folder; os.makedirs(folder, exist_ok=True)
    def write(self, name, row):
        row = {"logged": now_et().isoformat(timespec="seconds"), **row}
        with open(os.path.join(self.dir, name + ".jsonl"), "a") as f: f.write(json.dumps(row, default=str) + "\n")


class Adapter:
    """Instrument specifics. Subclasses: CryptoAdapter here; an options adapter can wrap forward.py's helpers."""
    tif = "day"
    def quote(self, sym): raise NotImplementedError          # -> dict(bid, ask, mid, t) or None
    def round_px(self, sym, px, up): raise NotImplementedError
    def round_qty(self, sym, qty): raise NotImplementedError  # rounds DOWN to a valid size, 0 if below the minimum
    def position_qty(self, sym): raise NotImplementedError    # what the broker says we hold now
    def multiplier(self, sym): return 1                       # 100 for options
    def fmt_qty(self, q): return str(q)


class CryptoAdapter(Adapter):
    tif = "gtc"                     # Alpaca crypto accepts gtc / ioc only
    def __init__(self): self._asset = {}

    def asset(self, sym):
        if sym not in self._asset:
            a = trade("GET", f"/v2/assets/{sym.replace('/', '')}")
            self._asset[sym] = dict(px_inc=float(a.get("price_increment") or 0.01),
                                    qty_inc=float(a.get("min_trade_increment") or 1e-9),
                                    min_qty=float(a.get("min_order_size") or 0), tradable=a.get("tradable"))
        return self._asset[sym]

    def quote(self, sym):
        q = (data("/v1beta3/crypto/us/latest/quotes", params={"symbols": sym}).get("quotes") or {}).get(sym)
        if not q or not q.get("ap") or not q.get("bp"): return None
        return dict(bid=q["bp"], ask=q["ap"], mid=(q["bp"] + q["ap"]) / 2, t=q.get("t"))

    def round_px(self, sym, px, up):
        """Decimal rounding to the asset's increment: float floor(px / 1e-9) turned 57951.35 into 57951.349999999."""
        inc = Decimal(repr(self.asset(sym)["px_inc"]))
        return float(Decimal(repr(round(px, 9))).quantize(inc, rounding=ROUND_CEILING if up else ROUND_FLOOR))

    def round_qty(self, sym, qty):
        a = self.asset(sym)
        q = float(Decimal(repr(round(qty, 12))).quantize(Decimal(repr(a["qty_inc"])), rounding=ROUND_FLOOR))
        return q if q >= a["min_qty"] and q > 0 else 0

    def position_qty(self, sym):
        p = trade("GET", f"/v2/positions/{sym.replace('/', '')}", ok404=True)
        return float(p["qty"]) if p else 0.0

    def fmt_qty(self, q): return f"{q:.9f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- orders
class Exec:
    def __init__(self, adapter, logs, tag="fwd"): self.a, self.L, self.tag = adapter, logs, tag

    def submit(self, sym, side, typ, qty, limit=None, tif=None):
        body = {"symbol": sym, "qty": self.a.fmt_qty(qty), "side": side, "type": typ, "time_in_force": tif or self.a.tif}
        body["client_order_id"] = f"{self.tag}-{uuid.uuid4().hex[:20]}"         # marks the order as this test's
        if limit is not None: body["limit_price"] = f"{limit:.10f}".rstrip("0").rstrip(".")
        try:
            o = trade("POST", "/v2/orders", json=body)
        except Exception as e:
            self.L.write("orders", dict(event="reject", body=body, error=str(e)[:300])); raise
        self.L.write("orders", dict(event="submit", body=body, id=o.get("id"), status=o.get("status")))
        return o

    def mine(self, o): return (o.get("client_order_id") or "").startswith(self.tag + "-")

    def get(self, oid): return trade("GET", f"/v2/orders/{oid}")

    def cancel(self, oid):
        try: trade("DELETE", f"/v2/orders/{oid}")
        except Exception as e: log("cancel failed", oid, e)

    def settle(self, oid, secs):
        """Wait up to `secs` for a fill, cancel what is left, return (filled qty, avg price, final order)."""
        end = time.time() + secs
        while True:
            o = self.get(oid)
            if o["status"] in DONE or time.time() >= end: break
            time.sleep(1)
        if o["status"] not in DONE:
            self.cancel(oid)
            for _ in range(10):                                 # a cancel can race a fill: wait for a final state
                time.sleep(1); o = self.get(oid)
                if o["status"] in DONE: break
        q = float(o.get("filled_qty") or 0)
        px = float(o["filled_avg_price"]) if q else 0.0
        self.L.write("orders", dict(event="final", id=oid, status=o["status"], filled_qty=q, avg=px,
                                    limit=o.get("limit_price"), type=o.get("type"), side=o.get("side")))
        return q, px, o

    # ------------------------------------------------------------ steps
    def spread_check(self, rec, sym, max_spread):
        """Quote at signal time; returns the quote or None (skip) if the spread is over max_spread of the mid."""
        q = self.a.quote(sym)
        if not q:
            rec.update(status="skip_no_quote"); return None
        sp = (q["ask"] - q["bid"]) / q["mid"]
        rec.update(sig_bid=q["bid"], sig_ask=q["ask"], sig_mid=q["mid"], sig_quote_t=q["t"], sig_spread=round(sp, 6))
        if q["ask"] < q["bid"]:
            rec.update(status="skip_crossed_quote"); return None
        if sp > max_spread:
            rec.update(status="skip_spread", note=f"spread {sp:.3%} of mid > {max_spread:.3%}"); return None
        return q

    def enter(self, rec, sym, budget, sig_mid, steps=(0.0, 0.25, 0.5), wait_s=20, max_chase=0.5, max_spread=None, wide_wait_s=15):
        """Buy up to `budget` dollars: limit at mid, then stepped toward the ask (fraction of the half-spread),
        re-quoting each step. Never pays more than sig_mid + max_chase x the signal half-spread, and skips a
        step whose live spread is over max_spread. Records every attempt."""
        att = rec.setdefault("entry_attempts", [])
        got, cost = 0.0, 0.0
        rec["qty_before"] = before = self.a.position_qty(sym)                 # someone else's holding: never sold
        cap = sig_mid + max_chase * (rec["sig_ask"] - rec["sig_bid"]) / 2
        mult = self.a.multiplier(sym)
        for frac in steps:
            q = self.a.quote(sym)
            if not q: att.append(dict(step=frac, note="no quote")); time.sleep(2); continue
            sp = (q["ask"] - q["bid"]) / q["mid"]
            if max_spread is not None and sp > max_spread:
                att.append(dict(step=frac, bid=q["bid"], ask=q["ask"], note=f"spread {sp:.3%} too wide, waited, no chase"))
                time.sleep(wide_wait_s); continue
            px = self.a.round_px(sym, min(q["mid"] + frac * (q["ask"] - q["mid"]), cap), up=False)
            qty = self.a.round_qty(sym, (budget - cost) / (px * mult))
            if qty <= 0:
                if got == 0: rec.update(status="skip_size", note=f"budget ${budget:,.2f} below minimum size at {px}")
                break
            o = self.submit(sym, "buy", "limit", qty, px)
            f, avg, _ = self.settle(o["id"], wait_s)
            att.append(dict(step=frac, bid=q["bid"], ask=q["ask"], mid=q["mid"], limit=px, qty=qty, filled=f, avg=avg))
            got += f; cost += f * avg * mult
            if f >= qty - 1e-12: break
        if got == 0:
            if rec.get("status") != "skip_size": rec["status"] = "no_fill"
            return False
        fill = cost / got / mult
        held = self.a.position_qty(sym) - before
        rec.update(status="open", qty=got, qty_held=held, entry_fill=fill, entry_cost=round(cost, 4),
                   entry_slip_vs_mid=round(fill / sig_mid - 1, 6), entry_time=now_et().isoformat(timespec="seconds"))
        if abs(held - got) > 1e-9:
            frac = 1 - held / got
            if 0 < frac <= 0.005: rec["fee_in_asset_frac"] = round(frac, 6)     # Alpaca crypto takes the buy fee in the coin
            else: self.anomaly(rec, "position_qty_differs_from_fill", f"filled {got}, broker holds {held}")
        return True

    def brackets(self, rec, tp, sl):
        """Target and stop from the ACTUAL fill, never from the signal mid."""
        f = rec["entry_fill"]
        rec.update(tp_px=f * (1 + tp), sl_px=f * (1 + sl), tp_pct=tp, sl_pct=sl)
        if rec["sig_mid"] <= rec["sl_px"] or rec["sig_mid"] >= rec["tp_px"]:
            self.anomaly(rec, "signal_mid_outside_brackets", f"mid {rec['sig_mid']} vs SL {rec['sl_px']:.6g} / TP {rec['tp_px']:.6g}")

    def monitor(self, rec, sym, deadline, poll_s=3, qlog=None):
        """Poll the mid; return (reason, trigger mid). Stops first if a quote crosses both."""
        n = 0
        while True:
            q = self.a.quote(sym); t = now_et()
            if q: rec.update(exit_trigger_bid=q["bid"], exit_trigger_ask=q["ask"])     # to measure exit slippage vs the bid
            if t >= deadline: return "TIME", (q or {}).get("mid")
            if q:
                n += 1
                pnl = q["mid"] / rec["entry_fill"] - 1
                if qlog and n % 5 == 1: qlog(dict(sym=sym, bid=q["bid"], ask=q["ask"], mid=q["mid"], t=q["t"], pnl_mid=round(pnl, 6)))
                if q["mid"] <= rec["sl_px"]: return "SL", q["mid"]
                if q["mid"] >= rec["tp_px"]: return "TP", q["mid"]
            time.sleep(poll_s)

    def exit(self, rec, sym, reason, trig_mid, ladder=(("market", 1.0, 120), ("bid", 1.0, 120), ("bid", 0.95, 120))):
        """Sell what the BROKER says we hold (not what we think we bought). Default ladder matches forward.py:
        market, then a limit at the bid, then a limit at bid x 0.95, each with its own wait."""
        rec.update(exit_reason=reason, exit_trigger_mid=trig_mid, exit_trigger_time=now_et().isoformat(timespec="seconds"))
        now_held = self.a.position_qty(sym)
        held = min(now_held - rec.get("qty_before", 0), rec.get("qty_held") or rec.get("qty") or 0)   # only what this trade added
        rec["qty_seen_at_exit"] = now_held
        left = self.a.round_qty(sym, held) if held > 0 else 0
        rec["exit_qty_target"] = left
        if held > 0 and left == 0: self.anomaly(rec, "dust_below_min_size", f"holding {held}, below minimum order size")
        sold, value = 0.0, 0.0
        for step, k, wait in ladder:
            if left <= 1e-12: break
            try:
                if step == "market":
                    o = self.submit(sym, "sell", "market", left)
                else:
                    q = self.a.quote(sym)
                    if not q: continue
                    o = self.submit(sym, "sell", "limit", left, self.a.round_px(sym, q["bid"] * k, up=False))
            except Exception as e:
                rec.setdefault("exit_errors", []).append(f"{step}: {str(e)[:200]}"); continue
            f, avg, _ = self.settle(o["id"], wait)
            sold += f; value += f * avg * self.a.multiplier(sym); left = round(left - f, 9)
        if sold:
            ex = value / sold / self.a.multiplier(sym)
            rec.update(exit_fill=ex, exit_time=now_et().isoformat(timespec="seconds"),
                       exit_slip_vs_trigger=round(ex / trig_mid - 1, 6) if trig_mid else None,
                       exit_slip_vs_bid=round(ex / rec["exit_trigger_bid"] - 1, 6) if rec.get("exit_trigger_bid") else None,
                       pnl_pct=round(ex / rec["entry_fill"] - 1, 6) if rec.get("entry_fill") else None,
                       pnl_usd=round(value - rec["entry_fill"] * sold * self.a.multiplier(sym), 4),
                       pnl_usd_net=round(value - rec["entry_cost"], 4))     # after any fee taken in the asset
        rec["status"] = "closed" if left <= 1e-12 else "EXIT_NOT_FILLED"
        if left > 1e-12: self.anomaly(rec, "exit_not_filled", f"{left} {sym} not sold")

    def post_checks(self, rec, sym):
        """After a trade: no position left above dust and no open orders on the symbol."""
        held = self.a.position_qty(sym); rec["qty_after"] = held
        if self.a.round_qty(sym, held - rec.get("qty_before", 0)) > 0: self.anomaly(rec, "position_left_open", f"{held} {sym} still held")
        oo = [o for o in (trade("GET", "/v2/orders", params={"status": "open", "limit": 500}) or [])
              if o.get("symbol", "").replace("/", "") == sym.replace("/", "") and self.mine(o)]
        if oo: self.anomaly(rec, "open_orders_left", f"{len(oo)} open orders on {sym}")
        if rec.get("exit_reason") == "SL" and rec.get("exit_fill") and rec["exit_fill"] > rec["entry_fill"]:
            self.anomaly(rec, "stop_exit_above_entry", "an SL exit filled above entry")
        if rec.get("exit_reason") == "TP" and rec.get("exit_fill") and rec["exit_fill"] < rec["entry_fill"]:
            self.anomaly(rec, "tp_exit_below_entry", "a TP exit filled below entry (target reached on mid, sold under fill)")

    def anomaly(self, rec, kind, detail):
        rec.setdefault("anomalies", []).append(kind)
        self.L.write("anomalies", dict(kind=kind, detail=detail, trade_id=rec.get("id"), sym=rec.get("sym")))
        log("ANOMALY", kind, detail)

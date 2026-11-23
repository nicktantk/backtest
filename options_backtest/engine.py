"""Options strategy backtester on daily closes with modelled (Black-Scholes) option prices.

No historical option quotes are used. Every option price is a Black-Scholes value from an
implied-vol proxy (see data.py) plus a volatility skew, and every trade pays a modelled
bid-ask half-spread on each leg at entry and exit plus $0.65 per contract commission.
"""
import numpy as np, pandas as pd
from scipy.special import ndtr, ndtri
from data import half_spread_frac, ETFS

COMM = 0.65 / 100          # per share-equivalent, per contract per side (IBKR-like)

def skew_iv(atm, k, s, T, etf):
    z = np.log(k / s) / (atm * np.sqrt(np.maximum(T, 1e-6)))
    z = np.clip(z, -3, 3)
    a = 0.15 if etf else 0.08
    return np.clip(atm * (1 - a * z + 0.02 * z * z), 0.05, 4.0)

def bs(s, k, T, r, v, cp):
    T = np.maximum(T, 1e-8)
    sq = v * np.sqrt(T)
    d1 = (np.log(s / k) + (r + 0.5 * v * v) * T) / sq
    d2 = d1 - sq
    if cp == 'C':
        return s * ndtr(d1) - k * np.exp(-r * T) * ndtr(d2)
    return k * np.exp(-r * T) * ndtr(-d2) - s * ndtr(-d1)

def strike_for_delta(s, T, r, atm, delta, cp, etf):
    """Strike whose (skewed) Black-Scholes delta equals `delta` (abs value, 0-1)."""
    k = s
    for _ in range(4):
        v = skew_iv(atm, k, s, T, etf)
        n = ndtri(delta) if cp == 'C' else ndtri(1 - delta)
        k = s * np.exp(-n * v * np.sqrt(T) + (r + 0.5 * v * v) * T)
    return k

# ---- strategy definitions ------------------------------------------------------------
# leg: (kind, selector, qty, dte_key) kind in C/P/S(stock); selector = delta or 'atm'
# rules: tp (fraction of credit captured, or fraction gain on debit), sl, exit_dte, filter
STRATS = {
 'long_call':        dict(legs=[('C', .50, 1, 'n')], dte=45, tp=1.0, sl=0.5, exit_dte=21),
 'long_put':         dict(legs=[('P', .50, 1, 'n')], dte=45, tp=1.0, sl=0.5, exit_dte=21),
 'long_straddle':    dict(legs=[('C', 'atm', 1, 'n'), ('P', 'atm', 1, 'n')], dte=45, tp=0.5, sl=0.4, exit_dte=21),
 'bull_call_debit':  dict(legs=[('C', .50, 1, 'n'), ('C', .25, -1, 'n')], dte=45, tp=0.5, sl=0.5, exit_dte=21, tp_of_max=True),
 'bear_put_debit':   dict(legs=[('P', .50, 1, 'n'), ('P', .25, -1, 'n')], dte=45, tp=0.5, sl=0.5, exit_dte=21, tp_of_max=True),
 'cash_secured_put': dict(legs=[('P', .30, -1, 'n')], dte=45, tp=0.5, sl=None, exit_dte=21),
 'covered_call':     dict(legs=[('S', None, 1, 'n'), ('C', .30, -1, 'n')], dte=35, tp=None, sl=None, exit_dte=0),
 'collar':           dict(legs=[('S', None, 1, 'n'), ('C', .30, -1, 'n'), ('P', .20, 1, 'n')], dte=35, tp=None, sl=None, exit_dte=0),
 'bull_put_spread':  dict(legs=[('P', .30, -1, 'n'), ('P', .15, 1, 'n')], dte=45, tp=0.5, sl=2.0, exit_dte=21),
 'bear_call_spread': dict(legs=[('C', .30, -1, 'n'), ('C', .15, 1, 'n')], dte=45, tp=0.5, sl=2.0, exit_dte=21),
 'iron_condor':      dict(legs=[('P', .20, -1, 'n'), ('P', .10, 1, 'n'), ('C', .20, -1, 'n'), ('C', .10, 1, 'n')], dte=45, tp=0.5, sl=2.0, exit_dte=21),
 'short_strangle':   dict(legs=[('P', .20, -1, 'n'), ('C', .20, -1, 'n')], dte=45, tp=0.5, sl=2.0, exit_dte=21),
 'call_calendar':    dict(legs=[('C', 'atm', -1, 'n'), ('C', 'atm', 1, 'f')], dte=30, far=60, tp=0.25, sl=0.5, exit_dte=5),
 # a-priori variants (fixed before seeing results): trend filter and earnings avoidance
 'bull_put_spread_trend': dict(legs=[('P', .30, -1, 'n'), ('P', .15, 1, 'n')], dte=45, tp=0.5, sl=2.0, exit_dte=21, filt='up200'),
 'cash_secured_put_trend': dict(legs=[('P', .30, -1, 'n')], dte=45, tp=0.5, sl=None, exit_dte=21, filt='up200'),
 'bull_put_spread_noearn': dict(legs=[('P', .30, -1, 'n'), ('P', .15, 1, 'n')], dte=45, tp=0.5, sl=2.0, exit_dte=21, noearn=True),
 'iron_condor_noearn': dict(legs=[('P', .20, -1, 'n'), ('P', .10, 1, 'n'), ('C', .20, -1, 'n'), ('C', .10, 1, 'n')], dte=45, tp=0.5, sl=2.0, exit_dte=21, noearn=True),
 'cash_secured_put_noearn': dict(legs=[('P', .30, -1, 'n')], dte=45, tp=0.5, sl=None, exit_dte=21, noearn=True),
}
DEBIT = {'long_call', 'long_put', 'long_straddle', 'bull_call_debit', 'bear_put_debit', 'call_calendar'}

def run(t, P, name, ivcol='iv', step=5, warm=252):
    spec = STRATS[name]
    etf = t in ETFS
    hsf = half_spread_frac(t)
    # Prices are split-adjusted (NVDA traded near $1 in 2016 on this basis), so dollar floors are
    # expressed relative to a typical $150 share price ($500 for SPY/QQQ): a $0.025 minimum
    # half-spread and $0.65 per contract commission at that price level.
    ref = 500.0 if t in ('SPY', 'QQQ') else 150.0
    floor_k = (0.01 if t in ('SPY', 'QQQ') else 0.025) / ref
    comm_k = COMM / ref
    dates = P.index; S = P.Close.values; IV = P[ivcol].values; R = P.r.values
    up200 = (P.Close > P.sma200).values; earn = P.earn.values
    dnum = dates.values.astype('datetime64[D]').astype(np.int64)
    trades, daily = [], {}
    n = len(P)
    for i in range(warm, n - 5, step):
        if spec.get('filt') == 'up200' and not up200[i]:
            continue
        exp_near = dnum[i] + spec['dte']
        e = np.searchsorted(dnum, exp_near, side='right') - 1     # last trading day on/before expiry
        if dnum[e] < exp_near - 4 or e >= n:   # expiry beyond the data
            continue
        last = e
        if spec['exit_dte'] > 0:
            last = np.searchsorted(dnum, exp_near - spec['exit_dte'], side='right') - 1
        if spec.get('noearn') and earn[i + 1:last + 1].any():
            continue
        s0, r0, a0 = S[i], R[i], IV[i]
        Tn = spec['dte'] / 365; Tf = spec.get('far', spec['dte']) / 365
        legs = []
        for kind, sel, q, dk in spec['legs']:
            if kind == 'S':
                legs.append((kind, None, q, None)); continue
            T = Tn if dk == 'n' else Tf
            k = s0 if sel == 'atm' else strike_for_delta(s0, T, r0, a0, sel, kind, etf)
            legs.append((kind, k, q, dk))
        # path of mids from i to last
        idx = np.arange(i, last + 1)
        s = S[idx]; a = IV[idx]; r = R[idx]
        tn = (exp_near - dnum[idx]) / 365.0
        tf = (dnum[i] + spec.get('far', spec['dte']) - dnum[idx]) / 365.0
        mids = []
        for kind, k, q, dk in legs:
            if kind == 'S':
                mids.append(s.copy()); continue
            T = tn if dk == 'n' else tf
            v = skew_iv(a, k, s, T, etf)
            m = bs(s, k, T, r, v, kind)
            if idx[-1] == e and dk == 'n' and spec['exit_dte'] == 0:
                m[-1] = max(0.0, s[-1] - k) if kind == 'C' else max(0.0, k - s[-1])
            mids.append(m)
        mids = np.array(mids); qs = np.array([l[2] for l in legs], float)
        is_opt = np.array([l[0] != 'S' for l in legs])
        val = (qs[:, None] * mids).sum(0)                      # mid value of position (per share)
        def cost(col, expiry=False):
            m = mids[:, col]
            floor, comm = floor_k * s[col], comm_k * s[col]
            c = 0.0
            for j in range(len(legs)):
                if not is_opt[j]:
                    c += abs(qs[j]) * 0.0002 * m[j]
                elif expiry:
                    if m[j] > 0.005: c += abs(qs[j]) * (0.5 * floor + comm)   # settle ITM at intrinsic
                else:
                    c += abs(qs[j]) * (max(floor, hsf * m[j]) + comm)
            return c
        entry_cost = cost(0)
        v0 = val[0]
        credit = -v0                                          # >0 for credit trades
        # max loss on risk capital: payoff grid at near expiry (far legs valued at BS for calendars)
        grid = s0 * np.exp(np.linspace(-4, 2.5, 400))
        pay = np.zeros_like(grid)
        for (kind, k, q, dk) in legs:
            if kind == 'S': pay += q * grid
            elif dk == 'f':
                pay += q * bs(grid, k, (spec['far'] - spec['dte']) / 365, r0, a0, kind)
            else: pay += q * (np.maximum(grid - k, 0) if kind == 'C' else np.maximum(k - grid, 0))
        pnl_grid = pay - v0 - entry_cost
        maxloss = -pnl_grid.min()
        unbounded = pnl_grid[-1] < pnl_grid[-20] - 1e-9 and pnl_grid[-1] < 0
        if any(l[0] == 'C' and l[2] < 0 for l in legs) and not any(l[0] == 'S' for l in legs) and unbounded:
            maxloss = max(0.20 * s0 + credit, maxloss * 0)   # Reg-T style margin for naked short call
        if name == 'short_strangle':
            maxloss = 0.20 * s0 + credit                     # naked margin approximation
        if any(l[0] == 'S' for l in legs):
            maxloss = v0 + entry_cost   # stock strategies: capital = cash outlay
        risk = max(maxloss, 0.0001 * s0)
        # exit scan
        pnl_mid = val - v0
        exit_j = len(idx) - 1; reason = 'time' if spec['exit_dte'] > 0 else 'expiry'
        maxprofit = pay.max() - v0 if name in ('bull_call_debit', 'bear_put_debit') else None
        for j in range(1, len(idx)):
            if name in DEBIT:
                base = v0
                if spec['tp'] is not None:
                    target = spec['tp'] * (maxprofit if spec.get('tp_of_max') else base)
                    if pnl_mid[j] >= target: exit_j, reason = j, 'tp'; break
                if spec['sl'] is not None and pnl_mid[j] <= -spec['sl'] * base: exit_j, reason = j, 'sl'; break
            else:
                if credit > 0 and spec['tp'] is not None and pnl_mid[j] >= spec['tp'] * credit: exit_j, reason = j, 'tp'; break
                if credit > 0 and spec['sl'] is not None and pnl_mid[j] <= -spec['sl'] * credit: exit_j, reason = j, 'sl'; break
        at_expiry = (idx[exit_j] == e and spec['exit_dte'] == 0)
        exit_cost = cost(exit_j, expiry=at_expiry)
        pnl = pnl_mid[exit_j] - entry_cost - exit_cost
        # daily P&L stream on risk capital (costs booked on entry/exit days)
        steps = np.diff(pnl_mid[:exit_j + 1], prepend=0.0)
        steps[0] -= entry_cost; steps[-1] -= exit_cost
        for j in range(exit_j + 1):
            dts = dates[idx[j]]
            daily.setdefault(dts, []).append(steps[j] / risk)
        trades.append(dict(ticker=t, strat=name, entry=dates[i], exit=dates[idx[exit_j]], days=exit_j,
                           spot=s0, iv=a0, credit=credit, risk=risk, pnl=pnl, ret=pnl / risk,
                           reason=reason, stock_ret=S[idx[exit_j]] / s0 - 1))
    return trades, daily

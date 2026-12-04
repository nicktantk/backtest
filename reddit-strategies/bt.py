"""Daily ETF backtests of strategies that recur on r/algotrading.
Signals use the close of day t; trades fill at that close (MOC) unless delay=1.
Costs are charged per unit of turnover. Idle cash earns the 13-week T-bill rate."""
import numpy as np, pandas as pd

D = 'data/'
def load(t):
    d = pd.read_csv(D + t + '.csv', index_col=0, parse_dates=True)
    return d[['Open', 'High', 'Low', 'Close']].astype(float)

IRX = load('IRX')['Close'] / 100
def rf_daily(idx):
    return (IRX.reindex(idx).ffill() / 252).fillna(0)

def run(px, pos, cost_bps=5, delay=0, lev=1.0, er=0.0):
    """px: close series; pos: target weight in [0,1] decided at close t.
    lev/er model a daily-rebalanced leveraged ETF (borrow at T-bill + expense ratio)."""
    r = px.pct_change().fillna(0)
    rf = rf_daily(px.index)
    if lev != 1.0:
        r = lev * r - (lev - 1) * rf - er / 252
    w = pos.shift(1 + delay).fillna(0)
    turn = w.diff().abs().fillna(w.abs())
    ret = w * r + (1 - w) * rf - turn * cost_bps / 1e4
    return ret, w

def stats(ret, w=None, rf=None):
    ret = ret.dropna()
    if rf is None: rf = rf_daily(ret.index)
    n = len(ret) / 252
    eq = (1 + ret).cumprod()
    cagr = eq.iloc[-1] ** (1 / n) - 1
    ex = ret - rf.reindex(ret.index).fillna(0)
    sh = ex.mean() / ret.std() * np.sqrt(252) if ret.std() > 0 else np.nan
    dd = (eq / eq.cummax() - 1).min()
    out = dict(CAGR=cagr, Vol=ret.std() * np.sqrt(252), Sharpe=sh, MaxDD=dd,
               Calmar=cagr / -dd if dd < 0 else np.nan)
    if w is not None:
        w = w.reindex(ret.index)
        out['InMkt'] = (w > 0).mean()
        out['Trades/yr'] = ((w > 0) & (w.shift(1) == 0)).sum() / n
    return out

# ---------- signals ----------
def sma(s, n): return s.rolling(n).mean()

def sig_trend(d, n=200, band=0.0):
    c = d['Close']; m = sma(c, n)
    pos = pd.Series(np.nan, index=c.index)
    pos[c > m * (1 + band)] = 1; pos[c < m * (1 - band)] = 0
    return pos.ffill().fillna(0)

def rsi(c, n=2):
    dlt = c.diff(); up = dlt.clip(lower=0); dn = -dlt.clip(upper=0)
    au = up.ewm(alpha=1 / n, adjust=False).mean(); ad = dn.ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + au / ad)

def _state(entry, exit_):
    pos = np.zeros(len(entry)); p = 0
    e = entry.values; x = exit_.values
    for i in range(len(e)):
        if p == 0 and e[i]: p = 1
        elif p == 1 and x[i]: p = 0
        pos[i] = p
    return pd.Series(pos, index=entry.index)

def sig_rsi2(d, lo=10, n_trend=200, n_exit=5):
    """Connors RSI(2): buy when RSI2<lo and close>SMA200; sell when close>SMA5."""
    c = d['Close']
    entry = (rsi(c, 2) < lo) & (c > sma(c, n_trend))
    exit_ = c > sma(c, n_exit)
    return _state(entry, exit_)

def ibs(d): return (d['Close'] - d['Low']) / (d['High'] - d['Low']).replace(0, np.nan)

def sig_ibs(d, lo=0.2, hi=0.8):
    """IBS: buy close when IBS<lo, sell close when IBS>hi."""
    v = ibs(d).fillna(0.5)
    return _state(v < lo, v > hi)

def sig_turnaround(d, k=2.5, lookback=10, atr_n=25, ibs_lo=0.3):
    """Popular 'QQQ turnaround Tuesday/lower band' mean reversion: close below
    (10d high - 2.5*avg range) and IBS<0.3; exit when close > yesterday's high."""
    c, h, l = d['Close'], d['High'], d['Low']
    band = h.rolling(lookback).max() - k * (h - l).rolling(atr_n).mean()
    entry = (c < band) & (ibs(d) < ibs_lo)
    exit_ = c > h.shift(1)
    return _state(entry, exit_)

def gem(start='2003-01-01', look=252, cost_bps=5):
    """Antonacci dual momentum, monthly: SPY vs EFA by 12m return if SPY beats T-bills, else bonds."""
    spy, efa = load('SPY')['Close'], load('EFA')['Close']
    bnd = load('AGG')['Close'].combine_first(load('IEF')['Close'] * np.nan)
    ief = load('IEF')['Close']
    px = pd.concat(dict(SPY=spy, EFA=efa, AGG=load('AGG')['Close'], IEF=ief), axis=1).dropna(subset=['SPY', 'EFA', 'IEF'])
    px = px[px.index >= pd.Timestamp(start) - pd.Timedelta(days=400)]
    r = px.pct_change()
    # bond leg: AGG when available, IEF before
    r['BND'] = r['AGG'].where(px['AGG'].notna(), r['IEF'])
    rf = rf_daily(px.index)
    tb12 = (1 + rf).rolling(look).apply(np.prod, raw=True) - 1
    mom = px[['SPY', 'EFA']] / px[['SPY', 'EFA']].shift(look) - 1
    me = px.index.to_series().groupby(px.index.to_period('M')).transform('max') == px.index.to_series()
    w = pd.DataFrame(np.nan, index=px.index, columns=['SPY', 'EFA', 'BND'])
    for t in px.index[me]:
        if np.isnan(mom.loc[t, 'SPY']): continue
        row = dict(SPY=0, EFA=0, BND=0)
        if mom.loc[t, 'SPY'] > tb12.loc[t]:
            row['SPY' if mom.loc[t, 'SPY'] >= mom.loc[t, 'EFA'] else 'EFA'] = 1
        else:
            row['BND'] = 1
        w.loc[t] = row
    w = w.ffill().fillna(0)
    wl = w.shift(1).fillna(0)
    turn = wl.diff().abs().sum(axis=1).fillna(0)
    ret = (wl * r[['SPY', 'EFA', 'BND']].fillna(0)).sum(axis=1) - turn * cost_bps / 1e4
    ret = ret[ret.index >= start]
    held = (wl[['SPY', 'EFA']].sum(axis=1)).reindex(ret.index)
    return ret, held

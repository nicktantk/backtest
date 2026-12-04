"""Build per-ticker daily panel: close, high, low, ATM IV proxy, rate, earnings flags."""
import pickle, numpy as np, pandas as pd
RAW = pickle.load(open('raw.pkl', 'rb'))
TICKERS = 'ADI AMAT AMD ARM AVGO INTC KLAC LRCX MPWR MRVL MU NVDA ON QCOM SMCI SOXX TSM TXN SPY QQQ'.split()
ETFS = {'SOXX', 'SPY', 'QQQ'}
# Liquidity tiers for option bid-ask (half-spread as a fraction of option mid, plus a floor in $)
TIGHT = {'SPY', 'QQQ', 'NVDA', 'AMD', 'TSM', 'MU', 'INTC', 'AVGO', 'SMCI', 'ARM', 'QCOM'}

def half_spread_frac(t):
    if t in ('SPY', 'QQQ'): return 0.01
    if t in TIGHT: return 0.02
    return 0.04        # ADI, AMAT, KLAC, LRCX, MPWR, MRVL, ON, SOXX, TXN: wider markets

def rv(logret, n):
    return logret.rolling(n).std() * np.sqrt(252)

def panel(t):
    d = RAW[t][['Open', 'High', 'Low', 'Close', 'Volume']].dropna().copy()
    vxn = RAW['^VXN']['Close'].reindex(d.index).ffill() / 100
    vix = RAW['^VIX']['Close'].reindex(d.index).ffill() / 100
    irx = RAW['^IRX']['Close'].reindex(d.index).ffill() / 100
    q = RAW['QQQ']['Close'].reindex(d.index)
    lr = np.log(d.Close).diff(); lq = np.log(q).diff()
    # IV proxy A ("market premium"): the stock's own blended realized vol (half 20-day, half 1-year variance)
    # times the market's implied-over-realized multiplier (VXN / same blend for QQQ; VIX / SPY blend for SPY).
    # It has no earnings bump, no stock-specific vol premium and a flat term structure.
    # IV proxy B ("no premium"): the blended realized vol itself, i.e. options priced at trailing realized vol.
    def blend(x):
        return np.sqrt(0.5 * rv(x, 20) ** 2 + 0.5 * rv(x, 252).fillna(rv(x, 60)) ** 2)
    base = blend(lr)
    if t == 'SPY':
        mkt_iv, mkt_base = vix, blend(np.log(RAW['SPY']['Close'].reindex(d.index)).diff())
    else:
        mkt_iv, mkt_base = vxn, blend(lq)
    mult = (mkt_iv / mkt_base).clip(0.8, 1.8)
    iv = base * mult
    d['iv_b'] = base.clip(0.08, 2.5)
    d['mult'] = mult
    d['iv'] = iv.clip(0.08, 2.5)
    d['r'] = irx.fillna(0.02)
    d['rv20'] = rv(lr, 20)
    d['sma50'] = d.Close.rolling(50).mean()
    d['sma200'] = d.Close.rolling(200).mean()
    # Earnings-day proxy (dates are public in advance in reality): volume >= 2.5x 50d median and a
    # top-gap day, at most one per 45 trading days. ETFs have none.
    d['earn'] = False
    if t not in ETFS:
        vm = d.Volume.rolling(50, min_periods=20).median().shift(1)
        move = (np.log(d.Open / d.Close.shift(1))).abs() + lr.abs()
        cand = (d.Volume >= 2.0 * vm)
        idx = np.where(cand.values)[0]
        last = -999
        for i in idx:
            if i - last < 40: 
                continue
            # choose the biggest-move candidate within the next 3 days cluster
            j = i + int(np.argmax(move.values[i:i + 3]))
            d.iloc[j, d.columns.get_loc('earn')] = True
            last = j
    return d.dropna(subset=['iv', 'Close'])

if __name__ == '__main__':
    P = {t: panel(t) for t in TICKERS}
    pickle.dump(P, open('panel.pkl', 'wb'))
    for t in TICKERS:
        p = P[t]
        print(t, p.index[0].date(), 'IV now %.0f%%  RV20 now %.0f%%  avgIV %.0f%% avgRV20 %.0f%%  earn/yr %.1f' % (
            100 * p.iv.iloc[-1], 100 * p.rv20.iloc[-1], 100 * p.iv.mean(), 100 * p.rv20.mean(), p.earn.sum() / (len(p) / 252)))

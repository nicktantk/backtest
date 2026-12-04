import pandas as pd, numpy as np
from bt import *
pd.set_option('display.width',250)
U='SPY QQQ IWM EFA EEM VNQ TLT IEF LQD TIP GLD SLV DBC USO UUP FXY'.split()
def build(U, look=252, vol_n=63, tgt=0.10, longshort=False, cost=5, gross_cap=1.0, start='2008-01-01', reb='W'):
    P=pd.concat({t:load(t)['Close'] for t in U},axis=1).dropna(how='all')
    P=P[P.index>='2005-01-01'].ffill()
    r=P.pct_change()
    mom=P/P.shift(look)-1
    rf=rf_daily(P.index); rf12=(1+rf).rolling(look).apply(np.prod,raw=True)-1
    sig=np.sign(mom.sub(rf12,axis=0))   # excess over cash
    if not longshort: sig=sig.clip(lower=0)
    vol=r.rolling(vol_n).std()*np.sqrt(252)
    n=P.notna().sum(axis=1)
    w=sig*(tgt/vol).div(np.sqrt(n),axis=0)  # per-asset risk budget, assumes ~0 corr
    w=w.where(P.notna()&vol.notna(),0).fillna(0)
    g=w.abs().sum(axis=1); w=w.div(np.maximum(g/gross_cap,1),axis=0)
    # rebalance weekly (Fridays)
    if reb=='W':
        mask=w.index.to_series().dt.dayofweek==4
        w=w.where(mask).ffill().fillna(0)
    wl=w.shift(1).fillna(0)
    turn=wl.diff().abs().sum(axis=1).fillna(0)
    cashw=1-wl.sum(axis=1).clip(upper=1)   # long cash leftover earns T-bill
    ret=(wl*r.fillna(0)).sum(axis=1)+cashw*rf-turn*cost/1e4
    return ret[start:], wl[start:]
if __name__=='__main__':
    for nm,kw in [('TSMOM long-only 16 ETFs',{}),('TSMOM long/short',dict(longshort=True)),('TSMOM long-only, 6m lookback',dict(look=126)),('TSMOM long-only, 9m',dict(look=189)),('TSMOM long-only, gross<=1.5 (leverage)',dict(gross_cap=1.5))]:
        r,w=build(U,**kw)
        a,b,c=stats(r[:'2014']),stats(r['2015':]),stats(r)
        print(f"{nm:40s} Full {c['CAGR']*100:5.1f}% Sh{c['Sharpe']:.2f} DD{c['MaxDD']*100:.0f}% | 08-14 Sh{a['Sharpe']:.2f} | OOS {b['CAGR']*100:5.1f}% Sh{b['Sharpe']:.2f} DD{b['MaxDD']*100:.0f}% | avg gross {w.abs().sum(axis=1).mean():.2f}")

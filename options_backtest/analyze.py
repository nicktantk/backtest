import pickle, sys, numpy as np, pandas as pd, math
from engine import STRATS
from data import TICKERS, ETFS
ivcol = sys.argv[1] if len(sys.argv) > 1 else 'iv'
T = pd.read_csv(f'trades_{ivcol}.csv', parse_dates=['entry', 'exit'])
D = pickle.load(open(f'daily_{ivcol}.pkl', 'rb'))
P = pickle.load(open('panel.pkl', 'rb'))
SPLIT = pd.Timestamp('2022-01-01')

def slots(name):
    s = STRATS[name]
    cd = s['dte'] - s['exit_dte']
    return max(1, math.ceil(cd * 252 / 365 / 5))

def port(name, tickers, start=None, end=None):
    """Daily return series: each open trade weighted 1/(active tickers * slots) of risk capital."""
    frames = {t: pd.Series(D.get((name, t), {})) for t in tickers}
    df = pd.DataFrame(frames).sort_index()
    active = pd.DataFrame({t: P[t].Close for t in tickers}).reindex(df.index).notna().sum(1)
    r = df.fillna(0).sum(1) / (active * slots(name))
    if start is not None: r = r[r.index >= start]
    if end is not None: r = r[r.index < end]
    return r

def stats(r):
    if len(r) < 20: return dict(cagr=np.nan, vol=np.nan, sharpe=np.nan, maxdd=np.nan)
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(252)
    dd = (eq / eq.cummax() - 1).min()
    return dict(cagr=cagr, vol=vol, sharpe=r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else np.nan, maxdd=dd)

def tstats(x):
    q = x.quantile(0.05)
    return dict(n=len(x), win=(x > 0).mean(), mean=x.mean(), median=x.median(), cvar5=x[x <= q].mean(),
                t=x.mean() / x.std() * np.sqrt(len(x)) if len(x) > 2 else np.nan)

def table(tickers, label):
    rows = []
    for name in STRATS:
        sub = T[(T.strat == name) & T.ticker.isin(tickers)]
        for per, msk, st, en in [('IS 2016-21', sub.entry < SPLIT, None, SPLIT), ('OOS 2022-26', sub.entry >= SPLIT, SPLIT, None)]:
            x = sub[msk].ret
            if len(x) == 0: continue
            row = dict(universe=label, strat=name, period=per, **tstats(x), **stats(port(name, tickers, st, en)))
            rows.append(row)
    return pd.DataFrame(rows)

def bench(tickers, st, en):
    px = pd.DataFrame({t: P[t].Close for t in tickers})
    r = px.pct_change().mean(1).dropna()
    r = r[r.index >= pd.Timestamp('2016-03-30')]
    if st is not None: r = r[r.index >= st]
    if en is not None: r = r[r.index < en]
    return stats(r)

if __name__ == '__main__':
    stocks = [t for t in TICKERS if t not in ETFS]
    groups = {'all20': TICKERS, 'semis_stocks': stocks, 'SOXX': ['SOXX'], 'QQQ': ['QQQ'], 'SPY': ['SPY']}
    out = pd.concat([table(v, k) for k, v in groups.items()])
    out.to_csv(f'summary_{ivcol}.csv', index=False)
    pd.set_option('display.width', 250); pd.set_option('display.max_rows', 500)
    fmt = out.copy()
    for c in ['win', 'mean', 'median', 'cvar5', 'cagr', 'vol', 'maxdd']: fmt[c] = (100 * fmt[c]).round(1)
    fmt[['t', 'sharpe']] = fmt[['t', 'sharpe']].round(2)
    print(fmt[fmt.universe.isin(['all20'])].to_string(index=False))
    for k, v in groups.items():
        for per, st, en in [('IS', None, SPLIT), ('OOS', SPLIT, None)]:
            b = bench(v, st, en); print('buy&hold', k, per, {a: round(100 * c, 1) if a != 'sharpe' else round(c, 2) for a, c in b.items()})

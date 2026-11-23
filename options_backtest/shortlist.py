import pickle, numpy as np, pandas as pd, sys
import analyze as A
from data import TICKERS, ETFS
stocks = [t for t in TICKERS if t not in ETFS]
# candidate: (label, strat, tickers, fraction of account committed as max-loss / cash)
C = [
 ('CSP semis stocks, skip earnings', 'cash_secured_put_noearn', stocks, 1.0),
 ('CSP SOXX', 'cash_secured_put', ['SOXX'], 1.0),
 ('Covered call semis stocks', 'covered_call', stocks, 1.0),
 ('Covered call SOXX', 'covered_call', ['SOXX'], 1.0),
 ('Collar SPY', 'collar', ['SPY'], 1.0),
 ('Collar QQQ', 'collar', ['QQQ'], 1.0),
 ('Iron condor SPY (1/3 of max loss)', 'iron_condor', ['SPY'], 1/3),
 ('Short strangle SPY (ref, undefined risk)', 'short_strangle', ['SPY'], 1.0),
 ('Bull put spread QQQ+SPY trend (1/3)', 'bull_put_spread_trend', ['QQQ', 'SPY'], 1/3),
 ('Bull put spread semis stocks skip-earn (1/3)', 'bull_put_spread_noearn', stocks, 1/3),
 ('Iron condor semis stocks skip-earn (1/3)', 'iron_condor_noearn', stocks, 1/3),
]
rows, yrs = [], {}
for lab, s, tk, f in C:
    r = A.port(s, tk) * f
    r = r[r.index >= '2016-04-01']
    for per, st, en in [('IS', None, A.SPLIT), ('OOS', A.SPLIT, None), ('2026 YTD', pd.Timestamp('2026-01-01'), None)]:
        x = r if st is None else r[r.index >= st]
        x = x if en is None else x[x.index < en]
        rows.append(dict(cand=lab, period=per, **A.stats(x)))
    yrs[lab] = (1 + r).groupby(r.index.year).prod() - 1
# benchmarks
for lab, tk in [('B&H semis stocks EW', stocks), ('B&H SOXX', ['SOXX']), ('B&H SPY', ['SPY']), ('B&H QQQ', ['QQQ'])]:
    px = pd.DataFrame({t: A.P[t].Close for t in tk}); r = px.pct_change().mean(axis=1).dropna(); r = r[r.index >= '2016-04-01']
    for per, st, en in [('IS', None, A.SPLIT), ('OOS', A.SPLIT, None), ('2026 YTD', pd.Timestamp('2026-01-01'), None)]:
        x = r if st is None else r[r.index >= st]; x = x if en is None else x[x.index < en]
        rows.append(dict(cand=lab, period=per, **A.stats(x)))
    yrs[lab] = (1 + r).groupby(r.index.year).prod() - 1
R = pd.DataFrame(rows)
for c in ['cagr', 'vol', 'maxdd']: R[c] = (100 * R[c]).round(1)
R['sharpe'] = R.sharpe.round(2)
pd.set_option('display.width', 250)
print(R.pivot(index='cand', columns='period', values=['cagr', 'sharpe', 'maxdd']).to_string())
Y = (100 * pd.DataFrame(yrs)).round(1).T
print(Y.to_string())
R.to_csv(f'shortlist_{A.ivcol}.csv', index=False); Y.to_csv(f'shortlist_by_year_{A.ivcol}.csv')

import pandas as pd, numpy as np, analyze as A
from data import TICKERS, ETFS
stocks=[t for t in TICKERS if t not in ETFS]
def full(s, tk):
    df = pd.DataFrame({t: pd.Series(A.D.get((s, t), {})) for t in tk}).sort_index().fillna(0).sum(axis=1)
    x = A.T[(A.T.strat == s) & A.T.ticker.isin(tk)]
    cnt = pd.Series(0, index=df.index, dtype=float)
    for e, q in zip(x.entry, x.exit): cnt.loc[e:q] += 1
    return (df / cnt.clip(lower=1))
out={}
for lab,s,tk in [('CSP semis skip-earn','cash_secured_put_noearn',stocks),('CSP SOXX','cash_secured_put',['SOXX']),('CSP semis all','cash_secured_put',stocks)]:
    r=full(s,tk); r=r[r.index>='2016-04-01']
    print(lab, {p:{k:round(v,2) for k,v in A.stats(r[(r.index<A.SPLIT) if p=='IS' else (r.index>=A.SPLIT)]).items()} for p in ['IS','OOS']})
    out[lab]=((1+r).groupby(r.index.year).prod()-1).round(3)
print(pd.DataFrame(out).T)

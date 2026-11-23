import pickle, sys, numpy as np, pandas as pd, time
from engine import run, STRATS
from data import TICKERS
P = pickle.load(open('panel.pkl', 'rb'))
ivcol = sys.argv[1] if len(sys.argv) > 1 else 'iv'
allt, dl = [], {}
t0 = time.time()
for name in STRATS:
    for t in TICKERS:
        tr, daily = run(t, P[t], name, ivcol)
        allt += tr
        for d, v in daily.items():
            dl.setdefault((name, t), {})[d] = sum(v)
    print(name, round(time.time() - t0), flush=True)
T = pd.DataFrame(allt)
T.to_csv(f'trades_{ivcol}.csv', index=False)
pickle.dump(dl, open(f'daily_{ivcol}.pkl', 'wb'))

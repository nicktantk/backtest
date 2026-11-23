"""Download daily OHLCV for the universe plus ^VXN, ^VIX and ^IRX into raw.pkl (yfinance)."""
import pickle, yfinance as yf
t = 'ADI AMAT AMD ARM AVGO INTC KLAC LRCX MPWR MRVL MU NVDA ON QCOM SMCI SOXX TSM TXN SPY QQQ ^VXN ^VIX ^IRX'.split()
d = yf.download(t, start='2015-01-01', end='2026-11-21', auto_adjust=False, progress=False, group_by='ticker')
pickle.dump(d, open('raw.pkl', 'wb'))

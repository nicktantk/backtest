"""Signals on one ticker-day. Each returns list of (side, entry_idx, entry_px, stop_px) or []."""
import numpy as np
def orb(b,info,k=15,stop_mode='or',atr_frac=0.1):
    """Opening-range breakout: OR = first k minutes. Buy-stop above OR high / sell-stop below OR low,
    first break wins. Stop: other side of the OR ('or'), OR midpoint ('mid') or atr_frac x daily ATR ('atr')."""
    m,o,h,l,c=b['m'],b['o'],b['h'],b['l'],b['c']
    n_or=k//5
    if len(m)<n_or+2 or m[0]!=570: return []
    orh,orl=h[:n_or].max(),l[:n_or].min()
    for i in range(n_or,len(m)):
        up=h[i]>orh; dn=l[i]<orl
        if up and dn: return []              # ambiguous bar
        if up or dn:
            side=1 if up else -1
            px=max(o[i],orh) if up else min(o[i],orl)
            if stop_mode=='or': st=orl if up else orh
            elif stop_mode=='mid': st=(orh+orl)/2
            else: st=px-side*atr_frac*info['atr']
            if (px-st)*side<=0: return []
            # entry happens inside bar i; if the stop is also inside bar i we treat it as stopped (conservative)
            return [(side,i,px,st)]
    return []
def first_candle(b,info,k=5,atr_frac=0.1):
    """Zarattini-Aziz style: direction = first k-min candle colour; stop order at its high/low; stop atr_frac x ATR."""
    m,o,h,l,c=b['m'],b['o'],b['h'],b['l'],b['c']; n=k//5
    if len(m)<n+2 or m[0]!=570: return []
    o0,c0,h0,l0=o[0],c[n-1],h[:n].max(),l[:n].min()
    if c0==o0: return []
    side=1 if c0>o0 else -1; trig=h0 if side>0 else l0
    for i in range(n,len(m)):
        if (side>0 and h[i]>trig) or (side<0 and l[i]<trig):
            px=max(o[i],trig) if side>0 else min(o[i],trig)
            return [(side,i,px,px-side*atr_frac*info['atr'])]
        if m[i]>=600: return []   # no trigger by 10:00 -> skip
    return []
def gap_go(b,info,k=15,g=0.03):
    """Gap >= g with the first k minutes agreeing; enter at the close of minute k, stop at the opposite k-min extreme."""
    m,o,h,l,c=b['m'],b['o'],b['h'],b['l'],b['c']; n=k//5
    if len(m)<n+2 or m[0]!=570: return []
    gap=o[0]/info['pc']-1
    if abs(gap)<g: return []
    side=1 if gap>0 else -1
    if (c[n-1]-o[0])*side<=0: return []
    st=l[:n].min() if side>0 else h[:n].max()
    return [(side,n-1,c[n-1],st)]

def rand15(b,info,k=15):
    """Control: coin-flip direction at the close of minute k, stop at the opposite OR extreme."""
    m,o,h,l,c=b['m'],b['o'],b['h'],b['l'],b['c']; n=k//5
    if len(m)<n+2 or m[0]!=570: return []
    side=1 if (int(c[n-1]*1000)+int(m[0]))%2 else -1
    st=l[:n].min() if side>0 else h[:n].max()
    if (c[n-1]-st)*side<=0: return []
    return [(side,n-1,c[n-1],st)]

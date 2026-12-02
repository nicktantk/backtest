import pickle, pandas as pd, numpy as np, run as R
DAYS=pickle.load(open('data/days.pkl','rb'))
spy={d:(b['c'][2]/b['o'][0]-1) for t,d,b,i in DAYS if t=='SPY'}
out=[]
for sig,rv,topn,g,uni in [('gap15',5,3,0.03,'all'),('gap15',3,20,0.02,'all'),('orb15_or',3,20,0.02,'all'),('orb15_or',0,None,0,'liquid'),('rand15',3,20,0.02,'all')]:
    days=DAYS if uni=='all' else [d for d in DAYS if d[0] in R.E.TIGHT1|R.E.TIGHT2]
    T=R.trades(days,sig,'hold',rv_min=rv,topn=topn,gap_min=g)
    T['spy15']=T.date.map(spy)
    for name,sub in [('all',T),('spy_agrees',T[np.sign(T.spy15)==T.side]),('spy_strong',T[(np.sign(T.spy15)==T.side)&(T.spy15.abs()>0.002)])]:
        for per,s in [('IS',sub[sub.date<'2022']),('OOS',sub[sub.date>='2022'])]:
            out.append(dict(sig=sig,rv=rv,topn=topn,uni=uni,filt=name,per=per,**R.stats(s)))
pd.set_option('display.width',250)
print(pd.DataFrame(out)[['sig','rv','topn','uni','filt','per','n','per_day','win','payoff','exp','stock_bp','t']].to_string())

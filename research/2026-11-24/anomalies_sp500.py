import pandas as pd, numpy as np
d=pd.read_pickle('/mnt/user-data/uploads/trading-bot/data/prices_2020-01-01_2024-12-31_518.pkl')
C=pd.DataFrame({k:v['Close'] for k,v in d.items()}).sort_index()
O=pd.DataFrame({k:v['Open'] for k,v in d.items()}).sort_index()
V=pd.DataFrame({k:v['Volume'] for k,v in d.items()}).sort_index()
spy=pd.read_pickle('/mnt/user-data/uploads/trading-bot/data/spy_2020-01-01_2024-12-31.pkl')
r=C.pct_change(fill_method=None)
def stats(x,name,per=252):
    x=x.dropna(); eq=(1+x).cumprod(); yrs=len(x)/per
    cagr=eq.iloc[-1]**(1/yrs)-1; sh=x.mean()/x.std()*np.sqrt(per); dd=(eq/eq.cummax()-1).min()
    by=x.groupby(x.index.year).apply(lambda z:(1+z).prod()-1).round(3).to_dict()
    print(f"{name:38s} CAGR {cagr:6.1%} Sharpe {sh:5.2f} MaxDD {dd:6.1%} {by}")
ew=r.mean(axis=1); stats(ew,"Benchmark: equal-weight universe")
stats(spy['Close'].pct_change(),"Benchmark: SPY buy&hold")
# H1 12-1 momentum monthly, top decile, 10bps/side on turnover
me=C.resample('ME').last(); mr=me.pct_change(fill_method=None)
sig=me.shift(1)/me.shift(12)-1
rets=[];prev=set();cost=0.001
for i in range(12,len(me)):
    s=sig.iloc[i-1].dropna()
    if len(s)<100: continue
    top=set(s.nlargest(len(s)//10).index)
    to=len(top^prev)/max(len(top),1); prev=top
    rets.append((me.index[i],mr.iloc[i][list(top)].mean()-to*cost))
h1=pd.Series(dict(rets)); stats(h1,"H1 12-1 momentum top decile (monthly)",12)
ewm=mr.mean(axis=1).loc[h1.index]; stats(ewm,"   same months, equal-weight",12)
# H2 weekly reversal: buy bottom decile of last 5d return, hold 5d, 10bps/side
w=C.resample('W-FRI').last(); wr=w.pct_change(fill_method=None)
rr=[]
for i in range(2,len(w)):
    s=wr.iloc[i-1].dropna()
    if len(s)<100: continue
    bot=s.nsmallest(len(s)//10).index
    rr.append((w.index[i],wr.iloc[i][bot].mean()-0.002))
h2=pd.Series(dict(rr)); stats(h2,"H2 weekly reversal bottom decile",52)
stats(wr.mean(axis=1).loc[h2.index],"   same weeks, equal-weight",52)
# H3 overnight vs intraday SPY
on=spy['Open']/spy['Close'].shift(1)-1; intra=spy['Close']/spy['Open']-1
stats(on-0.0002,"H3 SPY overnight (close->open), 2bps")
stats(intra,"   SPY intraday (open->close)")

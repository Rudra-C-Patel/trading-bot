import pandas as pd, numpy as np
d=pd.read_pickle('/mnt/user-data/uploads/trading-bot/data/prices_2020-01-01_2024-12-31_5321.pkl')
C=pd.DataFrame({k:v['Close'] for k,v in d.items() if len(v)}).sort_index()
V=pd.DataFrame({k:v['Volume'] for k,v in d.items() if len(v)}).sort_index()
dv=(C*V).rolling(50).mean()
me=C.resample('ME').last(); mr=me.pct_change(fill_method=None)
dvm=dv.resample('ME').last()
sig=me.shift(1)/me.shift(12)-1
def stats(x,name,per=12):
    x=x.dropna(); eq=(1+x).cumprod(); yrs=len(x)/per
    print(f"{name:45s} CAGR {eq.iloc[-1]**(1/yrs)-1:6.1%} Sharpe {x.mean()/x.std()*np.sqrt(per):5.2f} MaxDD {(eq/eq.cummax()-1).min():6.1%}",
          x.groupby(x.index.year).apply(lambda z:(1+z).prod()-1).round(2).to_dict())
for liq,label in [(3.5e6,'$3.5M'),(50e6,'$50M')]:
  for frac,fn in [(10,'decile'),(20,'top5%')]:
    rets=[];prev=set();ew=[]
    for i in range(12,len(me)):
        elig=(me.iloc[i-1]>5)&(dvm.iloc[i-1]>liq)
        s=sig.iloc[i-1][elig].dropna()
        nxt=mr.iloc[i][s.index].clip(-0.95,3)  # cap bad-data spikes
        top=set(s.nlargest(len(s)//frac).index)
        to=len(top^prev)/max(len(top),1);prev=top
        rets.append((me.index[i],nxt[list(top)].mean()-to*0.001)); ew.append((me.index[i],nxt.mean()))
    stats(pd.Series(dict(rets)),f"12-1 mom {fn}, liq>{label} (n~{len(s)})")
    stats(pd.Series(dict(ew)),f"   equal-weight eligible, liq>{label}")

import pandas as pd, numpy as np, warnings; warnings.filterwarnings('ignore')
U='/mnt/user-data/uploads/trading-bot/data/'
rows=[]
def sh(x,per): x=x.dropna(); return x.mean()/x.std()*np.sqrt(per) if x.std()>0 else 0
def cagr(x,per): x=x.dropna(); return (1+x).prod()**(per/len(x))-1
def mdd(x): e=(1+x.dropna()).cumprod(); return (e/e.cummax()-1).min()
def rec(area,name,strat,bench,per):
    strat=strat.dropna(); bench=bench.reindex(strat.index).fillna(0)
    h=len(strat)//2; a,b=strat.iloc[:h],strat.iloc[h:]; ba,bb=bench.iloc[:h],bench.iloc[h:]
    rows.append(dict(area=area,strategy=name,CAGR=cagr(strat,per),Sharpe=sh(strat,per),MaxDD=mdd(strat),
        Sh_1st=sh(a,per),Sh_2nd=sh(b,per),Bench_Sh_2nd=sh(bb,per),Bench_CAGR=cagr(bench,per),Bench_MaxDD=mdd(bench),
        start=str(strat.index[0])[:10],end=str(strat.index[-1])[:10]))
def daily(b):
    g=b.groupby(b.index.date); d=pd.DataFrame({'Open':g.Open.first(),'High':g.High.max(),'Low':g.Low.min(),'Close':g.Close.last()}); d.index=pd.to_datetime(d.index); return d
def timing(area,d,per,cost):
    c=d.Close; r=c.pct_change(); bench=r
    def go(name,pos):
        pos=pos.astype(float).shift(1).fillna(0); rec(area,name,pos*r-pos.diff().abs().fillna(0)*cost,bench,per)
    sma=lambda n:c.rolling(n).mean()
    go('SMA200 long/flat',c>sma(200)); go('SMA50>SMA200 long/flat',sma(50)>sma(200))
    go('12m time-series momentum long/flat',c/c.shift(252)>1); go('SMA20 long/flat',c>sma(20))
    # RSI2 Connors
    dlt=c.diff(); up=dlt.clip(lower=0).ewm(alpha=1/2).mean(); dn=(-dlt.clip(upper=0)).ewm(alpha=1/2).mean(); rsi=100-100/(1+up/dn)
    pos=pd.Series(0.0,index=c.index); inn=False; s5=sma(5); s200=sma(200)
    for i in range(len(c)):
        if not inn and rsi.iloc[i]<10 and c.iloc[i]>s200.iloc[i]: inn=True
        elif inn and c.iloc[i]>s5.iloc[i]: inn=False
        pos.iloc[i]=float(inn)
    go('RSI(2)<10 dip-buy in uptrend (Connors)',pos)
    dom=c.index.to_series(); m=dom.dt.to_period('M'); rank=dom.groupby(m).cumcount(); rk_end=dom.groupby(m).cumcount(ascending=False)
    go('Turn-of-month (last day + first 3)',(rk_end==0)|(rank<=2))
    if 'Open' in d: rec(area,'Overnight hold (close->open)',d.Open/c.shift(1)-1-2*cost,bench,per)
for s in ['SPY','QQQ']:
    b=pd.read_pickle(U+f'suite_bars_{s}_15Min_2016-01-01_2026-07-12.pkl'); timing(f'{s} daily',daily(b),252,0.0001)
    # intraday
    days=[g for _,g in b.groupby(b.index.date)]
    im,orb,gap=[],[],[]
    for k in range(1,len(days)):
        p,d=days[k-1],days[k]
        if len(d)<26: continue
        pc=p.Close.iloc[-1]; t=d.index; c0=d.Close
        # Gao et al intraday momentum: (prior close -> 10:00) sign -> trade 15:30-16:00
        r1=c0.iloc[1]/pc-1; last=c0.iloc[-1]/c0.iloc[-3]-1
        im.append((t[0],np.sign(r1)*last-0.0002))
        # ORB 30m
        hi,lo=d.High.iloc[:2].max(),d.Low.iloc[:2].min(); res=0
        for i in range(2,len(d)):
            if d.High.iloc[i]>hi:
                e=hi; ex=c0.iloc[-1]
                for j in range(i,len(d)):
                    if d.Low.iloc[j]<=lo: ex=lo;break
                res=ex/e-1-0.0002;break
            if d.Low.iloc[i]<lo:
                e=lo; ex=c0.iloc[-1]
                for j in range(i,len(d)):
                    if d.High.iloc[j]>=hi: ex=hi;break
                res=e/ex-1-0.0002;break
        orb.append((t[0],res))
        g=d.Open.iloc[0]/pc-1
        gap.append((t[0], (-np.sign(g)*(c0.iloc[-1]/d.Open.iloc[0]-1)-0.0002) if abs(g)>0.005 else 0.0))
    bench=daily(b).Close.pct_change()
    for name,v in [('Intraday momentum (1st 30m -> last 30m)',im),('Opening-range breakout 30m',orb),('Gap >0.5% fade to close',gap)]:
        x=pd.Series(dict(v)); x.index=pd.to_datetime(x.index).normalize(); rec(f'{s} intraday',name,x,bench,252)
for s,cost in [('GLD',0.0002),('USO',0.0003)]:
    b=pd.read_pickle(U+f'suite_bars_{s}_4HourRTH_2016-01-01_2026-07-12.pkl'); timing(f'{s} daily',daily(b),252,cost)
b=pd.read_pickle(U+'suite_bars_BTCUSD_1Hour_2021-01-01_2026-07-12.pkl'); bd=b.resample('D').agg({'Open':'first','High':'max','Low':'min','Close':'last'}).dropna()
timing('BTC daily',bd,365,0.001)
# cross-sectional equities
d=pd.read_pickle(U+'prices_2020-01-01_2024-12-31_5321.pkl')
C=pd.DataFrame({k:v['Close'] for k,v in d.items() if len(v)}).sort_index(); V=pd.DataFrame({k:v['Volume'] for k,v in d.items() if len(v)}).sort_index()
dv=(C*V).rolling(50).mean().resample('ME').last(); me=C.resample('ME').last(); mr=me.pct_change(fill_method=None).clip(-0.95,3)
vol=C.pct_change(fill_method=None).rolling(126).std().resample('ME').last(); hi52=C.rolling(252).max().resample('ME').last()
sigs={'12-1 momentum':me.shift(1)/me.shift(12)-1,'6-1 momentum':me.shift(1)/me.shift(6)-1,'3-1 momentum':me.shift(1)/me.shift(3)-1,
      '52-week-high proximity':me/hi52,'Low volatility (6m)':-vol,'1-month reversal':-(me/me.shift(1)-1)}
for name,sg in sigs.items():
    out=[];ew=[];prev=set()
    for i in range(13,len(me)):
        el=(me.iloc[i-1]>5)&(dv.iloc[i-1]>50e6); s=sg.iloc[i-1][el].dropna(); nx=mr.iloc[i]
        top=set(s.nlargest(len(s)//10).index); to=len(top^prev)/max(len(top),1); prev=top
        out.append((me.index[i],nx[list(top)].mean()-to*0.001)); ew.append((me.index[i],nx[s.index].mean()))
    rec('US stocks monthly (liq>$50M, top decile)',name,pd.Series(dict(out)),pd.Series(dict(ew)),12)
R=pd.DataFrame(rows)
R['SURVIVOR']=(R.Sh_1st>0.3)&(R.Sh_2nd>0.3)&(R.Sh_2nd>R.Bench_Sh_2nd)
pd.set_option('display.width',250); pd.set_option('display.max_columns',20)
f=R.copy()
for c in ['CAGR','MaxDD','Bench_CAGR','Bench_MaxDD']: f[c]=(f[c]*100).round(1)
for c in ['Sharpe','Sh_1st','Sh_2nd','Bench_Sh_2nd']: f[c]=f[c].round(2)
print(f[['area','strategy','CAGR','Sharpe','MaxDD','Sh_1st','Sh_2nd','Bench_Sh_2nd','Bench_CAGR','Bench_MaxDD','SURVIVOR']].to_string(index=False))
R.to_csv('sweep_results.csv',index=False)

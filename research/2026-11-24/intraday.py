import pandas as pd, numpy as np
COST=0.0002  # per side, fraction of price
def sim(day, side, entry_i, stop, R_mult=2.0, be_at=1.0):
    """walk bars from entry_i; returns R result. side +1 long,-1 short."""
    e=day.Open.iloc[entry_i]; risk=abs(e-stop)
    if risk<=e*0.0003: return None
    tgt=e+side*R_mult*risk; s=stop; moved=False
    for j in range(entry_i,len(day)):
        h,l=day.High.iloc[j],day.Low.iloc[j]
        hit_stop = (l<=s) if side>0 else (h>=s)
        hit_tgt  = (h>=tgt) if side>0 else (l<=tgt)
        if hit_stop: ex=s; break
        if hit_tgt: ex=tgt; break
        if not moved and ((h>=e+be_at*risk) if side>0 else (l<=e-be_at*risk)): s=e; moved=True
    else: ex=day.Close.iloc[-1]
    return (side*(ex-e) - 2*COST*e)/risk
def run(sym):
    b=pd.read_pickle(f'/mnt/user-data/uploads/trading-bot/data/suite_bars_{sym}_15Min_2016-01-01_2026-07-12.pkl')
    days=[g for _,g in b.groupby(b.index.date)]
    out={'S1 sweep-reversal (ICT proxy)':[], 'S2 breakout-retest':[]}
    for k in range(1,len(days)):
        p,d=days[k-1],days[k]
        if len(d)<20: continue
        pdh,pdl=p.High.max(),p.Low.min(); t=d.index
        # S1: first sweep of PDH/PDL in 9:30-11:00 that closes back inside
        for i in range(len(d)-1):
            if t[i].hour*60+t[i].minute>=11*60: break
            if d.High.iloc[i]>pdh and d.Close.iloc[i]<pdh:
                r=sim(d,-1,i+1,d.High.iloc[:i+1].max()); 
                if r is not None: out['S1 sweep-reversal (ICT proxy)'].append((t[i],r)); 
                break
            if d.Low.iloc[i]<pdl and d.Close.iloc[i]>pdl:
                r=sim(d,1,i+1,d.Low.iloc[:i+1].min())
                if r is not None: out['S1 sweep-reversal (ICT proxy)'].append((t[i],r))
                break
        # S2: close beyond PDH/PDL, then retest bar touches level and closes beyond -> enter next bar
        brk=None
        for i in range(1,len(d)-1):
            if t[i].hour>=15: break
            c=d.Close.iloc[i]
            if brk is None:
                if c>pdh: brk=1
                elif c<pdl: brk=-1
                continue
            lvl=pdh if brk>0 else pdl
            if brk>0 and d.Low.iloc[i]<=lvl and c>lvl:
                r=sim(d,1,i+1,d.Low.iloc[i]); 
                if r is not None: out['S2 breakout-retest'].append((t[i],r)); 
                break
            if brk<0 and d.High.iloc[i]>=lvl and c<lvl:
                r=sim(d,-1,i+1,d.High.iloc[i])
                if r is not None: out['S2 breakout-retest'].append((t[i],r))
                break
    for name,v in out.items():
        s=pd.Series(dict(v)); yr=s.groupby(s.index.year).sum().round(1).to_dict()
        print(f"{sym} {name:30s} trades {len(s):4d} win {(s>0).mean():.0%} avgR {s.mean():+.3f} totalR {s.sum():+.1f} | by year R {yr}")
for sym in ['SPY','QQQ']: run(sym)

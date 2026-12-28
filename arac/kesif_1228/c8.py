from c1 import *
import warnings;warnings.filterwarnings('ignore')
I=SK['iyilesme'];A0=np.asarray(AL).astype(bool);G0=A0&~(I<.5)   # iyilesme puani olmayan (banka) gecer
def al(ad,a,kl):
    a=a.astype(np.int8);r={x:kos(kl,(x,),al=a)[x] for x in (6,0,1,2,3)};R=kos(kl,(5,),tam=True,al=a)[5];s=np.array([e[-1]/e[0] for e,_,_,_ in R])
    dd=100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]);k=[pd.DataFrame({'j':i['j'],'g':i['get']}) for _,_,i,_ in R]
    top=pd.concat(k).groupby('j').g.sum().sort_values(ascending=False).index[:5].values;h=np.median(kos(kl,(5,),al=a,haric=list(top))[5])
    I_=np.concatenate([i['get'][i['ic']>=0] for _,_,i,_ in R]);nk=100*np.mean([(n/e).mean() for e,n,_,_ in R])
    m=idx[R[0][3]].year;y=[100*(np.median([pd.Series(e).groupby(m).last().pct_change().fillna(pd.Series(e).groupby(m).last().iloc[0]/e[0]-1)[q] for e,_,_,_ in R])) for q in range(2021,2027)]
    o=[np.median(r[x]) for x in (6,0,1,2,3)];print(f'{ad:36s} x{np.median(s):.1f} (kotu%10 {np.percentile(s,10):.1f}, gecen {100*(s>S0).mean() if S0 is not None else 0:.0f}%) | 15-20 x{o[0]:.1f} | {o[1]:.2f} {o[2]:.2f} {o[3]:.1f} {o[4]:.2f} | dusus {dd:.0f} | ilk5 haric {h:.1f} | nakit {nk:.0f} kazanan %{100*(I_>0).mean():.0f} | '+' '.join(f'{q:+.0f}' for q in y),flush=True);return s
S0=None
S0=al('ESKI (stop -20)',A0,RL)
for st,n in ((.35,'-35'),(0,'yok')): al(f'stop {n}',A0,{**RL,'stop':st})
al('iyilesme >= .5',G0,RL)
for st,n in ((.30,'-30'),(.35,'-35'),(.40,'-40'),(0,'yok')): al(f'iyilesme >= .5 + stop {n}',G0,{**RL,'stop':st})
# karsilastirma: ayni alanda secim icin tavan; AL havuzunun kendi dagilimi
P=pd.DataFrame(CD).ffill(limit=10).values;g=np.full(P.shape,np.nan);g[:-121]=P[121:]/P[1:-120]-1;x=np.r_[np.full(0,0)]
bx=np.full(len(idx),np.nan);bx[:-121]=xu[121:]/xu[1:-120]-1
f=A0&~pd.DataFrame(A0).shift(1).fillna(False).astype(bool).rolling(20,min_periods=1).max().fillna(0).astype(bool).values
for ad,m in (('AL iyilesen',f&(I>=.5)),('AL iyilesmeyen',f&(I<.5))):
    for lo,hi in ((2015,2020),(2021,2026)):
        q=(idx.year>=lo)&(idx.year<=hi);z=(g-bx[:,None])[q][m[q]];z=z[np.isfinite(z)];print(ad,lo,hi,'n',len(z),'120 gun BIST ustu ort %.1f ortanca %.1f, piyasayi gecen %%%.0f'%(100*z.mean(),100*np.median(z),100*(z>0).mean()))

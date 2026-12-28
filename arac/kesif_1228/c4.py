from c1 import *
import warnings;warnings.filterwarnings('ignore')
P_=np.asarray(PC);V=SK['v3'];base=OKD&(V>=.8)&LK&np.isfinite(CD);v=np.where(np.isfinite(V),np.where(V<.6,-1.0,V),-1.0)
def calis(ad,a,kl,vr=v):
    a=a.astype(np.int8);r={x:np.median(kos(kl,(x,),al=a,vr=vr)[x]) for x in (5,0,1,2,3)};R=kos(kl,(5,),n=100,tam=True,al=a,vr=vr)[5]
    I=np.concatenate([i[i['ic']>=0] for _,_,i,_ in R]);s=I['ic']-I['ig'];kh=100*((I['neden']==2)&(s<=5)).mean();dd=100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]);nk=100*np.mean([(n/e).mean() for e,n,_,_ in R])
    print(f'{ad:62s} x{r[5]:5.1f} | {r[0]:.2f} {r[1]:.2f} | {r[2]:5.1f} {r[3]:.2f} | dusus {dd:.0f} nakit %{nk:.0f} | islem/yil {len(I)/100/5.8:.0f}, alip 5 gunde "pahali" diye satilan %{kh:.0f}',flush=True)
O_=dict(kilit=1,kar=90);N_=dict(kilit=1,kar=1000)
print('kural | 21-26 | 15-17 18-20 | 21-24 25-26  (bilanco: v3>=.8, cikis v3<.6, stop -20, iz)')
print('--- eski satis: pahalilasinca (P>=90) sat');
for ad,a in (('fiyat sarti yok',base),('yalniz "zaten pahali olani alma" (P<80)',base&(P_<80)),('yalniz "ucuz" (P<=50), donus sarti YOK',base&(P_<=50)),('yalniz "ucuz" (P<=35), donus yok',base&(P_<=35)),('eski teknik AL (ucuz + donus)',base&TEK)): calis(ad,a,O_)
print('--- pahalilasinca sat kurali YOK')
for ad,a in (('fiyat sarti yok',base),('P<80',base&(P_<80)),('ucuz P<=50, donus yok',base&(P_<=50)),('eski teknik AL',base&TEK),('pahali P>=80',base&(P_>=80))): calis(ad,a,N_)
# olay: teknik AL verdigi gun, ayni gun ayni bilanco kalitesindeki digerlerine gore
print('\nOLAY: v3>=.8 hisse teknik AL verdiginde sonraki getiri - ayni gun v3>=.8 olan likit hisselerin ortalamasi (puan)')
P=pd.DataFrame(CD).ffill(limit=10).values;yl=idx.year.values
def olay(M,U,ad):
    f=M&~pd.DataFrame(M).shift(1).fillna(False).astype(bool).rolling(20,min_periods=1).max().fillna(0).astype(bool).values
    o=[]
    for h in (20,60,120,250):
        g=np.full(P.shape,np.nan);g[:-h-1]=P[h+1:]/P[1:-h]-1;m=np.nanmean(np.where(U,g,np.nan),axis=1);x=np.where(f,g-m[:,None],np.nan)
        for lo,hi in ((2015,2020),(2021,2026)):
            z=x[(yl>=lo)&(yl<=hi)];q=pd.Series(np.nanmean(z,axis=1),idx[(yl>=lo)&(yl<=hi)]).dropna();ay=q.groupby(q.index.to_period('Q')).mean();o.append(f'{h}g {lo%100}-{hi%100}: {100*np.nanmean(z):+.1f} (n{np.isfinite(z).sum()}, t{ay.mean()/(ay.std()/np.sqrt(len(ay))):+.1f})')
    print(ad,'|',' | '.join(o))
U=(V>=.8)&LK;olay(U&TEK,U,'teknik AL');olay(U&(P_<=35),U,'yalniz ucuz');olay(U&(ZR>=.9),U,'zirveye yakin')
I=SK['iyilesme'];U=(I>=.8)&LK;olay(U&TEK,U,'iyilesen: teknik AL');olay(U&(ZR>=.9),U,'iyilesen: zirveye yakin')

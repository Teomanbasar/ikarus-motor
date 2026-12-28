from yeni import *
from t2 import yil
from t7 import sat
import ort
OK=(O20>-25)&(O5<=15);KL=dict(kar=1000,kilit=1)
S_B=gunluk((2*komp(['sue_nk','sue_faal','satis_reel','roe_ivme'])+rk('zirve'))/3)
al,vr=mat(OK&(S_Y>=.9),S_Y,.7);ab,vb=mat(OK&(S_B>=.9),S_B,.7)
print('gunluk aday sayisi ortanca', [int(np.median(al[(idx.year==y)].sum(1))) for y in range(2015,2027)])
sat('YENI',KL,al,vr);sat('YENI-sade (bugunku 4 olcu + zirve)',KL,ab,vb)
print('-- oteki aday: bugunku sistem + stop35 + tut(v3>=.8), kilitli')
KT=dict(stop=.35,kos_v=.8,kilit=1);sat('R+stop35+tut',KT)
I=pd.concat([pd.DataFrame(i) for _,_,i,_ in kos(KT,(5,),tam=True)[5]]);I['l']=np.log1p(I['get']/100)/5;f=I.groupby('j').l.sum().sort_values(ascending=False)
print([(str(kol[j]),round(v/200,2)) for j,v in f.head(6).items()])
for m in (1,5,10): sat(f' en iyi {m} sirket haric',KT,haric=f.index[:m].values)
for v in (.75,.85): sat(f' tut esigi {v}',{**KT,'kos_v':v})
sat('R+stop35 (kilitli)',dict(stop=.35,kilit=1))
print('-- plasebo: ayni kural, puan hisseler arasinda karistirilmis (30 karistirma x 20 kosu)')
rg=np.random.default_rng(5);pl=[]
for q in range(30):
    pm=np.arange(C.shape[1]);g=np.where(SAN)[0];pm[g]=rg.permutation(g);a2,v2=mat(OK&(S_Y[:,pm]>=.9),np.where(np.isfinite(C),S_Y[:,pm],np.nan),.7)
    x=kos(KL,(5,6),n=20,al=a2,vr=v2);pl.append((np.median(x[5]),np.median(x[6])))
pl=np.array(pl);print('plasebo 21-26 ortanca x%.1f, en iyi x%.1f | 15-20 ortanca x%.1f, en iyi x%.1f'%(np.median(pl[:,0]),pl[:,0].max(),np.median(pl[:,1]),pl[:,1].max()),'| YENI 15-20 x%.1f, bugun x%.1f'%(np.median(kos(KL,(6,),al=al,vr=vr)[6]),np.median(kos(dict(kilit=1),(6,))[6])))
ew=lambda a,b:np.prod([1+np.nanmean((Cf[m1]/Cf[m0]-1)[LK[m0]&np.isfinite(Cf[m0])]) for m0,m1 in (lambda q:zip(q[:-1],q[1:]))(np.r_[np.where((idx>=a)&(idx<=b))[0][::21],np.where((idx>=a)&(idx<=b))[0][-1]])])
print('butun likit hisseler esit agirlik (maliyetsiz): 21-26 x%.1f, 15-20 x%.1f'%(ew('2021','2026-10-30'),ew('2015','2020-12-31')))
print('-- kayan 2 yil: baslangic ceyregi; 60 kosu ortancasi'); T=[]
for b in pd.date_range('2015-01-01','2024-10-01',freq='QS'):
    e=min(b+pd.DateOffset(years=2)-pd.Timedelta(days=1),pd.Timestamp('2026-10-30'));w=(('x',str(b.date()),str(e.date())),);y=np.median(kos(KL,w,n=60,al=al,vr=vr)[w[0]]);r=np.median(kos(dict(kilit=1),w,n=60)[w[0]]);T.append((b,y,r,bist(w[0])))
T=pd.DataFrame(T,columns=['b','yeni','bugun','bist']);
for a,q in (('2015-2020 baslangic',T[T.b<'2021']),('2021+ baslangic',T[T.b>='2021'])): print(a,len(q),'yeni>bugun %',round(100*(q.yeni>q.bugun).mean()),'yeni>BIST %',round(100*(q.yeni>q.bist).mean()),'bugun>BIST %',round(100*(q.bugun>q.bist).mean()),'zarar yeni',int((q.yeni<1).sum()),'ortanca',q[['yeni','bugun','bist']].median().round(2).to_dict())
print(T.assign(b=T.b.dt.strftime('%y-%m')).round(2).to_string(index=False))

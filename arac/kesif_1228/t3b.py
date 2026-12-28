from ort import *
# iyi bilancolu hisselerde 'kosu' firsatlari: v3>=.8 iken herhangi gunden sonraki 120 seansta endeksi >=50 puan gecen baslangiclar; o gun teknik durum neydi
Bx=BZad[BZ];h=120;n=len(idx);F=np.full(C.shape,np.nan);F[:-h]=Cf[h:]/Cf[:-h]-1;X=np.full(n,np.nan);X[:-h]=xu[h:]/xu[:-h]-1
iyi=(VR>=.8)&LK&np.isfinite(C)&np.isfinite(F)
for a,b,ad in (('2021','2024-12-31','2021-24'),('2025','2026-10-30','2025-26'),('2015','2020-12-31','2015-20')):
    d=(idx>=a)&(idx<=b);m=iyi&d[:,None];ex=F-X[:,None];print(ad,'iyi bilancolu hisse-gun',m.sum())
    T=pd.DataFrame({'d':Bx[m],'g':F[m]-0,'x':ex[m],'gun':np.where(m)[0]})
    G=T.groupby('d').agg(n=('g','size'),ort=('g','mean'),med=('g','median'),fazla=('x','mean'),fazlamed=('x','median'),buyuk=('x',lambda v:(v>.5).mean()));G['pay']=G.n/len(T);G['buyuk_pay']=G.buyuk*G.n/(T.x>.5).sum();print((G*1).round(3).sort_values('n',ascending=False).to_string())

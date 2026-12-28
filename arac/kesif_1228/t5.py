import numpy as np,pandas as pd
A=pd.read_pickle('A2.pkl');A=A[A.lk&A.v3r.notna()].copy()
A['ay']=A.giris.dt.to_period('M');M=A[A.giris==A.groupby('ay').giris.transform('min')].copy()
rk=lambda c:M.groupby('ay')[c].rank(pct=True)
def P(cs,mn=2):
    X=pd.concat([rk(c) for c in cs],axis=1);return X.mean(axis=1).where(X.notna().sum(axis=1)>=mn)
Sk={'v3 (bugun)':M.v3r,'Hareket (bugunku 4 olcu)':P(['sue_nk','sue_faal','satis_reel','roe_ivme']),'Deger':1-P(['pddd']).fillna(.5)+rk('fav_get'),
 'TAZE: iy1 favok':P(['iy1_favok_ttm'],1),'TAZE3: iy1favok+roe_ivme+satis_reel':P(['iy1_favok_ttm','roe_ivme','satis_reel']),
 'TAZE4: +sue_nk':P(['iy1_favok_ttm','roe_ivme','satis_reel','sue_nk']),'zirve':P(['zirve'],1),'TAZE4+zirve(1/3)':(2*P(['iy1_favok_ttm','roe_ivme','satis_reel','sue_nk'])+rk('zirve'))/3,
 'TAZE4+zirve(1/2)':(P(['iy1_favok_ttm','roe_ivme','satis_reel','sue_nk'])+rk('zirve'))/2,'TAZE4+zirve+sakin':(2*P(['iy1_favok_ttm','roe_ivme','satis_reel','sue_nk'])+rk('zirve')+rk('sakin'))/4,'v3+zirve':(M.v3r+rk('zirve'))/2,'v3+TAZE4+zirve':(M.v3r+P(['iy1_favok_ttm','roe_ivme','satis_reel','sue_nk'])+rk('zirve'))/3}
for h in (60,120):
    print(f'\n{h} seans, ust %10 ve ust %20 eksi likit ortalama (puan); buyuk kazanan katsayisi; yillar ust %10')
    for ad,s in Sk.items():
        w=M.assign(s=s)[M[f'r{h}'].notna()&s.notna()];w['x']=w[f'r{h}']-w.groupby('ay')[f'r{h}'].transform('mean');w['b']=w.groupby('ay')[f'r{h}'].rank(pct=True)>.9;w['r']=w.groupby('ay').s.rank(pct=True)
        o=[]
        for a,b in (('2021','2026-12'),('2015','2020-12')):
            z=w[(w.ay>=a)&(w.ay<=b)];u=z[z.r>.9].groupby('ay').x.mean();v=z[z.r>.8].groupby('ay').x.mean();bk=z[z.r>.9].b.mean()/z.b.mean();lagn=h//21;u0=u-u.mean();se=np.sqrt(((u0**2).sum()+2*sum((1-k/(lagn+1))*(u0.values[k:]*u0.values[:-k]).sum() for k in range(1,lagn+1)))/len(u)**2);o.append(f'{100*u.mean():+5.1f} (t {u.mean()/se:+.1f}) {100*v.mean():+5.1f} kz {bk:.2f}')
        y=w[w.r>.9].groupby(['yil' if 'yil' in w else w.giris.dt.year,'ay']).x.mean().groupby(level=0).mean()
        print(f'{ad:36s} 21-26: {o[0]} || 15-20: {o[1]} || '+' '.join(f'{100*y.get(k,np.nan):+5.1f}' for k in range(2015,2027)))

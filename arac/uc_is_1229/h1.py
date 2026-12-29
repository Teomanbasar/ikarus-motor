import sys,numpy as np,pandas as pd
from ort import kos,C,LK,idx,kol
from c1 import RL,xu
R=kos(RL,(5,6),tam=True)
for d in (5,6): print('nakit payi',d,round(100*np.mean([(n/e).mean() for e,n,_,_ in R[d]]),1))
from d1 import panel
A=panel();E=A.sort_values('giris').drop_duplicates(['t','bdonem']);E=E[E.lk&E.pdart.notna()&(E.giris>='2015')&((E.giris-E.bilgi).dt.days<=10)].copy()
def ek(b,n): y,m=int(b[:4]),int(b[5:]);q=y*4+m//3-1+n;return f'{q//4}/{(q%4+1)*3:02d}'
ro=A.drop_duplicates(['t','bdonem']).set_index(['t','bdonem']).roe
E['roe2']=ro.reindex(pd.MultiIndex.from_arrays([E.t,E.bdonem.map(lambda b:ek(b,2))])).values;E['dr']=100*(E.roe2-E.roe)
E['q']=E.giris.dt.to_period('Q');E['s']=(-E.pdart).groupby(E.q).rank(pct=True);E['uc']=E.s>=.8
Cf=pd.DataFrame(C).ffill(limit=10).values
print('roe olcegi',E.roe.describe().round(3).to_dict())
for h in (60,120):
    ok=E.i+1+h<len(idx);x=pd.Series(np.nan,E.index);w=E[ok];x[ok]=Cf[w.i+1+h,w.j]/C[w.i+1,w.j]-1;E[f'x{h}']=x
D=(('2015-17','2015Q1','2017Q4'),('2018-20','2018Q1','2020Q4'),('2018Q3-2019Q2','2018Q3','2019Q2'),('2021-24','2021Q1','2024Q4'),('2025-26','2025Q1','2026Q4'))
for ad,a,b in D:
    e=E[(E.q>=a)&(E.q<=b)];o=[]
    for h in (60,120):
        z=e[e[f'x{h}'].notna()];f=(z[z.s>2/3].groupby('q')[f'x{h}'].mean()-z[z.s<1/3].groupby('q')[f'x{h}'].mean()).dropna();o.append(f'{100*f.mean():+.1f} ({len(f)} ceyrek)')
    r=e[e.dr.notna()];print(ad,'getiri farki 60/120',o,'| 2 ceyrek sonra ROE degisimi (puan, ortanca): en ucuz %20',round(r[r.uc].dr.median(),1),'n',int(r.uc.sum()),'digerleri',round(r[~r.uc].dr.median(),1),'| baslangic ROE ortanca',round(100*r[r.uc].roe.median(),1),round(100*r[~r.uc].roe.median(),1))

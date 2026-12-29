import d2,numpy as np,pandas as pd,warnings;warnings.filterwarnings('ignore')
from c1 import idx,kol,xu,CD,LK,SK
from ikarus import portfoy_bt as P
import ort
from ort import C
A=d2.panel();n=len(idx);Cf=pd.DataFrame(C).ffill(limit=10).values;VOL=np.load(ort.Y+'p4.npz')['VOL'].astype(float);LQ=LK&np.isfinite(C)
vr=pd.DataFrame(np.where(LQ,VOL,np.nan)).rank(axis=1,ascending=False).values
E=A[(A.groupby(['t','bdonem']).giris.transform('min')==A.giris)&(A.giris>='2014-12-29')&(A.gercek==True)&A.lk&((A.giris-A.bilgi).dt.days<=10)].copy();E=E[E.i+121<n]
print('testteki raporlar: hepsi likit suzgecten gecmis mi',bool(E.lk.all()),'| rapor gununde 20g ort hacim (TL) %5/ortanca',np.nanpercentile(VOL[E.i,E.j],[5,50]).round(0),'| 2025+ %5',np.nanpercentile(VOL[E.i,E.j][(E.giris>='2025').values],5).round(0),'| gun basina likit hisse',LQ[(idx>='2015')].sum(1).mean().round(0),LQ[(idx>='2025')].sum(1).mean().round(0))
E['q']=[idx[i+1].year*4+(idx[i+1].month-1)//3 for i in E.i];E['r200']=vr[E.i,E.j]
G=A[A.lk&A.i.isin(set(E.i))]
for k,_,y in d2.AD+[('sue_nk','',1),('v3r','',1)]:
    E['u_'+k]=(y*G[k]).groupby(G.i).rank(pct=True).reindex(E.index)
for h in (60,120):
    E[f'x{h}']=Cf[E.i+1+h,E.j]/C[E.i+1,E.j]-1;E[f'x{h}']-=E.i.map({i:np.nanmedian((Cf[i+1+h]/C[i+1]-1)[LQ[i]]) for i in E.i.unique()})
E=E[E.x120.notna()]
for h in (60,120):
    g=E.groupby('q')[f'x{h}'];E[f'w{h}']=E[f'x{h}'].clip(g.transform(lambda s:s.quantile(.01)),g.transform(lambda s:s.quantile(.99)))
def f(w,k,c):
    a=w[w['u_'+k]>2/3].groupby('q')[c].mean()-w[w['u_'+k]<1/3].groupby('q')[c].mean();a=a.dropna();return P.karne_nw(a),a
print('olcu | ham 60/120 (t60) | %1-99 kirpilmis 60/120 (t60,t120) | hacimde ilk 200, kirpilmis | kirpilmis 2025-26')
for k,ad,_ in d2.AD+[('sue_nk','[kiyas] net kar surprizi',1),('v3r','[kiyas] bugunku puan',1)]:
    if k=='kapas': continue
    o=[]
    for w,c in ((E,'x'),(E,'w'),(E[E.r200<=200],'w')):
        (m1,t1,_),a=f(w,k,c+'60');(m2,t2,_),b=f(w,k,c+'120');o.append(f'{100*m1:+.1f}/{100*m2:+.1f} ({t1:+.1f},{t2:+.1f})')
        if c=='w' and len(w)==len(E): s=f"{100*a[a.index>=8100].mean():+.1f}/{100*b[b.index>=8100].mean():+.1f}"
    print(f'{ad:30s} | '+' | '.join(o)+' | '+s)
print('\nBAYRAK, iyi bilancolular, kirpilmis')
B=E[E.v3r>=.8]
for c in ('b1','b2','b3','b4','bay'):
    o=[]
    for h in (60,120): a=(B[B[c]].groupby('q')[f'w{h}'].mean()-B[~B[c]].groupby('q')[f'w{h}'].mean()).dropna();m,t,_=P.karne_nw(a);o.append(f'{100*m:+.1f} (t {t:+.1f})')
    print(c,int(B[c].sum()),o)
print('\nSAF TEMEL SEPET (teknik yok, likit, esit agirlik, maliyet dahil; onceki gunun puani)')
V=SK['v3'];Pp=pd.DataFrame(CD).ffill(limit=10).values;son=np.where(idx<=pd.Timestamp('2026-10-30'))[0][-1]
def sepet(M,ay,b0,b1,mal=True):
    g=pd.Series(np.arange(n),idx);g=g[(idx>=b0)&(idx<=b1)];key=[g.index.year,(g.index.month-1)//ay];st=list(g.groupby(key).first().values)+[g.values[-1]];v=1.;onc=np.zeros(Pp.shape[1]);L=[1.];nn=[]
    for a,c in zip(st[:-1],st[1:]):
        u=LK[a-1]&np.isfinite(Pp[a])&np.isfinite(Pp[c])&M[a-1];w=u/max(1,u.sum());g_=np.where(u,Pp[c]/Pp[a],1);z=(np.abs(w-onc)*(.002+.5*np.nan_to_num(ort.SP[a],nan=.01))).sum() if mal else 0;v*=(w*g_).sum()*(1-z) if u.any() else 1;onc=w*g_/max((w*g_).sum(),1e-9);L.append(v);nn.append(u.sum())
    L=np.array(L);return v,100*(1-(L/np.maximum.accumulate(L)).min()),np.mean(nn)
tum=np.ones(V.shape,bool);D=(('2015-17','2015-01-01','2017-12-31'),('2018-20','2018-01-01','2020-12-31'),('2021-24','2021-01-01','2024-12-31'),('2025-26','2025-01-01','2026-10-30'),('2021-26','2021-01-01','2026-10-30'),('2015-26','2015-01-01','2026-10-30'))
for ad,M in (('puan ust %20',V>=.8),('puan ust %10',V>=.9),('puan alt %20',V<=.2),('butun likitler',tum)):
    for ay in (3,1):
        print(f'{ad:16s} {"ceyreklik" if ay==3 else "aylik":9s}',' '.join(f'{d} x{sepet(M,ay,a,b)[0]:.2f}' for d,a,b in D),f'| hisse {sepet(M,ay,*D[4][1:])[2]:.0f}, ay/ceyrek sonu dusus %{sepet(M,ay,*D[4][1:])[1]:.0f}')
print('BIST100 (temettusuz)',' '.join(f'{d} x{xu[np.where(idx<=b)[0][-1]]/xu[np.where(idx>=a)[0][0]]:.2f}' for d,a,b in D))

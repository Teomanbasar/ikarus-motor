from c1 import *
import warnings;warnings.filterwarnings('ignore')
from b2 import kurgu
yeni=gun((2*har+zk)/3);SPm=ort.SP
IDX=idx[(idx>='2015-01-01')&(idx<='2026-10-30')];ay=pd.Series(np.arange(len(idx)),idx).loc[IDX].groupby([IDX.year,IDX.month]).first().values
son=np.where(idx<=pd.Timestamp('2026-10-30'))[0][-1];ay=np.r_[ay,son]
P=pd.DataFrame(CD).ffill(limit=10).values
def son_n(M,n): return pd.DataFrame(M.astype(float)).rolling(n,min_periods=1).max().values>0
def tut(gir,cik):
    H=np.zeros(gir.shape,bool);h=np.zeros(gir.shape[1],bool)
    for t in range(gir.shape[0]): h=(h&~cik[t])|gir[t];H[t]=h
    return H
V=SK['v3'];I=SK['iyilesme'];dn=np.isfinite
ak,vk,Dk=kurgu(('kar','kanit','borc','kalite8','spek+'),True)
L={'v3 >= 0,8 (teknik yok)':(V>=.8),
 'v3>=.8 + son 60 seansta teknik AL':(V>=.8)&son_n(TEK&(V>=.8),60),
 'ESKI LISTE: AL verdi, v3 .6 altina dusene dek':tut(np.asarray(AL).astype(bool),~(V>=.6)),
 'iyilesme ust %20':(I>=.8),
 'iyilesme ust %20 + son 60 seansta teknik AL':(I>=.8)&son_n(TEK&(I>=.8),60),
 'iyilesme ust %20 + zirveye yakin':(I>=.8)&(ZR>=.7),
 'YENI PUAN ust %10 (canli)':(yeni>=.9),
 'YENI PUAN: gir .9 cik .7':tut(yeni>=.9,~(yeni>=.7)),
 'YENI PUAN ust %10 + v3>=.8':(yeni>=.9)&(V>=.8),
 'TEK LISTE adayi':tut(np.asarray(ak).astype(bool),~(Dk>=.7)),
 'zirveye yakin ust %10 (bilanco yok)':(ZR>=.9)}
def seri(M):
    r=[];b=[];x=[];n=[];onc=np.zeros(P.shape[1])
    for a,c in zip(ay[:-1],ay[1:]):
        u=LK[a-1]&dn(P[a])&dn(P[c]);g=P[c]/P[a]-1;m=M[a-1]&u;k=m.sum();w=m/k if k else np.zeros(len(m))
        ms=np.nansum(np.abs(w-onc)*(0.002+np.nan_to_num(SPm[a],nan=0.01)*.5)) if SPm.shape==P.shape else np.abs(w-onc).sum()*.004
        r.append((np.nansum(w*g)-ms) if k>=3 else np.nan);b.append(np.nanmean(g[u]));x.append(xu[c]/xu[a]-1);n.append(k);onc=w
    return map(np.array,(r,b,x,n))
yy=np.array([idx[a].year for a in ay[:-1]])
print('SP sekli',SPm.shape,'ortalama',np.nanmean(SPm).round(4),'ay',len(yy))
t=lambda d:np.nanmean(d)/(np.nanstd(d,ddof=1)/np.sqrt(np.isfinite(d).sum()))
SER={}
print('aylik ustunluk % (t) | 2015-20 | 2021-26 | 2021-24 | 2025-26 | likit ortalamaya karsi ; sonra BIST100e karsi 21-26 | hisse/ay | pozitif ay %')
for ad,M in L.items():
    r,b,x,n=seri(M);SER[ad]=(r,b,x,n);d=r-b;e=r-x;o=[]
    for lo,hi in ((2015,2020),(2021,2026),(2021,2024),(2025,2026)): m=(yy>=lo)&(yy<=hi);o.append(f'{100*np.nanmean(d[m]):+.2f} ({t(d[m]):+.1f})')
    m=yy>=2021;print(f"{ad:46s} | "+' | '.join(o)+f" ; {100*np.nanmean(e[m]):+.2f} ({t(e[m]):+.1f}), 25-26 {100*np.nanmean(e[yy>=2025]):+.2f} | {n[yy<2021].mean():.0f}/{n[m].mean():.0f} | {100*np.nanmean(d[m]>0):.0f}")
b=SER['v3 >= 0,8 (teknik yok)'][1];x=SER['v3 >= 0,8 (teknik yok)'][2]
print('likit ortalama aylik',[(p,round(100*b[(yy>=p[0])&(yy<=p[1])].mean(),2),'BIST',round(100*x[(yy>=p[0])&(yy<=p[1])].mean(),2)) for p in ((2015,2020),(2021,2024),(2025,2026))])
def fark(a,b):
    d=SER[a][0]-SER[b][0];print(f'FARK {a}  -  {b}:',' | '.join(f'{lo}-{hi} {100*np.nanmean(d[(yy>=lo)&(yy<=hi)]):+.2f} ({t(d[(yy>=lo)&(yy<=hi)]):+.1f})' for lo,hi in ((2015,2020),(2021,2026),(2021,2024),(2025,2026))))
K=list(L);fark(K[1],K[0]);fark(K[4],K[3]);fark(K[5],K[3]);fark(K[6],K[2]);fark(K[6],K[0]);fark(K[9],K[2]);fark(K[9],K[6]);fark(K[3],K[0]);fark(K[7],K[2])
print('yil yil YENI - likit ort (aylik toplam %) :',{int(y):round(100*np.nansum((SER[K[6]][0]-b)[yy==y])) for y in range(2015,2027)})
print('yil yil ESKI - likit ort                 :',{int(y):round(100*np.nansum((SER[K[2]][0]-b)[yy==y])) for y in range(2015,2027)})
print('yil yil TEK LISTE - likit ort            :',{int(y):round(100*np.nansum((SER[K[9]][0]-b)[yy==y])) for y in range(2015,2027)})
# teknik eslesmis fark, aile
F=pd.read_pickle('aile.pkl').iloc[1:];F.index=pd.MultiIndex.from_tuples(list(F.index),names=['p','g','c','t','k','h'])
print('\nTEKNIK VAR - YOK, ayni kuralin esi (yillik ort log puan), kac ciftte arti')
for k in ('-','karal'):
    for h in ('-','v3>=.8'):
        Q=F.xs((k,h),level=['k','h']);a=Q.xs('teknik',level='t');b_=Q.xs('-',level='t');j=a.index.intersection(b_.index);d=(a.loc[j]-b_.loc[j])
        print(f'kar al {k:6s} v3 {h:7s} cift {len(j):3d} | '+' | '.join(f'{n} {100*d.loc[:,y0:y1].mean(1).mean():+.0f} (%{100*(d.loc[:,y0:y1].mean(1)>0).mean():.0f})' for n,y0,y1 in (('15-20',2015,2020),('21-24',2021,2024),('25-26',2025,2026)))+f' | teknikli ort {100*a.loc[j].loc[:,2021:].mean(1).mean():.0f} teknikssiz {100*b_.loc[j].loc[:,2021:].mean(1).mean():.0f}')
print('\n2021-26 en iyi 15:');z=F.loc[:,2021:].sum(1).sort_values(ascending=False);print('\n'.join(f'{np.exp(v):5.1f}  15-20 {np.exp(F.loc[i,2015:2020].sum()):5.1f}  {i}' for i,v in z.head(15).items()))

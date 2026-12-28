from a3 import *
ort.C=np.ascontiguousarray(CD);a,v,d_=kur(G)
def oz(kurl,al,vr,ad,n=3000):
    R=kos(kurl,(5,),n=n,tam=True,al=al,vr=vr)[5];w=np.array([e[-1]/e[0] for e,_,_,_ in R]);dd=np.array([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R])
    print(f'\n{ad}: {n} kosu | en kotu x{w.min():.1f} %1 x{np.percentile(w,1):.1f} %5 x{np.percentile(w,5):.1f} %10 x{np.percentile(w,10):.1f} %25 x{np.percentile(w,25):.1f} ortanca x{np.median(w):.1f} %75 x{np.percentile(w,75):.1f} %90 x{np.percentile(w,90):.1f} en iyi x{w.max():.0f} | endeksin (7.2) altinda %{100*(w<7.2).mean():.1f}, enflasyonun (8.9) altinda %{100*(w<8.9).mean():.1f}, x12 alti %{100*(w<12).mean():.0f}')
    print(' en buyuk dusus ortanca %.0f, kotu %%10 %.0f, en kotu %.0f'%(100*np.median(dd),100*np.percentile(dd,90),100*dd.max()))
    m=R[0][3];y12=[];zar=[];yl=[]
    for e,_,_,_ in R[:1000]:
        r=e[250:]/e[:-250]-1;y12.append((r.min(),(r<0).mean()));t=np.maximum.accumulate(e);s=0;b=0
        for q in (e<t): s=s+1 if q else 0;b=max(b,s)
        zar.append(b);z=pd.Series(e,idx[m]).groupby(idx[m].year).last();yl.append((z/z.shift(1).fillna(e[0])-1).values)
    y12=np.array(y12);yl=np.array(yl);print(' 12 aylik: en kotu 12 ay ortanca %.0f, kotu %%10 %.0f; zararda biten 12 ay payi %%%.0f | zirveyi yeniden gorme en uzun ortanca %.0f seans, kotu %%10 %.0f'%(100*np.median(y12[:,0]),100*np.percentile(y12[:,0],10),100*y12[:,1].mean(),np.median(zar),np.percentile(zar,90)))
    print(' yil bazinda kotu %10 / ortanca / iyi %10:',' | '.join(f'{y}: {100*np.percentile(yl[:,q],10):+.0f}/{100*np.median(yl[:,q]):+.0f}/{100*np.percentile(yl[:,q],90):+.0f}' for q,y in enumerate(range(2021,2027))),'| BIST 2026 dahil')
    I=pd.concat([pd.DataFrame(i).assign(k=k) for k,(_,_,i,_) in enumerate(R[:500])]);K=I[I.ic>=0];g=K['get'];print(f' islem/kosu {len(K)/500:.0f} | kazanan %{100*(g>0).mean():.0f}, ort kazanc {g[g>0].mean():+.0f}, ort kayip {g[g<=0].mean():+.0f}, ortanca {g.median():+.1f} | -%20den kotu %{100*(g<-20).mean():.1f}, -%30dan kotu %{100*(g<-30).mean():.1f}, en kotu {g.min():.0f} | +%50 ustu %{100*(g>50).mean():.0f}, +%100 ustu %{100*(g>100).mean():.0f} | tutma gun ortanca {np.median(GUN[K.ic]-GUN[K.ig]):.0f}')
    print(' cikis nedeni:',{n:f'{100*(K.neden==q).mean():.0f}% ort {K[K.neden==q]["get"].mean():+.0f}' for q,n in ((1,'stop'),(3,'puan'),(4,'takip'),(2,'kar al'))})
    # art arda zarar
    ar=[]
    for k,q in K.groupby('k'):
        s=b=0
        for x in q.sort_values('ic')['get']<=0: s=s+1 if x else 0;b=max(b,s)
        ar.append(b)
    print(' art arda zararli islem, en uzun seri ortanca',np.median(ar),'kotu %10',np.percentile(ar,90))
oz(KL,a,v,'YENI PUAN');oz(RL,None,None,'BUGUNKU')
print('\n-- kisi teknik analizle bekletirse (alis gecikmesi, seans)')
sh=lambda m,k:np.vstack([np.zeros((k,m.shape[1]),m.dtype),m[:-k]]) if k else m
for g in (0,1,3,5,10,15,20,30): print(g,med(KL,sh(a,g),v,d=D4))
print('-- gecikmeli ama hala listede (sira>=.9) olma sartiyla')
for g in (5,10,20): print(g,med(KL,sh(a,g)*(a>0),v,d=D4))
cf=cfD;h20=pd.DataFrame(cf).rolling(20,min_periods=5).max().values;c=pd.DataFrame(cf);ma20=c.rolling(20).mean().values
for ad,q in (('20 gunluk tepeden en az %5 geri cekilmisken al',cf<=.95*h20),('20 gunluk tepenin %2 yakininda al',cf>=.98*h20),('20 gunluk ortalama ustunde al',cf>ma20),('20 gunluk ortalama altinda al',cf<ma20)): print(ad,med(KL,(a*q).astype(np.int8),v,d=D4))
print('eski teknik AL sartiyla',med(KL,(a*TEK).astype(np.int8),v,d=D4))
print('eski teknik AL sartiyla, sira>=.8',med(KL,((OKD&(d_>=.8)&LK&TEK)).astype(np.int8),v,d=D4))
print('kendi secimi: hep EN YUKSEK puanli 5: ');
rm={}
for q in D4:
    _,b0,b1=DON[q];m=(idx>=b0)&(idx<=b1);e=bir(b0,b1,0,KL,a,v,rmat=np.ascontiguousarray(np.nan_to_num(d_[m])))[0];rm[DON[q][0]]=round(e[-1]/e[0],2)
print(rm)
for n in (2,3,4,5,8,10): r=kos({**KL,'N':n},(5,),n=1000,al=a,vr=v)[5];print(n,'hisse: ortanca x%.1f, kotu %%10 x%.1f, en kotu x%.1f'%(np.median(r),np.percentile(r,10),r.min()))

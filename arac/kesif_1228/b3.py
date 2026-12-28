from b2 import *
import ort
KAPI['spekA']=['S1 60 gunde en cok 3 tavan'];KAPI['spekB']=['S5 oynaklik ust %30 degil'];KAPI['spekC']=['S3 PD/DD <= 10']
T=('kar','kanit','borc','kalite8','spek+')
if __name__=='__main__':
    a,v,D=kurgu(T,True);b=olc('TEK LISTE adayi',a,v)
    print('-- parca cikar');[olc('  cikar '+k,*kurgu(tuple(x for x in T if x!=k),True)[:2]) for k in T];olc('  yalniz kalite8+spek+',*kurgu(('kalite8','spek+'),True)[:2]);olc('  bankasiz',*kurgu(T,False)[:2]);olc('  + nakit',*kurgu(T+('nakit',),True)[:2])
    print('-- komsu: esikler')
    for lab,col,f in (('borc<=2','Q4 net borc/FAVOK <= 3',lambda X:(X.netborc<=0)|((X.favok_ttm>0)&(X.netborc/X.favok_ttm<=2))),('borc<=4','Q4 net borc/FAVOK <= 3',lambda X:(X.netborc<=0)|((X.favok_ttm>0)&(X.netborc/X.favok_ttm<=4))),('v3>=.7','Q7 v3 >= 0,8',lambda X:X.v3r>=.7),('v3>=.9','Q7 v3 >= 0,8',lambda X:X.v3r>=.9),('oynaklik<=.6','S5 oynaklik ust %30 degil',lambda X:X.sgr<=.6),('oynaklik<=.8','S5 oynaklik ust %30 degil',lambda X:X.sgr<=.8),('tavan<=2','S1 60 gunde en cok 3 tavan',lambda X:X.tav<=2),('tavan<=5','S1 60 gunde en cok 3 tavan',lambda X:X.tav<=5),('PD/DD<=7','S3 PD/DD <= 10',lambda X:(X.pddd>0)&(X.pddd<=7)),('PD/DD<=15','S3 PD/DD <= 10',lambda X:(X.pddd>0)&(X.pddd<=15))):
        o=W[col].copy();W[col]=f(W);olc('  '+lab,*kurgu(T,True)[:2]);W[col]=o
    for g_,c_ in ((.85,.7),(.8,.7),(.9,.6),(.9,.8)): olc(f'  giris {g_} cikis {c_}',*kurgu(T,True,gir=g_,cik=c_)[:2])
    for n in (10,7): olc(f'  en iyi {n}',*kurgu(T,True,ilk=n)[:2])
    print('-- hisse sayisi');[olc(f'  {n} hisse',a,v,{**KL,'N':n}) for n in (3,4,8)]
    olc('  stop %15',a,v,{**KL,'stop':.15});olc('  stop yok',a,v,{**KL,'stop':0})
    R=kos(KL,(5,),tam=True,al=a,vr=v)[5];I=pd.concat([pd.DataFrame(i) for _,_,i,_ in R]);I['l']=np.log1p(I['get']/100)/5;f=I.groupby('j').l.sum().sort_values(ascending=False);print('en katkili',[(str(kol[j]),round(x/200,2)) for j,x in f.head(8).items()])
    for m in (5,10): r=kos(KL,(5,),al=a,vr=v,haric=f.index[:m].values)[5];print(f'  en iyi {m} haric x{np.median(r):.1f}')
    sh=lambda m,k:np.vstack([np.zeros((k,m.shape[1]),m.dtype),m[:-k]]);[print(f'  {g} gun gec x{np.median(kos(KL,(5,),al=sh(a,g),vr=v)[5]):.1f}') for g in (1,5,10)]
    bj=np.array([list(kol).index(t) for t in BK.t.unique()]);print('banka: listede banka olan gun payi %',round(100*(a[(idx>='2021')][:,bj].sum(1)>0).mean()),' 2015-20 %',round(100*(a[(idx>='2015')&(idx<'2021')][:,bj].sum(1)>0).mean()));B_=I[I.j.isin(bj)&(I.ic>=0)];print('  banka islemi/kosu',round(len(B_)/200,1),'ort getiri',round(B_['get'].mean(),1),'digerleri',round(I[~I.j.isin(bj)&(I.ic>=0)]['get'].mean(),1))
    # plasebo eleme: ayni sayida hisseyi rastgele ele
    rg=np.random.default_rng(3);a1,v1,D1=kurgu((),True);oran=a[(idx>='2021')].sum()/a1[(idx>='2021')].sum();pl=[]
    for q in range(20):
        hf=np.arange(len(idx))//60;u=rg.random((hf.max()+1,C.shape[1]));pm=(a1*(u[hf]<oran)).astype(np.int8);R=kos(KL,(5,),n=40,tam=True,al=pm,vr=v1)[5];pl.append((np.median([e[-1]/e[0] for e,_,_,_ in R]),100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]),np.percentile([e[-1]/e[0] for e,_,_,_ in R],10)))
    pl=np.array(pl);print('rastgele eleme (20 deneme): ortanca x%.1f (en iyi %.1f), dusus ortanca %.0f (en iyi %.0f), kotu %%10 x%.1f (en iyi %.1f)'%(np.median(pl[:,0]),pl[:,0].max(),np.median(pl[:,1]),pl[:,1].min(),np.median(pl[:,2]),pl[:,2].max()))
    N=3000;R=kos(KL,(5,),n=N,tam=True,al=a,vr=v)[5];w=np.array([e[-1]/e[0] for e,_,_,_ in R]);dd=np.array([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]);print('3000 kura: en kotu x%.1f, %%5 x%.1f, %%10 x%.1f, ortanca x%.1f, ortalama x%.1f, %%90 x%.1f | BIST alti %%%.1f, enflasyon alti %%%.1f | dusus ortanca %.0f kotu %%10 %.0f'%(w.min(),*np.percentile(w,[5,10]),np.median(w),w.mean(),np.percentile(w,90),100*(w<7.2).mean(),100*(w<8.9).mean(),100*np.median(dd),100*np.percentile(dd,90)))
    K=pd.concat([pd.DataFrame(i[i['ic']>=0]) for _,_,i,_ in R[:300]])['get'];print('islem kazanan %%%.0f ort +%.0f / %.0f, en kotu %.0f, -%%30dan kotu %%%.1f'%(100*(K>0).mean(),K[K>0].mean(),K[K<=0].mean(),K.min(),100*(K<-30).mean()))

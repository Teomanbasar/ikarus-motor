from b1 import *
from t2 import yil
def banka_satir():
    b=pd.read_pickle(Y+'banka.pkl.gz');b=b[b.t.isin(kol)&b.v3r.notna()].copy();b['giris']=pd.to_datetime(b.giris).astype('datetime64[ns]');b['bilgi']=pd.to_datetime(b.bilgi).astype('datetime64[ns]')
    b=b.merge(O[['t','donem','sue_nk','roe_ivme','nk_ttm','oz','roe','F']].rename(columns={'donem':'bdonem'}),on=['t','bdonem'],how='left',suffixes=('','_o'));b['sue_faal']=np.nan;b['satis_reel']=np.nan
    b['i']=idx.get_indexer(b.giris);b['j']=pd.Index(kol).get_indexer(b.t);b=b[(b.i>=0)];b=b[LK[b.i,b.j]&((b.giris-b.bilgi).dt.days<=200)];b['banka']=True;return b
BK=banka_satir()
KAPI={'kar':['Q1 net kar > 0','Q2 faaliyet kari > 0'],'kanit':['K1 net ve faaliyet kari birlikte artti'],'borc':['Q4 net borc/FAVOK <= 3'],'kalite':['Q8 v3 >= 0,6'],'kalite8':['Q7 v3 >= 0,8'],'F6':['Q6 F-skoru >= 6'],
 'spek':['S1 60 gunde en cok 3 tavan','S2 oynaklik ust %10 degil','S3 PD/DD <= 10'],'spek+':['S1 60 gunde en cok 3 tavan','S5 oynaklik ust %30 degil','S3 PD/DD <= 10'],'nakit':['Q3n']}
W['Q3n']=(W.fnakit_ttm>0)|W.fnakit_ttm.isna();W['banka']=False
BW=BK.copy();BW['nk_ttm']=pd.to_numeric(BW.nk_ttm,errors='coerce');BW['tav']=TAV[BW.i,BW.j];BW['sgr']=SGR[BW.i,BW.j]
for q in KAP+['Q3n']: BW[q]=True
BW['Q1 net kar > 0']=BW.nk_ttm>0;BW['K1 net ve faaliyet kari birlikte artti']=BW.sue_nk>0;BW['Q8 v3 >= 0,6']=BW.v3r>=.6;BW['Q7 v3 >= 0,8']=BW.v3r>=.8;BW['S1 60 gunde en cok 3 tavan']=BW.tav<=3;BW['S2 oynaklik ust %10 degil']=BW.sgr<=.9;BW['S5 oynaklik ust %30 degil']=BW.sgr<=.7
def kurgu(kapi=(),banka=False,ilk=None,gir=.9,cik=.7,once=False,spk_cik=False):
    """kapi: alis sartlari; once=True: siralama yalniz sartlari gecenler icinde; ilk: haftalik listede en iyi N"""
    X=pd.concat([W,BW],ignore_index=True) if banka else W.copy();X=X.copy()
    ks=[c for k in kapi for c in KAPI[k]];X['ok']=X[ks].all(axis=1) if ks else True
    X['zx']=cfD[X.i,X.j]/HD[X.i,X.j];s=(2*komp(OL,W=X)+rk('zx',X))/3;r=s.groupby(X.giris).rank(pct=True);X['r']=r
    D=np.full(C.shape,np.nan);D[X.i.values,X.j.values]=r.values;D=pd.DataFrame(D).ffill(limit=8).values
    okm=np.full(C.shape,np.nan);okm[X.i.values,X.j.values]=X.ok.astype(float).values;okm=pd.DataFrame(okm).ffill(limit=8).values==1
    a=OKD&(D>=gir)&LK&np.isfinite(CD)&okm
    if ilk:
        Z=np.where(a,D,-1);sr=np.argsort(np.argsort(-Z,axis=1),axis=1);a=a&(sr<ilk)
    v=np.where(np.isfinite(D),np.where(D<cik,-1.0,D),-1.0);return a.astype(np.int8),v,D
def olc(ad,a,v,kl=KL,n=200):
    r={x:kos(kl,(x,),n=n,al=a,vr=v)[x] for x in (5,0,1,2,3)};R=kos(kl,(5,),n=n,tam=True,al=a,vr=v)[5];R2=kos(kl,(6,),n=n,tam=True,al=a,vr=v)[6]
    dd=lambda R:100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]);nk=100*np.mean([(b/e).mean() for e,b,_,_ in R]);I=np.concatenate([i['get'][i['ic']>=0] for _,_,i,_ in R]);m=(idx>='2021')&(idx<='2026-10-30');m5=(idx>='2015')&(idx<'2021');y=yil(R[:100]);o=[np.median(r[x]) for x in (5,0,1,2,3)]
    y12=np.median([(e[250:]/e[:-250]-1).min() for e,_,_,_ in R])*100
    print(f"{ad:44s} x{o[0]:5.1f} (%10 {np.percentile(r[5],10):4.1f}, ort {r[5].mean():4.1f}) | {o[1]:.2f} {o[2]:.2f} | {o[3]:5.1f} {o[4]:.2f} | dusus {dd(R):.0f}/{dd(R2):.0f} kotu12ay {y12:.0f} | liste {a[m].sum(1).mean():4.1f}/{a[m5].sum(1).mean():4.1f} bos gun %{100*(a[m].sum(1)==0).mean():.0f} nakit %{nk:.0f} | -%30 islem %{100*(I<-30).mean():.1f} | "+' '.join(f'{100*q:+.0f}' for q in y),flush=True);return o
if __name__=='__main__':
    m=(idx>='2021')&(idx<='2026-10-30');x=xu[m];m2=(idx>='2015')&(idx<'2021');z=xu[m2];print('BIST100 en buyuk dusus 21-26 %.0f, 15-20 %.0f; en kotu 12 ay %.0f'%(100*(1-(x/np.maximum.accumulate(x)).min()),100*(1-(z/np.maximum.accumulate(z)).min()),100*(x[250:]/x[:-250]-1).min()))
    print('kural | 21-26 (kotu %10, ortalama) | 15-17 18-20 | 21-24 25-26 | dusus 21-26/15-20 | liste boyu ...| yillar')
    olc('ESKI SISTEM',AL,VR,RL);olc('YENI (canli)',*kurgu()[:2])
    olc('+ bankalar',*kurgu(banka=True)[:2])
    for k in KAPI: olc('+ '+k,*kurgu((k,),banka=True)[:2])
    P1=('kar','kanit','borc','kalite','spek');olc('PAKET kar+kanit+borc+kalite+spek',*kurgu(P1,True)[:2]);olc('PAKET, nakit de',*kurgu(P1+('nakit',),True)[:2]);olc('PAKET, borcsuz',*kurgu(('kar','kanit','kalite','spek'),True)[:2])
    olc('PAKET kalite8',*kurgu(('kar','kanit','borc','kalite8','spek'),True)[:2]);olc('PAKET spek+',*kurgu(('kar','kanit','borc','kalite','spek+'),True)[:2]);olc('PAKET kalite8 spek+',*kurgu(('kar','kanit','borc','kalite8','spek+'),True)[:2])
    for n in (20,15,10,7,5): olc(f'PAKET, en iyi {n}',*kurgu(P1,True,ilk=n)[:2])
    for n in (20,10,5): olc(f'paketsiz, en iyi {n}',*kurgu((),True,ilk=n)[:2])

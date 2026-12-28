from yeni import *
from t2 import yil
d=(5,2,3,0,1,4);base=kos({},d);OK=(O20>-25)&(O5<=15);KN=dict(kar=1000)
def sat(ad,kur,al=None,vr=None,n=200,**k):
    r=kos(kur,d,al=al,vr=vr,n=n,**k); o=[np.median(r[x]) for x in d]; w=(r[5]>base[5][:n]).mean()
    R=kos(kur,(5,),n=60,tam=True,al=al,vr=vr,**k)[5]; dd=np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]); ni=np.mean([(i['ic']>=0).sum() for _,_,i,_ in R]);y=yil(R)
    print(f"{ad:44s} x{o[0]:5.2f} (%10 {np.percentile(r[5],10):4.1f}; {100*w:3.0f}%) | {o[1]:5.2f} {o[2]:.2f} | {o[3]:.2f} {o[4]:.2f} | {o[5]:6.1f} | dus {100*dd:.0f} isl {ni:.0f} | "+' '.join(f'{100*v:+4.0f}' for v in y),flush=True);return R
def shift(m,k):
    o=np.zeros_like(m);o[k:]=m[:-k];return o
if __name__=='__main__':
    al,vr=mat(OK&(S_Y>=.9),S_Y,.7)
    R=sat('ADAY: yeni>=.9 cik<.7',KN,al,vr)
    sat(' BUGUN, tavan/taban kilidi gercekci',dict(kilit=1));KL=dict(kar=1000,kilit=1)
    sat(' tavanda alinmaz, tabanda satilmaz',KL,al,vr)
    for g in (1,3,5): sat(f' {g} gun gec alis (kilitli)',KL,shift(al,g),vr)
    SP0=SP.copy()
    import ort
    ort.SP=SP0*2;sat(' makas 2 kat (kilitli)',KL,al,vr);ort.SP=SP0
    I=pd.concat([pd.DataFrame(i) for _,_,i,_ in kos(KL,(5,),tam=True,al=al,vr=vr)[5]]);I['l']=np.log1p(I['get']/100)/5;f=I.groupby('j').l.sum().sort_values(ascending=False)/200
    print('en cok katki:',[(kol[j],round(v,2)) for j,v in f.head(10).items()],'toplam',round(f.sum(),2))
    for m in (1,5,10): sat(f' en iyi {m} sirket haric',KL,al,vr,haric=f.index[:m].values)
    print('-- komsu ayarlar (kilitli)')
    for e in (.8,.85,.9,.95):
        for c in (.6,.7,.8): 
            a2,v2=mat(OK&(S_Y>=e),S_Y,c);sat(f' giris {e} cikis {c}',KL,a2,v2)
    for kw,ad in ((dict(stop=.15),'stop 15'),(dict(stop=.35),'stop 35'),(dict(stop=0),'stop yok'),(dict(iz_a=9),'takip yok'),(dict(iz_b=.2),'takip 20/20'),(dict(iz_b=.35),'takip 20/35'),(dict(N=3),'3 hisse'),(dict(N=8),'8 hisse'),(dict(geri=0),'geri giris yok'),(dict(slot_tut=0),'yer tutma yok')): sat(' '+ad,{**KL,**kw},al,vr)
    print('-- formul parcalari (kilitli)')
    t4=['iy1_favok_ttm','roe_ivme','satis_reel','sue_nk'];z=rk('zirve')
    F={'zirve yarim':(TAZE4+z)/2,'zirve ceyrek':(3*TAZE4+z)/4,'yalniz zirve':z,'yalniz iyilesme':TAZE4}
    for c in t4: F['cikar '+c]=(2*komp([x for x in t4 if x!=c])+z)/3
    F['v3+zirve']=(2*rk('v3r')+z)/3;F['bugunku hareket+zirve']=(2*komp(['sue_nk','sue_faal','satis_reel','roe_ivme'])+z)/3
    for ad,s in F.items():
        g=gunluk(s);a2,v2=mat(OK&(g>=.9),g,.7);sat(' '+ad,KL,a2,v2)

from yeni import *
d=(5,2,3,0,1,4);base=kos({},d)
from t2 import yil
def sat(ad,kur,al=None,vr=None,**k):
    r=kos(kur,d,al=al,vr=vr,**k); o=[np.median(r[x]) for x in d]; w=(r[5]>base[5]).mean()
    R=kos(kur,(5,),n=60,tam=True,al=al,vr=vr,**k)[5]; dd=np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]); ni=np.mean([(i['ic']>=0).sum() for _,_,i,_ in R]);nk=np.mean([(b/e).mean() for e,b,_,_ in R]);y=yil(R)
    print(f"{ad:44s} x{o[0]:5.2f} (%10 {np.percentile(r[5],10):4.1f}; {100*w:3.0f}%) | {o[1]:5.2f} {o[2]:.2f} | {o[3]:.2f} {o[4]:.2f} | {o[5]:6.1f} | dus {100*dd:.0f} isl {ni:.0f} nak {100*nk:.0f} | "+' '.join(f'{100*v:+4.0f}' for v in y),flush=True)
K0=dict(stop=.35);KT=dict(stop=.35,kos_v=.8);NP=dict(stop=.35,kar=1000)
print('kural | 21-26 | 21-24 25-26 | 15-17 18-20 | toplam | yillar 2021..26')
sat('BUGUN',{});sat('BUGUN +stop35+tut',KT)
kot=np.zeros(C.shape,bool)
print('-- teknik AL ayni, bilanco puani yeni')
for ad,s in (('yeni puan',S_Y),('taze puan',S_T)):
    for e in (.8,.9):
        al,vr=mat(TEK&(s>=e),s,.6);sat(f'{ad}>={e} + teknik AL, bugunku satis',{},al,vr);sat(f'{ad}>={e} + teknik AL, stop35 kar al yok',NP,al,vr);sat(f'{ad}>={e} + teknik AL, stop35+tut',KT,al,vr)
print('-- teknik AL yok: puan yeter; satis: puan bozulunca / takip stopu; P kullanilmaz')
OK=(O20>-25)&(O5<=15)
for ad,s in (('yeni puan',S_Y),('taze puan',S_T),('v3',S_V)):
    for e in (.9,.95):
        for c in (.5,.7):
            al,vr=mat(OK&(s>=e),s,c)
            sat(f'{ad}>={e}, cik<{c}, takip 20/25 stop20',dict(kar=1000),al,vr)
        al,vr=mat(OK&(s>=e),s,.5);sat(f'{ad}>={e}, cik<0.5, takip yok stop35',dict(kar=1000,stop=.35,iz_a=9),al,vr)

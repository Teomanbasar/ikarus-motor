# bilgi: puan listesinden rastgele N hisse, teknik AL ve kar al yok; satis yalniz puan < 0.6 (stoplu / stopsuz)
import numpy as np,ort
from ort import kos,LK,idx
from c1 import RL,KL,CD,SK,VR,AL,OKD,xu
V=np.asarray(VR);a=(V>=.8)&LK&np.isfinite(CD);al=np.ascontiguousarray((a&OKD).astype(np.int8));al0=np.ascontiguousarray(a.astype(np.int8))
bi={d:ort.bist(d) for d in range(7)}
def yaz(ad,k,A):
    r=kos(k,(0,1,2,3,5,6),al=A);R=kos(k,(5,),tam=True,al=A)[5];dd=100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,*_ in R]);isl=np.mean([len(i) for _,_,i,_ in R])/5.83
    print(f"{ad:34s} 21-26 x{np.median(r[5]):.1f} (kotu %10 x{np.percentile(r[5],10):.1f}, iyi %10 x{np.percentile(r[5],90):.1f}) BIST100 alti %{100*(r[5]<bi[5]).mean():.0f} | 15-20 x{np.median(r[6]):.1f} |",' '.join(f'{np.median(r[x]):.2f}' for x in range(4)),f'| dusus %{dd:.0f} | yilda islem {isl:.0f}',flush=True)
yaz('BUGUNKU 5 hisse',RL,None)
sz={**KL,'stop':0,'iz_a':-1,'geri':0}
for N in (3,5,10,15,20,30):
    yaz(f'yalniz puan, stopsuz, {N}',{**sz,'N':N},al0)
for N in (5,10,20): yaz(f'yalniz puan + bugunku stoplar, {N}',{**KL,'N':N},al)

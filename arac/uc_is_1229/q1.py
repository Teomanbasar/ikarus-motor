import numpy as np,ctypes as ct,ort
from ort import kos,C,LK,PC,idx,DON
from c1 import RL,KL,CD,VR,AL,xu
V=np.asarray(VR);A0=np.asarray(AL).astype(np.int8);r=C[1:]/C[:-1]-1;g=idx[1:]
for a,b in (('2015','2020-03-12'),('2020-03-13','2026-12-31')):
    x=np.abs(r[(g>=a)&(g<=b)]);x=x[np.isfinite(x)];print(a,b,'%10,5 ustu hareket payi %.3f%%, %20,5 ustu %.4f%%'%(100*(x>.105).mean(),100*(x>.205).mean()) if 0 else (a,b,round(100*(x>.105).mean(),3),round(100*(x>.205).mean(),4)))
ort.L=ct.CDLL('/home/claude/kesif/sim3.so');K=int(np.searchsorted(idx,np.datetime64('2020-03-13')))
a=(V>=.8)&LK&np.isfinite(CD);B1=np.ascontiguousarray(a.astype(np.int8));A35=np.ascontiguousarray((A0.astype(bool)&(PC<=35)).astype(np.int8));sz={**KL,'stop':0,'iz_a':-1,'geri':0}
def ko(k,al,duz,ds=(0,1,2,3,5,6)):
    o={}
    for d in ds:
        m0=int(np.where((idx>=DON[d][1])&(idx<=DON[d][2]))[0][0]);ort.L.lim(max(0,K-m0) if duz else 0);o[d]=kos(k,(d,),al=al)[d]
    return o
Z={}
for ad,k,al in (('A bugunku',RL,None),('A yalniz P<=35 (rejimsiz, yaklasik)',RL,A35),('B yalniz puan 5',sz,B1),('B yalniz puan 10',{**sz,'N':10},B1),('B yalniz puan 15',{**sz,'N':15},B1)):
    for dz in (0,1):
        o=ko(k,al,dz);Z[ad,dz]=o;print(f"{ad:38s} {'sinir duzeltilmis' if dz else 'eski sinir       '}",' '.join(f'{DON[d][0]} x{np.median(o[d]):.2f}' for d in o),flush=True)
for a in ('A bugunku','A yalniz P<=35 (rejimsiz, yaklasik)'):
    for b in ('B yalniz puan 5','B yalniz puan 10','B yalniz puan 15'):print(b,'>',a,'kura:',{DON[d][0]:int((Z[b,1][d]>Z[a,1][d]).sum()) for d in (5,6)})

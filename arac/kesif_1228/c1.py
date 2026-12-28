from b2 import *
import ort
zr=np.full(C.shape,np.nan);X0=G.copy();X0['zx']=cfD[X0.i,X0.j]/HD[X0.i,X0.j]
def gun(s,W=X0): return gunluk(s,W)
har=komp(OL,W=X0);zk=rk('zx',X0);v3=rk('v3r',X0)
SK={'v3':gun(v3),'iyilesme':gun(har)};ZR=gun(zk);TK_=TEK;NO=np.ones(C.shape,bool)
if __name__=='__main__':
    print('S4 AYRISTIRMA: secim ust %20 | fiyat sarti | satis || 21-26 | 15-17 18-20 | 21-24 25-26 | dusus | aday/gun')
    for sn,s in SK.items():
        for pn,p in (('fiyat sarti yok',NO),('eski teknik AL',TK_),('zirveye yakin (ust %30)',ZR>=.7),('zirveden uzak (alt %30)',ZR<=.3)):
            for en,(k,c) in (('eski satis (kar al 90)',(RL,.6)),('yeni satis (kar al yok)',(KL,.7))):
                a=(OKD&(s>=.8)&p&LK&np.isfinite(CD)).astype(np.int8);v=np.where(np.isfinite(s),np.where(s<c,-1.0,s),-1.0)
                r={x:np.median(kos(k,(x,),al=a,vr=v)[x]) for x in (5,0,1,2,3)};R=kos(k,(5,),n=100,tam=True,al=a,vr=v)[5];dd=100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]);m=idx>='2021'
                print(f'{sn:9s} | {pn:24s} | {en:24s} || x{r[5]:5.1f} | {r[0]:.2f} {r[1]:.2f} | {r[2]:5.1f} {r[3]:.2f} | {dd:.0f} | {a[m].sum(1).mean():.0f}',flush=True)
    print('12 Aralik zirve denemesinin benzeri: v3>=.8 ve fiyat zirvenin %95 ustu');z95=cfD/HD>=.95
    for sn in SK:
        s=SK[sn];a=(OKD&(s>=.8)&z95&LK&np.isfinite(CD)).astype(np.int8);v=np.where(np.isfinite(s),np.where(s<.7,-1.0,s),-1.0);r={x:np.median(kos(KL,(x,),al=a,vr=v)[x]) for x in (5,0,1,2,3)};print(sn,{DON[x][0]:round(float(q),2) for x,q in r.items()})

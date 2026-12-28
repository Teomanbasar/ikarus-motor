import sys;sys.path.insert(0,'/home/claude/ikarus-motor')
from c1 import *
from ikarus import zirve_eski as Z
VOL=np.load(Y+'p4.npz')['VOL'].astype(float);K=pd.DataFrame(CD,index=idx);V=pd.DataFrame(VOL,index=idx)
C_,ev,M=Z.olcumler(K,V,idx)
for ad,m in M.items():
    print(ad,end=' | ')
    for a,b in (('2015-06-01','2020-12-31'),('2021-01-01','2026-10-30')):
        r,bb,n,y=Z.aylik(C_,ev,m,idx,a,b);d=r-bb;print(f'{a[:4]}-{b[:4]} {100*np.nanmean(d):+.2f} (t {Z.t_(d):+.1f}) n{n.mean():.0f}',end=' | ')
    print()

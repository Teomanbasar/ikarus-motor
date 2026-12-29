
import numpy as np,pandas as pd,ort
from ort import C,LK,idx,SP
from c1 import CD,SK
Vs=SK['v3'];Pp=pd.DataFrame(CD).ffill(limit=10).values
def st(b0,b1):
    g=pd.Series(np.arange(len(idx)),idx);g=g[(idx>=b0)&(idx<=b1)];return list(g.groupby([g.index.year,g.index.month]).first().values)+[g.values[-1]]
def sepet(M,st):
    v=1.;o=np.zeros(Pp.shape[1])
    for a,c in zip(st[:-1],st[1:]):
        u=LK[a-1]&np.isfinite(Pp[a])&np.isfinite(Pp[c])&M[a-1];w=u/max(1,u.sum());g=np.where(u,Pp[c]/Pp[a],1);z=(np.abs(w-o)*(.002+.5*np.nan_to_num(SP[a],nan=.01))).sum();v*=(w*g).sum()*(1-z);o=w*g/(w*g).sum()
    return v
for a,b in (('2021-12-28','2026-12-28'),('2021-01-01','2026-06-30'),('2021-01-01','2026-12-28')): print(a,b,'ust%20 x{:.1f} evren x{:.1f}'.format(sepet(Vs>=.8,st(a,b)),sepet(np.ones(C.shape,bool),st(a,b))))

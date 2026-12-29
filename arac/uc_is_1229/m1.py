import numpy as np,pandas as pd,ort
from ort import kos,idx
from c1 import RL,xu
R=kos(RL,(('x','2015-01-01','2026-12-28'),),tam=True)[('x','2015-01-01','2026-12-28')] if False else None
import ort
K=ort.kos(RL,(('t','2021-01-01','2026-10-30'),),tam=True)[('t','2021-01-01','2026-10-30')]
s=pd.Series(xu,idx);y=s.groupby(s.index.year).last().pct_change()*100;print('BIST100 yil',y.round(0).to_dict())
r=pd.DataFrame([pd.Series(e,idx[m]).groupby(idx[m].year).last().pct_change()*100 for e,_,_,m in K]);print('sistem yil ortanca',r.median().round(0).to_dict())
for a,b in (('2021-12-28','2026-12-28'),('2021-09-18','2026-09-18'),('2020-12-31','2026-10-30')): print(a,b,'BIST x%.2f'%(s[:b].iloc[-1]/s[:a].iloc[-1]))
K2=ort.kos(RL,(('u','2021-09-17','2026-09-18'),),n=200)[('u','2021-09-17','2026-09-18')];print('sistem 5 yil Eyl21-Eyl26 ortanca x%.1f %%10-90'%np.median(K2),np.percentile(K2,[10,90]).round(1))
from ikarus import data as D
t=D.tufe(update=False).astype(float);print('TUFE',{x:round(float(t[t.index>=x].iloc[0]),1) for x in ('2020-12-01','2021-09-01','2026-09-01')},t.index[-1])
n=5.83
for nm,v in (('BIST',7.2),('sistem',9.7),('hedef12',12),('evren',7.0),('sepet',11.4)): print(nm,'yillik %%%.1f, BIST ustu yillik %.1f'%(100*(v**(1/n)-1),100*((v/7.2)**(1/n)-1)))

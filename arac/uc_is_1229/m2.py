import numpy as np,pandas as pd,ort
from ort import idx
from c1 import RL,xu
s=pd.Series(xu,idx);b=lambda a,c:s[:c].iloc[-1]/s[:a].iloc[-1]
print('BIST sonu2020-29Ara2026 x%.2f, 28Ara21-28Ara26 x%.2f, 31Ara20-30Haz26 x%.2f'%(b('2020-12-31','2026-12-29'),b('2021-12-28','2026-12-28'),b('2020-12-31','2026-06-30')))
def S(a,c):
    r=ort.kos(RL,(('q',a,c),),n=200)[('q',a,c)];return 'ortanca x%.1f %%10-90 %s'%(np.median(r),np.percentile(r,[10,90]).round(1))
print('sistem 2021-01..2026-12-28',S('2021-01-01','2026-12-28'));print('sistem 28Ara21-28Ara26',S('2021-12-28','2026-12-28'));print('sistem ..30Haz26',S('2021-01-01','2026-06-30'))
mac=1.2717*3.868*1.3074*1.4758;k=1.2285*2.5916*1.4373*1.366;print('MAC 21-24 x%.2f kistas x%.2f'%(mac,k),'sonu2024 fiyat',.603422/1.055,'bugune x%.2f'%(mac*.566611/(.603422/1.055)))
o=1.32188*3.0555*1.52315*1.50502*1.19041*1.19859;ok=1.28989*2.87246*1.37441*1.37796*1.20684*1.26443;print('OYAK 21-26H1 x%.2f kistas x%.2f'%(o,ok))
n=5.83
for nm,v in (('BIST',7.2),('sistem',9.7),('hedef12',12)): print(nm,'yillik %%%.1f, BIST ustu yillik %.1f'%(100*(v**(1/n)-1),100*((v/7.2)**(1/n)-1)))

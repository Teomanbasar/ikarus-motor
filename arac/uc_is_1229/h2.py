import numpy as np,pandas as pd
from ort import kos,C,idx
from c1 import RL,xu,AL
f=pd.read_csv('/home/claude/ikarus-motor/data/kredi_faiz.csv',index_col=0,parse_dates=True)['TP.APIFON4'].dropna().reindex(idx,method='ffill').values
gun=np.r_[0,np.diff(idx).astype('timedelta64[D]').astype(int)]
R=kos(RL,(5,6),tam=True)
for d in (5,6):
    o=[];s=[]
    for e,n,_,m in R[d]:
        r=e[1:]/e[:-1]-1+(n[:-1]/e[:-1])*(f[m][:-1]/100*gun[m][1:]/365);o.append(np.prod(1+r));s.append(e[-1]/e[0])
    print(d,'faizsiz',round(np.median(s),2),'nakde gecelik faiz (brut)',round(np.median(o),2))
# canli kayit gecmise gore olagan mi: 29 seanslik pencere, ilk gun acik AL'ler + sonraki yeni AL'ler, cikis yok
A=np.asarray(AL).astype(bool);Cf=pd.DataFrame(C).ffill(limit=10).values;W=29;L=[]
for t in range(np.where(idx>='2015')[0][0],len(idx)-W-1,5):
    gor=set();x=[];e=t+W
    for i in range(t,e):
        for j in np.where(A[i])[0]:
            if j in gor: continue
            gor.add(j);p,q=C[i+1,j],Cf[e,j]
            if np.isfinite(p) and np.isfinite(q): x.append((q/p-1)-(xu[e]/xu[i+1]-1))
    if len(x)>=15: L.append((idx[t],100*np.mean(x),len(x)))
L=pd.DataFrame(L,columns=['t','x','n']);print('pencere',len(L),'ortanca fazla',round(L.x.median(),1),'<=-5.2 payi %',round(100*(L.x<=-5.2).mean(),1),'2021+',round(100*(L[L.t>='2021'].x<=-5.2).mean(),1),'n ort',round(L.n.mean()));print(L.x.quantile([.05,.1,.25,.75]).round(1).to_dict())

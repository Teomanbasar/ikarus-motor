import numpy as np,pandas as pd,ort
from ort import idx
from c1 import RL,xu
R=ort.kos(RL,(('q','2015-01-01','2026-12-28'),),n=200,tam=True)['q'] if False else ort.kos(RL,(('q','2015-01-01','2026-12-28'),),n=200,tam=True)[('q','2015-01-01','2026-12-28')]
s=pd.Series(xu,idx);t=pd.DataFrame([pd.Series(e,idx[m]) for e,_,_,m in R]);nk=pd.DataFrame([pd.Series(k/e,idx[m]) for e,k,_,m in R])
y=t.T.groupby(t.columns.year).last();y.loc[2014]=1;Y=y.sort_index();g=(Y/Y.shift(1)-1).iloc[1:]*100;g.iloc[0]=(Y.loc[2015]/t.iloc[:,0].values-1)*100
b=s.groupby(s.index.year).last().pct_change()*100
print(pd.DataFrame({'sistem':g.median(axis=1).round(0),'bist':b.round(0),'nakit':(100*nk.mean().groupby(nk.columns.year).mean()).round(0)}).to_string())
a=np.searchsorted(t.columns,pd.Timestamp('2021-12-28'));print('kesintisiz (portfoy dolu) 28Ara21-28Ara26 ortanca x%.1f'%np.median(t.iloc[:,-1]/t.iloc[:,a]),'| 31Ara20-30Haz26 x%.1f'%np.median(t.loc[:,:'2026-06-30'].iloc[:,-1]/t.loc[:,:'2020-12-31'].iloc[:,-1]))

import json,numpy as np,pandas as pd,ort
from ort import C,LK,idx,kol
from c1 import xu,CD
P1=pd.DataFrame(C,idx,kol);g=pd.Timestamp('2026-11-17');s=idx[-1]
r=(P1.loc[s]/P1.loc[g]-1)*100;u=pd.Series(LK[idx.get_loc(g)],kol);x=r[u].dropna()
print('likit hisse',len(x),'ort',round(x.mean(),1),'ortanca',round(x.median(),1),'%10-90',x.quantile([.1,.9]).round(1).tolist(),'endeksi gecen %',round(100*(x>-5.3).mean()),'< -60:',x[x<-60].round(0).to_dict(),'>60',x[x>60].round(0).to_dict())
print('kirpilmis ort (-%1..99)',round(x.clip(x.quantile(.01),x.quantile(.99)).mean(),1))
dr=P1.loc[g:s].pct_change(fill_method=None);print('|gunluk|>%11 hareket',int((dr[x.index].abs()>.11).sum().sum()))
p4=np.load(ort.Y+'p4.npz')['VOL'];v=pd.Series(p4[idx.get_loc(g)],kol)[x.index].astype(float);q=pd.qcut(v.rank(),5,labels=['en dusuk hacim','2','3','4','en yuksek hacim']);print(x.groupby(q,observed=True).mean().round(1).to_dict())
d=json.load(open('/home/claude/ikarus-motor/data/defter.json'))['kural']['stoplu'];L=list(d['acik'].values())+d['kapali'];f=[]
for z in L:
    e=pd.Timestamp(z.get('cikis',s));a=pd.Timestamp(z['giris']);uu=LK[idx.get_loc(a)];o=np.nanmean(P1.loc[e].values[uu]/P1.loc[a].values[uu]-1)*100;y=(P1[z['t']].loc[:e].ffill().iloc[-1]/P1[z['t']].loc[a]-1)*100;f.append((a,z.get('cikis') is not None,y-o,y-100*(xu[idx.get_loc(e)]/xu[idx.get_loc(a)]-1)))
f=pd.DataFrame(f,columns=['a','kapali','ev','bi']);print('kayit-evren ort %.1f ortanca %.1f gecen %d/%d | kapali ort %.1f gecen %d/%d'%(f.ev.mean(),f.ev.median(),(f.ev>0).sum(),len(f),f[f.kapali].ev.mean(),(f[f.kapali].ev>0).sum(),f.kapali.sum()));i=f[f.a=='2026-11-17'];print('17 Kas',len(i),round(i.ev.mean(),1),'sonraki',round(f[f.a>'2026-11-17'].ev.mean(),1));print('en iyi 3 cikinca',round(f.ev.sort_values()[:-3].mean(),1))

from a3 import *
ort.C=np.ascontiguousarray(CD);a,v,d_=kur(G)
R=kos(KL,(5,),n=1000,tam=True,al=a,vr=v)[5];I=pd.concat([pd.DataFrame(i).assign(k=k) for k,(_,_,i,_) in enumerate(R)]);I['t']=kol[I.j];I['g']=idx[I.ig].date;I['c']=np.where(I.ic>=0,idx[I.ic.clip(lower=0)].astype(str),'acik')
u=I.groupby(['t','g','c'])['get'].agg(['first','size']).reset_index()
print(u.sort_values('first').head(12).to_string());print(u.sort_values('first').tail(20).to_string())
# en buyuk kazananlarda fiyat yolu makul mu: sinir disi gun var mi
for q in u.sort_values('first').tail(12).itertuples():
    j=list(kol).index(q.t);i0=idx.get_loc(pd.Timestamp(q.g));i1=len(idx)-40 if q.c=='acik' else idx.get_loc(pd.Timestamp(q.c));r=pd.Series(CD[i0:i1+1,j]).dropna().pct_change().dropna();print(q.t,q.g,'gun',len(r),'>=9.5% gun',(r>=.095).sum(),'>10.5% gun',(r>.105).sum(),'VOL mn',round(np.load(Y+'p4.npz')['VOL'][i0,j]/1e6,1))

import pickle,numpy as np,pandas as pd,ort
from ort import C,PC,idx,kol,LK,SP
from c1 import OKD,CD,xu;import a3
V=np.asarray(ort.VR);BD=ort.BD
def tablo(f):
    R=pickle.load(open(f,'rb'));return {d:pd.concat([pd.DataFrame(i).assign(k=k) for k,(_,_,i,_) in enumerate(R[d])]).assign(tur=lambda x:x.neden//10,n=lambda x:x.neden%10).reset_index(drop=True) for d in (5,6)}
X=tablo('g1_geri.pkl')
for d in (5,6):
    I=X[d];G=I[I.tur==1];h=dict(sayi=len(G),satis_yok=0,rapor_eski=0,sure=0,puan=0,o5=0,likit=0,muaf_pahali=int((G.n==2).sum()),fiyat=0)
    S={k:g for k,g in I[I.n==2].groupby(['k','j'])}
    for _,x in G.sample(min(3000,len(G)),random_state=1).iterrows():
        s=S.get((x.k,x.j));e=int(x.ig)
        # karar gunu: girisin onceki seansi
        w=e-1;q=None if s is None else s[s.ic<=w].ic
        if q is None or not len(q):h['satis_yok']+=1;continue
        t=int(q.max());h['rapor_eski']+=not BD[w,int(x.j)]>BD[t,int(x.j)];h['sure']+=w-t>250;h['puan']+=not V[w,int(x.j)]>=.8;h['o5']+=not OKD[w,int(x.j)];h['likit']+=not LK[w,int(x.j)];h['fiyat']+=abs(ort.C[e,int(x.j)]/x.gf-1)>1e-9
    print(d,h)
for f in ('g1_geri.pkl','g1_kapi.pkl'):
    X=tablo(f)
    for d in (5,6):
        I=X[d];I=I[I.ic>=0];I['l']=np.log1p(I['get'].clip(-99.9)/100);I['g']=I.ic-I.ig;I['b']=np.log(xu[I.ic]/xu[I.ig])
        print(f,ort.DON[d][0],{int(t):dict(kazanma=round((g.l>0).mean(),2),ortlog=round(g.l.mean(),3),gun_basi_bin=round(1000*g.l.sum()/g.g.sum(),2),bist_ustu_gun_basi=round(1000*(g.l-g.b).sum()/g.g.sum(),2)) for t,g in I.groupby('tur')})
X=tablo('g1_geri.pkl');j=list(kol).index('SISE');g=X[5];I=pd.concat([X[6],X[5]]);s=I[(I.j==j)&(I.tur==1)];print('SISE geri alis',len(s),s.groupby(['ig','ic']).agg(n=('k','size'),get=('get','mean'),ned=('n','first')).reset_index().assign(ig=lambda x:[str(idx[i])[:10] for i in x.ig],ic=lambda x:[str(idx[i])[:10] for i in x.ic]).sort_values('n',ascending=False).head(6).to_string())

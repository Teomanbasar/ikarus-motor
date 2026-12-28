from yeni import *
from t2 import yil
OK=(O20>-25)&(O5<=15);KL=dict(kar=1000,kilit=1)
S_B=gunluk((2*komp(['sue_nk','sue_faal','satis_reel','roe_ivme'])+rk('zirve'))/3);al,vr=mat(OK&(S_B>=.9),S_B,.7)
if __name__=='__main__':
    R=kos(KL,(5,),tam=True,al=al,vr=vr)[5];print('taban',np.median([e[-1]/e[0] for e,_,_,_ in R]))
    gr=np.full(C.shape,np.nan);gr[1:]=Cf[1:]/Cf[:-1]-1
    lim=np.where(idx<'2020-03-13',.205,.105)[:,None]
    imk=np.abs(gr)>lim
    print('butun panelde sinir disi hisse-gun',imk.sum(),'yillara',{y:int(imk[idx.year==y].sum()) for y in range(2015,2027)})
    # elde tutulan gunlerde
    say={};top=0
    for e,nk,I,m in R:
        for i in I:
            b=i['ic'] if i['ic']>=0 else m[-1]
            for g in np.where(imk[i['ig']+1:b+1,i['j']])[0]: say[(i['ig']+1+g,i['j'])]=say.get((i['ig']+1+g,i['j']),0)+1
    print('elde tutulan ayri sinir disi hisse-gun',len(say),'kosu basi',sum(say.values())/200)
    s=pd.DataFrame([(str(idx[a].date()),kol[b],round(100*gr[a,b],1),v,round(100*(xu[a]/xu[a-1]-1),1)) for (a,b),v in say.items()],columns=['gun','t','getiri','kosu','endeks']);s['katki']=np.log1p(s.getiri/100)*s.kosu/200/5
    print(s.sort_values('katki',key=abs,ascending=False).head(30).to_string(index=False));print('arti',(s.getiri>0).sum(),'eksi',(s.getiri<0).sum(),'net log katki',round(s.katki.sum(),3))

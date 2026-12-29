"""Uc is (29 Ara). Sartlar: claude/uc_is_sartlar_1229.md. python3 g1.py geri|kapi|kontrol"""
import sys,ctypes as ct,numpy as np,pandas as pd,ort
from d2 import ortam
o=ortam()   # B satiri eski sim ile
from c1 import OKD,CD,LK,idx,kol,RL,DON,xu
from ort import C,PC
import a3
ort.L=ct.CDLL('/home/claude/kesif/sim2.so');SO=ort.L;M=C.shape[1];med=np.median
A0,V,gun,r=o['A0'],o['V'],o['gun'],o['r'];KT=(gun(r('sue_nk'))<=.2)&(gun(r('sue_faal'))<=.2)
U0=OKD&(a3.o20<=10)&(V>=.8)&LK&np.isfinite(CD)&~KT
BDm=np.ascontiguousarray(np.nan_to_num(ort.BD,nan=-1).astype(np.float32))
i8=lambda x:np.ascontiguousarray(x.astype(np.int8))
ds_=(0,1,2,3,5,6)
def calis(ds,al=None,U=None,AL2=None,mod=0,sahte=0,n=200,haric=None,kur=RL,tam=False):
    al=i8(A0 if al is None else al);U=i8(U0 if U is None else U);A2=None if AL2 is None else i8(AL2)
    if haric is not None: U[:,haric]=0;A2 is not None and A2.__setitem__((slice(None),haric),0)
    out={}
    for d in ds:
        _,a,b=DON[d];m0=np.where((idx>=a)&(idx<=b))[0][0];P=lambda x,s:None if x is None else ct.c_void_p(int(x.ctypes.data+m0*M*s))
        SO.ayar(P(U,1),P(A2,1),P(BDm,4),mod,250,sahte)
        out[d]=ort.kos(kur,(d,),n=n,al=al,vr=np.ascontiguousarray(V),haric=haric,tam=tam)[d]
    SO.ayar(None,None,None,0,250,0);return out
dd=lambda R:100*med([1-(e/np.maximum.accumulate(e)).min() for e,*_ in R])
def yil(R):
    q=[]
    for e,_,_,mm in R: s=pd.Series(e,idx[mm]).groupby(idx[mm].year).last();q.append(np.log(s/s.shift(1).fillna(e[0])))
    return pd.DataFrame(q)
bi=[xu[q[-1]]/xu[q[0]] for q in (np.where((idx>=a)&(idx<=b))[0] for _,a,b in DON)]
def kotu(kw):
    s=ort.SP;ort.SP=np.ascontiguousarray(s*2);p4=np.load(ort.Y+'p4.npz')['VOL'].astype(float)
    from ikarus import data as D
    tf=D.tufe(update=False);cp=pd.Series(tf.astype(float).values,index=pd.to_datetime(tf.index)+pd.DateOffset(months=2)).reindex(idx,method='ffill').bfill().values;LS=p4>=(15e6*cp/cp[-1])[:,None]
    g=lambda x:np.vstack([np.zeros((1,M),bool),(x&LS)[:-1]])
    k={**kw,'U':g(U0),'al':g(kw.get('al',A0))}
    if kw.get('AL2') is not None:k['AL2']=g(kw['AL2'])
    try:return med(calis((5,),kur={**RL,'bat_p':.02,'bat_k':.70},**k)[5])
    finally:ort.SP=s
B=calis(ds_);BR=calis((5,6),tam=True);Bk=kotu({});BY=yil(BR[5]);print('B',{DON[d][0]:round(med(B[d]),2) for d in ds_},'kotumser',round(Bk,2))
def rapor(ad,kw,sahte):
    d=calis(ds_,**kw);R=calis((5,6),tam=True,**kw);I=pd.concat([pd.DataFrame(i) for _,_,i,_ in R[5]]);h=list(I.assign(l=np.log1p(I.get('get')/100 if False else np.clip(I['get']/100,-.999,None))).groupby('j').l.sum().sort_values(ascending=False).index[:5])
    q=[med(d[x])/med(B[x]) for x in range(4)];h1=med(calis((5,),haric=h,**kw)[5])/med(calis((5,),haric=h)[5]);F=(yil(R[5])-BY).median();eb=F.idxmax();ey=np.exp(F.drop(eb).sum());x5,x6=dd(R[5])-dd(BR[5]),dd(R[6])-dd(BR[6]);kz=int((d[5]>B[5]).sum());r5=med(d[5])/med(B[5]);kt=kotu(kw)
    S=[med(s)/med(B[5][:50]) for s in sahte];s95=np.percentile(S,95);y50=med(d[5][:50])/med(B[5][:50])
    st=[r5>=1.1,min(q)>=1,kz>=150,h1>1,ey>1,max(x5,x6)<=2,kt>max(Bk,bi[5]),y50>s95]
    print(f"{ad}: 21-26 x{med(d[5]):.2f} ({r5:.3f}) 15-20 x{med(d[6]):.2f} | donem {' '.join(f'{x:.3f}' for x in q)} | kura {kz} | ilk5siz {h1:.3f} ({','.join(kol[h])}) | {eb} haric {ey:.3f} | dusus {x5:+.1f}/{x6:+.1f} | kotumser {kt:.2f} | sahte ort {np.mean(S):.3f} %95 {s95:.3f}, kural(50) {y50:.3f} | {''.join('+' if s else '-' for s in st)} {sum(st)}/8")
    for dn in (5,6):
        I=pd.concat([pd.DataFrame(i) for _,_,i,_ in R[dn]]);I['tur']=I.neden//10;I['n']=I.neden%10
        for t,g in I.groupby('tur'):print('   ',DON[dn][0],'tur',t,'(0 normal,1 geri alis,2 kapi2) islem/kura',round(len(g)/200,1),'ort %',round(g.get('get').mean() if False else g['get'].mean(),1),'ortanca',round(g['get'].median(),1),'gun',round((g.ic-g.ig)[g.ic>=0].mean()),'neden',(g.n.value_counts(normalize=True)*100).round().to_dict())
    return R
son=lambda X,n:pd.DataFrame(X).rolling(n,min_periods=1).max().values>0
CP=pd.DataFrame(np.where(np.isfinite(CD),CD,np.nan))
from ikarus import data as D_
def kapi2():
    # ana trend: PC'nin olctugu fiyat/M3 serisi, 200 seans ort; geri cekilme: fiyatin 50 seans ort
    m=D_.m3().copy();m.index=pd.to_datetime(m.index);mm=m.reindex(idx,method='ffill').values
    f=CP.ffill(limit=5);z=f.div(mm,axis=0);tr=(z>z.rolling(200,min_periods=200).mean()).values;s=f.rolling(50,min_periods=50).mean();alt=(f<s).values;ust=(f>s).values;dun=(f.shift(1)<=s.shift(1)).values
    return U0&tr&ust&dun&son(np.vstack([np.zeros((1,M)),alt[:-1].astype(float)]),10)
if __name__=='__main__':
    g=sys.argv[1]
    if g=='geri':
        sah=[calis((5,),mod=2,sahte=s,n=50)[5] for s in range(40)];R=rapor('IS1 geri alis',dict(mod=1),sah)
        import pickle;pickle.dump(R,open('g1_geri.pkl','wb'))
    if g=='faiz':
        from g3 import sentetik;Q=o['Q'];sb=sentetik().set_index(['t','bdonem']).sbay.reindex(pd.MultiIndex.from_arrays([Q.t,Q.bdonem])).values;print('bayrak bilinmeyen %',round(100*np.isnan(sb).mean(),1));BF=gun(pd.Series(sb,Q.index))==1;m=idx>='2021';print('bayrak: AL gunlerinin yuzde kaci',round(100*(A0&BF)[m].sum()/A0[m].sum()),'15-20',round(100*(A0&BF)[~m].sum()/A0[~m].sum()));sah=[]
        for k in range(40):   # bilgi: ayni payda rastgele hisse elemek
            rg=np.random.default_rng([99,k]);p=(A0&BF).sum()/A0.sum();q=np.ceil(np.arange(len(idx))/60).astype(int);X=rg.random((q.max()+1,M))<p;sah.append(calis((5,),al=A0&~X[q],n=50)[5])
        rapor('IS2 faiz bayragi',dict(al=A0&~BF),sah)
    if g=='kapi':
        E=kapi2();n=E.sum(1);print('gunluk aday: AL',round(A0[idx>='2021'].sum(1).mean(),1),'kapi2',round(n[idx>='2021'].mean(),1),'ikisi birden',int((E&A0).sum()),'/',int(E.sum()),'P90 ustu pay',round((PC[E]>=90).mean(),2))
        def sh(k):
            rg=np.random.default_rng([77,k]);X=np.zeros_like(E)
            for i in np.where(n>0)[0]:
                u=np.where(U0[i])[0];X[i,rg.choice(u,min(n[i],len(u)),replace=False)]=1
            return X
        sah=[calis((5,),AL2=sh(s),n=50)[5] for s in range(40)];R=rapor('IS3 ikinci kapi',dict(AL2=E),sah)
        import pickle;pickle.dump(R,open('g1_kapi.pkl','wb'))

import numpy as np,pandas as pd
from n1 import *
r1=(Pd/Pd.shift(1)-1).values
TAV=r1>=.095;TAB=r1<=-.095
def tar2(b0,b1,off):
    q=pd.Series(np.arange(n),idx);q=q[(idx>=b0)&(idx<=b1)];g=q.groupby([q.index.year,q.index.month]);return sorted(set([x.values[min(off,len(x)-1)] for _,x in g]+[q.values[0] if off else q.values[0],q.values[-1]]))
def kos2(f,b0,b1,k=None,off=0,gec=0,kilit=True,haric=None,spk=1.,ay=1,kay=False):
    """gunluk deger; tavandaysa alinmaz (para nakitte), tabandaysa satilamaz (elde kalir)"""
    st=tar2(b0,b1,off)[::1];v=1.;o=np.zeros(M);L=[1.];blok=[];T=[st[0]];top=np.zeros(M)
    if ay>1: st=st[:-1][::ay]+[st[-1]]
    for a,c in zip(st[:-1],st[1:]):
        u=LK[a-1]&np.isfinite(Pp[a])&np.isfinite(Pp[c])
        if haric is not None: u=u.copy();u[haric]=False
        w=f(a-1-gec,u,k);W=w/max(1,w.sum())
        if kilit:
            al=(W>o)&TAV[a];blok.append(((W>0)&TAV[a]).sum()/max(1,(W>0).sum()));W=np.where(al,o,W);sat=(W<o)&TAB[a];W=np.where(sat,o,W)
            if W.sum()>1: x=~sat;W[x]*=max(0,(1-W[~x].sum()))/max(W[x].sum(),1e-12)
        G=np.where(W>0,Pp[c]/Pp[a],1);z=(np.abs(W-o)*(.002+.5*spk*np.nan_to_num(SP[a],nan=.01))).sum();x=(W*G).sum()+(1-W.sum());top+=np.log1p(np.clip(W*(G-1),-.99,None));v*=x*(1-z);o=W*G/x;L.append(v);T.append(c)
    L=np.array(L);return v,100*(1-(L/np.maximum.accumulate(L)).min()),100*np.mean(blok) if blok else 0,top,pd.Series(L,idx[T])
if __name__=='__main__':
    X={'7 Borsafolio':s7,'6 Minervini':s6,'[puan ust %20]':S['[puan ust %20]'],'[butun likitler]':S['[butun likitler]']}
    for ad,f in X.items():
        for et,kw in (('kilitsiz (ilk hesap)',dict(kilit=False)),('tavan/taban kilidi',{}),('kilit + 1 gun gec',dict(gec=1)),('kilit + 2 kat makas',dict(spk=2.))):
            r=[kos2(f,a,b,**kw) for _,a,b in D];print(f'{ad:18s} {et:22s}',' '.join(f'{d[0]} x{x[0]:.2f}' for d,x in zip(D,r)),f'| tavanda olan %{r[5][2]:.0f}',flush=True)
        o=[[kos2(f,a,b,off=q)[0] for q in range(0,20,2)] for _,a,b in D];print(f'{ad:18s} ayin 10 farkli gunu: ortanca',' '.join(f'{d[0]} x{np.median(x):.2f}' for d,x in zip(D,o)),'| 21-26 en az/cok',round(min(o[4]),1),round(max(o[4]),1),flush=True)
        r=kos2(f,*D[4][1:]);h=np.argsort(-r[3])[:5];e=kos2(f,*D[4][1:],haric=h)[0];y=r[4].groupby(r[4].index.year).last().pct_change()*100;print('   21-26 en cok katki',list(kol[h]),'haric x%.1f'%e,'yillar',y.round(0).to_dict())

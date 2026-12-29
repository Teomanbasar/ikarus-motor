import numpy as np,pandas as pd,ort
from ort import C,LK,idx,kol,SP,Y
from c1 import CD,SK,xu,VR
from d1 import panel
A=panel();Vs=SK['v3'];n,M=C.shape;Pd=pd.DataFrame(CD).ffill(limit=10);Pp=Pd.values;fin=~np.isin(kol,A.t.unique())
def gun(c):
    X=np.full((n,M),np.nan);X[A.i.values,A.j.values]=c.values.astype(float);return pd.DataFrame(X).ffill(limit=8).values
mc=A.pddd*A.oz;mc=mc.where(A.oz>0);fd=mc+A.nb
MC=gun(mc);EY=gun((A.kk/fd).where(fd>0));RO=gun(A.roic);PS=gun((mc/A.ttmsat).where(A.ttmsat>0));SY=gun(A.ttmsat/mc);NY=gun(A.ttmnk/mc);CY=gun(A.cf/mc);BY=gun(1/A.pddd.where(A.pddd>0));FY=gun((A.favok/fd).where(fd>0));F=gun(A.F)
R=lambda k:(Pd/Pd.shift(k)-1).values
r252,r126=R(252),R(126);r12_1=(Pd.shift(21)/Pd.shift(252)-1).values;ma={k:Pd.rolling(k,min_periods=k).mean().values for k in (50,150,200)};m200=pd.DataFrame(ma[200]);hi=Pd.rolling(252,min_periods=200).max().values;lo=Pd.rolling(252,min_periods=200).min().values
g=Pd.pct_change(fill_method=None);SO=(g.rolling(21,min_periods=18).mean()/np.sqrt((g.clip(upper=0)**2).rolling(21,min_periods=18).mean()).replace(0,np.nan)).values
sr=lambda x,u:pd.Series(np.where(u,x,np.nan)).rank(pct=True).values
def en(x,u,k): 
    z=np.where(u&np.isfinite(x),x,-np.inf);o=np.argsort(-z,kind='stable')[:k];w=np.zeros(M,bool);w[o[np.isfinite(z[o])]]=True;return w
def s1(i,u,k):
    u=u&np.isfinite(EY[i])&np.isfinite(RO[i]);return en(sr(EY[i],u)+sr(RO[i],u),u,k or 20)
def s2(i,u,k): v=u&np.isfinite(MC[i]);return en(r252[i],v&(sr(MC[i],v)<=1/3)&(PS[i]<1),k or 25)
def s3(i,u,k):
    X=np.vstack([sr(z[i],u) for z in (BY,NY,SY,FY,CY)]);c=np.isfinite(X).sum(0);v=u&(c>=3);q=np.where(v,np.nanmean(np.where(np.isfinite(X),X,np.nan),axis=0),np.nan);return en(r126[i],v&(sr(q,v)>.9),k or 25)
def s4(i,u,k):
    v=u&np.isfinite(BY[i]);w=v&(sr(BY[i],v)>.8)&(F[i]>=8);return en(F[i]+BY[i]*1e-6,w,k) if k else w
def s5(i,u,k): return en(r12_1[i],u,k or 20)
RSr=(.4*R(63)+.2*r126+.2*R(189)+.2*r252)
def s6(i,u,k):
    p=Pp[i];w=u&(p>ma[50][i])&(ma[50][i]>ma[150][i])&(ma[150][i]>ma[200][i])&(ma[200][i]>ma[200][i-21])&(p>=1.3*lo[i])&(p>=.75*hi[i])&(sr(RSr[i],u)>=.7);return en(RSr[i],w,k or 20)
def s7(i,u,k): return en(SO[i],u,k or 20)
S={'1 Sihirli Formul':s1,'2 Tiny Titans':s2,'3 Trending Value':s3,'4 Piotroski':s4,'5 Momentum 12-1':s5,'6 Minervini':s6,'7 Borsafolio momentum':s7,'[puan ust %20]':lambda i,u,k:en(Vs[i],u&(Vs[i]>=.8),k or 999),'[butun likitler]':lambda i,u,k:u}
D=(('15-17','2015-01-01','2017-12-31'),('18-20','2018-01-01','2020-12-31'),('21-24','2021-01-01','2024-12-31'),('25-26','2025-01-01','2026-10-30'),('21-26','2021-01-01','2026-10-30'),('15-26','2015-01-01','2026-10-30'))
def tar(b0,b1):
    q=pd.Series(np.arange(n),idx);q=q[(idx>=b0)&(idx<=b1)];return list(q.groupby([q.index.year,q.index.month]).first().values)+[q.values[-1]]
def kos_(f,b0,b1,k=None,yil=False,rg=None,kc=20):
    st=tar(b0,b1);v=1.;L=[1.];o=np.zeros(M);nn=[];h=None
    for a,c in zip(st[:-1],st[1:]):
        u=LK[a-1]&np.isfinite(Pp[a])&np.isfinite(Pp[c])
        if rg is not None: w=np.zeros(M,bool);w[rg.choice(np.where(u)[0],kc,replace=False)]=True
        elif yil and h is not None and idx[a].month!=5: 
            m=h>0;m&=np.isfinite(Pp[c]);w=None
        else: w=f(a-1,u,k)
        if w is None: W=np.where(m,h,0);W=W/W.sum() if W.sum()>0 else W
        else: W=w/max(1,w.sum())
        G=np.where(W>0,Pp[c]/Pp[a],1);z=(np.abs(W-o)*(.002+.5*np.nan_to_num(SP[a],nan=.01))).sum();x=(W*G).sum()+(1-W.sum());v*=x*(1-z);o=W*G/x;h=o;L.append(v);nn.append((W>0).sum())
    L=np.array(L);return v,100*(1-(L/np.maximum.accumulate(L)).min()),np.mean(nn)
if __name__=='__main__':
    P={}
    for kc in (20,25,5):
        rg=np.random.default_rng(11);P[kc]={d:np.array([kos_(None,a,b,rg=rg,kc=kc)[0] for _ in range(500)]) for d,a,b in D if d in ('15-26','21-26')}
        print('rastgele',kc,{d:np.percentile(x,[50,95,99.3]).round(1).tolist() for d,x in P[kc].items()})
    T={}
    for k in (None,5):
        print('--- ',k or 'yayimlanan sayi')
        for ad,f in S.items():
            if k==5 and ad.startswith('[b'): continue
            r=[kos_(f,a,b,k,yil=ad[0]=='1') for _,a,b in D];kc=5 if k else (25 if ad[0] in '23' else 20);p=(P[kc]['15-26']<r[5][0]).mean()*100;p2=(P[kc]['21-26']<r[4][0]).mean()*100;T[(k,ad)]=r
            print(f"{ad:24s} "+' '.join(f'{d[0]} x{x[0]:.2f}' for d,x in zip(D,r))+f' | dusus(ay) %{r[5][1]:.0f} | hisse {r[5][2]:.0f} | rastgeleyi gecme 15-26 %{p:.1f} 21-26 %{p2:.1f}',flush=True)
    print('BIST100',' '.join(f'{d} x{xu[np.where(idx<=b)[0][-1]]/xu[np.where(idx>=a)[0][0]]:.2f}' for d,a,b in D))
    e=T[(None,'[butun likitler]')];b=T[(None,'[puan ust %20]')]
    for ad in list(S)[:7]:
        r=T[(None,ad)];kc=25 if ad[0] in '23' else 20;c=[sum(r[i][0]>e[i][0] for i in range(4))>=3,(P[kc]['15-26']<r[5][0]).mean()>.993,r[4][0]>b[4][0]];print(ad,''.join('+' if x else '-' for x in c),'GECTI' if all(c) else 'KALDI')

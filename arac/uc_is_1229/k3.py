import json,numpy as np,pandas as pd,ort
from ort import kos,C,LK,idx,kol,PC,DON,SP
from c1 import RL,xu,AL,VR,CD,SK
n=len(idx);A=np.asarray(AL).astype(bool);V=np.asarray(VR);Vs=SK['v3'];Pp=pd.DataFrame(CD).ffill(limit=10).values;son=np.where(idx<=pd.Timestamp('2026-10-30'))[0][-1]
def ay_bas(b0='2015-01-01',b1='2026-10-30'):
    g=pd.Series(np.arange(n),idx);g=g[(idx>=b0)&(idx<=b1)];return list(g.groupby([g.index.year,g.index.month]).first().values)+[g.values[-1]]
def sepet(M,st):
    v=1.;L=[1.];onc=np.zeros(Pp.shape[1])
    for a,c in zip(st[:-1],st[1:]):
        u=LK[a-1]&np.isfinite(Pp[a])&np.isfinite(Pp[c])&M[a-1];w=u/max(1,u.sum());g=np.where(u,Pp[c]/Pp[a],1);z=(np.abs(w-onc)*(.002+.5*np.nan_to_num(SP[a],nan=.01))).sum();v*=(w*g).sum()*(1-z);onc=w*g/(w*g).sum();L.append(v)
    return np.array(L)
st=ay_bas();T=np.ones(C.shape,bool);E=sepet(T,st);U=sepet(Vs>=.8,st);D=sepet(Vs<=.2,st);X=xu[st]
f=pd.read_csv('/home/claude/ikarus-motor/data/kredi_faiz.csv',index_col=0,parse_dates=True)['TP.APIFON4'].dropna().reindex(idx,method='ffill').values
gn=np.r_[0,np.diff(idx).astype('timedelta64[D]').astype(int)];MV=np.cumprod(1+f/100*gn/365)[st]
print('kontrol 2015-26: evren x%.0f ust x%.0f alt x%.0f bist x%.1f gecelik faiz x%.1f'%(E[-1],U[-1],D[-1],X[-1]/X[0],MV[-1]/MV[0]))
def egri(al,vr,nk,seed0=0):
    R=ort.kos(RL,(4,),n=nk,al=np.ascontiguousarray(al.astype(np.int8)),vr=np.ascontiguousarray(vr),tam=True)[4];m0=R[0][3][0];return np.array([e[np.array(st)-m0] for e,*_ in R])
P=egri(A,V,200)
rng=np.random.default_rng(5);S=[]
for _ in range(20):
    p=rng.permutation(C.shape[1]);S.append((egri(A[:,p]&LK&np.isfinite(CD),V[:,p],25),p))
ISE=[]
for e,p in S:
    Vp=Vs[:,p];ISE.append((e,sepet(Vp>=.8,st),sepet(Vp<=.2,st)))
print('ise yaramaz sistem (karistirilmis) 2015-26 ortanca x%.1f, gercek x%.1f'%(np.median([np.median(e[:,-1]/e[:,0]) for e,_,_ in ISE]),np.median(P[:,-1]/P[:,0])))
def w(x,k): return x[...,k:]/x[...,:-k]
for k in (12,18,24):
    a=w(P,k)<w(E,k);b=w(U,k)<=w(D,k);r=(a&b).mean();ap=np.mean([(w(e,k)<w(E,k)).mean() for e,_,_ in ISE]);bp=np.mean([(w(u,k)<=w(d,k)).mean() for _,u,d in ISE]);rp=np.mean([((w(e,k)<w(E,k))&(w(u,k)<=w(d,k))).mean() for e,u,d in ISE])
    print(f'KIRMIZI {k} ay: gercek sistem: portfoy evrenin gerisinde %{100*a.mean():.0f}, puan farki<=0 %{100*b.mean():.0f}, ikisi %{100*r:.0f} || ise yaramaz: %{100*ap:.0f} %{100*bp:.0f} ikisi %{100*rp:.0f} || gercek: BIST100 gerisi %{100*(w(P,k)<w(X,k)).mean():.0f}, gecelik faiz gerisi %{100*(w(P,k)<w(MV,k)).mean():.0f}')
# defter: sinir yok, her AL ayri kayit, canli satis kurallari
def defter(al,vr):
    o=[];Cc=np.asarray(CD)
    for j in range(C.shape[1]):
        i=0;s=np.where(al[:,j])[0]
        if not len(s): continue
        q=0
        while q<len(s):
            t=s[q]+1
            if t>=n or not np.isfinite(Cc[t,j]): q+=1;continue
            g=tp=Cc[t,j];c=None
            for d in range(t,n-1):
                p=Cc[d,j]
                if np.isfinite(p): tp=max(tp,p)
                else: p=np.nan
                if PC[d,j]>=90 or vr[d,j]<0 or (tp>=1.2*g and p<=.75*tp) or p<=.8*g: c=d+1;break
            o.append((j,t,c if c is not None else -1));
            if c is None: break
            q=np.searchsorted(s,c)
    return pd.DataFrame(o,columns=['j','g','c'])
EW=np.ones(n);  # gunluk evren endeksi (aylik sepetlerin gunluk degeri)
for a,c in zip(ay_bas(b1='2027-01-01')[:-1],ay_bas(b1='2027-01-01')[1:]):
    u=LK[a-1]&np.isfinite(Pp[a]);z=np.nanmean(np.where(np.isfinite(Pp[a:c+1,u]),Pp[a:c+1,u],np.nan)/Pp[a,u],axis=0+1);EW[a:c+1]=EW[a]*z
B=defter(A,V);B=B[B.g>=st[0]].reset_index(drop=True);print('defter kaydi',len(B))
wk=np.array([d.isocalendar()[0]*100+d.isocalendar()[1] for d in idx])
def olc(B,k):
    r=[]
    for m in range(len(st)-1-k):
        a,e=st[m],st[m+k];x=B[(B.g>=a)&(B.g<e)];c=np.where((x.c<0)|(x.c>e),e,x.c);y=Pp[c,x.j]/Pp[x.g,x.j]-1;fz=y-(EW[c]/EW[x.g]-1);fb=y-(xu[c]/xu[x.g]-1);r.append((np.nanmean(fz)*100,np.nanmean(fb)*100,len(np.unique(wk[x.g])),len(x)))
    return pd.DataFrame(r,columns=['ev','bist','hafta','n'])
o=olc(B,6);print('SARI 6 ay: farkli giris haftasi ortanca',o.hafta.median(),'enaz/encok',o.hafta.min(),o.hafta.max(),'>=25 olan pay %',round(100*(o.hafta>=25).mean()),'| kayit ortanca',o.n.median());print('  evrene gore ort kayit farki dagilim',o.ev.quantile([0,.05,.25,.5,.75]).round(1).to_dict(),'<-10 pay %',round(100*(o.ev<-10).mean(),1),'<-5 %',round(100*(o.ev<-5).mean(),1))
z=pd.concat([olc(defter(A[:,p]&LK&np.isfinite(CD),V[:,p]).query('g>=@st[0]'),6) for _,p in S[:6]]);print('  ise yaramaz sistemde <-10 pay %',round(100*(z.ev<-10).mean(),1),'<-5 %',round(100*(z.ev<-5).mean(),1),'ortanca',round(z.ev.median(),1))
o9=olc(B,9);o12=olc(B,12);print('25 hafta: 9 ayda %',round(100*(o9.hafta>=25).mean()),'12 ayda %',round(100*(o12.hafta>=25).mean()),'ortanca hafta',o9.hafta.median(),o12.hafta.median())
# gercek canli kayit, evrene gore
d=json.load(open('/home/claude/ikarus-motor/data/defter.json'))['kural']['stoplu'];J=list(kol);q=[]
for x in list(d['acik'].values())+d['kapali']:
    j=J.index(x['t']);g=idx.get_loc(pd.Timestamp(x['giris']));c=idx.get_loc(pd.Timestamp(x['cikis'])) if x.get('cikis') else n-1;y=100*(Pp[c,j]/Pp[g,j]-1);q.append((x['t'],x['giris'],y,x['getiri'],y-100*(EW[c]/EW[g]-1),y-100*(xu[c]/xu[g]-1)))
q=pd.DataFrame(q,columns=['t','giris','hesap','defter','evren','bist']);print('CANLI son gun',idx[-1].date(),'kayit',len(q),'getiri hesap/defter',q.hesap.mean().round(1),q.defter.mean().round(1),'evrene gore',q.evren.mean().round(1),'BIST100e gore',q.bist.mean().round(1),'evreni gecen',int((q.evren>0).sum()));g=idx.get_loc(pd.Timestamp('2026-11-17'));print('17 Kas-son: evren %.1f bist %.1f'%(100*(EW[-1]/EW[g]-1),100*(xu[-1]/xu[g]-1)))

print('=====')
BS=[defter(A[:,p]&LK&np.isfinite(CD),V[:,p]).query('g>=@st[0]') for _,p in S]
for k in (6,12,18,24):
    g=100*(w(U,k)/w(D,k)-1);z=np.concatenate([100*(w(u,k)/w(d,k)-1) for _,u,d in ISE]);l=olc(B,k).ev.values;zl=np.concatenate([olc(x,k).ev.values for x in BS])
    for ad,r,q in (('puan ust-alt',g,z),('defter-evren',l,zl)):
        r=r[np.isfinite(r)];q=q[np.isfinite(q)];t=np.percentile(r,10)
        print(k,'ay',ad,'| gercek %%5/10/50: %.0f %.0f %.0f | sahte %%50/90: %.0f %.0f | esik 0: yanlis alarm %%%.0f, yakalama %%%.0f | esik %.0f (yanlis alarm %%10): yakalama %%%.0f'%(*np.percentile(r,[5,10,50]),*np.percentile(q,[50,90]),100*(r<=0).mean(),100*(q<=0).mean(),t,100*(q<=t).mean()))
g=100*(w(U,18)/w(D,18)-1);print('18 ay puan farki<=0 olan pencere baslangiclari',[str(idx[st[i]])[:7] for i in np.where(g<=0)[0]]);g=100*(w(U,12)/w(D,12)-1);print('12 ay',[str(idx[st[i]])[:7] for i in np.where(g<=0)[0]])
a=np.where(idx==pd.Timestamp('2026-11-16'))[0][0];s2=[a+1,n-1];print('canli donem puan sepetleri 17 Kas-28 Ara: ust %.1f alt %.1f hepsi %.1f'%tuple(100*(sepet(M,s2)[-1]-1) for M in (Vs>=.8,Vs<=.2,T)))

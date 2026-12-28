# BAGIMSIZ KOD: ort/yeni/sim.c kullanilmaz. Gun gun ilerler; her gun yalniz o gune kadarki veri dilimi kullanilir.
import numpy as np,pandas as pd,sys
from bisect import bisect_right
from collections import defaultdict
P='panel/';a=np.load(P+'p1.npz');g=[pd.Timestamp(x) for x in a['idx']];ad=[str(x) for x in a['kol']];F=a['C'].copy();X=a['xu'];b=np.load(P+'p3.npz');MK=np.nan_to_num(b['SP']);LQ=b['LK']>0
F[g.index(pd.Timestamp('2023-02-08'))]=np.nan
A=pd.read_pickle(P+'A.pkl.gz');A=A[A.t.isin(ad)&A.v3r.notna()]
hafta=defaultdict(list)
for r in A[['t','giris','bilgi','sue_nk','sue_faal','satis_reel','roe_ivme']].itertuples(index=False): hafta[pd.Timestamp(r.giris)].append(r)
no={t:i for i,t in enumerate(ad)};OLC=['sue_nk','sue_faal','satis_reel','roe_ivme']
def yuzde(d):   # {hisse: deger} -> ortalama sirali yuzdelik (esitler ortalama)
    v=sorted(d.values());n=len(v);import bisect
    return {t:((bisect.bisect_left(v,x)+1+bisect.bisect_right(v,x))/2)/n for t,x in d.items()}
def son(seri,i,k=10):   # i gunu dahil geriye en cok k gun boslukla son fiyat
    for q in range(i,max(-1,i-k-1),-1):
        if seri[q]==seri[q]: return seri[q]
    return float('nan')
def puanla(i):
    gec=F[:i+1];uy=[r for r in hafta.get(g[i],[]) if LQ[i,no[r.t]] and gec[i,no[r.t]]==gec[i,no[r.t]] or (LQ[i,no[r.t]])]
    uy=[r for r in uy if (r.giris-r.bilgi).days<=200]
    if not uy: return {}
    y={o:yuzde({r.t:float(getattr(r,o)) for r in uy if getattr(r,o) is not None and float(getattr(r,o))==float(getattr(r,o))}) for o in OLC};z={}
    for r in uy:
        s=gec[max(0,i-259):i+1,no[r.t]];dol=[son(s,q) for q in range(len(s))][-250:];ge=[x for x in dol if x==x]
        if len(ge)>=60 and dol[-1]==dol[-1]: z[r.t]=dol[-1]/max(ge)
    zy=yuzde(z);p={}
    for r in uy:
        h=[y[o][r.t] for o in OLC if r.t in y[o]]
        if len(h)>=2 and r.t in zy: p[r.t]=(2*sum(h)/len(h)+zy[r.t])/3
    return yuzde(p)
bas=g.index(next(x for x in g if x.year>=2020));bit=max(i for i,x in enumerate(g) if x<=pd.Timestamp('2026-10-30'))
sir=[None]*len(g);son_p={};yas={}
for i in range(bas,bit+1):
    p=puanla(i)
    for t,v in p.items(): son_p[t]=v;yas[t]=i
    sir[i]={t:v for t,v in son_p.items() if i-yas[t]<=8}
def uygun(i,t):
    j=no[t];c=F[i,j]
    if not c==c or not LQ[i,j]: return False
    s=F[:i+1,j];c5,c20=son(s,i-5),son(s,i-20)
    return c5==c5 and c20==c20 and 100*(c/c5-1)<=15 and 100*(c/c20-1)-100*(X[i]/X[i-20]-1)>-25
AD=[None]*len(g)
i0=next(i for i,x in enumerate(g) if x.year==2021)
for i in range(i0,bit+1): AD[i]=[t for t,v in sir[i].items() if v>=.9 and uygun(i,t)]
def kosu(k):
    R=np.random.default_rng([31,k]).random((bit-i0+1,len(ad)));para=1e5;el={};bekle={};sat=[];al=[];fy={};D=[]
    for i in range(i0,bit+1):
        f=F[i];on=F[i-1] if i>i0 else None
        kap=lambda t:on is not None and on[no[t]]>0 and f[no[t]]==f[no[t]] and f[no[t]]/on[no[t]]-1
        for t,n in sat:
            c=f[no[t]]
            if c!=c or (kap(t) is not False and kap(t)<=-.095): continue
            para+=el[t]['ad']*c*(1-.002-MK[i,no[t]]/2);del el[t]
            if n=='stop': bekle[t]=(c,g[i])
        deg=para+sum(v['ad']*fy.get(t,v['al']) for t,v in el.items())
        for t in al:
            c=f[no[t]]
            if len(el)>=5 or t in el or not c>0 or (kap(t) is not False and kap(t)>=.095): continue
            tu=min(deg/5,para)
            if tu<1000: break
            m=1+.002+MK[i,no[t]]/2;el[t]=dict(ad=tu/(c*m),al=c,te=c);para-=tu
        for t in ad:
            if f[no[t]]==f[no[t]]: fy[t]=f[no[t]]
        D.append(para+sum(v['ad']*fy[t] for t,v in el.items()));sat=[]
        for t,v in el.items():
            c=f[no[t]];p=sir[i].get(t)
            if c==c: v['te']=max(v['te'],c)
            if p is None or p<.7: sat.append((t,'puan'))
            elif c==c and v['te']>=1.2*v['al'] and c<=.75*v['te']: sat.append((t,'takip'))
            elif c==c and c<=.8*v['al']: sat.append((t,'stop'))
        geri=[]
        for t in list(bekle):
            c=f[no[t]];p=sir[i].get(t)
            if (g[i]-bekle[t][1]).days>120 or p is None or p<.7: del bekle[t]
            elif c==c and c>=1.1*bekle[t][0]: geri.append(t);del bekle[t]
        yer=5-len(el)+len(sat)-len(bekle);geri=geri[:max(0,yer)];yer-=len(geri)
        ad_=[t for t in AD[i] if t not in el and t not in bekle and t not in geri];ad_.sort(key=lambda t:-R[i-i0,no[t]]);al=geri+(ad_[:yer] if yer>0 else [])
    return D[-1]/D[0]
if __name__=='__main__':
    from a3 import *
    ort.C=np.ascontiguousarray(CD);aa,vv,dd=kur(G)
    rg=np.random.default_rng(9);gun=rg.choice([i for i in range(i0,bit) if hafta.get(g[i])],30,replace=False);fark=0;n=0
    for i in gun:
        for t,v in sir[i].items():
            w=dd[i,no[t]];n+=1;fark=max(fark,abs(w-v)) if w==w else 9
    print('A4 30 rastgele gun, karsilastirilan sira',n,'en buyuk fark',fark)
    tum=max(abs(dd[i,no[t]]-v) if dd[i,no[t]]==dd[i,no[t]] else 9 for i in range(i0,bit+1) for t,v in sir[i].items());print('butun gunler en buyuk fark',tum)
    for k in range(10):
        x=kosu(k);e=bir('2021-01-01','2026-10-30',k,KL,aa,vv)[0];y=e[-1]/e[0];print(k,'ayri kod x%.4f'%x,'ana kod x%.4f'%y,'fark %%%.3f'%(100*(x/y-1)),flush=True)

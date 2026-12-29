from c1 import *
import warnings;warnings.filterwarnings('ignore')
from ort import C,Y
P=pd.DataFrame(CD).ffill(limit=10).values;V=SK['v3'];A0=np.asarray(AL).astype(bool);p1=np.load(Y+'p1.npz');Sad_=p1['Sad'].astype(str);S=Sad_[p1['S']];pc=np.asarray(PC);j=list(kol).index('SISE')
bas,son=pd.Timestamp('2020-11-02'),pd.Timestamp('2023-02-14');m=(idx>=bas)&(idx<=son)
print('SISE durum gunleri',pd.Series(S[m,j]).value_counts().to_dict());print('P dagilimi',pd.Series(pc[m,j]).describe().round(0).to_dict(),'P<=35 gun',(pc[m,j]<=35).sum(),'P<=50',(pc[m,j]<=50).sum(),'P>=80',(pc[m,j]>=80).sum(),'toplam',m.sum())
for d in idx[A0[:,j]]:
    i=idx.get_loc(d);g=lambda h:round(100*(P[i+1+h,j]/P[i+1,j]-1));b=lambda h:round(100*(xu[i+1+h]/xu[i+1]-1));print(d.date(),'fiyat',round(P[i+1,j],2),'P',round(pc[i,j]),'sonra 60/120/250',g(60),g(120),g(250),'BIST',b(60),b(120),b(250),'o gun toplam aday',A0[i].sum())
a,b=idx.get_indexer([bas])[0],idx.get_indexer([son])[0];print('SISE 11/2020-02/2023 kat',round(P[b,j]/P[a,j],2),'BIST',round(xu[b]/xu[a],2),'aylik fiyat',{str(k):round(v,1) for k,v in pd.Series(P[m,j],idx[m]).resample('QE').last().items()})
R=kos(RL,(5,4),tam=True)
for x in (5,4):
    q=[(n,i[i['j']==j]) for n,(_,_,i,_) in enumerate(R[x])];w=[y for _,y in q if len(y)];mm=np.where(R[x][0][3])[0];print(DON[x][0],'SISE alan kura',len(w),'/200');
    L=[(str(idx[mm[0]+int(t['ig'])].date()),str(idx[mm[0]+int(t['ic'])].date()) if t['ic']>=0 else 'acik',round(100*float(t['get'])),int(t['neden'])) for y in w for t in y];print('  ',pd.Series(L).value_counts().head(8).to_dict())
print('\n=== GENEL SAYIM')
hi=(V>=.8)&LK;n=len(idx);run=np.zeros(hi.shape,int);al=np.zeros(hi.shape,int);r=np.zeros(hi.shape[1],int);s=np.zeros(hi.shape[1],int)
for t in range(n): r=np.where(hi[t],r+1,0);s=np.where(hi[t],s+A0[t],0);run[t]=r;al[t]=s
T0=np.argwhere(run==60);o=[]
for t,k in T0:
    if t+1>=n or idx[t]<pd.Timestamp('2015-01-01'): continue
    d={'t':t,'k':k,'al':al[t,k]>0,'y':idx[t].year,'q':idx[t].to_period('Q')}
    f=[ 'pahali' if pc[u,k]>=80 else 'ucuz degil' if pc[u,k]>50 else '35-50' if pc[u,k]>35 else 'ucuz ama donus yok' for u in range(t-59,t+1)];d.update({'f_'+x:f.count(x)/60 for x in ('pahali','ucuz degil','35-50','ucuz ama donus yok')})
    d['once']=P[t,k]/P[t-60,k]-1-(xu[t]/xu[t-60]-1)
    for h in (60,120,250):
        if t+1+h<n:
            z=P[t+1+h]/P[t+1]-1;z=np.where(LK[t],z,np.nan);z=np.where(np.abs(z)>20,np.nan,z);d[f'x{h}']=z[k]-np.nanmean(z);d[f'b{h}']=z[k]-(xu[t+1+h]/xu[t+1]-1)
    d['sonra_al']=A0[t+1:t+121,k].any();o.append(d)
D=pd.DataFrame(o);print('olay',len(D),'60 seansta AL vermeyen',(~D.al).sum(),f'%{100*(~D.al).mean():.0f}','; bunlarin sonraki 120 seansta AL vereni %',round(100*D[~D.al].sonra_al.mean()))
print('AL vermeyenlerde gunlerin dagilimi',D[~D.al][[c for c in D if c.startswith('f_')]].mean().round(2).to_dict(),'| ilk 60 seansta BIST ustu ort',round(100*D[~D.al].once.mean(),1),'AL verenler',round(100*D[D.al].once.mean(),1))
def oz(w,ad):
    q=[]
    for h in (60,120,250):
        z=w[w[f'x{h}'].notna()];f=z.groupby('q')[f'x{h}'].mean();q.append(f"{h}g {100*f.mean():+.1f} (t {f.mean()/f.std()*np.sqrt(len(f)*60/max(60,h)):+.1f}) ort.hisse {100*z[f'x{h}'].mean():+.1f} ortanca {100*z[f'x{h}'].median():+.1f} BISTi gecen %{100*(z[f'b{h}']>0).mean():.0f}")
    z=w[w.x120.notna()];dn=[100*z[(z.y>=a)&(z.y<=b)].x120.mean() for a,b in ((2015,2017),(2018,2020),(2021,2024),(2025,2026))];print(f'{ad:34s} n{len(w):4d} | '+' | '.join(q)+' | 120g donem '+' '.join(f'{x:+.1f}' for x in dn))
print('likit hisse ORTALAMASINA gore');oz(D[D.al],'60 seansta AL verdi');oz(D[~D.al],'AL vermedi (SISE gibi)')
w=D[~D.al];oz(w[w.f_pahali+w['f_ucuz degil']>=.5],' - cogunlukla ucuz bolge disinda');oz(w[w['f_ucuz ama donus yok']+w['f_35-50']>.5],' - cogunlukla ucuz ama donus yok');oz(w[w.once>0],' - bu arada endeksi gecmis');oz(w[w.once<=0],' - bu arada endeksin gerisinde (gitmemis)')
w=D[~D.al&D.x250.notna()&(D.y>=2021)].sort_values('x250',ascending=False);print('en cok gidenler',[(kol[int(a)],str(idx[int(b)].date()),round(100*c)) for a,b,c in zip(w.k[:10],w.t[:10],w.x250[:10])]);print('en kotuler',[(kol[int(a)],str(idx[int(b)].date()),round(100*c)) for a,b,c in zip(w.k[-6:],w.t[-6:],w.x250[-6:])])

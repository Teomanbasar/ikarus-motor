from ort import *
Vv=VR;n=len(idx);Sx=Sad[S];Bx=BZad[BZ]
A=pd.read_pickle(Y+'A.pkl.gz');san=np.isin(kol,A.t.unique())
R=kos({},(5,),n=200,tam=True)[5];al={}
for e,nk,i,m in R:
    for a in i: al.setdefault((a['j'],idx[a['ig']].year),0); al[(a['j'],idx[a['ig']].year)]+=1/200
print('yil | likit hisse | ilk %10 kazananin yil getirisi ort/ortanca | kazananlarda yil icinde: v3>=0.8 olan, v3 0.6-0.8 en iyi, hep <0.6 | AL veren | kosu basi alinan')
for y in range(2015,2027):
    d=np.where((idx.year==y)&(idx<='2026-10-30'))[0];i0,i1=d[0]-1,d[-1]
    if i0<0: continue
    ok=LK[d].mean(0)>.5; ok&=np.isfinite(Cf[i0])&np.isfinite(Cf[i1]); g=Cf[i1]/Cf[i0]-1;j=np.where(ok)[0];top=j[np.argsort(-g[j])][:max(1,int(len(j)*.1))]
    mx=np.nanmax(np.where(np.isfinite(Vv[d][:,top]),Vv[d][:,top],-1),0); AL_=AL[d][:,top].any(0)
    ilk=np.nanmax(np.where(np.isfinite(Vv[d[:len(d)//3]][:,top]),Vv[d[:len(d)//3]][:,top],-1),0)
    kal=[al.get((t,y),0) for t in top]
    # iyi bilancolu evrende (yilin ilk 1/3'unde >=.8) dagilim
    good=np.nanmax(np.where(np.isfinite(Vv[d[:len(d)//3]][:,j]),Vv[d[:len(d)//3]][:,j],-1),0)>=.8
    print(y,len(j),f"%{100*g[top].mean():.0f}/{100*np.median(g[top]):.0f} endeks %{100*(xu[i1]/xu[i0]-1):.0f}",'|',(mx>=.8).sum(),((mx>=.6)&(mx<.8)).sum(),(mx<.6).sum(),'/',len(top),'| AL',AL_.sum(),'| alinan',round(sum(min(1,k) for k in kal),1),'| iyi bilanco grubunda >%100 giden',int((g[j][good]>1).sum()),'/',good.sum(),'ort %',round(100*g[j][good].mean()),'digerleri ort',round(100*g[j][~good].mean()))

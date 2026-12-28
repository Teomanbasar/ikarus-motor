from ort import *
# stop sonrasi hisse ne yapti: 20 kosu, 2021+
R=kos({},(5,),n=200,tam=True)[5]
I=pd.concat([pd.DataFrame(i).assign(k=k) for k,(e,nk,i,m) in enumerate(R)]);I=I[I.ic>=0]
son=np.where(idx<='2026-10-30')[0][-1]
s=I[I.neden==1].drop_duplicates(['j','ic']).copy();
for h in (20,60,120,250):
    ok=s.ic+h<len(idx)-0; q=s[ok]; g=100*(Cf[q.ic+h,q.j]/Cf[q.ic,q.j]-1); x=100*(xu[q.ic+h]/xu[q.ic]-1); print(h,'n',len(q),'hisse ort',round(np.nanmean(g),1),'ortanca',round(np.nanmedian(g),1),'endeks',round(x.mean(),1),'maliyete donen %',round(100*np.mean([np.nanmax(Cf[a:a+h+1,b])>=gf for a,b,gf in zip(q.ic,q.j,q.gf)])))
s['yil']=idx[s.ic].year;print(s.groupby('yil').size().to_dict())
print('stop olan alislarda, alistan sonra en derin kapanis (stop olmasa 120 gun):')
a=I.drop_duplicates(['j','ig']);a=a[a.ig+120<len(idx)]
mn=np.array([np.nanmin(Cf[i:i+121,j])/gf-1 for i,j,gf in zip(a.ig,a.j,a.gf)]);fn=np.array([Cf[i+120,j]/gf-1 for i,j,gf in zip(a.ig,a.j,a.gf)])
for lo,hi in ((-.1,0),(-.15,-.1),(-.2,-.15),(-.25,-.2),(-.3,-.25),(-.4,-.3),(-1,-.4)):
    m=(mn>lo)&(mn<=hi);print(f'  en derin {100*lo:.0f}..{100*hi:.0f}: n {m.sum()} ({100*m.mean():.0f}%) | 120. gun ort {100*np.nanmean(fn[m]):+.0f} ortanca {100*np.nanmedian(fn[m]):+.0f} arti %{100*np.nanmean(fn[m]>0):.0f}')

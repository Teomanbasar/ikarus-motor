from c1 import *
import warnings;warnings.filterwarnings('ignore')
I=SK['iyilesme'];A0=np.asarray(AL).astype(bool)
def al(ad,a):
    a=a.astype(np.int8);r={x:kos(RL,(x,),al=a)[x] for x in (5,6,0,1,2,3)};R=kos(RL,(5,),tam=True,al=a)[5];R0=kos(RL,(5,),tam=True)[5]
    dd=100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]);nk=100*np.mean([(n/e).mean() for e,n,_,_ in R]);k=[]
    for _,_,i,_ in R: k.append(pd.DataFrame({'j':i['j'],'g':i['get']}))
    top=pd.concat(k).groupby('j').g.sum().sort_values(ascending=False).index[:5].values;h=np.median(kos(RL,(5,),al=a,haric=list(top))[5]);m=idx>='2021';m5=(idx>='2015')&(idx<'2021')
    o=[np.median(r[x]) for x in (5,6,0,1,2,3)];print(f'{ad:46s} 21-26 x{o[0]:.1f} (kotu %10 {np.percentile(r[5],10):.1f}, en kotu {r[5].min():.1f}) | 15-20 x{o[1]:.1f} | {o[2]:.2f} {o[3]:.2f} {o[4]:.1f} {o[5]:.2f} | dusus {dd:.0f} nakit %{nk:.0f} | ilk5 haric x{h:.1f} | aday/gun {a[m].sum(1).mean():.1f}/{a[m5].sum(1).mean():.1f}, bos gun %{100*(a[m].sum(1)==0).mean():.0f}',flush=True);return r
b=al('ESKI SISTEM',A0)
for e in (.5,.6,.7,.8): r=al(f'ESKI + iyilesme sirasi >= {e}',A0&(I>=e))

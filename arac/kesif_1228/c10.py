import sys;sys.path.insert(0,'/home/claude/ikarus-motor')
from c1 import *
from ikarus import is1_bt as I1
I=SK['iyilesme'];A0=np.asarray(AL).astype(bool);Ah=pd.read_pickle(Y+'A.pkl.gz')
S,san=I1.iyilesme_sirasi(idx,pd.Index(kol),Ah,LK&np.isfinite(CD));y=A0&(~san[None,:]|(S>=.5));r=A0&~(I<.5);m=idx>='2015'
print('AL',(A0&m[:,None]).sum(),'resmi',(y&m[:,None]).sum(),'arastirma',(r&m[:,None]).sum(),'farkli',((y!=r)&m[:,None]).sum())
f=(y!=r)&m[:,None];print('resmi al, arastirma alma',(f&y).sum(),'| tersi',(f&r).sum(),'; tersinde resmi sira NaN',(f&r&~np.isfinite(S)).sum(),'; arastirma sira NaN',(f&r&~np.isfinite(I)).sum())
d=(S-I)[A0&np.isfinite(S)&np.isfinite(I)];print('sira farki: 0 olan pay',(np.abs(d)<1e-9).mean(),'ort mutlak',np.abs(d).mean());i,j=np.where(f);print('yil',dict(pd.Series(idx.year[i]).value_counts().sort_index()));print(pd.Series(kol[j]).value_counts().head(8).to_dict())
K={**RL,'stop':.35}
for ad,a in (('resmi tanim',y),('arastirma tanimi',r),('resmi, sirasi olmayan gecer',A0&~(S<.5)),('yalniz stop',A0)): print(ad,{DON[x][0]:round(float(np.median(kos(K,(x,),al=a.astype(np.int8))[x])),2) for x in (0,1,2,3,5)})

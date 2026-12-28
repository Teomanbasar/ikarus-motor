from a3 import *
sys_=__import__('sys');sys_.path.insert(0,'/home/claude/ikarus-motor')
from ikarus import yeni_puan as Y2
CC=pd.DataFrame(CD,index=idx,columns=kol);A0=pd.read_pickle(Y+'A.pkl.gz');al2,SR=Y2.matrisler((idx,CC,None,None,None,None,pd.Series(xu,idx),None),A0,LK&np.isfinite(C0))
a,v,d=kur(G);print('sira farki',np.nanmax(np.abs(SR-d)),'nan uyumu',(np.isfinite(SR)==np.isfinite(d)).mean(),'alis farki',(al2.astype(int)!=a).sum(),al2.sum())

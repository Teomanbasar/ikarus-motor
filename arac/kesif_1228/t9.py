from yeni import *
import sys;sys.path.insert(0,'/home/claude/ikarus-motor')
from ikarus import portfoy_bt as P
OK=(O20>-25)&(O5<=15);al,vr=mat(OK&(S_Y>=.9),S_Y,.7)
m=(idx>='2021')&(idx<='2026-10-30');df=lambda x:pd.DataFrame(x[m],index=idx[m],columns=kol)
S_=pd.DataFrame(np.where(al[m]>0,'AL tek tik','X'),index=idx[m],columns=kol)
for k in range(3):
    sr=np.random.default_rng([31,k]).random((m.sum(),len(kol)))
    e,T,_=P.sim(idx[m],df(C),S_,df(PC),df(vr),df(TK),N=5,sira=sr,spread=df(SP),**{**P._CANLI2,'karal':1000});a=e.deger.values;b=bir('2021-01-01','2026-10-30',k,dict(kar=1000),al,vr)[0]
    print(k,'resmi kod',round(a[-1]/a[0],4),'hizli',round(b[-1]/b[0],4),len(T))
# gelecek bilgisi kontrolu: rapor KAP'ta yayimlanmadan puanda kullanilmis mi
O=pd.read_pickle(Y+'O.pkl.gz');q=A.merge(O[['t','donem','yayin_an','gercek']].rename(columns={'donem':'bdonem','gercek':'g2'}),on=['t','bdonem'],how='left');h=q.g2==True;print('gercek tarihli satir %',round(100*h.mean(),1),'yayindan once kullanilan',int((q[h].giris<=q[h].yayin_an.dt.normalize()).sum()))
g=A.groupby('t').giris.min();print('A satir',len(A))

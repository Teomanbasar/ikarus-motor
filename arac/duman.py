# Yerel duman testi: sahte fiyatlarla yeni test kodu calisiyor mu (sonuclar ANLAMSIZ). Son satirdaki cagri degistirilir. Ciktilar /tmp altina yazilir.
# yerel duman testi: sahte fiyatlarla kod calisiyor mu (sonuclar anlamsiz)
import sys; sys.path.insert(0,'/home/claude/ikarus-motor')
import numpy as np,pandas as pd
from ikarus import data as D, engine as E, portfoy_bt as P
from pathlib import Path
import tempfile, shutil
rng=np.random.default_rng(1); days=pd.bdate_range('2013-01-01','2026-12-22')
mk=np.cumsum(rng.normal(0.0009,0.013,len(days)))
xu=pd.Series(100*np.exp(mk),index=days)
def fake(ts,**k):
    out={}
    for t in sorted(ts)[:150] if ts else sorted(CACHE):
        if t in CACHE: out[t]=CACHE[t]; continue
        c=10*np.exp(mk+np.cumsum(rng.normal(0,0.02,len(days))))
        o=c*np.exp(rng.normal(0,0.008,len(days)))
        CACHE[t]=out[t]=pd.DataFrame({'open':o,'high':np.maximum(o,c)*1.01,'low':np.minimum(o,c)*.99,'close':c,'volume':rng.lognormal(20,1,len(days))},index=days)
    return out
CACHE={}
D.prices=fake; D.xu100=lambda **k: xu.copy(); m=D.m3(update=False); D.m3=lambda *a,**k:m
E.DEFAULTS['m3_gecikme_gun']=25
# varsayilan motor degismedi mi
t0=fake(['AAA'])['AAA']; a=E.compute(t0,xu,m,'D',sig_mod='faz'); b=E.compute(t0,xu,m,'D',sig_mod='faz',faz_zorunlu=('c2',))
AL=['ALINABILIR','TOPLANIYOR','YAKIN']; print('AL gun',a.sinyal.isin(AL).sum(),'D1',b.sinyal.isin(AL).sum()); a.sinyal.to_pickle('/tmp/yeni.pkl'); t0.to_pickle('/tmp/t0.pkl'); xu.to_pickle('/tmp/xu.pkl')
import ikarus.portfoy_bt as pb
R0=pb.R; yaz=Path.write_text
def wt(self,txt,**k): return yaz(Path('/tmp')/self.name if 'temel' in str(self) else self,txt,**k)
Path.write_text=wt
from ikarus import temel as T
G=T.gecmis_birlesik(); ks=sorted(G)[:150]; G={k:G[k] for k in ks}; T.gecmis_birlesik=lambda *a,**k: json.loads(json.dumps(G)) if 0 else __import__('copy').deepcopy(G)
D.ham_kapanis=lambda ts,**k:{t:CACHE[t]['close']*1.3 for t in ts if t in CACHE}
from ikarus import temel as T; G=T.gecmis_birlesik(); ks=sorted(G)[:150]; G={k:G[k] for k in ks}; T.gecmis_birlesik=lambda *a,**k: __import__('copy').deepcopy(G)
D.prices(ks)
import pandas as pd
D.ham_bolunme=lambda ts,**k:{t:(CACHE[t]['close'],pd.Series(dtype=float)) for t in ts if t in CACHE}
D.bist_list=lambda *a,**k: pd.read_csv('/home/claude/ikarus-motor/data/bist_liste.csv')
from ikarus import banka_zaman as BZ
BZ.tufe_uzun=lambda L: pd.Series(np.linspace(200,4500,170),index=pd.date_range("2012-11-01",periods=170,freq="MS"))

O_=P.B.olaylar(T.gecmis_birlesik(), m); r2=np.random.default_rng(3); L_=[]
F0=pd.read_csv('/home/claude/ikarus-motor/data/kap_fr_idx.csv',dtype=str); F0=F0[F0.t.fillna('')!='']; F0['konu']='x'
for a,d in zip(O_.t,O_.donem):
    y,mm=map(int,d.split('/')); z=pd.Timestamp(y,mm,1)+pd.offsets.MonthEnd(0)+pd.Timedelta(days=int(r2.integers(28,58)),hours=19)
    bosmu=y<2016
    if y!=2023: L_.append(dict(t=a+', ABC',yil='' if bosmu else str(y),per='' if bosmu else str(mm//3),tarih=z.strftime('%d.%m.%Y %H:%M:%S'),idx=str(len(L_)),kural='',konu='Finansal Rapor',hafta='h'))
pd.concat([pd.DataFrame(L_),F0]).to_csv('/tmp/kap_fr_takvim.csv',index=False)
rc=pd.read_csv
def rc2(f,*a,**k): return rc('/tmp/kap_fr_takvim.csv' if 'kap_fr_takvim' in str(f) else f,*a,**k)
pd.read_csv=rc2
tc=pd.DataFrame.to_csv
def tc2(self,f=None,*a,**k): return tc(self,'/tmp/karne_olay.csv.gz' if 'karne_olay' in str(f) else f,*a,**k)
pd.DataFrame.to_csv=tc2
P.n1_test('kapsam')

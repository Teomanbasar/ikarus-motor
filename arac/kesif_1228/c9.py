from c1 import *
import warnings;warnings.filterwarnings('ignore')
D_='/home/claude/ikarus-motor/data/'
P=pd.DataFrame(CD).ffill(limit=10).values;kj={t:j for j,t in enumerate(kol)}
def gunle(t):   # bildirimin bilindigi seans: 18:00 sonrasi ertesi gun
    t=t.where(t.dt.hour<18,t+pd.Timedelta(days=1)).dt.normalize();return idx.searchsorted(t.values)
g=pd.read_csv(D_+'geri_alim.csv');g['z']=pd.to_datetime(g.tarih,format='%d.%m.%Y %H:%M:%S',errors='coerce');g=g[g.konu.fillna('').str.contains('Payların Geri Alınmasına')&g.z.notna()]
g=g.assign(t=g.hisse.fillna('').str.split(r'[,\s]+')).explode('t');g=g[g.t.isin(kj)]
a=pd.read_csv(D_+'kap_pas.csv');d=pd.read_csv(D_+'kap_pas_detay.csv');a['z']=pd.to_datetime(a.tarih,format='%d.%m.%Y %H:%M:%S',errors='coerce')
d=d.merge(a[['index','z','ilgili','gonderen']],on='index',how='left');d['t']=d.ilgili.fillna(d.gonderen).fillna('').str.split(r'[,\s]+').str[0];d=d[d.t.isin(kj)&d.z.notna()&(d.net_nom>0)]
yon=d[d.gorev.fillna('').str.lower().str.contains('yönetim|genel müdür|başkan|yonetim')]
def dalga(x,s=90):
    x=x[['t','z']].copy();x['i']=gunle(x.z);x=x[x.i<len(idx)].sort_values(['t','z']);f=x.groupby('t').z.diff().dt.days;x=x[f.isna()|(f>s)];M=np.zeros(P.shape,bool);x=x[x.z>='2021-04-01'];M[x.i.values,[kj[t] for t in x.t]]=True;return M
Vv=np.where(np.isfinite(SK['v3']),SK['v3'],np.where(np.asarray(VR)>=0,np.asarray(VR),np.nan))
def olay(ad,M,U):
    o=[]
    for h in (20,60,120):
        q=np.full(P.shape,np.nan);q[:-h-1]=P[h+1:]/P[1:-h]-1;q[np.abs(q)>5]=np.nan;m=np.nanmean(np.where(LK,q,np.nan),1);x=np.where(M&U,q-m[:,None],np.nan)-0.012
        s=pd.Series(np.nanmean(x,1),idx).dropna();ay=s.groupby(s.index.to_period('M')).mean();v=x[np.isfinite(x)];o.append(f'{h}g ort {100*v.mean():+.1f} ortanca {100*np.median(v):+.1f} (n{len(v)} t{ay.mean()/ay.std()*np.sqrt(len(ay)*20/max(h,20)):+.1f})')
        if h==120: yy=pd.DataFrame({'y':idx.year.values[np.where(np.isfinite(x))[0]],'v':v}).groupby('y').v.mean()
    print(f'{ad:38s}',' | '.join(o),'| 120g yil:',' '.join(f'{y%100}:{100*q:+.0f}' for y,q in yy.items()))
print('likit hisselerin ORTALAMASINA gore, maliyet %1,2 dusulmus')
GA,IA,IY=dalga(g),dalga(d),dalga(yon)
for n,M in (('geri alim, yeni dalga',GA),('iceriden alim (herkes)',IA),('yonetici alimi',IY)):
    olay(n+' | hepsi',M,LK);olay(n+' | v3>=.6',M,LK&(Vv>=.6));olay(n+' | v3>=.8',M,LK&(Vv>=.8));olay(n+' | v3<.4',M,LK&(Vv<.4))

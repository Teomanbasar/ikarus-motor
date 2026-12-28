from ort import *
import sys; sys.path.insert(0,'/home/claude/ikarus-motor')
from ikarus import temel as T
def hazir():
    A=pd.read_pickle(Y+'A.pkl.gz');O=pd.read_pickle(Y+'O.pkl.gz');tf=pd.read_csv('/home/claude/ikarus-motor/data/tufe.csv',header=None if False else 0);tf.columns=['g','v'];cp=pd.Series(tf.v.astype(float).values,index=pd.to_datetime(tf.g))
    from ikarus import banka_zaman
    O=O[O.tip=='sanayi'].drop_duplicates(['t','donem']).copy();O['q']=O.donem.str[:4].astype(int)*4+O.donem.str[5:].astype(int)//3-1;O['tarih']=pd.to_datetime(O.donem.str.replace('/','-')+'-01')
    try:
        from ikarus import data as D
        cl=D.tufe(update=False);cl=pd.Series(cl.astype(float).values,index=pd.to_datetime(cl.index))
    except Exception as e: cl=cp
    s=pd.concat([cp[~cp.index.isin(cl.index)],cl]).sort_index();O['cpi']=O.tarih.map(s)
    num=['nk_ttm','fk_ttm','favok_ttm','fnakit_ttm','satis_ttm','netborc','oz','sue_nk','sue_faal','satis_reel','roe_ivme','k_marj','varlik','roe']
    for c in num: O[c]=pd.to_numeric(O[c],errors='coerce')
    O=O.sort_values(['t','q']);b=O.set_index(['t','q'])
    def lag(c,k,reel=True):
        v=pd.Series(O[c].values,index=b.index).reindex(pd.MultiIndex.from_arrays([O.t,O.q-k])).values
        if reel: v=v*O.cpi.values/b['cpi'].reindex(pd.MultiIndex.from_arrays([O.t,O.q-k])).values
        return v
    for c in ('nk_ttm','fk_ttm','favok_ttm','fnakit_ttm','satis_ttm','netborc','oz'):
        O['d4_'+c]=O[c]-lag(c,4);O['d1_'+c]=O[c]-lag(c,1);O['d2_'+c]=O[c]-lag(c,2)
    O['iv_faal']=O.d1_favok_ttm-lag('d1_favok_ttm',1)
    s4=np.vstack([lag('sue_faal',k,False) for k in range(4)]);O['art_faal']=np.nansum(s4>0,0)+np.where(np.isfinite(s4).sum(0)>=3,0,np.nan)
    O['sue_faal_ort2']=np.nanmean(np.vstack([s4[0],s4[1]]),0);O['oz_buyume']=O.oz/lag('oz',4)-1;O['satis_buy']=O.satis_ttm/lag('satis_ttm',4)-1
    O['marj4']=O.favok_ttm/O.satis_ttm-lag('favok_ttm',4)/lag('satis_ttm',4);O['marj1']=O.favok_ttm/O.satis_ttm-lag('favok_ttm',1)/lag('satis_ttm',1)
    O['roe_d']=O.nk_ttm/O.oz-lag('nk_ttm',4)/lag('oz',4)
    ek=[c for c in O if c.startswith(('d4_','d1_','d2_'))]+['iv_faal','art_faal','sue_faal_ort2','oz_buyume','satis_buy','marj4','marj1','roe_d','nk_ttm','favok_ttm','fk_ttm','netborc','fnakit_ttm','satis_ttm','varlik','kara_donus','cpi']
    A=A[A.t.isin(kol)].merge(O[['t','donem']+ek].rename(columns={'donem':'bdonem'}),on=['t','bdonem'],how='left')
    A['i']=idx.get_indexer(A.giris);A['j']=pd.Index(kol).get_indexer(A.t);A=A[A.i>=0].copy()
    for c in ('oz','pddd','sue_nk','sue_faal','satis_reel','roe_ivme','F','roe','fav_get','k_nakit','k_efk','k_marj','k_borc'): A[c]=pd.to_numeric(A[c],errors='coerce')
    A['mcap']=A.pddd*A.oz;A['yas']=(A.giris-A.bilgi).dt.days;A['lk']=LK[A.i,A.j]&(A.yas<=200)
    ev=A.mcap+A.netborc.clip(lower=0).fillna(0)
    for c in ('nk_ttm','favok_ttm','fk_ttm','fnakit_ttm'): A['iy4_'+c]=A['d4_'+c]/A.mcap;A['iy1_'+c]=A['d1_'+c]/A.mcap;A['iy2_'+c]=A['d2_'+c]/A.mcap
    A['iy4ev_favok']=A.d4_favok_ttm/ev;A['iv_faal_m']=A.iv_faal/A.mcap;A['borc_azal']=-A.d4_netborc/A.mcap;A['ey']=A.nk_ttm/A.mcap;A['kucuk']=-A.mcap/A.cpi
    lg=np.log(Cf);xl=np.log(xu)
    def mom(a,b): return (lg[np.clip(A.i-b,0,None),A.j]-lg[np.clip(A.i-a,0,None),A.j])-(xl[np.clip(A.i-b,0,None)]-xl[np.clip(A.i-a,0,None)])
    A['m20']=mom(20,0);A['m60']=mom(60,0);A['m120']=mom(120,0);A['m250']=mom(250,20)
    H=pd.DataFrame(Cf).rolling(250,min_periods=60).max().values;A['zirve']=Cf[A.i,A.j]/H[A.i,A.j]
    vo=pd.DataFrame(Cf).pct_change(fill_method=None).rolling(120,min_periods=60).std().values;A['sakin']=-vo[A.i,A.j]
    vol=np.load(Y+'p4.npz')['VOL'].astype(float);vu=vol/pd.DataFrame(vol).rolling(120,min_periods=60).mean().values;A['hacim_art']=vu[A.i,A.j]
    A['P']=PC[A.i,A.j];A['ucuzP']=-A.P
    n=len(idx)
    for h in (60,120,250):
        e=A.i.values+1;ok=e+h<n;r=np.full(len(A),np.nan);r[ok]=Cf[e[ok]+h,A.j.values[ok]]/Cf[e[ok],A.j.values[ok]]-1;A[f'r{h}']=r
    return A
if __name__=='__main__':
    A=hazir();A.to_pickle('A2.pkl');print(A.shape,A[['iy4_favok_ttm','iy1_favok_ttm','d4_nk_ttm','oz_buyume','marj4']].describe().round(3).to_string());print(A.cpi.isna().mean(),A.bdonem.max())

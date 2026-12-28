from ort import *
A=pd.read_pickle('A2.pkl');A=A[A.v3r.notna()].copy()
G=A[A.lk].copy()
def rk(c,W=G): return W.groupby('giris')[c].rank(pct=True)
def komp(cs,mn=2,W=G):
    X=pd.concat([rk(c,W) for c in cs],axis=1);return X.mean(axis=1).where(X.notna().sum(axis=1)>=mn)
def gunluk(s,W=G,sinir=15):
    """haftalik puanin gunluk yuzdelik sirasi; 15 takvim gununden eski sira gecersiz"""
    r=s.groupby(W.giris).rank(pct=True);X=np.full(C.shape,np.nan);X[W.i.values,W.j.values]=r.values
    d=pd.DataFrame(X);return d.ffill(limit=8).values
TAZE4=komp(['iy1_favok_ttm','roe_ivme','satis_reel','sue_nk'])
YENI=(2*TAZE4+rk('zirve'))/3
S_Y=gunluk(YENI);S_T=gunluk(TAZE4);S_V=np.where(VR>=0,VR,np.nan)
H250=pd.DataFrame(Cf).rolling(250,min_periods=60).max().values;ZIR=Cf/H250
xs=pd.Series(xu);cs=pd.DataFrame(Cf);O5=(100*(cs/cs.shift(5)-1)).values;O20=(100*(cs/cs.shift(20)-1)).values-(100*(xs/xs.shift(20)-1)).values[:,None]
BZs=BZad[BZ];TEK=np.isin(BZs,['AL cift tik','AL tek tik'])
SAN=np.isin(kol,A.t.unique());BANKA=~SAN
def mat(alis,puan,cik):
    """alis: bool matris; puan: cikis icin gunluk sira; cik: bu siranin alti bozuldu"""
    al=(alis&LK&np.isfinite(C)).astype(np.int8);vr=np.where(np.isfinite(puan),np.where(puan<cik,-1.0,puan),-1.0);return al,vr

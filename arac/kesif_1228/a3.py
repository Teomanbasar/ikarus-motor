from a2 import *
import ort
# 8 Subat 2023 iptal seansi: fiyat yok sayilir (duzeltme)
CD=C0.copy();CD[idx=='2023-02-08']=np.nan;ort.C=np.ascontiguousarray(CD)
OL=['sue_nk','sue_faal','satis_reel','roe_ivme'];cfD=pd.DataFrame(CD).ffill(limit=10).values;HD=pd.DataFrame(cfD).rolling(250,min_periods=60).max().values;csD=pd.DataFrame(cfD)
o5=(100*(csD/csD.shift(5)-1)).values;o20=(100*(csD/csD.shift(20)-1)).values-(100*(xs/xs.shift(20)-1)).values[:,None];OKD=(o20>-25)&(o5<=15)
def kur(W,lk=LK,ol=OL,cik=.7,gir=.9):
    W=W.copy();W['zx']=cfD[W.i,W.j]/HD[W.i,W.j]
    s=(2*komp(ol,W=W)+rk('zx',W))/3;d=gunluk(s,W);a=(OKD&(d>=gir)&lk&np.isfinite(CD)).astype(np.int8);v=np.where(np.isfinite(d),np.where(d<cik,-1.0,d),-1.0);return a,v,d
RL=dict(kilit=1)
if __name__=='__main__':
    a0,v0,d0=kur(G);print('DUZELTILMIS TABAN YENI',med(KL,a0,v0,d=D4),'BUGUN',med(RL,None,None,d=D4))
    # A3: raporlar 20 seans (28 gun) gec bilinse
    A['giris']=A.giris.astype('datetime64[ns]');G['giris']=G.giris.astype('datetime64[ns]');X=A[['t','giris']+OL].sort_values('giris');g=G[['t','giris','i','j','lk']].copy();g['q']=g.giris-pd.Timedelta(days=28);g['sira']=np.arange(len(g));g=g.sort_values('q')
    L_=pd.merge_asof(g,X.rename(columns={'giris':'q'}),on='q',by='t',tolerance=pd.Timedelta(days=15)).sort_values('sira');a,v,_=kur(L_);print('A3 raporlar 20 seans gec: YENI',med(KL,a,v,d=D4),flush=True)
    g['q']=g.giris-pd.Timedelta(days=84);L2=pd.merge_asof(g.sort_values('q'),X.rename(columns={'giris':'q'}),on='q',by='t',tolerance=pd.Timedelta(days=15)).sort_values('sira');a,v,_=kur(L2);print('   (bilgi) 60 seans gec:',med(KL,a,v,d=D4),flush=True)
    # A5 likidite
    VOL=np.load(Y+'p4.npz')['VOL'].astype(float);var=np.isfinite(VOL)&np.isfinite(cfD);print('bugunku likidite esigini gecen pay, yillar',{y:round(float(LK[idx.year==y].sum()/var[idx.year==y].sum()),2) for y in range(2015,2027)})
    sr=pd.DataFrame(np.where(var,VOL,np.nan)).rank(axis=1,pct=True).values
    tf=pd.read_csv('/home/claude/ikarus-motor/data/tufe.csv');tf.columns=['g','v'];cp=pd.Series(tf.v.astype(float).values,index=pd.to_datetime(tf.g)+pd.DateOffset(months=2)).reindex(idx,method='ffill').bfill().values;es=15e6*cp/cp[-1]
    for ad,lk in (('yalniz gecmis hacim: hacimde ust %60',sr>.4),('sert: ust %40',sr>.6),('sert: reel 15 mn TL',VOL>=es[:,None])):
        W=A.copy();W=W[lk[W.i,W.j]&(W.yas<=200)];a,v,_=kur(W,lk);b=(AL.astype(bool)&lk).astype(np.int8);print('A5',ad,'YENI',med(KL,a,v,d=D4),'BUGUN',med(RL,b,None,d=D4),flush=True)
    lkS=VOL>=es[:,None];W=A[lkS[A.i,A.j]&(A.yas<=200)]
    print('A7 batma yilda %2, -%70: YENI',med({**KL,'bat_p':.02,'bat_k':.7},a0,v0,d=D4),'BUGUN',med({**RL,'bat_p':.02,'bat_k':.7},None,None,d=D4))
    # B5 hepsi birden
    SP0=SP.copy();ort.SP=SP*2;a,v,_=kur(W,lkS);kt=dict(bat_p=.02,bat_k=.7);sh=lambda m:np.vstack([np.zeros((1,m.shape[1]),m.dtype),m[:-1]]);b=(AL.astype(bool)&lkS).astype(np.int8)
    print('B5 kotumser hepsi: YENI',med({**KL,**kt},sh(a),v,d=D4),'BUGUN',med({**RL,**kt},sh(b),None,d=D4),'BIST',round(bist(5),2));ort.SP=SP0

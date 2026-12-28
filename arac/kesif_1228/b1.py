from a3 import *
import ort
ort.C=np.ascontiguousarray(CD);a0,v0,d0=kur(G)
O=pd.read_pickle(Y+'O.pkl.gz');O=O.drop_duplicates(['t','donem']);
for c in ('sue_faal','sue_nk','F','roe','nk_ttm','fk_ttm','fnakit_ttm','netborc','favok_ttm','oz'): O[c]=pd.to_numeric(O[c],errors='coerce')
O['q']=O.donem.str[:4].astype(int)*4+O.donem.str[5:].astype(int)//3-1;O=O.sort_values(['t','q']);O['sf1']=O.groupby('t').sue_faal.shift(1).where(O.groupby('t').q.shift(1)==O.q-1)
g=np.zeros(CD.shape);pv=pd.DataFrame(CD).ffill().values;g[1:]=np.nan_to_num(CD[1:]/pv[:-1]-1);TAV=pd.DataFrame((g>=.095).astype(float)).rolling(60,min_periods=1).sum().values
SG=pd.DataFrame(np.where(np.isfinite(CD),g,np.nan)).rolling(60,min_periods=40).std().values;SGR=pd.DataFrame(np.where(LK,SG,np.nan)).rank(axis=1,pct=True).values;YAS=np.cumsum(np.isfinite(CD),0)
def ekle(W):
    k=['nk_ttm','fk_ttm','fnakit_ttm','netborc','favok_ttm','sf1'];W=W.drop(columns=[c for c in k if c in W]).merge(O[['t','donem']+k].rename(columns={'donem':'bdonem'}),on=['t','bdonem'],how='left')
    for c in ('F','sue_nk','sue_faal','satis_reel','k_marj','oz','pddd','roe'): W[c]=pd.to_numeric(W[c],errors='coerce')
    i,j=W.i.values,W.j.values;W['sira']=d0[i,j];W['zx']=cfD[i,j]/HD[i,j];W['tav']=TAV[i,j];W['sgr']=SGR[i,j];W['yasg']=YAS[i,j];W['mcap']=W.pddd*W.oz
    b=W.netborc/W.favok_ttm
    W['Q1 net kar > 0']=W.nk_ttm>0;W['Q2 faaliyet kari > 0']=W.fk_ttm>0;W['Q3 faaliyet nakdi > 0']=W.fnakit_ttm>0
    W['Q4 net borc/FAVOK <= 3']=(W.netborc<=0)|((W.favok_ttm>0)&(b<=3));W['Q5 net borc <= ozkaynak']=(W.oz>0)&(W.netborc<=W.oz);W['Q6 F-skoru >= 6']=W.F>=6;W['Q7 v3 >= 0,8']=W.v3r>=.8;W['Q8 v3 >= 0,6']=W.v3r>=.6
    W['K1 net ve faaliyet kari birlikte artti']=(W.sue_nk>0)&(W.sue_faal>0);W['K2 reel satis artti']=W.satis_reel>0;W['K3 marj artti']=W.k_marj>0;W['K4 iki ceyrek ust uste faaliyet artisi']=(W.sue_faal>0)&(W.sf1>0)
    W['S1 60 gunde en cok 3 tavan']=W.tav<=3;W['S2 oynaklik ust %10 degil']=W.sgr<=.9;W['S3 PD/DD <= 10']=(W.pddd>0)&(W.pddd<=10);W['S4 en az 1 yillik borsa gecmisi']=W.yasg>=250;W['S5 oynaklik ust %30 degil']=W.sgr<=.7
    n=len(idx)
    for h in (60,120):
        e=i+1;ok=e+h<n;r=np.full(len(W),np.nan);r[ok]=cfD[e[ok]+h,j[ok]]/cfD[e[ok],j[ok]]-1;W[f'r{h}']=r
    mn=np.full(len(W),np.nan);R=pd.DataFrame(cfD[::-1]).rolling(121,min_periods=1).min().values[::-1];ok=i+121<n;mn[ok]=R[i[ok]+1,j[ok]]/cfD[i[ok]+1,j[ok]]-1;W['mn']=mn
    return W
W=ekle(G.copy());KAP=[c for c in W if c[:2] in ('Q1','Q2','Q3','Q4','Q5','Q6','Q7','Q8','K1','K2','K3','K4','S1','S2','S3','S4','S5') and c[2]==' ']
if __name__=='__main__':
    W['ay']=W.giris.dt.to_period('M');
    for h in (60,120): W[f'x{h}']=W[f'r{h}']-W.groupby('giris')[f'r{h}'].transform('mean')
    # 1) zirve sorusu
    M=W[W.giris==W.groupby('ay').giris.transform('min')].copy();iy=pd.concat([M.groupby('giris')[c].rank(pct=True) for c in OL],axis=1);M['iyi']=iy.mean(axis=1).groupby(M.giris).rank(pct=True);M=M[M.iyi>=.8]
    print('IYILESMEDE UST %20 OLAN HISSELER, zirveye uzakliga gore (aylik ornek)');
    for ad,q in (('2015-20',M[M.giris<'2021']),('2021-26',M[M.giris>='2021'])):
        for lo,hi in ((0,.1),(.1,.2),(.2,.35),(.35,.5),(.5,1)):
            u=q[(1-q.zx>=lo)&(1-q.zx<hi+(hi==1))].dropna(subset=['r120']);print(ad,f'zirvenin %{100*lo:.0f}-{100*hi:.0f} altinda n {len(u)} | 60g {100*u.x60.mean():+.1f} 120g piyasaya gore {100*u.x120.mean():+.1f} (ortanca {100*u.x120.median():+.1f}) | artida %{100*(u.r120>0).mean():.0f} | yolda -%30 goren %{100*(u.mn<=-.3).mean():.0f}')
    # 2) elemeler, listedekiler
    L=W[(W.sira>=.9)].copy();L['al']=a0[L.i,L.j]>0;L=L[L.al];print('\nLISTE: hafta basi ortalama',round(L[L.giris>='2021'].groupby('giris').size().mean(),1))
    print('eleme | gecen % | 2021-26: gecen/kalan 120g piyasaya gore (60g fark) | -%30 goren gecen/kalan | 2015-20 ayni')
    for k in KAP:
        o=[]
        for q in (L[L.giris>='2021'],L[L.giris<'2021']):
            q=q.dropna(subset=['r120']);y,z=q[q[k]],q[~q[k]];mm=lambda u,c:100*u.groupby('ay')[c].mean().mean();o.append(f'%{100*len(y)/len(q):.0f} | {mm(y,"x120"):+.1f} / {mm(z,"x120"):+.1f} (60g {mm(y,"x60")-mm(z,"x60"):+.1f}) | %{100*(y.mn<=-.3).mean():.0f} / %{100*(z.mn<=-.3).mean():.0f}')
        print(f'{k:42s} {o[0]} || {o[1]}')
    q=L[(L.t=='TRHOL')];print('\nTRHOL listede:',q[['giris','sira','F','v3r','pddd','tav','sgr','netborc','favok_ttm','nk_ttm']].iloc[::3].head(14).to_string())

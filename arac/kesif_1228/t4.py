import numpy as np,pandas as pd,sys
A=pd.read_pickle('A2.pkl');A=A[A.lk&A.v3r.notna()].copy()
A['ay']=A.giris.dt.to_period('M');ilk=A.groupby('ay').giris.transform('min');M=A[A.giris==ilk].copy();M['yil']=M.giris.dt.year
M['s_v3']=M.v3r
OL=['v3r','sue_nk','sue_faal','satis_reel','roe_ivme','F','roe','fav_get','k_marj','iy4_nk_ttm','iy1_nk_ttm','iy2_nk_ttm','iy4_favok_ttm','iy1_favok_ttm','iy2_favok_ttm','iy4_fk_ttm','iy1_fk_ttm','iy4_fnakit_ttm','iv_faal_m','art_faal','sue_faal_ort2','oz_buyume','satis_buy','marj4','marj1','roe_d','borc_azal','ey','kucuk','m20','m60','m120','m250','zirve','sakin','hacim_art','ucuzP']
def tablo(M,h,ad):
    M=M[M[f'r{h}'].notna()].copy();M['x']=M[f'r{h}']-M.groupby('ay')[f'r{h}'].transform('median');M['xo']=M[f'r{h}']-M.groupby('ay')[f'r{h}'].transform('mean')
    M['b']=(M.groupby('ay')[f'r{h}'].rank(pct=True)>.9).astype(float);o=[]
    for f in OL:
        r=M.groupby('ay')[f].rank(pct=True);w=M[r.notna()].assign(r=r[r.notna()])
        ic=w.groupby('ay').apply(lambda g:g.r.corr(g[f'r{h}'].rank()) if len(g)>30 else np.nan,include_groups=False).dropna()
        u=w[w.r>.8].groupby('ay').xo.mean();a=w[w.r<=.2].groupby('ay').xo.mean();bu=w[w.r>.8].groupby('ay').b.mean()/w.groupby('ay').b.mean()
        yy=u.groupby(u.index.year).mean();o.append((f,ic.mean(),ic.mean()/ic.std()*np.sqrt(len(ic)/(h/21)) if len(ic)>5 else np.nan,100*u.mean(),100*a.mean(),bu.mean(),*[100*yy.get(y,np.nan) for y in sorted(set(M.yil))]))
    print(f'\n== {ad}, {h} seans. IC | ~t | ust %20 - ortalama | alt %20 | buyuk kazanan katsayisi | yillar (ust %20)');print(pd.DataFrame(o,columns=['olcu','IC','t','ust','alt','kazanan',*[str(y) for y in sorted(set(M.yil))]]).round(2).sort_values('ust',ascending=False).to_string(index=False))
y=M[M.giris>='2021'];tablo(y,120,'BUTUN LIKIT 2021-26');tablo(y[y.v3r>=.8],120,'IYI BILANCO (v3>=.8) 2021-26')

import numpy as np,pandas as pd
def sentetik():
    O=pd.read_pickle('oneri_olcu.pkl');k=pd.read_csv('/home/claude/ikarus-motor/data/kredi_faiz.csv',index_col=0,parse_dates=True)['TP.KTF17'].dropna()
    f={}
    for b in O.bdonem.unique():
        e=pd.Timestamp(int(b[:4]),int(b[5:]),1)+pd.offsets.MonthEnd(0);w=k[(k.index>e-pd.DateOffset(years=1))&(k.index<=e)];f[b]=w.mean() if len(w)>=40 else np.nan
    O['oran']=O.bdonem.map(f);O['sfaiz']=O.fborc*O.oran/100;O['sbay']=np.where(O.kk.isna()|O.sfaiz.isna()|O.nb.isna(),np.nan,((O.kk<1.5*O.sfaiz)&(O.nb>0)).astype(float));return O
if __name__=='__main__':
    O=sentetik();print('oran',{b:round(x,1) for b,x in O.groupby('bdonem').oran.first().items() if b.endswith('12')})
    for b in ('2019/12','2021/12','2025/12','2026/09'):
        x=O[(O.bdonem==b)&O.t.isin(['THYAO','BIMAS','SISE','EREGL','TUPRS','FROTO','ASELS','PETKM','VESTL','TTKOM'])];print(b);print(x.set_index('t')[['fborc','nb','kk','fg','sfaiz','sbay']].div([1e9]*5+[1]).round(1).to_string())
    e=O[(O.bdonem<'2022')&O.fborc.gt(0)&O.fg.gt(0)];o=e.sfaiz/e.fg;print('2015-21 tahmini/aciklanan net faiz gideri: ortanca',round(o.median(),2),'%25-75',o.quantile([.25,.75]).round(2).tolist(),'sira korelasyonu',round(e.sfaiz.corr(e.fg,method='spearman'),2))
    e=O[O.sbay.notna()&O.faizk.notna()&(O.bdonem<'2022')];g=(e.faizk<1.5)&(e.nb>0);print('eski bayrakla uyum 2015-21',pd.crosstab(e.sbay,g).to_dict())
    print('yil bayrak payi %',(100*O.groupby(O.bdonem.str[:4]).sbay.mean()).round().to_dict())

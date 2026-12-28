import pandas as pd,numpy as np
F=pd.read_pickle('aile.pkl');E=F.iloc[0];F=F.iloc[1:];F.index=pd.MultiIndex.from_tuples(list(F.index),names=['p','g','c','t','k','h'])
x=lambda s,a,b:np.exp(s.loc[a:b].sum());bist=dict(zip(range(2015,2027),[None]*12))
print('kural  21-26 | 15-20 | 21,22,23,24,25,26');sh=lambda n,s:print(f'{n:44s} {x(s,2021,2026):5.1f} | {x(s,2015,2020):5.1f} | '+' '.join(f'{100*(np.exp(s[y])-1):+.0f}' for y in range(2021,2027)))
sh('ESKI',E)
for p in ('v3','iyilesme','iyi+zirve 2:1','deger','kalite','iyi+sakin','iyi+ucuz'):
    for h in ('-','v3>=.8'):
        for t in ('-','teknik'):
            for k in ('-','karal'):
                try: sh(f'{p} g.8 c.6 {t} {k} {h}',F.loc[(p,.8,.6,t,k,h)])
                except KeyError: pass
YL=list(range(2015,2027))
def yuru(A,ad,K=1):
    o={}
    for y in range(2018,2027): s=A.loc[:,[c for c in YL if c<y]].sum(axis=1).sort_values(ascending=False).index[:K];o[y]=A.loc[s,y].mean()
    s=pd.Series(o);print(f'{ad:40s} 2018-26 x{np.exp(s.sum()):.1f} 21-26 x{np.exp(s.loc[2021:].sum()):.1f} | 24-26 x{np.exp(s.loc[2024:].sum()):.2f} (eski {x(E,2024,2026):.2f})')
z=[('zirve' in i[0] or 'mom' in i[0]) for i in F.index];z=np.array(z)
for K in (1,10): yuru(F,f'hepsi K{K}',K);yuru(F[~z],f'zirve/momentum YOK K{K}',K);yuru(F[~z&(F.index.get_level_values('t')=='teknik')],f'zirvesiz, teknik SART K{K}',K);yuru(F[~z&(F.index.get_level_values('t')=='-')],f'zirvesiz, tekniksiz K{K}',K)

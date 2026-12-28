from c1 import *
import itertools,warnings;warnings.filterwarnings('ignore')
lg=np.log(np.where(cfD>0,cfD,np.nan))
def mm(a,b): return lg[np.clip(X0.i-b,0,None),X0.j]-lg[np.clip(X0.i-a,0,None),X0.j]
X0['m120']=mm(120,0);X0['m250']=mm(250,20);X0['m60']=mm(60,0);X0['ucuz']=-np.asarray(PC)[X0.i,X0.j];X0['sak']=-SG[X0.i,X0.j]
q=lambda c:rk(c,X0);deg=(q('fav_get')+(1-X0.groupby('giris').pddd.rank(pct=True)))/2;kal=(q('F')+q('roe'))/2;rg=np.random.default_rng(8)
PU={'v3':v3,'iyilesme':har,'deger':deg,'kalite':kal,'zirve':zk,'mom120':q('m120'),'mom250':q('m250'),'sakin':q('sak'),'ucuz bolge':q('ucuz'),'iyi+zirve 2:1':(2*har+zk)/3,'iyi+zirve 1:1':(har+zk)/2,'v3+zirve 2:1':(2*v3+zk)/3,'v3+iyi+zirve':(v3+har+zk)/3,'iyi+mom250':(2*har+q('m250'))/3,'iyi+deger':(har+deg)/2,'iyi+kalite':(har+kal)/2,'iyi+ucuz':(2*har+q('ucuz'))/3,'iyi+sakin':(2*har+q('sak'))/3,'v3+mom120':(2*v3+q('m120'))/3,'kalite+zirve':(kal+zk)/2,'deger+zirve':(deg+zk)/2}
PG={k:gun(s) for k,s in PU.items()};V8=(SK['v3']>=.8)
W0=('2015-01-01','2026-10-30');YL=list(range(2015,2027))
def yillik(kl,a,v,n=30):
    R=kos(kl,(('x',*W0),),n=n,tam=True,al=a,vr=v)[('x',*W0)];o=[]
    for e,_,_,m in R: s=pd.Series(e,idx[m]).groupby(idx[m].year).last();o.append(np.log(s/s.shift(1).fillna(e[0])).values)
    return np.mean(o,0)
AIL={};AIL[('ESKI SISTEM',)]=yillik(RL,AL,VR,100)
for (pn,s),g,c,t,k,h in itertools.product(PG.items(),(.8,.9),(.6,.7),(0,1),(90,1000),(0,1)):
    if h and pn=='v3': continue
    a=OKD&(s>=g)&LK&np.isfinite(CD)
    if t: a=a&TEK
    if h: a=a&V8
    if a[idx>='2015'].sum()<3000: continue
    AIL[(pn,g,c,'teknik' if t else '-','karal' if k==90 else '-','v3>=.8' if h else '-')]=yillik(dict(kilit=1,kar=k),a.astype(np.int8),np.where(np.isfinite(s),np.where(s<c,-1.0,s),-1.0))
F=pd.DataFrame(AIL,index=YL).T;F.to_pickle('aile.pkl');xs_=pd.Series(xu,idx);xs_=xs_[(xs_.index<=W0[1])].groupby(lambda d:d.year).last();B_=np.log(xs_/xs_.shift(1)).loc[YL];E_=F.iloc[0]
print('aile',len(F),'ortalama yillik; 2021-26 toplam x: eski sistem %.1f, BIST %.1f, aile ortancasi %.1f'%(np.exp(E_[2021:].sum() if False else E_.loc[2021:].sum()),np.exp(B_.loc[2021:].sum()),np.exp(F.loc[:,2021:].sum(1).median())))
def yuru(bas,olcut,ad,K=1,aile=F):
    o={};
    for y in range(bas,2027):
        g=aile.loc[:,[c for c in YL if c<y]] if olcut=='tum' else aile.loc[:,[c for c in YL if y-olcut<=c<y]]
        sec=g.sum(1).sort_values(ascending=False).index[:K];o[y]=(aile.loc[sec,y].mean(),sec[0])
    p=lambda a,b:np.exp(sum(o[y][0] for y in range(a,b+1)));r=lambda S,a,b:np.exp(S.loc[a:b].sum())
    print(f'\n{ad}: {bas}-2026 x{p(bas,2026):.1f} (eski {r(E_,bas,2026):.1f}, BIST {r(B_,bas,2026):.1f}) | 2021-26 x{p(2021,2026):.1f} (eski {r(E_,2021,2026):.1f}, BIST {r(B_,2021,2026):.1f})')
    print('   '+' ; '.join(f"{y} {100*(np.exp(v)-1):+.0f} (eski {100*(np.exp(E_[y])-1):+.0f}, B {100*(np.exp(B_[y])-1):+.0f})" for y,(v,_) in o.items()));
    if K==1: print('   secilen: '+' ; '.join(f"{y}: {'/'.join(map(str,n))}" for y,(_,n) in o.items()))
yuru(2018,'tum','S1 gecmisin EN IYI kurali',1);yuru(2018,'tum','S1 gecmisin en iyi 10 kuralinin ortalamasi',10);yuru(2018,3,'S1 son 3 yilin en iyisi',1);yuru(2018,3,'S1 son 3 yilin en iyi 10',10)
# S2
bl=list(itertools.combinations(YL,6));al_,ke,en=0,0,[];FM=F.values
for ic in bl:
    i=[YL.index(y) for y in ic];d=[k for k in range(12) if k not in i];b=FM[:,i].sum(1).argmax();o=FM[:,d].sum(1);en.append((o<o[b]).mean());ke+=o[b]<FM[0,d].sum()
en=np.array(en);print(f'\nS2: {len(bl)} bolme; yarida en iyi olan kural oteki yarida ortancanin altina %{100*(en<.5).mean():.0f}; ortalama yuzdelik %{100*en.mean():.0f}; eski sistemin gerisine dustugu %{100*ke/len(bl):.0f}')
print('\nOzellik bazinda ortalama yillik log getiri (butun aile): 2015-20 | 2021-24 | 2025-26')
D=F.iloc[1:].copy();D.index=pd.MultiIndex.from_tuples([tuple(i) for i in D.index],names=['puan','gir','cik','tek','kar','v3']);z=pd.DataFrame({'15-20':D.loc[:,2015:2020].mean(1),'21-24':D.loc[:,2021:2024].mean(1),'25-26':D.loc[:,2025:2026].mean(1)})
for k in ('puan','tek','kar','v3','gir','cik'): print((100*z.groupby(level=k).mean()).round(0).sort_values('21-24',ascending=False).T.to_string() if k!='puan' else (100*z.groupby(level=k).mean()).round(0).sort_values('21-24',ascending=False).to_string());print()
print('puan x teknik (21-26 ort yillik log):');zz=D.loc[:,2021:2026].mean(1);print((100*zz.groupby(level=['puan','tek']).mean().unstack()).round(0).to_string());zz=D.loc[:,2015:2020].mean(1);print('15-20');print((100*zz.groupby(level=['puan','tek']).mean().unstack()).round(0).to_string())

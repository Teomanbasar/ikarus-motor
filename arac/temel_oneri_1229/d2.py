"""Temel analiz onerileri testi (29 Ara). Tanimlar ve sartlar: claude/temel_oneri_testi_1229.md (getiriden once). python3 d1.py olcu | sayim | karne | portfoy"""
import sys;sys.path.insert(0,'/home/claude/ikarus-motor')
import gzip,json,numpy as np,pandas as pd,warnings;warnings.filterwarnings('ignore')
from ikarus import temel as T,temel_bt2 as B,data as D,portfoy_bt as P
R='/home/claude/ikarus-motor/temel/';SIZ={(2022,12),(2023,3),(2023,6),(2023,9)}
AD=[('cek_sur','Cekirdek kar surprizi',1),('roic','ROIC',1),('droic','ROIC degisimi',1),('nakdon','Nakit donusumu',1),('fcfv','Serbest nakit verimi',1),('dccc','Nakit suresi degisimi',-1),('alsis','Alacak sismesi',-1),('stsis','Stok sismesi',-1),
 ('faizk','Faiz karsilama',1),('refin','Refinansman riski',-1),('ihr','Ihracat payi',1),('dihr','Ihracat payi degisimi',1),('pdart','Karliliga gore PD/DD',-1),('kendi','Kendi gecmisine gore ucuzluk',-1),('dbrut','Brut marj degisimi',1),('kapas','Kaliteli kapasite artisi',1)]
def olculer():
    U=json.load(gzip.open(R+'gecmis_yeni.json.gz'));U={h:{'grup':'XI_29','tab':g['tab']} for h,g in U.items() if g.get('tab')}
    for g in U.values():
        for v in g['tab'].values():
            p=[v.get(k) for k in ('3D','3DA','3DB','3DC')];v['3KK']=None if p[0] is None or p[1] is None and p[2] is None else sum(x or 0 for x in p)
            a,b=v.get('3HC'),v.get('3HB');v['3FG']=None if a is None and b is None else -(a or 0)-(b or 0)
            a,b=v.get('4BD'),v.get('4BC');v['4TS']=None if a is None or b is None else a+b
    m3=D.m3().copy();N=T.ilk_birim(U);cp=B._tufe_ay();rows=[];c9=sum(cp(2023,i) for i in range(1,10))/9;t2=lambda t:{tuple(map(int,k.split('/'))):v for k,v in t.items()}
    for h in U:
        ham,nom=t2(U[h]['tab']),t2(N[h]['tab']);muaf=h in T.TMS29_MUAF
        for d in sorted(ham):
            if d<(2014,3): continue
            tms=d>=(2023,12) and not muaf;yo=esas=None;tab=nom
            if tms:
                tab,yo=B.birim_tablo(ham,nom,d,cp);esas=(lambda dd,a_=tab,b_=yo:(nom,{}) if dd<(2023,12) else None if dd==(2023,12) else (a_,b_))
            alt={k:v for k,v in tab.items() if k<=d};d1=(d[0]-1,d[1]);kiyas=(not tms or d[1]==12 or d1>=(2024,3)) and d1 in alt
            tt=lambda k,e=d:T._ttm(alt,e,k);b=alt.get(d,{});b1=alt.get(d1,{}) if kiyas else {};r={'t':h,'bdonem':f'{d[0]}/{d[1]:02d}'}
            if not (b.get('1BL') or 0)>0: b={}
            if not (b1.get('1BL') or 0)>0: b1={}
            kk,kk1=tt('3KK'),tt('3KK',d1) if kiyas else None;s,s1=tt('3C'),tt('3C',d1) if kiyas else None
            nb=lambda x:None if not x or x.get('2N') is None else (x.get('2AA') or 0)+(x.get('2BA') or 0)-(x.get('1AA') or 0)-(x.get('1AB') or 0)
            def roic(x,k):
                q=nb(x);v=None if q is None else x['2N']+q;return k/v if k is not None and v and v>0 else None
            r['kk']=kk;r['nb']=nb(b);r['roic']=roic(b,kk);a=roic(b1,kk1);r['droic']=None if None in (r['roic'],a) else r['roic']-a
            fa,am,cf,cx=tt('3DF'),tt('4B'),tt('4C'),tt('4CAI');fv=None if None in (fa,am) else fa+am;r['favok']=fv
            r['nakdon']=cf/fv if cf is not None and fv and fv>0 else None;r['fcf']=None if None in (cf,cx) else cf+cx;r['cf']=cf
            nk=tt('3Z');v0,v1=b.get('1BL'),b1.get('1BL');r['tahak']=(nk-cf)/((v0+v1)/2) if None not in (nk,cf,v0,v1) else None
            sm=lambda k:None if None in (s,k) or s<=0 else s-(0 if k is None else k)
            def ccc(x,s_,br):
                if not x or None in (s_,br) or s_<=0 or s_-br<=0 or x.get('1AC') is None: return None
                m=s_-br;return 365*((x.get('1AF') or 0)/m+x['1AC']/s_-(x.get('2AAGAA') or 0)/m)
            br,br1=tt('3D'),tt('3D',d1) if kiyas else None;c0,c1=ccc(b,s,br),ccc(b1,s1,br1);r['dccc']=None if None in (c0,c1) else c0-c1
            sg=s/s1 if s and s1 and s>0 and s1>0 else None
            for k,kod in (('alsis','1AC'),('stsis','1AF')):
                x,y=b.get(kod),b1.get(kod);r[k]=x/y-sg if sg and x is not None and y and y>0.01*(s1 or 1) else None
            fg=tt('3FG');r['fg']=fg;r['faizk']=None if None in (kk,fg) else (1e6 if fg<=0 else kk/fg)
            q=None if not b or fv is None else (b.get('1AA') or 0)+(b.get('1AB') or 0)+fv;r['refin']=None if q is None else ((b.get('2AA') or 0)/q if q>0 else (1e6 if (b.get('2AA') or 0)>0 else None))
            i0=lambda e:(lambda a,c:a/c if a is not None and c and c>0 and -0.01<=a/c<=1.01 else None)(tt('4BD',e),tt('4TS',e))
            r['ihr']=i0(d);a=i0(d1) if kiyas else None;r['dihr']=None if None in (r['ihr'],a) else r['ihr']-a
            r['dbrut']=None if None in (br,br1,sg) else br/s-br1/s1
            sa=lambda x,y:None if not x or not y or y<=0 or x.get('1AC') is None else ((x.get('1AF') or 0)+x['1AC'])/y
            a,c=sa(b,s),sa(b1,s1);r['dsa']=None if None in (a,c) else a-c
            m=T._m3_oran(m3,d,d1);yg=1.0 if not tms else (yo.get((d,'g'),1.)/yo.get((d1,'g'),1.));y0,y1=b.get('1BG'),b1.get('1BG');mg=y0/y1 if y0 and y1 and y1>0 else None
            r['capam']=-cx/am if None not in (cx,am) and am>0 else None;r['mdvx']=None if not mg or not m else mg/(m*yg)-1
            try:
                w={k:{**v,'3DF':v.get('3KK'),'3Z':None} for k,v in tab.items()};wn={k:{**v,'3DF':v.get('3KK'),'3Z':None} for k,v in nom.items()}
                if tms:
                    es=(lambda dd,a_=w,b_=yo:(wn,{}) if dd<(2023,12) else None if dd==(2023,12) else (a_,b_));z=T.isaretler({**w,'_c912':cp(2023,12)/c9} if d==(2023,12) else w,m3,d,yo,es)
                else: z=T.isaretler(w,m3,d)
                r['cek_sur']=z.get('sue_faal')
            except Exception as e: r['cek_sur']=None;r['hata']=repr(e)[:80]
            rows.append(r)
    O=pd.DataFrame(rows);O.to_pickle('oneri_olcu.pkl');print(O.shape,'hata',O.get('hata',pd.Series(dtype=str)).value_counts().head().to_dict())
    y=O.bdonem.str[:4].astype(int);print((100*O.drop(columns=['t','bdonem']).notna().groupby(y).mean()).round(0).T.to_string());print(O.describe(percentiles=[.05,.5,.95]).T.round(3).to_string())
def panel():
    from ort import idx,kol,C,LK,Y
    A=pd.read_pickle(Y+'A.pkl.gz');A=A[A.t.isin(kol)].merge(pd.read_pickle('oneri_olcu.pkl'),on=['t','bdonem'],how='left');z=pd.Index(kol);A['i']=idx.get_indexer(A.giris);A['j']=z.get_indexer(A.t);A=A[(A.i>=0)&A.v3r.notna()].copy()
    num=[c for c in A if c not in ('t','giris','bilgi','bdonem','gercek','hata')];A[num]=A[num].apply(pd.to_numeric,errors='coerce').astype(float).replace([np.inf,-np.inf],np.nan);A['i']=A.i.astype(int);A['j']=A.j.astype(int)
    A['lk']=(LK&np.isfinite(C))[A.i,A.j]&((A.giris-A.bilgi).dt.days<=200).values;A.loc[~(A.oz>0),['roe','roe_ivme']]=np.nan
    mc=A.pddd*A.oz;fd=mc+A.nb;A['fcfv']=(A.fcf/fd).where(fd>0);A['nkk']=np.where(A.favok>0,fd/A.favok,np.nan)
    il=A[A.groupby(['t','bdonem']).giris.transform('min')==A.giris].sort_values(['t','giris']);g={t:(x.giris.values,x.nkk.values) for t,x in il.groupby('t')};o=np.full(len(A),np.nan);tv,gv,nv=A.t.values,A.giris.values,A.nkk.values
    for n in range(len(A)):
        if nv[n]==nv[n]:
            a,b=g[tv[n]];w=b[a<gv[n]][-16:];w=w[np.isfinite(w)]
            if len(w)>=8 and w.std()>0: o[n]=(nv[n]-np.median(w))/w.std()
    A['kendi']=o;A['pdart']=np.nan
    L=A[A.lk&(A.pddd>0)&A.roe.notna()]
    def art(x):
        if len(x)<30: return pd.Series(np.nan,x.index)
        y=np.log(x.pddd);r=x.roe.clip(*x.roe.quantile([.02,.98]));k=np.polyfit(r,y,1);return y-np.polyval(k,r)
    A.loc[L.index,'pdart']=pd.concat([art(x) for _,x in L.groupby('giris')])
    tms=(A.bdonem>='2022/12')&~A.t.isin(T.TMS29_MUAF);A.loc[tms,'faizk']=np.nan   # 29 Ara denetim: 3HC'ye parasal kazanc karisiyor
    rq=lambda c:A[c].where(A.lk).groupby(A.giris).rank(pct=True)
    A['kapas']=np.where(A[['roic','capam','mdvx']].isna().any(axis=1),np.nan,((rq('roic')>.5)&(A.capam>1.5)&(A.mdvx>0)).astype(float))
    A['b1']=(A.kk<0);A['b2']=(A.faizk<1.5)&(A.nb>0);A['b3']=(A.cf<0)&(rq('tahak')>.9);A['b4']=(rq('dbrut')<=.2)&(rq('dsa')>.8);A['bay']=A.b1|A.b2|A.b3|A.b4
    sek=dict(zip(D.bist_list()['ticker'],D.bist_list()['sektor']));A['sek']=A.t.map(sek).fillna('?');Q=A[A.lk];s=lambda c,y=1:(y*Q[c]).groupby(Q.giris).rank(pct=True)
    def hib(c,y):
        g=(y*Q[c]).groupby([Q.giris,Q.sek]);w=g.rank(pct=True).where(g.transform('count')>=5);e=s(c,y);return (.5*e+.5*w).where(w.notna(),e)
    ort=lambda L:(lambda X:X.mean(axis=1).where(X.notna().sum(axis=1)>=2))(pd.concat(L,axis=1))
    h=ort([s('cek_sur'),s('droic'),s('dbrut'),s('dihr')]);k=ort([s('roic'),s('tahak',-1),s('nakdon'),s('dccc',-1),s('faizk')]);v=ort([hib('fcfv',1),hib('pdart',-1),hib('kendi',-1)])
    A['yp']=((h+k+v)/3).groupby(Q.giris).rank(pct=True);return A
def karne(kapsam):
    from ort import idx,kol,C,LK,Y
    A=panel();n_=len(idx);Cv=C;Cf=pd.DataFrame(C).ffill(limit=10).values;LQ=LK&np.isfinite(C);MM=AD+[('sue_nk','[kontrol] net kar surprizi',1),('v3r','[kiyas] bugunku puan',1),('yp','[P2] onerilen puan',1)]
    ev=A[(A.groupby(['t','bdonem']).giris.transform('min')==A.giris)&(A.giris>='2014-12-29')&(A.gercek==True)&A.lk&((A.giris-A.bilgi).dt.days<=10)].copy();ev=ev[ev.i+1<n_];q_=lambda x:x.year*4+(x.month-1)//3
    ev['cq']=[q_(idx[i+1]) for i in ev.i];ev=ev[ev.cq>=8060];son=pd.Series(np.arange(n_),index=[q_(x) for x in idx]).groupby(level=0).max();ev=ev[ev.cq.isin({q for q,i in son.items() if n_-1-i>=120})];ev=ev[np.isfinite(Cv[ev.i+1,ev.j])].copy()
    gr={i:a for i,a in A[A.lk&A.i.isin(set(ev.i))].groupby('i')};dn=lambda q:0 if q<8072 else 1 if q<8084 else 2 if q<8100 else 3
    for E_ in 'AB':
        for k,_,y in MM: ev[E_+k]=np.nan
    J={(i,t):n for n,(i,t) in zip(ev.index,zip(ev.i,ev.t))}
    U={(E_,k):np.full(0,0) for E_ in 'AB' for k,_,_ in MM};D_={}
    for i,a in gr.items():
        for E_,w in (('A',a),('B',a[a.v3r>=.8])):
            for k,_,y in MM:
                u=w[k].values*1.0 if k=='kapas' else P.karne_yuzdelik(y*w[k].values)
                for t,x in zip(w.t.values,u): D_[(E_,k,i,t)]=x
    for E_ in 'AB':
        for k,_,_ in MM:
            x=np.array([D_.get((E_,k,i,t),np.nan) for i,t in zip(ev.i,ev.t)]);ev['u'+E_+k]=x
            ev[E_+k]=np.where(x!=x,np.nan,np.where(x==1,1,-1)) if k=='kapas' else np.where(x>2/3,1,np.where(x<1/3,-1,np.where(np.isfinite(x),0,np.nan)))
    ev['B']=ev.v3r>=.8;print('olay',len(ev),'B',ev.B.sum())
    if not kapsam:
        for h in (60,120):
            md={i:np.nanmedian((Cf[i+1+h]/Cv[i+1]-1)[LQ[i]]) for i in ev.i.unique()};bo={i:np.nanmean((Cf[i+1+h]/Cv[i+1]-1)[a[a.v3r>=.8].j.values]) if (a.v3r>=.8).any() else np.nan for i,a in gr.items()}
            r=Cf[ev.i+1+h,ev.j]/Cv[ev.i+1,ev.j]-1;ev[f'X{h}']=r-np.array([md[i] for i in ev.i]);ev[f'Y{h}']=r-np.array([bo[i] for i in ev.i])
        ev=ev[ev.X60.notna()&ev.X120.notna()].copy()
    or_=lambda w,c:w.groupby(['cq','t'])[c].mean().groupby(level=0).mean();pp=lambda v:' -  ' if v!=v else f'{100*v:+.1f}'
    def kos(ev,yaz=True):
        S={}
        for E_ in 'AB':
            W0=ev if E_=='A' else ev[ev.B]
            for k,ad,_ in MM:
                c=E_+k;w=W0[W0[c].notna()];g=w.groupby('cq').size()/W0.groupby('cq').size();ku=w[w[c]==1].groupby('cq').t.nunique();ka=w[w[c]==-1].groupby('cq').t.nunique();q=[x for x in sorted(W0.cq.unique()) if ku.get(x,0)>=5 and ka.get(x,0)>=5 and g.get(x,0)>=.5];n=[sum(dn(x)==p for x in q) for p in range(4)]
                o={'q':q,'n':n,'yet':len(q)>=24 and min(n)>=4,'ad':ad,'dolu':W0[c].notna().mean()};S[(E_,k)]=o
                if kapsam: continue
                W=W0[W0.cq.isin(q)];u,a=W[W[c]==1],W[W[c]==-1];o['nu']=len(u);o['na']=len(a)
                for h in (60,120):
                    f=or_(u,f'X{h}')-or_(a,f'X{h}');o[f'o{h}'],o[f't{h}'],o[f'p{h}']=P.karne_nw(f);o[f'd{h}']=[f[[x for x in f.index if dn(x)==p]].mean() for p in range(4)];o[f'y{h}']=or_(u.dropna(subset=[f'Y{h}']),f'Y{h}').mean()
                    ic=W.dropna(subset=['u'+c,f'X{h}']).groupby('cq').apply(lambda x:x['u'+c].corr(x[f'X{h}'],method='spearman'));o[f'ic{h}']=ic.mean();o[f'ict{h}']=ic.mean()/ic.std()*np.sqrt(len(ic)) if len(ic)>3 else np.nan
        return S
    S=kos(ev)
    if kapsam:
        for (E_,k),o in S.items(): print(E_,f"{o['ad']:30s} ceyrek {len(o['q']):2d} {o['n']} dolu %{100*o['dolu']:.0f} {'yeterli' if o['yet'] else 'YETERSIZ'}")
        b=ev[ev.B];print('bayrak payi A/B %:',{c:(round(100*ev[c].mean(),1),round(100*b[c].mean(),1)) for c in ('b1','b2','b3','b4','bay')});print('yp ile v3r korelasyon',ev[['yp','v3r']].corr().iloc[0,1].round(2));return
    an=[(E_,k) for E_ in 'AB' for k,_,_ in AD];ph={a:S[a]['p60'] if S[a]['yet'] and S[a]['p60']==S[a]['p60'] else 1. for a in an};us=0;HP={}
    for r_,a in enumerate(sorted(an,key=lambda a:ph[a])): us=max(us,min(1.,ph[a]*(len(an)-r_)));HP[a]=us
    S2=kos(ev[~ev.bdonem.isin(['2022/12','2023/03','2023/06','2023/09'])])
    print('evren olcu | ceyrek | 60g 120g | t60 | Holm | donem60 ; donem120 | ustB | IC60 (t) IC120 | 2023siz 60 120 | karar')
    for (E_,k),o in S.items():
        ref=(E_,k) not in HP;ned=[] if o['yet'] else ['veri yetersiz']
        if o['yet']:
            if not(o['o60']>0 and o['o120']>0): ned.append('fark')
            if sum(a>0 and b>0 for a,b in zip(o['d60'],o['d120']))<3: ned.append('donem')
            if not(o['d60'][3]>=0 and o['d120'][3]>=0): ned.append('2025-26')
            if not ref and HP[(E_,k)]>.05: ned.append('Holm')
            if E_=='B' and not(o['y60']>0 and o['y120']>0): ned.append('butun B')
        s=S2[(E_,k)];print(f"{E_} {o['ad']:30s} | {len(o['q']):2d} | {pp(o['o60'])} {pp(o['o120'])} | {o['t60']:+.2f} | {'-' if ref else format(HP[(E_,k)],'.3f')} | {' '.join(map(pp,o['d60']))} ; {' '.join(map(pp,o['d120']))} | {pp(o['y60'])} {pp(o['y120'])} | {o['ic60']:+.3f} ({o['ict60']:+.1f}) {o['ic120']:+.3f} | {pp(s['o60'])} {pp(s['o120'])} | {'GECTI' if not ned else 'gecmedi: '+', '.join(ned)}")
    print('\nKIRMIZI BAYRAK: bayrakli - bayraksiz (n bayrakli) 60 / 120 ; donemler 120')
    for E_,W in (('A',ev),('B',ev[ev.B])):
        for c in ('b1','b2','b3','b4','bay'):
            o=[]
            for h in (60,120):
                u,a=or_(W[W[c]],f'X{h}'),or_(W[~W[c]],f'X{h}');f=(u-a).dropna();m,t,_=P.karne_nw(f);o.append((m,t,[f[[x for x in f.index if dn(x)==p]].mean() for p in range(4)]))
            print(E_,c,int(W[c].sum()),'/',len(W),'|',pp(o[0][0]),f'(t {o[0][1]:+.1f})',pp(o[1][0]),f'(t {o[1][1]:+.1f}) ;',' '.join(map(pp,o[1][2])))
def portfoy():
    from c1 import OKD,CD,TEK,AL,VR,LK,idx,kol,kos,RL,DON,xu,cfD
    A=panel();g=A[A.lk];san=np.isin(kol,A.t.unique());V=np.asarray(VR)
    def gun(c):
        X=np.full(CD.shape,np.nan);X[g.i.values,g.j.values]=g[c].values.astype(float);return pd.DataFrame(X).ffill(limit=8).values
    BY=gun('bay')==1;N=gun('yp');A0=np.asarray(AL).astype(bool);rk_=lambda c:gun('_'+c)
    for c in ('sue_nk','sue_faal'): g['_'+c]=g.groupby('giris')[c].rank(pct=True)
    KT=(rk_('sue_nk')<=.2)&(rk_('sue_faal')<=.2);v3=gun('v3r');yk=TEK&LK&np.isfinite(CD)&~KT&(v3>=.8);m=idx>='2015';print('kontrol: v3 ile yeniden kurulan AL',(yk&san)[m].sum(),'gercek',(A0&san)[m].sum(),'ortak',(yk&A0&san)[m].sum())
    AN=np.where(san,TEK&LK&np.isfinite(CD)&~KT&(N>=.8),A0);VN=np.where(san,np.where(np.isfinite(N)&~KT&(N>=.6),N,-1.),V);ko={'B':(A0,V),'P1':(A0&~BY,V),'P2':(AN,VN),'P3':(AN&~BY,VN)}
    P1_=lambda a:np.vstack([np.zeros((1,a.shape[1]),bool),a[:-1]]);W={}
    from ikarus import data as D_
    tf=D_.tufe(update=False);cp=pd.Series(tf.astype(float).values,index=pd.to_datetime(tf.index)+pd.DateOffset(months=2)).reindex(idx,method='ffill').bfill().values;VOL=np.load('/home/claude/kesif/panel/p4.npz')['VOL'].astype(float);LS=VOL>=(15e6*cp/cp[-1])[:,None]
    import ort
    def kotu(a,v):
        s=ort.SP;ort.SP=np.ascontiguousarray(s*2)
        try: return kos({**RL,'bat_p':.02,'bat_k':.70},(5,),al=P1_(a&LS).astype(np.int8),vr=np.ascontiguousarray(v))[5]
        finally: ort.SP=s
    for n,(a,v) in ko.items():
        a=a.astype(np.int8);v=np.ascontiguousarray(v);W[n]={d:kos(RL,(d,),al=a,vr=v,tam=True)[d] for d in range(7)};W[n]['k']=kotu(a.astype(bool),v)
        k=pd.concat([pd.DataFrame({'j':i['j'],'l':np.log1p(np.clip(i['get'],-.999,None))}) for _,_,i,_ in W[n][5]]);W[n]['t5']=list(k.groupby('j').l.sum().sort_values(ascending=False).index[:5])
    son=lambda n,d:np.array([e[-1]/e[0] for e,*_ in W[n][d]]);dd=lambda n,d:100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,*_ in W[n][d]])
    def yil(n):
        o=[]
        for e,_,_,mm in W[n][5]: s=pd.Series(e,idx[mm]).groupby(idx[mm].year).last();o.append(np.log(s/s.shift(1).fillna(e[0])))
        return pd.DataFrame(o)
    bi=[xu[q[-1]]/xu[q[0]] for q in (np.where((idx>=a)&(idx<=b))[0] for _,a,b in DON)];print('BIST',[round(x,2) for x in bi]);Yb=yil('B');med=np.median
    for n in ko:
        a=ko[n][0];m5=idx>='2021';print(f"\n{n}: aday/gun {a[m5].sum(1).mean():.1f} | "+' '.join(f'{DON[d][0]} x{med(son(n,d)):.2f}' for d in range(7))+f" | kotu%10 {np.percentile(son(n,5),10):.1f} | dusus 21-26 {dd(n,5):.0f} 15-20 {dd(n,6):.0f} | yillar "+' '.join(f'{100*np.expm1(x):+.0f}' for x in yil(n).median()))
        if n=='B': continue
        o=[med(son(n,d))/med(son('B',d)) for d in range(4)];h=W[n]['t5'];h1=med(kos(RL,(5,),al=ko[n][0].astype(np.int8),vr=np.ascontiguousarray(ko[n][1]),haric=h)[5]);h0=med(kos(RL,(5,),al=A0.astype(np.int8),haric=h)[5]);F=(yil(n)-Yb).median();eb=F.idxmax();q=np.exp(F.drop(eb).sum());dx=[dd(n,x)-dd('B',x) for x in (5,6)];kz=int((son(n,5)>son('B',5)).sum());R_=med(son(n,5))/med(son('B',5))
        st=[(R_>=1.1,f'1 oran {R_:.3f}'),(min(o)>=1,'2 donem '+' / '.join(f'{x:.2f}' for x in o)),(kz>=150,f'3 kura {kz}'),(h1/h0>1,f"4 ilk5siz {h1:.1f}/{h0:.1f} ({','.join(kol[j] for j in h)})"),(q>1,f'5 en iyi yil {eb} haric {q:.3f}'),(max(dx)<=2,f'6 dusus {dx[0]:+.1f} / {dx[1]:+.1f}'),(med(W[n]['k'])>max(med(W['B']['k']),bi[5]),f"7 kotumser {med(W[n]['k']):.2f} / {med(W['B']['k']):.2f}")]
        print('   '+' ; '.join(f"{b} {'TAMAM' if a else 'KALDI'}" for a,b in st)+f"  => {'GECTI' if all(x[0] for x in st) else 'KALDI'}")

def hazir():
    A=panel();Q=A[A.lk].copy();r=lambda c,y=1:(y*Q[c]).groupby(Q.giris).rank(pct=True)
    H=[r('sue_nk'),r('sue_faal'),r('satis_reel'),r('roe_ivme')];K=[r('F'),r('roe')];Dg=[r('fav_get'),r('pddd',-1)]
    return A,Q,r,H,K,Dg
def birles(Q,H,K,Dg):
    m=lambda L,n:(lambda X:X.mean(axis=1).where(X.notna().sum(axis=1)>=n))(pd.concat(L,axis=1))
    X=pd.concat([m(H,2),m(K,1),m(Dg,1)],axis=1);return X.mean(axis=1).where(X.notna().sum(axis=1)>=2)
def kontrol():
    A,Q,r,H,K,Dg=hazir();y=birles(Q,H,K,Dg).groupby(Q.giris).rank(pct=True);print('v3 yeniden kurma: korelasyon %.4f, ort fark %.4f, >=.8 ortak %.3f'%(y.corr(Q.v3r),(y-Q.v3r).abs().mean(),((y>=.8)&(Q.v3r>=.8)).sum()/(Q.v3r>=.8).sum()))
YER={'H':['cek_sur','droic','dbrut','dihr'],'K':['roic','tahak','nakdon','dccc','faizk','refin','alsis','stsis','ihr','kapas'],'D':['fcfv','pdart','kendi']};YON={k:y for k,_,y in AD};YON['tahak']=-1;ADI={k:a for k,a,_ in AD};ADI['tahak']='Tahakkuk'
def ortam():
    from c1 import OKD,CD,TEK,AL,VR,LK,idx,kol,kos,RL,DON,xu
    A,Q,r,H,K,Dg=hazir();san=np.isin(kol,A.t.unique());V=np.asarray(VR);A0=np.asarray(AL).astype(bool);oi,oj=Q.i.values,Q.j.values
    def gun(v):
        X=np.full(CD.shape,np.nan);X[oi,oj]=np.asarray(v,float);return pd.DataFrame(X).ffill(limit=8).values
    KT=(gun(r('sue_nk'))<=.2)&(gun(r('sue_faal'))<=.2);TB=TEK&LK&np.isfinite(CD)&~KT
    def kur(y,g=.8,c=.6,t=True):
        N=gun(y);return np.where(san,(TB if t else LK&np.isfinite(CD)&~KT&OKD)&(N>=g),A0),np.where(san,np.where(np.isfinite(N)&~KT&(N>=c),N,-1.),V)
    import ort;tf=D.tufe(update=False);cp=pd.Series(tf.astype(float).values,index=pd.to_datetime(tf.index)+pd.DateOffset(months=2)).reindex(idx,method='ffill').bfill().values;VOL=np.load(ort.Y+'p4.npz')['VOL'].astype(float);LS=VOL>=(15e6*cp/cp[-1])[:,None]
    k_=lambda a,v,ds,**kw:kos(RL,ds,al=np.ascontiguousarray(a.astype(np.int8)),vr=np.ascontiguousarray(v),**kw)
    def kotu(a,v):
        s=ort.SP;ort.SP=np.ascontiguousarray(s*2);b=a&LS;b=np.vstack([np.zeros((1,b.shape[1]),bool),b[:-1]])
        try: return np.median(kos({**RL,'bat_p':.02,'bat_k':.70},(5,),al=b.astype(np.int8),vr=np.ascontiguousarray(v))[5])
        finally: ort.SP=s
    def yil(R):
        o=[]
        for e,_,_,mm in R: s=pd.Series(e,idx[mm]).groupby(idx[mm].year).last();o.append(np.log(s/s.shift(1).fillna(e[0])))
        return pd.DataFrame(o)
    dd=lambda R:100*np.median([1-(e/np.maximum.accumulate(e)).min() for e,*_ in R]);med=np.median
    def al5(a,v): 
        R=k_(a,v,(5,),tam=True)[5];k=pd.concat([pd.DataFrame({'j':i['j'],'l':np.log1p(np.clip(i['get'],-.999,None))}) for _,_,i,_ in R]);return R,list(k.groupby('j').l.sum().sort_values(ascending=False).index[:5])
    B={'d':k_(A0,V,(0,1,2,3,5,6))};B['R'],_=al5(A0,V);B['dd']=dd(B['R']);B['dd6']=dd(k_(A0,V,(6,),tam=True)[6]);B['y']=yil(B['R']);B['k']=kotu(A0,V);bi=[xu[q[-1]]/xu[q[0]] for q in (np.where((idx>=a)&(idx<=b))[0] for _,a,b in DON)]
    print('B',{DON[d][0]:round(med(B['d'][d]),2) for d in B['d']},'dusus',round(B['dd']),round(B['dd6']),'kotumser',round(B['k'],2),flush=True);m5=idx>='2021'
    def rapor(ad,a,v,es=None):
        d=k_(a,v,(0,1,2,3,5,6));R,h=al5(a,v);o=[med(d[x])/med(B['d'][x]) for x in range(4)];h1=med(k_(a,v,(5,),haric=h)[5]);h0=med(k_(A0,V,(5,),haric=h)[5]);F=(yil(R)-B['y']).median();eb=F.idxmax();q=np.exp(F.drop(eb).sum());x5,x6=dd(R)-B['dd'],dd(k_(a,v,(6,),tam=True)[6])-B['dd6'];kz=int((d[5]>B['d'][5]).sum());r5=med(d[5])/med(B['d'][5]);kt=kotu(a,v)
        st=[r5>=1.1,min(o)>=1,kz>=150,h1/h0>1,q>1,max(x5,x6)<=2,kt>max(B['k'],bi[5])]+([r5>es] if es else [])
        print(f"{ad:30s} 21-26 x{med(d[5]):5.1f} ({r5:.2f}) 15-20 x{med(d[6]):.1f} | "+' '.join(f'{x:.2f}' for x in o)+f" | kura {kz} | ilk5siz {h1/h0:.2f} | {eb} haric {q:.2f} | dusus {x5:+.0f}/{x6:+.0f} | kotumser {kt:.1f} | aday {a[m5].sum(1).mean():.1f} | sart {''.join('+' if s else '-' for s in st)} {sum(st)}/{len(st)}"+(' GECTI' if all(st) else ''),flush=True);return r5
    return dict(A=A,Q=Q,r=r,H=H,K=K,D=Dg,kur=kur,rapor=rapor,k_=k_,B=B,gun=gun,med=med,idx=idx,A0=A0,V=V,xu=xu,san=san,TB=TB)
def ekle():
    o=ortam();Q,r=o['Q'],o['r'];P0={'H':o['H'],'K':o['K'],'D':o['D']};S=lambda ek:birles(Q,*[P0[p]+ek.get(p,[]) for p in 'HKD']).groupby(Q.giris).rank(pct=True);rk=lambda k:Q[k].astype(float) if k=='kapas' else r(k,YON[k])
    y0=S({});a,v=o['kur'](y0);o['rapor']('[kontrol] v3 yeniden kurma',a,v)
    # birinci testin duzeltilmis portfoyu
    BY=o['gun'](Q.bay.astype(float))==1;o['rapor']('P1 bugunku+bayrak (duzelt.)',o['A0']&~BY,o['V']);a,v=o['kur'](Q.yp);o['rapor']('P2 onerilen puan (duzelt.)',a,v);o['rapor']('P3 P2+bayrak (duzelt.)',a&~BY,v)
    ts=Q.t.values;ut=np.array(sorted(set(ts)));rg=np.random.default_rng(29);ES={}
    for p in 'HKD':
        w=[]
        for n in range(40):
            k=YER[p][n%len(YER[p])];pm=dict(zip(ut,rg.permutation(ut)));g=pd.Series(rk(k).values,index=pd.MultiIndex.from_arrays([Q.giris,ts]));x=pd.Series(g.reindex(pd.MultiIndex.from_arrays([Q.giris,[pm[t] for t in ts]])).values,Q.index);a,v=o['kur'](S({p:[x]}));w.append(o['med'](o['k_'](a,v,(5,))[5])/o['med'](o['B']['d'][5]))
        ES[p]=np.percentile(w,95);print(f'SAHTE {p}: ortanca oran {np.median(w):.2f}, %5 {np.percentile(w,5):.2f}, %95 {ES[p]:.2f}',flush=True)
    for p in 'HKD':
        for k in YER[p]: a,v=o['kur'](S({p:[rk(k)]}));o['rapor'](f'{p}+ {ADI[k]}',a,v,ES[p])
    for p in 'HKD': a,v=o['kur'](S({p:[rk(k) for k in YER[p]]}));o['rapor'](f'{p} hepsi',a,v,ES[p])
    a,v=o['kur'](S({p:[rk(k) for k in YER[p]] for p in 'HKD'}));o['rapor']('HEPSI birden',a,v,max(ES.values()))
def grupla(A,r,Q,idx,xu,C):
    X=pd.concat([r('F'),r('roe'),r('roic'),r('nakdon'),r('refin',-1)],axis=1);ks=X.mean(axis=1).where(X.notna().sum(axis=1)>=3).groupby(Q.giris).rank(pct=True);Cf=pd.DataFrame(C).ffill(limit=10).values;i,j=Q.i.values,Q.j.values;i0=np.clip(i-120,0,None);g=pd.Series(np.where(i>=120,Cf[i,j]/Cf[i0,j]/(xu[i]/xu[i0])-1,np.nan),Q.index)
    gr=g.groupby(Q.giris).rank(pct=True);return ks,(gr<=.5)&(Q.kendi<0),gr.notna()&Q.kendi.notna()&ks.notna()
def iyi():
    o=ortam();A,Q,r,idx,xu=o['A'],o['Q'],o['r'],o['idx'],o['xu'];from ort import C,LK
    ks,gm,ok=grupla(A,r,Q,idx,xu,C);iy=ks>=.7;Cf=pd.DataFrame(C).ffill(limit=10).values;n_=len(idx);Q=Q.assign(ks=ks,gm=gm,iy=iy,ok=ok)
    E=Q[(A.groupby(['t','bdonem']).giris.transform('min').loc[Q.index]==Q.giris)&(Q.giris>='2014-12-29')&Q.ok&((Q.giris-Q.bilgi).dt.days<=10)];E=E[E.i+1<n_];LQ=LK&np.isfinite(C)
    for h in (60,120,250):
        e=E[E.i+1+h<n_].copy();ort_={i:np.nanmean((Cf[i+1+h]/C[i+1]-1)[LQ[i]]) for i in e.i.unique()};e['x']=Cf[e.i+1+h,e.j]/C[e.i+1,e.j]-1-np.array([ort_[i] for i in e.i])-.012;e=e[e.x.notna()];e['q']=pd.PeriodIndex(idx[e.i+1],freq='Q')
        for ad,m in (('iyi + gitmemis',e.iy&e.gm),('iyi + gitmis',e.iy&~e.gm),('iyi degil + gitmemis',~e.iy&e.gm),('ikisi de degil',~e.iy&~e.gm)):
            w=e[m];f=w.groupby('q').x.mean();s=P.karne_nw(f.rename(lambda p:p.year*4+p.quarter-1));dn=[f[(f.index.year>=a)&(f.index.year<=b)].mean() for a,b in ((2015,2017),(2018,2020),(2021,2024),(2025,2026))];print(f"{h}g {ad:22s} n {len(w):5d} ort {100*f.mean():+5.1f} (t {s[1]:+.1f}) ortanca hisse {100*w.x.median():+5.1f} | "+' '.join(f'{100*x:+.1f}' for x in dn),flush=True)
    g=(iy&gm).astype(float);G=o['gun'](g)==1;N=o['gun'](ks);_,vv=o['kur'](ks,.7,.5);from c1 import OKD,CD;san=o['san'];a1=np.where(san,o['TB']&G,o['A0']);o['rapor']('K1 iyi+gitmemis+teknik',a1,vv);a2=np.where(san,OKD&LK&np.isfinite(CD)&G,o['A0']);o['rapor']('K2 iyi+gitmemis, tekniksiz',a2,vv);o['rapor']('K3 bugunku + K1',o['A0']|a1,np.where(san,np.maximum(np.where(np.isnan(o['V']),-1,o['V']),vv),o['V']))
def uzun():
    from ort import C,LK,idx
    A=panel();Cf=pd.DataFrame(C).ffill(limit=10).values;n_=len(idx);E=A[(A.groupby(['t','bdonem']).giris.transform('min')==A.giris)&(A.giris>='2014-12-29')&(A.gercek==True)&A.lk&((A.giris-A.bilgi).dt.days<=10)&(A.i+251<n_)].copy();E['x']=Cf[E.i+251,E.j]/C[E.i+1,E.j]-1;E=E[E.x.notna()];E['q']=pd.PeriodIndex(idx[E.i+1],freq='Q');E['x']-=E.groupby('q').x.transform('median')
    for k,ad,y in AD+[('sue_nk','[kiyas] net kar surprizi',1),('v3r','[kiyas] bugunku puan',1),('F','[kiyas] F-skoru',1),('roe','[kiyas] ROE',1),('yp','onerilen puan',1)]:
        s=(y*E[k]).groupby(E.q).rank(pct=True);f=(E.x[s>2/3].groupby(E.q).mean()-E.x[s<1/3].groupby(E.q).mean()).dropna();md=(E.x[s>2/3].groupby(E.q).median()-E.x[s<1/3].groupby(E.q).median()).dropna();ic=E.assign(s=s).dropna(subset=['s']).groupby('q').apply(lambda w:w.s.corr(w.x,method='spearman')).dropna()
        dn=[f[(f.index.year>=a)&(f.index.year<=b)].mean() for a,b in ((2015,2017),(2018,2020),(2021,2024),(2025,2026))];print(f"{ad:30s} 250g ort fark {100*f.mean():+5.1f} ortanca fark {100*md.mean():+5.1f} IC {ic.mean():+.3f} (t~{ic.mean()/ic.std()*np.sqrt(len(ic)/4):+.1f}) | "+' '.join(f'{100*x:+.0f}' for x in dn),flush=True)
if __name__=='__main__': {'kontrol':kontrol,'karne':lambda:karne(False),'ekle':ekle,'iyi':iyi,'uzun':uzun}[sys.argv[1]]()

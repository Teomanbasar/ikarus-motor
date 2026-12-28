from a1 import *
import ort
med=lambda k,al=al,vr=vr,d=(5,),n=200,**q:{DON[x][0]:round(float(np.median(v)),2) for x,v in kos(k,d,al=al,vr=vr,n=n,**q).items()}
D4=(5,0,1,2,3)
def fiyat_degis(maske):
    """maskeli gunlerin getirisi 0: fiyat serisi yeniden zincirlenir"""
    g=np.full(C.shape,np.nan);prev=pd.DataFrame(C).ffill().values
    r=np.ones(C.shape);r[1:]=np.where(np.isfinite(C[1:])&np.isfinite(prev[:-1]),C[1:]/prev[:-1],1.0);r[maske]=1.0
    ilk=np.array([C[np.where(np.isfinite(C[:,j]))[0][0],j] if np.isfinite(C[:,j]).any() else np.nan for j in range(C.shape[1])])
    X=np.cumprod(np.where(np.isfinite(r),r,1),0)*ilk;return np.where(np.isfinite(C),X,np.nan)
gr=np.full(C.shape,np.nan);pv=pd.DataFrame(C).ffill().values;gr[1:]=C[1:]/pv[:-1]-1
lim=np.where(idx<'2020-03-13',.205,.105)[:,None];imk=np.abs(gr)>lim;C0=ort.C.copy()
print('deprem haftasi gunleri',[(str(d.date()),round(100*(xu[i]/xu[i-1]-1),1)) for i,d in enumerate(idx) if '2023-02-01'<=str(d.date())<='2023-02-20'])
print('eksik gunler: 2023-12-2x',[str(d.date()) for d in idx if '2023-12-20'<=str(d.date())<='2023-12-29'],[str(d.date()) for d in idx if '2022-06-22'<=str(d.date())<='2022-06-30'],[str(d.date()) for d in idx if '2025-12-20'<=str(d.date())<='2025-12-30'])
print('taban YENI',med(KL,d=D4),'BUGUN',med(dict(kilit=1),None,None,d=D4))
def yeniden(Cx,ad):
    """fiyat degisince zirve, puan, sartlar da yeniden; bugunku sistemin sinyali ayni"""
    ort.C=np.ascontiguousarray(Cx);cf=pd.DataFrame(Cx).ffill(limit=10).values;H=pd.DataFrame(cf).rolling(250,min_periods=60).max().values;G['zx']=cf[G.i,G.j]/H[G.i,G.j]
    s=gunluk((2*komp(['sue_nk','sue_faal','satis_reel','roe_ivme'])+rk('zx'))/3);cs=pd.DataFrame(cf);o5=(100*(cs/cs.shift(5)-1)).values;o20=(100*(cs/cs.shift(20)-1)).values-(100*(xs/xs.shift(20)-1)).values[:,None]
    a,v=mat((o20>-25)&(o5<=15)&(s>=.9),s,.7);print(ad,'YENI',med(KL,a,v,d=D4),'BUGUN',med(dict(kilit=1),None,None,d=D4),flush=True);ort.C=C0
yeniden(fiyat_degis(imk),'A1 butun sinir disi gunler 0:')
u=imk&(gr>0);yeniden(fiyat_degis(u),'   yalniz yukari olanlar 0 (en kotumser):')
m8=np.zeros(C.shape,bool);m8[(idx=='2023-02-08')|(idx=='2023-02-15')]=True;yeniden(fiyat_degis(m8),'   8 ve 15 Subat 2023 tamamen 0:')
b8=al.copy();q=np.where(idx=='2023-02-08')[0]
if len(q): b8[q[0]-1]=0;print('   8 Subat 2023 alisi yasak',med(KL,b8,vr))

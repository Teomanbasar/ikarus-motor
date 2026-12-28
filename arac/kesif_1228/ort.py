import ctypes as ct, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
Y='/home/claude/kesif/panel/'
L=ct.CDLL('/home/claude/kesif/sim.so')
class K(ct.Structure):
    _fields_=[('stop',ct.c_double),('geri',ct.c_double),('bekle',ct.c_int),('iz_a',ct.c_double),('iz_b',ct.c_double),('kar',ct.c_double),('kos_v',ct.c_double),('pen_iz',ct.c_double),('kar_iz',ct.c_double),('bilanco',ct.c_double),('slot_tut',ct.c_int),('N',ct.c_int),('volk',ct.c_double),('be_a',ct.c_double),('kar_alt',ct.c_double),('kilit',ct.c_int),('bat_p',ct.c_double),('bat_k',ct.c_double),('tohum',ct.c_int)]
ISL=np.dtype([('j','i4'),('ig','i4'),('ic','i4'),('neden','i4'),('gf','f8'),('cf','f8'),('get','f8')])
V0=dict(stop=.20,geri=.10,bekle=120,iz_a=.20,iz_b=.25,kar=90,kos_v=9,pen_iz=0,kar_iz=0,bilanco=0,slot_tut=1,N=5,volk=0,be_a=0,kar_alt=0,kilit=0,bat_p=0,bat_k=0,tohum=0)
p1=np.load(Y+'p1.npz');p2=np.load(Y+'p2.npz');p3=np.load(Y+'p3.npz')
idx=pd.DatetimeIndex(p1['idx'].astype('datetime64[ns]'));kol=p1['kol'].astype(str);C=np.ascontiguousarray(p1['C']);xu=p1['xu']
Sad=p1['Sad'].astype(str);S=p1['S'];BZad=p1['BZad'].astype(str);BZ=p1['BZ'];PC=np.ascontiguousarray(p2['PC']);VR=np.ascontiguousarray(p2['VR']);TK=p2['TK'];SP=np.ascontiguousarray(np.nan_to_num(p3['SP']));LK=p3['LK']>0;BD=p3['BD']
AL=np.isin(Sad[S],['AL cift tik','AL tek tik']).astype(np.int8)
Cf=pd.DataFrame(C).ffill(limit=10).values
r1=pd.DataFrame(C).pct_change(fill_method=None);SIG=np.ascontiguousarray((r1.rolling(60,min_periods=20).std()*np.sqrt(20)).values)
GUN=((idx-idx[0]).days.values).astype(np.int32)
DON=[("2015-17","2015-01-01","2017-12-31"),("2018-20","2018-01-01","2020-12-31"),("2021-24","2021-01-01","2024-12-31"),("2025-26","2025-01-01","2026-10-30"),("2015-2026","2015-01-01","2026-10-30"),("2021-26","2021-01-01","2026-10-30"),("2015-20","2015-01-01","2020-12-31")]
d8=np.ctypeslib.ndpointer(np.float64,flags='C')
_RN={}
def rnd(k,T):
    if (k,T) not in _RN: _RN[(k,T)]=np.random.default_rng([31,k]).random((T,C.shape[1]))
    return _RN[(k,T)]
def bir(a,b,k,kur,al=None,vr=None,pc=None,haric=None,rmat=None):
    m=np.where((idx>=a)&(idx<=b))[0];s=slice(m[0],m[-1]+1);T=len(m);al=AL if al is None else al;vr=VR if vr is None else vr;pc=PC if pc is None else pc
    A=al[s]
    if haric is not None: A=A.copy();A[:,haric]=0
    A=np.ascontiguousarray(A);R=np.random.default_rng([31,k]).random((T,C.shape[1])) if rmat is None else rmat
    eq=np.empty(T);nk=np.empty(T);I=np.empty(4000,ISL);ac=ct.c_int();kk=K(**{**V0,**kur,'tohum':k});P=lambda x:x.ctypes.data_as(ct.c_void_p)
    c_,p_,v_,s_,g_=(np.ascontiguousarray(x[s]) for x in (C,pc,vr,SP,SIG));G=GUN[s].copy()
    n=L.sim(T,C.shape[1],P(c_),P(A),P(p_),P(v_),P(s_),P(g_),P(G),P(R),ct.byref(kk),P(eq),P(nk),P(I),4000,ct.byref(ac))
    I=I[:n].copy();I['ig']+=m[0];I['ic'][I['ic']>=0]+=m[0]
    return eq,nk,I,m
def kos(kur,don=(5,),n=200,al=None,vr=None,pc=None,haric=None,tam=False):
    out={}
    for d in don:
        _,a,b=DON[d] if isinstance(d,int) else d
        with ThreadPoolExecutor(2) as ex: R=list(ex.map(lambda k:bir(a,b,k,kur,al,vr,pc,haric),range(n)))
        out[d]=R if tam else np.array([r[0][-1]/r[0][0] for r in R])
    return out
def bist(d):
    _,a,b=DON[d] if isinstance(d,int) else d;m=np.where((idx>=a)&(idx<=b))[0];return xu[m[-1]]/xu[m[0]]

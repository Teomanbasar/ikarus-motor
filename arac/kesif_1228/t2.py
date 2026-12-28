from ort import *
d=(5,2,3,0,1,4)
base=kos({},d)
YIL=[2021,2022,2023,2024,2025,2026]
def yil(R):
    o=[]
    for e,_,_,m in R:
        s=pd.Series(e,idx[m]).groupby(idx[m].year).last();o.append(np.log(s/ s.shift(1).fillna(e[0])).values)
    return np.exp(np.median(o,axis=0))-1
def sat(ad,kur,**k):
    r=kos(kur,d,**k); o=[np.median(r[x]) for x in d]; w=(r[5]>base[5]).mean()
    R=kos(kur,(5,),n=100,tam=True,**k)[5]; dd=np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]); ni=np.mean([(i['ic']>=0).sum() for _,_,i,_ in R]);y=yil(R)
    print(f"{ad:34s} x{o[0]:5.2f} (%10 {np.percentile(r[5],10):4.1f}; {100*w:3.0f}%) | {o[1]:5.2f} {o[2]:.2f} | {o[3]:.2f} {o[4]:.2f} | {o[5]:6.1f} | dus {100*dd:.0f} isl {ni:.0f} | "+' '.join(f'{100*v:+4.0f}' for v in y),flush=True)
if __name__=='__main__':
    x=[ (xu[np.where(idx.year==y)[0][-1]]/xu[np.where(idx.year==y-1)[0][-1]]-1)*100 for y in YIL[:-1]];print('BIST yil',[round(v) for v in x], round(100*(xu[np.where(idx<='2026-10-30')[0][-1]]/xu[np.where(idx.year==2025)[0][-1]]-1)))
    print('kural | 21-26 (%10; kazanma) | 21-24 25-26 | 15-17 18-20 | toplam | 2021..2026 yillik %')
    sat('BUGUN',{})
    for s in (.20,.35):
        print('--- stop',s)
        for p in (75,80,85,95,1000): sat(f'kar al P>={p}',dict(stop=s,kar=p))
        sat('kar al 90',dict(stop=s))
        for v in (.6,.7,.8,.9): sat(f'P>=90 ama v3>={v} ise tut',dict(stop=s,kos_v=v))
        for t in (.10,.15,.20,.25): sat(f'P>=90dan sonra tepeden -{int(100*t)} sat',dict(stop=s,kos_v=0,kar_iz=t))
        for t in (.10,.15,.20,.25): sat(f' ayni, yalniz v3>=0,8',dict(stop=s,kos_v=.8,kar_iz=t))
        for a,b in ((.2,.35),(.5,.25),(9,.25)): sat(f'takip stopu +{int(100*a)}/-{int(100*b)}, kar al 90',dict(stop=s,iz_a=a,iz_b=b))

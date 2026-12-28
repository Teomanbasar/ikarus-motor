from ort import *
d=(5,2,3,0,1,4)
base=kos({},d)
def sat(ad,kur):
    r=kos(kur,d); o=[np.median(r[x]) for x in d]; w=(r[5]>base[5]).mean()
    R=kos(kur,(5,),n=60,tam=True)[5]; dd=np.median([1-(e/np.maximum.accumulate(e)).min() for e,_,_,_ in R]); st=np.mean([(i['neden']==1).sum() for _,_,i,_ in R]); ni=np.mean([(i['ic']>=0).sum() for _,_,i,_ in R])
    print(f"{ad:28s} 21-26 x{o[0]:5.2f} (%10 {np.percentile(r[5],10):.1f}, {100*w:3.0f}% kazanir) | 21-24 {o[1]:.2f} 25-26 {o[2]:.2f} | 15-17 {o[3]:.2f} 18-20 {o[4]:.2f} | toplam {o[5]:5.1f} | dusus {100*dd:.0f} | stop {st:.1f} islem {ni:.0f}",flush=True)
sat('BUGUN -20 geri+10',{})
for s in (.10,.15,.25,.30,.35,.40,.50): sat(f'stop -{int(s*100)}',dict(stop=s))
sat('stop yok',dict(stop=0))
for v in (1.5,2,2.5,3): sat(f'oynakliga gore {v}x',dict(volk=v))
print('-- geri giris / yer')
sat('-20, geri giris yok',dict(geri=0));sat('-20, yer tutma yok',dict(slot_tut=0));sat('-20 geri +5',dict(geri=.05));sat('-20 geri +20',dict(geri=.20));sat('-20 bekle 60',dict(bekle=60))

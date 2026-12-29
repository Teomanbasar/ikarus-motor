from c1 import *
P=pd.DataFrame(CD).ffill(limit=10).values;j=list(kol).index('SISE');pc=np.asarray(PC);V=SK['v3'];S_=lambda d:idx.searchsorted(pd.Timestamp(d))
for a,b in (('2020-05-13','2020-07-08'),('2020-07-08','2020-11-02'),('2020-07-08','2021-12-31'),('2020-07-08','2022-12-30'),('2020-11-02','2022-12-30'),('2021-08-09','2022-12-30'),('2020-12-31','2021-12-31')):
    x,y=S_(a),S_(b);print(a,idx[y].date(),'SISE',round(P[x,j],2),'->',round(P[y,j],2),'x%.2f'%(P[y,j]/P[x,j]),'BIST x%.2f'%(xu[y]/xu[x]))
i=S_('2020-07-07');print('satis gunu P',pc[i-1:i+3,j],'v3',V[i-1:i+2,j].round(2));m=(idx>='2020-07-08')&(idx<='2022-12-30');print('satistan sonra P>=80 gun payi',(pc[m,j]>=80).mean().round(2),'P<=35',(pc[m,j]<=35).mean().round(2))
# 2021 agustos: neden alinmadi - bos yer var miydi
R=kos(RL,(5,),tam=True)[5];mm=np.where(R[0][3])[0];t=S_('2021-08-04')-mm[0];print('2021-08-04..06 bos yer olan kura',sum(any((( I['ig']<=t+k)&((I['ic']<0)|(I['ic']>t+k))).sum()<5 for k in (0,1,2)) for _,_,I,_ in R),'/200')
# butun kar al satislari sonrasi
R=kos(RL,(4,),tam=True)[4];mm=np.where(R[0][3])[0];L=set()
for _,_,I,_ in R:
    for q in I[(I['neden']==2)&(I['ic']>=0)]: L.add((int(q['j']),mm[0]+int(q['ic'])))
o=[]
for k,t in L:
    if t+250<len(idx): o.append((idx[t].year,*[P[t+h,k]/P[t,k]-xu[t+h]/xu[t] for h in (60,120,250)],P[t+250,k]/P[t,k],V[t-1,k]))
D=pd.DataFrame(o,columns=['y','a','b','c','k','v']);D=D[D.k<20]
for ad,w in (('hepsi',D),('v3>=.8',D[D.v>=.8]),('2015-20',D[D.y<2021]),('2021-24',D[(D.y>2020)&(D.y<2025)]),('2025+',D[D.y>2024])): print('kar al sonrasi BIST ustu',ad,'n',len(w),(100*w[['a','b','c']].mean()).round(1).tolist(),'ortanca',(100*w[['a','b','c']].median()).round(1).tolist(),'250de 2 kati asan %',round(100*(w.k>=2).mean()))

// portfoy_bt.sim'in _CANLI2 davranisinin birebir C karsiligi + yeni satis kurallari
#include <math.h>
#include <string.h>
#include <stdlib.h>
#define MAL 0.002
typedef struct{double stop,geri; int bekle; double iz_a,iz_b; double kar; double kos_v; double pen_iz; double kar_iz; double bilanco; int slot_tut; int N; double volk; double be_a; double kar_alt; int kilit; double bat_p,bat_k; int tohum; } Kural;
// kos_v: P>=kar iken VR>=kos_v ise tut (kosullu). kar_iz>0: P>=kar gorulunce satma, o andan sonraki tepeden kar_iz dususte sat (kos_v sarti varsa once o).
// bilanco: VR < bilanco -> 'bozuldu' (canli: VR=-1 zaten <0; esik 0)
// volk>0: stop = -volk*sig (sig matrisi), sinirli 0.10-0.45
// 29 Ara: geri alis hakki + pahalilik muafiyeti. g_mod: 0 kapali, 1 gercek, 2 sahte (hak rastgele iyi hisseye)
static const signed char*g_U=0,*g_AL2=0; static const float*g_BD=0; static int g_lim=0; void lim(int t){g_lim=t;} static int g_mod=0,g_sure=250,g_sahte=0;
void ayar(const signed char*U,const signed char*AL2,const float*BD,int mod,int sure,int sahte){g_U=U;g_AL2=AL2;g_BD=BD;g_mod=mod;g_sure=sure;g_sahte=sahte;}
typedef struct{int j,ig,ic,neden;double gf,cf,get;} Isl;
int sim(int T,int M,const double*C,const signed char*AL,const double*PC,const double*VR,const double*SP,const double*SIG,const int*GUN,const double*R,const Kural*k,double*eq,double*nak,Isl*isl,int maxi,int*acik){
  double cash=100000; int N=k->N; double *son=malloc(M*8); for(int j=0;j<M;j++)son[j]=NAN;
  int pj[32],pg[32],np=0; double pa[32],pf[32],pt[32]; int parm[32]; double partepe[32];
  int bj[256],bg[256],nb=0; double bp[256];
  unsigned long long rs=88172645463325252ULL^((unsigned long long)(k->tohum+1)*2654435761ULL);int al[64],nal=0,sj[64],sn[64],ns=0; int ni=0; signed char pm[32]={0},am[64]={0}; int*hs_=malloc(M*4); float*hb=malloc(M*4); for(int j=0;j<M;j++)hs_[j]=-1; unsigned long long rq=1469598103934665603ULL^((unsigned long long)(k->tohum+1)*1099511628211ULL)^((unsigned long long)(g_sahte+7)*2654435761ULL);
  for(int i=0;i<T;i++){
    const double*c=C+(size_t)i*M; const double*sp=SP+(size_t)i*M;
    for(int q=0;q<ns;q++){int j=sj[q];double p=c[j];int x=-1;for(int a=0;a<np;a++)if(pj[a]==j)x=a;
      if(x>=0&&!isnan(p)&&k->kilit&&i>0&&c[j-M]>0&&p/c[j-M]-1<=-(i<g_lim?0.195:0.095))continue;
      if(x>=0&&!isnan(p)){double hs=0.5*sp[j];cash+=pa[x]*p*(1-MAL-hs);
        if(ni<maxi){Isl z={j,pg[x],i,sn[q]+10*pm[x],pf[x],p,100*(p*(1-MAL-hs)/(pf[x]*(1+MAL))-1)};isl[ni]=z;}ni++;
        if(sn[q]==2&&g_mod){int h=j;if(g_mod==2){const signed char*u=g_U+(size_t)i*M;int n=0;h=-1;for(int z=0;z<M;z++)if(u[z]){n++;rq^=rq<<13;rq^=rq>>7;rq^=rq<<17;if(rq%n==0)h=z;}}
          if(h>=0){hs_[h]=i;hb[h]=g_BD[(size_t)i*M+h];}}
        if(sn[q]==1&&k->geri>0&&nb<256){bj[nb]=j;bp[nb]=p;bg[nb]=GUN[i];nb++;}
        for(int a=x;a<np-1;a++){pj[a]=pj[a+1];pg[a]=pg[a+1];pa[a]=pa[a+1];pf[a]=pf[a+1];pt[a]=pt[a+1];pm[a]=pm[a+1];parm[a]=parm[a+1];partepe[a]=partepe[a+1];}np--;}}
    ns=0; double e0=cash;for(int a=0;a<np;a++)e0+=pa[a]*(isnan(son[pj[a]])?pf[a]:son[pj[a]]);
    for(int q=0;q<nal;q++){int j=al[q],var=0;for(int a=0;a<np;a++)if(pj[a]==j)var=1;if(np>=N||var)continue;double p=c[j];if(isnan(p)||p<=0)continue;if(k->kilit&&i>0&&c[j-M]>0&&p/c[j-M]-1>=(i<g_lim?0.195:0.095))continue;
      double t=e0/N;if(cash<t)t=cash;if(t<1000)break;double hs=0.5*sp[j];double a=t/(p*(1+MAL+hs));cash-=a*p*(1+MAL+hs);pj[np]=j;pg[np]=i;pa[np]=a;pf[np]=p;pt[np]=p;parm[np]=0;partepe[np]=0;pm[np]=am[q];if(g_mod&&am[q]==1)hs_[j]=-1;np++;}
    nal=0; for(int j=0;j<M;j++)if(!isnan(c[j]))son[j]=c[j];
    double e=cash;for(int a=0;a<np;a++)e+=pa[a]*(isnan(son[pj[a]])?pf[a]:son[pj[a]]); eq[i]=e;nak[i]=cash;
    if(k->bat_p>0)for(int a=0;a<np;a++){rs^=rs<<13;rs^=rs>>7;rs^=rs<<17;double u=(rs>>11)*(1.0/9007199254740992.0);if(u<k->bat_p/252){double p0=(isnan(son[pj[a]])?pf[a]:son[pj[a]])*(1-k->bat_k);cash+=pa[a]*p0*(1-MAL);if(ni<maxi){Isl z={pj[a],pg[a],i,9,pf[a],p0,100*(p0/pf[a]-1)};isl[ni]=z;}ni++;for(int b=a;b<np-1;b++){pj[b]=pj[b+1];pg[b]=pg[b+1];pa[b]=pa[b+1];pf[b]=pf[b+1];pt[b]=pt[b+1];pm[b]=pm[b+1];parm[b]=parm[b+1];partepe[b]=partepe[b+1];}np--;a--;}}
    const double*pc=PC+(size_t)i*M,*vr=VR+(size_t)i*M;
    for(int a=0;a<np;a++){int j=pj[a];double p=c[j];int g=!isnan(p);if(g&&p>pt[a])pt[a]=p;double gf=pf[a];int nd=0;
      int boz=vr[j]<k->bilanco; int iz=k->iz_a>=0&&g&&pt[a]>=gf*(1+k->iz_a)&&p<=pt[a]*(1-k->iz_b);
      double sv=k->stop; if(k->volk>0){double s=SIG[(size_t)i*0+(size_t)pg[a]*M+j];if(isnan(s))s=0.10;sv=k->volk*s;if(sv<0.10)sv=0.10;if(sv>0.45)sv=0.45;}
      int st=sv>0&&g&&p<=gf*(1-sv);
      if(k->be_a>0&&g&&pt[a]>=gf*(1+k->be_a)&&p<=gf)iz=1; // kara gecince zarara dondurme
      if(parm[a]&&g&&p>partepe[a])partepe[a]=p;
      int pah=pc[j]>=k->kar&&!pm[a];
      if(pah&&k->kos_v<9){int bs=vr[j]<0||iz||st;if(!bs&&vr[j]>=k->kos_v){ if(k->kar_iz>0&&!parm[a]&&g){parm[a]=1;partepe[a]=p;} pah=0; }}
      if(pah)nd=2; else if(parm[a]&&g&&p<=partepe[a]*(1-k->kar_iz))nd=5; else if(boz)nd=3; else if(iz)nd=4; else if(st)nd=1;
      if(nd){sj[ns]=j;sn[ns]=nd;ns++;}}
    int ge[64],nge=0;
    if(k->geri>0){int w=0;for(int b=0;b<nb;b++){int j=bj[b];double p=c[j];int at=0;if(GUN[i]-bg[b]>k->bekle||vr[j]<0)at=1;else if(!isnan(p)&&pc[j]<k->kar&&p>=bp[b]*(1+k->geri)){ge[nge++]=j;at=1;}
        if(!at){bj[w]=bj[b];bp[w]=bp[b];bg[w]=bg[b];w++;}}nb=w;}
    int taban=N-np+ns-(k->slot_tut?nb:0);int mg=taban>0?taban:0;if(nge>mg)nge=mg;int bos=taban-nge;
    // not: kesilen geri girisler Python'da da bekleyen listesinden dusmus olur
    if(bos>0){const signed char*s=AL+(size_t)i*M;const double*r=R+(size_t)i*M;int cj[64];double cr[64];int nc=0;if(bos>63)bos=63;
      const signed char*u=g_mod?g_U+(size_t)i*M:0,*s2=g_AL2?g_AL2+(size_t)i*M:0;const float*bd=g_mod?g_BD+(size_t)i*M:0;signed char cm[64];
      for(int j=0;j<M;j++){int t=0;if(u&&hs_[j]>=0&&u[j]&&i-hs_[j]<=g_sure&&bd[j]>hb[j])t=1;else if(s[j])t=3;else if(s2&&s2[j])t=2;if(!t)continue;int v=0;for(int a=0;a<np&&!v;a++)v=pj[a]==j;for(int b=0;b<nb&&!v;b++)v=bj[b]==j;for(int b=0;b<nge&&!v;b++)v=ge[b]==j;if(v)continue;
        double x=r[j];if(nc==bos&&x<=cr[nc-1])continue;int q=nc<bos?nc++:nc-1;while(q>0&&cr[q-1]<x){cr[q]=cr[q-1];cj[q]=cj[q-1];cm[q]=cm[q-1];q--;}cr[q]=x;cj[q]=j;cm[q]=t==3?0:t;}
      nal=0;for(int b=0;b<nge;b++){am[nal]=0;al[nal++]=ge[b];}for(int q=0;q<nc;q++){am[nal]=cm[q];al[nal++]=cj[q];}
    } else {nal=0;for(int b=0;b<nge;b++){am[nal]=0;al[nal++]=ge[b];}}
  }
  for(int a=0;a<np;a++){if(ni<maxi){double p=son[pj[a]];Isl z={pj[a],pg[a],-1,10*pm[a],pf[a],p,100*(p/(pf[a]*(1+MAL))-1)};isl[ni]=z;}ni++;}
  *acik=np;free(son);free(hs_);free(hb);return ni<maxi?ni:maxi;}

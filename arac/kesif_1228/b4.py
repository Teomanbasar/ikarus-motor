from b1 import *
import json
s=json.load(open('/home/claude/ikarus-app/data/sonuclar.json'));T=json.load(open('/home/claude/ikarus-motor/temel/temel.json'))['hisseler'];H={x['t']:x for x in s['hisseler']};k_=list(kol);i=len(idx)-1
# bankalar dahil sira
from ikarus import yeni_puan as Y2
rows={}
for t,x in H.items():
    k=x.get('temel') or {};z=k.get('isaretler') or {};v=(k.get('v3') or {}).get('sira')
    if k.get('tip') not in('sanayi','banka') or v is None or not (x.get('likidite') or {}).get('likit') or t not in k_: continue
    if k.get('donem_gun') and (pd.Timestamp('2026-12-28')-pd.Timestamp(k['donem_gun'])).days>200: continue
    b=k['tip']=='banka';rows[t]={'sue_nk':z.get('sue_nk'),'sue_faal':None if b else z.get('sue_faal'),'satis_reel':None if b else z.get('satis_reel'),'roe_ivme':z.get('roe_ivme'),'zirve':cfD[i,k_.index(t)]/HD[i,k_.index(t)],'tip':k['tip'],'v3':v}
X=pd.DataFrame(rows).T;R=Y2.puanla(X)
def kon(t):
    h=(T[t].get('ham') or {});k=H[t]['temel'];j=k_.index(t);b=X.at[t,'tip']=='banka';o=[]
    g=lambda c:h.get(c)
    if not (g('net_kar') or 0)>0: o.append('net kâr yok')
    if not b:
        if not (g('faaliyet_kari') or 0)>0: o.append('faaliyet kârı yok')
        if not ((X.at[t,'sue_nk'] or 0)>0 and (X.at[t,'sue_faal'] or 0)>0): o.append('net ve faaliyet kârı birlikte artmamış')
        nb,fv=g('net_borc'),g('favok')
        if nb is None or not (nb<=0 or ((fv or 0)>0 and nb/fv<=3)): o.append(f'borç {nb/fv:.1f}x' if nb and fv and fv>0 else 'borç/FAVÖK')
    elif not (X.at[t,'sue_nk'] or 0)>0: o.append('kâr artmamış')
    if X.at[t,'v3']<.8: o.append(f'bilanço puanı %{100*X.at[t,"v3"]:.0f}')
    if TAV[i,j]>3: o.append(f'{TAV[i,j]:.0f} tavan')
    if not SGR[i,j]<=.7: o.append(f'oynaklık %{100*SGR[i,j]:.0f}')
    if not (k.get('pddd') and 0<k['pddd']<=10): o.append(f'PD/DD {k.get("pddd")}')
    return o
L=[t for t in R.index if R.sira[t]>=.9 and H[t]['fiyat_ivme']['o5']<=15 and H[t]['fiyat_ivme']['o20_x']>-25];L.sort(key=lambda t:-R.sira[t])
G_=[t for t in L if not kon(t)];print(len(L),'->',len(G_),[(t,round(100*R.sira[t]),H[t]['temel']['pddd'] and round(H[t]['temel']['pddd'],1)) for t in G_])
for t in L:
    if kon(t): print('elenen',t,kon(t))
print('banka siralari',{t:(round(100*R.sira[t]),round(100*X.at[t,'v3'])) for t in R.index if X.at[t,'tip']=='banka' and R.sira[t]==R.sira[t]})
for t in('KCHOL','TTKOM','ARSAN','HLGYO'): print(t,round(100*R.sira.get(t)),kon(t))

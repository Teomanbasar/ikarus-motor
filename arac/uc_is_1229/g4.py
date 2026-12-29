# bilgi: kesintisiz 2015-26 (geri alis hakki yil basinda sifirlanmaz)
from g1 import *
b=calis((4,))[4];y=calis((4,),mod=1)[4];z=calis((4,),AL2=kapi2())[4];print('2015-26 kesintisiz: B x%.1f, geri alis oran %.2f (%d/200), kapi2 oran %.2f (%d/200)'%(med(b),med(y)/med(b),(y>b).sum(),med(z)/med(b),(z>b).sum()))

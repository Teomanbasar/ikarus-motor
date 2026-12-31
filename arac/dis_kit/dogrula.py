"""Kit dogru kuruldu mu? Bugunku sistemin bilinen sonucunu yeniden uretir. Tutmazsa hicbir teste baslama."""
import sys, warnings; warnings.filterwarnings("ignore")
import numpy as np
from ort import kos
from c1 import RL
r = kos(RL, (0, 1, 2, 3, 5, 6), n=200); m = {d: float(np.median(r[d])) for d in r}
BEK = {0: 1.91, 1: 2.89, 2: 7.00, 3: 1.14, 5: 9.70, 6: 4.67}; AD = {0: "2015-17", 1: "2018-20", 2: "2021-24", 3: "2025-26", 5: "2021-26", 6: "2015-20"}
ok = True
for d, b in BEK.items():
    t = abs(m[d] / b - 1) < 0.01; ok &= t; print(f"{AD[d]}: x{m[d]:.2f} (beklenen x{b:.2f}) {'TAMAM' if t else 'TUTMADI'}")
print("KIT DOGRU" if ok else "KIT HATALI: teste baslama"); sys.exit(0 if ok else 1)

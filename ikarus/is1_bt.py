"""IS 1 resmi testi: zarar stopu -%35 + alista bilanco iyilesme sirasi >= 0,50 (bankalar muaf). Kural ve 7 sart sonuctan once yazildi, Teoman onayi 28 Ara 23:45:
proje notu is1_sartlar_stop_iyilesme_1228. Yalniz test, canliya BAGLI DEGIL. Komut: temel is1"""
import multiprocessing as mp
import os
import numpy as np
import pandas as pd
from . import data as D, portfoy_bt as P, t1_bt as T1
from .yeni_puan import OLCU, BILANCO_GUN, SIRA_OMRU, IPTAL

ESIK, STOP = 0.50, 0.35
DON = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", T1.SON),
       ("2021-26", "2021-01-01", T1.SON), ("2015-20", "2015-01-01", "2020-12-31"), ("2015-2026", "2015-01-01", T1.SON)]
ANA = 4
W_ = {}


def iyilesme_sirasi(idx, z, A, LK):
    """-> (sira matrisi 0-1, sanayi maskesi). Sira: dort olcunun yuzdelik ortalamasinin (en az ikisi dolu) o gunku yuzdeligi; banka disi, likit, bilancosu guncel hisseler."""
    A = A[A.t.isin(z) & A.v3r.notna()].copy(); san = z.isin(A.t.unique()); A["i"] = idx.get_indexer(A.giris); A["j"] = z.get_indexer(A.t); A = A[A.i >= 0]
    A = A[LK[A.i.values, A.j.values] & ((A.giris - A.bilgi).dt.days <= BILANCO_GUN).values]; S = np.full((len(idx), len(z)), np.nan)
    for i, g in A.groupby("i"):
        r = g[OLCU].apply(pd.to_numeric, errors="coerce").rank(pct=True); S[i, g.j.values] = r.mean(axis=1).where(r.notna().sum(axis=1) >= 2).rank(pct=True).values
    return pd.DataFrame(S).ffill(limit=SIRA_OMRU).values, san


def _is(a):
    kol, dn, k, hal = a; (idx, C, PC, TK, SP, VR), S = W_["P"], W_["S"][(kol if kol == "Y" else "B", hal == "kotu")]
    m = (idx >= pd.Timestamp(DON[dn][1])) & (idx <= pd.Timestamp(DON[dn][2])); kw = dict(P._CANLI2)
    if kol != "B":
        kw["ek_stop"] = lambda i, j, p, gf, gt, gun: "STOP zarar 35" if p <= gf * (1 - STOP) else None
    if hal.startswith("h5"):
        S = S.copy(); S.iloc[:, W_[hal]] = "X"
    if hal == "kotu":
        kw["batma"] = (0.02, 0.70, np.random.default_rng(5000 + k))
    e, T, poz = P.sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=np.random.default_rng([31, k]).random(C[m].shape), spread=SP[m] * (2 if hal == "kotu" else 1), taban_kilit=True, tavan_kilit=True, **kw)
    v = e["deger"].values.astype(float); o = {"W": v[-1] / v[0], "dd": -(v / np.maximum.accumulate(v) - 1).min(), "n": len(T)}
    if dn == ANA and hal == "ana":
        Cl = C[m].ffill().iloc[-1]; o["T"] = pd.concat([T[["t", "getiri"]], pd.DataFrame([(t, 100 * (Cl[t] / x[1] - 1)) for t, x in poz.items()], columns=["t", "getiri"])])
        y = pd.Series(v, e.index); s = y.groupby(y.index.year).last(); o["yil"] = np.log(s / s.shift(1).fillna(v[0])); o["enk"] = float(T.getiri.min())
    return a, o


def test(kosu=200, girdi=None, dosya=None):
    P_, SP, A, BD, LK = girdi or T1.hazirla(); idx, C, S0, PC, VR, TK, xu = P_[:7]; z = C.columns; med = np.median
    C = C.copy(); C.loc[C.index == IPTAL] = np.nan; Sr, san = iyilesme_sirasi(idx, z, A, LK); eski = np.isin(S0.values.astype(str), ["AL cift tik", "AL tek tik"])
    gecer = ~san[None, :] | (Sr >= ESIK); yeni = eski & gecer
    VOL = pd.DataFrame(P.EKSTRA["VOL"]).reindex(index=idx, columns=z).values.astype(float); tf = D.tufe(update=False)
    cp = pd.Series(tf.astype(float).values, index=pd.to_datetime(tf.index) + pd.DateOffset(months=2)).reindex(idx, method="ffill").bfill().values; LS = VOL >= (15e6 * cp / cp[-1])[:, None]
    kay = lambda M: np.vstack([np.zeros((1, M.shape[1]), bool), M[:-1]]); ortu = lambda M: pd.DataFrame(np.where(M, "AL tek tik", "X"), index=idx, columns=z)
    W_.clear(); W_.update({"P": (idx, C, PC, TK, SP, VR), "S": {("B", False): ortu(eski), ("Y", False): ortu(yeni), ("B", True): ortu(kay(eski & LS)), ("Y", True): ortu(kay(yeni & LS))}})
    ctx = mp.get_context("fork"); K = ("Y", "S", "B"); Q = {}
    def kos(isler):
        with ctx.Pool(os.cpu_count()) as pool:
            Q.update(dict(pool.imap_unordered(_is, isler, chunksize=4)))
    kos([(a, d, k, "ana") for a in K for d in range(len(DON)) for k in range(kosu)] + [(a, ANA, k, "kotu") for a in K for k in range(kosu)])
    en5 = {}
    for a in ("Y", "S"):
        T = pd.concat([Q[(a, ANA, k, "ana")]["T"] for k in range(kosu)]); f = T.assign(l=np.log1p(T.getiri.astype(float).clip(lower=-99.9) / 100)).groupby("t").l.sum().sort_values(ascending=False); en5[a] = list(f.index[:5]); W_["h5" + a] = [z.get_loc(t) for t in en5[a]]
    kos([(a, ANA, k, "h5" + h) for h in ("Y", "S") for a in (h, "B") for k in range(kosu)])
    w = lambda a, d=ANA, h="ana", c="W": np.array([Q[(a, d, k, h)][c] for k in range(kosu)], float); xv = xu.values.astype(float); b = []
    for _, d0, d1 in DON:
        mm = np.where((idx >= pd.Timestamp(d0)) & (idx <= pd.Timestamp(d1)))[0]; b.append(xv[mm[-1]] / xv[mm[0]])
    g = lambda x: f"x{med(x):.2f} ({np.percentile(x, 10):.1f}-{np.percentile(x, 90):.1f}; {x.min():.1f})"
    L = [f"IS 1, RESMI KOSU ({pd.Timestamp.now():%d.%m.%Y}). {kosu} eslenmis kura, 5 hisse, faizsiz, tavan/taban kilitli. Y = stop -%35 + iyilesme >= 0,50; S = yalniz stop -%35; B = bugunku. Veri sonu {idx[-1]:%Y-%m-%d}, test sonu {T1.SON}.", "",
         "donem | BIST100 | Y (%10-%90; en kotu) | S | B | Y/B | S/B | Y>B | en buyuk dusus Y/S/B | islem Y/S/B"]
    for d in range(len(DON)):
        y, s, r = w("Y", d), w("S", d), w("B", d); L.append(f"  {DON[d][0]:9s} | x{b[d]:.2f} | {g(y)} | {g(s)} | {g(r)} | {med(y) / med(r):.3f} | {med(s) / med(r):.3f} | {(y > r).sum()}/{kosu} | " + "/".join(f"%{100 * med(w(a, d, c='dd')):.1f}" for a in K) + " | " + "/".join(f"{med(w(a, d, c='n')):.0f}" for a in K))
    yl = {a: pd.DataFrame([Q[(a, ANA, k, "ana")]["yil"] for k in range(kosu)]) for a in K}; L.append("  yillar Y | S | B: " + " ; ".join(f"{q} " + " | ".join(f"%{100 * np.expm1(yl[a][q].median()):+.0f}" for a in K) for q in range(2021, 2027)))
    L.append("  tek islemde en kotu kayip, kura ortancasi Y/S/B: " + "/".join(f"%{med(w(a, c='enk')):.0f}" for a in K))
    nb = eski & (idx >= "2015-01-01")[:, None]; L.append(f"  AL hisse-gunu {nb.sum()}; iyilesme sartinda elenen {(nb & ~yeni).sum()}, bunun sirasi hic olmayan (banka disi) {(nb & san[None, :] & ~np.isfinite(Sr)).sum()}; muaf {(nb & ~san[None, :]).sum()} ({', '.join(z[(nb & ~san[None, :]).any(0)][:20])})")
    def degerlendir(a):
        y, r, yk, rk = w(a), w("B"), w(a, h="kotu"), w("B", h="kotu"); o = [med(w(a, d)) / med(w("B", d)) for d in range(4)]; h1, h0 = med(w(a, h="h5" + a)), med(w("B", h="h5" + a)); F = (yl[a] - yl["B"]).median(); eb = F.idxmax(); kal = float(np.exp(F.drop(eb).sum()))
        dd = [100 * (med(w(a, d, c="dd")) - med(w("B", d, c="dd"))) for d in (ANA, 5)]
        return [("1 2021-26 orani >= 1,10", med(y) / med(r) >= 1.10, f"{med(y) / med(r):.3f}"), ("2 dort donem >= 1,00", min(o) >= 1, " / ".join(f"{v:.3f}" for v in o)), ("3 gecen kura >= 150/200", (y > r).sum() >= .75 * kosu, f"{(y > r).sum()}/{kosu}"),
                (f"4 en iyi 5 sirket ({', '.join(en5[a])}) iki koldan cikinca > 1,00", h1 / h0 > 1, f"x{h1:.2f} / x{h0:.2f} = {h1 / h0:.3f}"), (f"5 en iyi yil ({eb}) cikinca > 1,00", kal > 1, f"{kal:.3f}"),
                ("6 dusus en cok 2 puan derin (2021-26, 2015-20)", max(dd) <= 2, " / ".join(f"{v:+.1f}" for v in dd)), ("7 kotumser: B ve BIST100 ustunde", med(yk) > med(rk) and med(yk) > b[ANA], f"x{med(yk):.2f}; B x{med(rk):.2f}; BIST100 x{b[ANA]:.2f}")]
    pay = med(w("Y")) / med(w("S")); L += ["", f"PARCA SARTI: iyilesmenin yalniz stopa katkisi 2021-26: {pay:.3f} (en az 1,03) -> {'iyilesme kalir, Y degerlendirilir' if pay >= 1.03 else 'iyilesme cikarilir, S (yalniz stop) degerlendirilir'}"]
    sec = "Y" if pay >= 1.03 else "S"; st = degerlendir(sec); L += ["", f"SARTLAR ({sec})"] + [f"  {a}: {c} -> {'TAMAM' if v else 'KALDI'}" for a, v, c in st] + [f"KARAR: {'GECTI' if all(x[1] for x in st) else 'KALDI'}"]
    txt = "\n".join(L); (dosya or D.ROOT / "temel" / "is1_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)

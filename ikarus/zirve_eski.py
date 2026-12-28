"""28 Ara 2026. 52 haftalik zirveye yakinlik, daha once GETIRISINE BAKILMAMIS 2006-06..2014-09 doneminde ise yariyor mu?
Sartlar claude/yol_sorgulama_1228.md S6 (hesaptan once yazildi). Karar olcusu: ust %30, aylik, esit agirlik, evren ortalamasina karsi.
Canli sisteme BAGLI DEGIL; yalniz test. Komut: temel zirve_eski"""
import numpy as np
import pandas as pd
from . import data as D

BAS, SON = "2006-06-01", "2014-09-30"
MAL = 0.002 + 0.0035      # degisen her birim icin: komisyon + yarim fark


def aylik(C, evren, M, idx, bas, son):
    """C: kapanis (gun x hisse, bosluk doldurulmus). M, evren: bool. Ay basi, bir onceki seansin bilgisi. -> (getiri, evren ort, adet)"""
    g = pd.Series(np.arange(len(idx)), idx); g = g[(idx >= bas) & (idx <= son)]
    ay = g.groupby([g.index.year, g.index.month]).first().values; ay = np.r_[ay, g.values[-1]]
    r, b, n, onc = [], [], [], np.zeros(C.shape[1])
    for a, c in zip(ay[:-1], ay[1:]):
        x = C[c] / C[a] - 1; u = evren[a - 1] & np.isfinite(x) & (x < 3) & (x > -0.9); m = M[a - 1] & u; k = m.sum(); w = m / k if k else np.zeros(len(m))
        r.append(np.nansum(np.where(m, w * x, 0)) - MAL * np.abs(w - onc).sum() if k >= 3 else np.nan); b.append(x[u].mean() if u.sum() else np.nan); n.append(k); onc = w
    return np.array(r), np.array(b), np.array(n), np.array([idx[a].year for a in ay[:-1]])


def t_(d):
    d = d[np.isfinite(d)]; return d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if len(d) > 5 else np.nan


def olcumler(K, V, idx):
    """K: kapanis DataFrame; V: 20 gunluk ort. hacim (TL)."""
    Cf = K.ffill(limit=10); H = Cf.rolling(250, min_periods=200).max(); z = (Cf / H)
    ev = (V.rank(axis=1, pct=True) > 0.25) & z.notna(); s = z.where(ev).rank(axis=1, pct=True)
    return Cf.values, ev.values, {"zirveye yakin ust %30 (KARAR)": (s >= 0.7).values, "zirveye yakin ust %10": (s >= 0.9).values, "zirveden uzak alt %30": (s <= 0.3).values}


def calistir():
    from . import portfoy_bt as P, temel as T, engine as E
    xu = P._xu_duzelt(D.xu100(start="2005-01-01")); xu = xu[xu.index < "2015-02-01"]; m3 = D.m3()
    px = D.prices(sorted(T.gecmis_birlesik()), start="2005-01-01"); px = {t: d[d.index < "2015-02-01"] for t, d in px.items()}; px = {t: d for t, d in px.items() if len(d) >= 400}
    K = pd.DataFrame({t: d["close"] for t, d in px.items()}).sort_index(); K = K[K.index.isin(xu.index)]; idx = K.index
    V = pd.DataFrame({t: (d["close"] * d["volume"]).rolling(20).mean() for t, d in px.items()}).reindex(idx)
    yuk = (xu > xu.rolling(200).mean()).shift(1).reindex(idx).fillna(False).astype(bool).values; TA = pd.DataFrame(False, index=idx, columns=K.columns)
    for t in K.columns:
        try:
            q = {c: np.any([E.compute(px[t], xu, m3, "D", ha=h, sig_mod="faz", c1_esik=c).sinyal.isin(P.AL).reindex(idx).fillna(False).astype(bool).values for h in (False, True)], axis=0) for c in (35, 50)}
            TA[t] = np.where(yuk, q[50], q[35])
        except Exception as e:
            print("atlandi", t, repr(e)[:80])
    C, ev, M = olcumler(K, V, idx); M["son 60 seansta teknik AL"] = (TA.astype(float).rolling(60, min_periods=1).max() > 0).values & ev
    L = ["ZIRVEYE YAKINLIK, BAKILMAMIS DONEM 2006-06..2014-09 (28 Ara 2026). Sartlar onceden: yol_sorgulama_1228 S6. Bilanco yok; bugun listede olan hisseler.",
         f"hisse {K.shape[1]}, evrende ay basina ortalama {ev[(idx >= BAS) & (idx <= SON)].sum(1).mean():.0f}; maliyet degisim basina %{100 * MAL:.2f}", "",
         "aylik ustunluk, puan (t) | tum donem | 2006-09 | 2010-14 | hisse/ay | pozitif ay"]
    for ad, m in M.items():
        r, b, n, y = aylik(C, ev, m, idx, BAS, SON); d = r - b; f = lambda q: f"{100 * np.nanmean(d[q]):+.2f} ({t_(d[q]):+.1f})"
        L.append(f"{ad:32s} | {f(y > 0)} | {f(y < 2010)} | {f(y >= 2010)} | {n.mean():.0f} | %{100 * np.nanmean(d > 0):.0f}")
        if "KARAR" in ad:
            o, t = np.nanmean(d), t_(d); kr = "BAGIMSIZ DESTEK VAR" if o > 0 and t >= 1.65 else ("DESTEK YOK (2021-26'ya ozgu sayilir)" if o <= 0 else "KANITLANMADI")
            yl = " ".join(f"{q}:{100 * np.nansum(d[y == q]):+.0f}" for q in sorted(set(y)))
    L += ["", "karar satiri yil yil (aylik farklarin toplami, puan): " + yl, f"KARAR: {kr}"]
    txt = "\n".join(L); (D.ROOT / "temel" / "zirve_eski_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)

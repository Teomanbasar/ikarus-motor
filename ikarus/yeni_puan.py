"""YENI PUAN (28 Ara 2026, Teoman onayi 20:56). Kural ve gecme sartlari: proje notu yeni_puan_sartlar_1228.
Bilancosu yeni iyilesen + fiyati 52 haftalik zirvesine yakin hisse. Teknik AL, Percentile, kalite ve deger KULLANILMAZ.
Test (`temel yeni_puan`) ile canli tarama (scan) ayni puanla() ve alinir() fonksiyonlarini kullanir."""
from __future__ import annotations

import json
import numpy as np
import pandas as pd

OLCU = ["sue_nk", "sue_faal", "satis_reel", "roe_ivme"]
AL_SIRA, SAT_SIRA = 0.90, 0.70
STOP, IZ_AKTIF, IZ_GERI = 0.20, 0.20, 0.25
O5_UST, O20X_ALT = 15.0, -25.0
BILANCO_GUN, SIRA_OMRU = 200, 8          # bilanco en fazla 200 gunluk; haftalik sira en cok 8 seans gecerli
ZIRVE_N, ZIRVE_MIN, BOSLUK = 250, 60, 10


def puanla(X: pd.DataFrame) -> pd.DataFrame:
    """X: o gunku likit, puanlanabilir, bilancosu guncel banka disi hisseler (OLCU + 'zirve'). Doner: iyilesme, zirve_sira, sira (0-1)."""
    r = X[OLCU].astype(float).rank(pct=True)
    iy = r.mean(axis=1).where(r.notna().sum(axis=1) >= 2)
    z = X["zirve"].astype(float).rank(pct=True)
    return pd.DataFrame({"iyilesme": iy, "zirve_sira": z, "sira": ((2 * iy + z) / 3).rank(pct=True)})


def zirve_orani(C: pd.DataFrame) -> pd.DataFrame:
    """Kapanis / son 250 seansin en yuksek kapanisi (o gun dahil). Eksik gun en cok 10 seans tasinir."""
    c = C.ffill(limit=BOSLUK)
    return c / c.rolling(ZIRVE_N, min_periods=ZIRVE_MIN).max()


def alinir(sira, o5, o20x):
    """Alis sarti (likidite ayrica bakilir)."""
    return (sira >= AL_SIRA) & (o5 <= O5_UST) & (o20x > O20X_ALT)


# ------------------------------------------------------------------------------------------------ CANLI
def canli(stocks: list, px: dict, xu: pd.Series, dosya) -> dict:
    """Her taramada: haftanin ilk islem gununde sira yenilenir, hafta boyunca gecerli. stocks'a 'yp' ekler; doner: hafta, liste, giren, cikan."""
    gun = pd.Timestamp(xu.index[-1]).tz_localize(None).normalize() if getattr(xu.index, "tz", None) is None else pd.Timestamp(xu.index[-1]).tz_convert("Europe/Istanbul").tz_localize(None).normalize()
    try:
        K = json.loads(dosya.read_text(encoding="utf-8"))
    except Exception:
        K = {"hafta": None, "sira": {}, "giris": {}}
    hafta = f"{gun.isocalendar()[0]}-{gun.isocalendar()[1]:02d}"
    if K.get("hafta") != hafta:
        rows = []
        for s in stocks:
            k = s.get("temel") or {}; i = k.get("isaretler") or {}; df = px.get(s["t"])
            if k.get("tip") != "sanayi" or (k.get("v3") or {}).get("sira") is None or df is None or not (s.get("likidite") or {}).get("likit"):
                continue
            if k.get("donem_gun") and (gun - pd.Timestamp(k["donem_gun"])).days > BILANCO_GUN:
                continue
            c = df["close"].dropna()
            if len(c) < ZIRVE_MIN:
                continue
            rows.append({"t": s["t"], **{o: i.get(o) for o in OLCU}, "zirve": float(c.iloc[-1] / c.iloc[-ZIRVE_N:].max())})
        if len(rows) < 100:   # veri eksikse eski siralar korunur
            print("[uyari] yeni puan: yalniz", len(rows), "hisse; siralama yenilenmedi")
        else:
            X = pd.DataFrame(rows).set_index("t"); R = puanla(X); once = {t for t, v in K["sira"].items() if v["sira"] >= AL_SIRA}
            for t, r in R.iterrows():
                if r["sira"] == r["sira"]:
                    K["sira"][t] = {"gun": f"{gun:%Y-%m-%d}", "sira": round(float(r["sira"]), 4), "iyi": round(float(r["iyilesme"]), 3), "zirve": round(float(X.at[t, "zirve"]), 3)}
            K["hafta"], K["gun"], K["n"] = hafta, f"{gun:%Y-%m-%d}", int(R["sira"].notna().sum())
            simdi = {t for t, v in K["sira"].items() if v["sira"] >= AL_SIRA and v["gun"] == K["gun"]}
            K["giren"] = sorted(simdi - once) if once else []; K["cikan"] = sorted(t for t in once if not R["sira"].get(t, 0) >= SAT_SIRA)
    K["sira"] = {t: v for t, v in K["sira"].items() if np.busday_count(v["gun"], f"{gun:%Y-%m-%d}") <= SIRA_OMRU}
    liste = []
    for s in stocks:
        v = K["sira"].get(s["t"])
        if not v:
            continue
        f = s.get("fiyat_ivme") or {}; lik = bool((s.get("likidite") or {}).get("likit"))
        al = bool(lik and f.get("o5") is not None and alinir(v["sira"], f["o5"], f.get("o20_x") if f.get("o20_x") is not None else -99))
        if al:
            K["giris"].setdefault(s["t"], f"{gun:%Y-%m-%d}"); liste.append(s["t"])
        s["yp"] = {"sira": v["sira"], "iyi": v["iyi"], "zirve": v["zirve"], "gun": v["gun"], "al": al, "giris": K["giris"].get(s["t"]) if al else None,
                   "neden": None if al else "sira" if v["sira"] < AL_SIRA else "sig" if not lik else "hizli" if (f.get("o5") or 0) > O5_UST else "dusus"}
    # %90'in altina inen hisse listeden cikmis sayilir; gecici 'hizli yukseldi' hali giris gununu sifirlamaz
    K["giris"] = {t: g for t, g in K["giris"].items() if (K["sira"].get(t) or {}).get("sira", 0) >= AL_SIRA}
    H = {s["t"]: s for s in stocks}; liste.sort(key=lambda t: -H[t]["yp"]["sira"])
    dosya.write_text(json.dumps(K, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {"hafta": K.get("hafta"), "gun": K.get("gun"), "n": K.get("n"), "liste": liste, "giren": K.get("giren", []), "cikan": K.get("cikan", [])}


# ------------------------------------------------------------------------------------------------ TEST
IPTAL = pd.Timestamp("2023-02-08")   # deprem: seans iptal edildi, islemler gecersiz
W_ = {}


def matrisler(P_, A, LK):
    """Testin alis (bool) ve sira matrisleri; siralama gunleri A.giris (haftanin ilk seansi ve yeni bilanco gunleri)."""
    idx, C = P_[0], P_[1]; z = C.columns; xu = P_[6]
    A = A[A.t.isin(z) & A.v3r.notna()].copy(); A["i"] = idx.get_indexer(A.giris); A["j"] = z.get_indexer(A.t); A = A[A.i >= 0]
    A = A[LK[A.i.values, A.j.values] & ((A.giris - A.bilgi).dt.days <= BILANCO_GUN).values]
    Z = zirve_orani(C).values; A["zirve"] = Z[A.i.values, A.j.values]; S = np.full(C.shape, np.nan)
    for i, g in A.groupby("i"):
        S[i, g.j.values] = puanla(g[OLCU + ["zirve"]].apply(pd.to_numeric, errors="coerce"))["sira"].values
    S = pd.DataFrame(S).ffill(limit=SIRA_OMRU).values
    c = C.ffill(limit=BOSLUK); o5 = 100 * (c / c.shift(5) - 1); o20x = (100 * (c / c.shift(20) - 1)).sub(100 * (xu / xu.shift(20) - 1), axis=0)
    with np.errstate(invalid="ignore"):
        al = alinir(S, o5.values, o20x.values) & LK & np.isfinite(C.values)
    return al, S


def _is(a):
    from . import portfoy_bt as P
    ad, dn, k, hal = a; (idx, C, PC, TK, SP), M = W_["P"], W_["M"][(ad, hal)]; _, b0, b1 = W_["DON"][dn]
    m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)); S = M["S"]
    if hal == "h5":
        S = S.copy(); S.iloc[:, W_["H5"][ad]] = "X"
    sr = np.random.default_rng([31, k]).random(C[m].shape); kw = {**P._CANLI2, **M["kw"]}
    if hal == "kotu":
        kw["batma"] = (0.02, 0.70, np.random.default_rng(5000 + k))
    e, T, poz = P.sim(idx[m], C[m], S[m], PC[m], M["VR"][m], TK[m], N=5, sira=sr, spread=SP[m] * (2 if hal == "kotu" else 1), taban_kilit=True, tavan_kilit=True, **kw)
    v = e["deger"].values.astype(float); o = {"W": v[-1] / v[0], "dd": -(v / np.maximum.accumulate(v) - 1).min(), "n": len(T)}
    if dn == 4 and hal == "ana":
        Cl = C[m].ffill().iloc[-1]; o["T"] = pd.concat([T[["t", "getiri"]], pd.DataFrame([(t, 100 * (Cl[t] / gf - 1)) for t, (_a, gf, _g) in poz.items()], columns=["t", "getiri"])]); y = pd.Series(v, e.index); s = y.groupby(y.index.year).last(); o["yil"] = s / s.shift(1).fillna(v[0]) - 1
    return a, o


def test(kosu=200, cikti=None):
    import os, multiprocessing as mp
    from . import data as D, t1_bt as T1
    P_, SP, A, BD, LK = T1.hazirla(); idx, C, S0, PC, VR, TK, xu, m3 = P_; z = C.columns
    C = C.copy(); C.loc[C.index == IPTAL] = np.nan; P_ = (idx, C, S0, PC, VR, TK, xu, m3); al, SR = matrisler(P_, A, LK)
    ortu = lambda M_, ad_=None: pd.DataFrame(np.where(M_, "AL tek tik", "X"), index=idx, columns=z)
    # sert likidite: gunluk ort. islem reel 15 mn TL (TUFE, 2 ay gecikmeli)
    from . import portfoy_bt as P
    VOL = pd.DataFrame(P.EKSTRA["VOL"]).reindex(index=idx, columns=z).values.astype(float); tf = D.tufe(update=False); cp = pd.Series(tf.astype(float).values, index=pd.to_datetime(tf.index) + pd.DateOffset(months=2)).reindex(idx, method="ffill").bfill().values
    LS = (VOL >= (15e6 * cp / cp[-1])[:, None]) & np.isfinite(C.values); al2, SR2 = matrisler(P_, A, LS); kay = lambda M_: np.vstack([np.zeros((1, M_.shape[1]), bool), M_[:-1]])
    vr = lambda s: pd.DataFrame(np.where(np.isfinite(s) & (s >= SAT_SIRA), s, -1.0), index=idx, columns=z); eski = np.isin(S0.values.astype(str), ["AL cift tik", "AL tek tik"]); KY = {"karal": 1000}
    M = {("YENI", "ana"): {"S": ortu(al), "VR": vr(SR), "kw": KY}, ("BUGUN", "ana"): {"S": ortu(eski), "VR": VR, "kw": {}},
         ("YENI", "kotu"): {"S": ortu(kay(al2)), "VR": vr(SR2), "kw": KY}, ("BUGUN", "kotu"): {"S": ortu(kay(eski & LS)), "VR": VR, "kw": {}}}
    for a in ("YENI", "BUGUN"):
        M[(a, "h5")] = M[(a, "ana")]
    DON = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", T1.SON), ("2021-26", "2021-01-01", T1.SON), ("2015-2026", "2015-01-01", T1.SON)]
    W_.clear(); W_.update({"P": (idx, C, PC, TK, SP), "M": M, "DON": DON, "H5": {}}); ctx = mp.get_context("fork"); med = np.median
    with ctx.Pool(os.cpu_count()) as pool:
        Q = dict(pool.imap_unordered(_is, [(a, d, k, "ana") for a in ("YENI", "BUGUN") for d in range(6) for k in range(kosu)] + [(a, 4, k, "kotu") for a in ("YENI", "BUGUN") for k in range(kosu)], chunksize=4))
    T = pd.concat([Q[("YENI", 4, k, "ana")]["T"] for k in range(kosu)]); f = T.assign(l=np.log1p(T.getiri.astype(float).clip(lower=-99.9) / 100) / 5).groupby("t").l.sum().sort_values(ascending=False) / kosu; W_["H5"] = {"YENI": [z.get_loc(t) for t in f.index[:5]]}
    with ctx.Pool(os.cpu_count()) as pool:
        Q.update(dict(pool.imap_unordered(_is, [("YENI", 4, k, "h5") for k in range(kosu)], chunksize=4)))
    w = lambda a, d, h="ana", c="W": np.array([Q[(a, d, k, h)][c] for k in range(kosu)], float); xv = xu.values.astype(float); b = []
    for _, d0, d1 in DON:
        mm = np.where((idx >= pd.Timestamp(d0)) & (idx <= pd.Timestamp(d1)))[0]; b.append(xv[mm[-1]] / xv[mm[0]])
    L = [f"YENI PUAN, RESMI KOSU ({pd.Timestamp.now():%d.%m.%Y}). {kosu} eslenmis kosu, 5 hisse, faizsiz, tavanda alinmaz / tabanda satilmaz, 8 Subat 2023 yok sayilir. Veri sonu {idx[-1]:%Y-%m-%d}, test sonu {T1.SON}, {len(z)} hisse.", "",
         "donem | BIST100 | YENI ortanca (%10-%90; en kotu) | BUGUN ortanca (%10-%90; en kotu) | oran | yeni kazanir | en buyuk dusus yeni/bugun | islem yeni/bugun"]
    g = lambda x: f"x{med(x):.2f} ({np.percentile(x, 10):.1f}-{np.percentile(x, 90):.1f}; {x.min():.1f})"
    for d in range(6):
        y, r = w("YENI", d), w("BUGUN", d); L.append(f"  {DON[d][0]:9s} | x{b[d]:.2f} | {g(y)} | {g(r)} | {med(y) / med(r):.2f} | {(y > r).sum()}/{kosu} | %{100 * med(w('YENI', d, c='dd')):.0f}/%{100 * med(w('BUGUN', d, c='dd')):.0f} | {med(w('YENI', d, c='n')):.0f}/{med(w('BUGUN', d, c='n')):.0f}")
    yl = lambda a: pd.DataFrame([Q[(a, 4, k, "ana")]["yil"] for k in range(kosu)]).median(); xs = pd.Series(xv, idx).groupby(idx.year).last(); L.append("  yillar yeni | bugun: " + " ; ".join(f"{y} %{100 * yl('YENI')[y]:+.0f} | %{100 * yl('BUGUN')[y]:+.0f}" for y in range(2021, 2027)))
    y5, r5, h5, yk, rk = w("YENI", 4), w("BUGUN", 4), w("YENI", 4, "h5"), w("YENI", 4, "kotu"), w("BUGUN", 4, "kotu"); o = [med(w("YENI", d)) / med(w("BUGUN", d)) for d in range(4)]
    st = [("1 2021-26 >= x12", med(y5) >= 12, f"x{med(y5):.2f}"), ("2 donemler (ilk uc >= 1,00; 2025-26 >= 0,95)", min(o[:3]) >= 1 and o[3] >= .95, " / ".join(f"{v:.2f}" for v in o)), ("3 bugunkunu gecen kosu >= 150/200", (y5 > r5).sum() >= .75 * kosu, f"{(y5 > r5).sum()}/{kosu}"),
          (f"4 en iyi 5 sirket ({', '.join(f.index[:5])}) haric >= x12", med(h5) >= 12, f"x{med(h5):.2f}"), ("5 kotumser hal: bugunkunun ve BIST100'un ustunde", med(yk) > med(rk) and med(yk) > b[4], f"yeni x{med(yk):.2f}, bugun x{med(rk):.2f}, BIST100 x{b[4]:.2f}")]
    gec = all(s[1] for s in st); L += ["", "SARTLAR"] + [f"  {a}: {c} -> {'TAMAM' if v else 'KALDI'}" for a, v, c in st] + [f"KARAR: {'GECTI' if gec else 'KALDI'}"]
    sg = np.where(idx <= pd.Timestamp(T1.SON))[0][-1]; L += ["", f"gunluk aday ortanca (2021+): {med(al[idx >= '2021-01-01'].sum(1)):.0f}"]
    txt = "\n".join(L); (cikti or D.ROOT / "temel" / "yeni_puan_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)
    return al, SR, P_, LK

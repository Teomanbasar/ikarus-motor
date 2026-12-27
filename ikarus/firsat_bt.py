"""Firsatlar + faz motoru islem simulasyonu (12 Kas 2026, Teoman: "faz motoru yeni firsatlar mantigiyla kar ettirir mi?").

Her gun, her hisse icin o gun BILINEN son bilanco (yayin varsayimi: Q4 +100, digerleri +75 gun) ile:
  firsat = temel puan (esit agirlik) donem kesitinin en ust %20'si + kotu surpriz degil
           + IKARUS Percentile <= 20 + son 20 gunde endekse gore <= +%10 + son 5 gunde <= +%15
Islem: sinyal gununun ertesi kapanisinda al, cikis sinyalinin ertesi kapanisinda sat. Hisse basina ayni anda tek islem.
Maliyet: gidis-donus %0.3 dusulur. Getiri BIST100'e gore fazla getiri (%).
Cikti: temel/fbt_sonuc.txt, temel/fbt_islemler.csv.gz
"""
from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd

from . import data as D
from . import engine as E
from . import temel_bt2 as B

R = D.ROOT / "temel"
MALIYET = 0.3
AL = ("ALINABILIR", "TOPLANIYOR", "YAKIN")


# 22 Kas: deger bileseni secenekleri (test icin). "kar" = canli (net kar / PD ve PD/DD).
DEGERLER = {"kar": ["kaz_get", "pddd"], "faal": ["fv_get", "pddd"], "kar+faal": ["kaz_get", "fv_get", "pddd"],
            "favok": ["fav_get", "pddd"], "faal_tek": ["fv_get"]}
DEGER = "favok"   # 22 Kas: canli da bu
DEGERLER["favok+sna"] = ["fav_get", "sna_get", "pddd"]
DEGERLER["favok_std"] = ["fav_std_get", "pddd"]   # 5 Ara: standart FAVOK (diger faaliyet gelir/gideri haric)
KALITELER = {"canli": ["F", "roe"], "roic": ["F", "roic"], "nakit": ["F", "roe", "nakit_kal"], "roic+nakit": ["F", "roic", "nakit_kal"]}
KALITE = "canli"
HAM_DONDUR = False
DEGER_AGIRLIK = 1.0
SEKTOR = False
POTANSIYEL = False
DOVPOZ = None   # 13 Ara: "A" = v3e dorduncu bilesen (esit agirlik), "B" = doviz pozisyonu en kotu %20 v3r=0 (alinmaz/elde ise bilanco bozuldu)
SEKTOR_MAP = {}
GYO_GRUP = False
GYO_SET = set()
GYO_TABAN = 0.6
HAREKET_AGIRLIK = 1.0   # 20 Ara: v3 bilesen agirliklari (canli esit)
KALITE_AGIRLIK = 1.0
BANKA_TAB = None   # 16 Ara: {banka: {(yil, ay): kalemler}} (temel/bankalar.json) verilirse bankalar da puanlanir (scan._temel_v3 banka kolu)
BANKA_HARIC = {"ISBTR"}   # canlida AYRI_SINIF
# 16 Ara (Teoman: her banka turu kendi icinde, az sirketli grupta ust %20 gevsesin/kalksin; olcum duzeltmeleri)
BANKA_GRUP = False        # True: gelir_reel (satis_reel yerine), turlere gore siralama, sermaye yedegi
KUCUK_MOD = None          # None | "gevsek" (v3r + 0.2: ust %40 al, alt %40 sat) | "kaldir" (siralama sarti yok, yalniz kotu surpriz)
KUCUK_N = 20
SIGORTA_DAHIL = False
SIGORTA = {"AGESA", "AKGRT", "ANHYT", "ANSGR", "RAYSG", "TURSG"}
KALKINMA = {"TSKB", "KLNMA"}
SERMAYE_YEDEK = {}        # t -> pay sayisi (bugunku piyasa degeri / son fiyat); 2OA yoksa
DEGERLER.update({"kar_pk": ["kaz_pk", "pddd"], "kar_pk2": ["kaz_pk2", "pddd"], "yok": [], "pddd": ["pddd"], "favok+pk": ["fav_get", "kaz_pk", "pddd"]})


HAM_FIYAT = None   # 24 Ara (test): {t: temettu dusulmemis kapanis serisi}; verilirse piyasa degeri bununla hesaplanir
HAM_BILGI = {"var": 0, "yok": 0, "oran": []}


HAM_BOL = None   # 24 Ara (test): {t: (Yahoo Close, bolunmeler)}; verilirse o gunku gercek pay sayisiyla piyasa degeri
BOL_BILGI = {"var": 0, "yok": 0, "elle": 0, "oran": [], "son": {}}
DONUK = None     # 24 Ara (test): ({donemler}, referans donem): o donemlerin v3r / kotu degeri referans donemden tasinir (sizinti kontrolu)


def _mcap_fiyat(t, df, j, e=None, pay=None):
    """Giris gununden onceki kapanis, piyasa degeri icin. HAM_FIYAT yoksa duzeltilmis fiyat (eski davranis).
    HAM_BOL: PD = Close(g) x (bilanco gununden SONRAKI bolunme carpanlari) x bilanco gunundeki odenmis sermaye. Yahoo'nun bilmedigi
    bolunmede Close zaten hamdir; bilanco ile g arasindaysa tek gunluk > %25 dususten carpan bulunur. Donus: PD / pay."""
    if HAM_BOL is not None and e is not None and pay and pay == pay and t in HAM_BOL and _ok(e.get("sermaye_d")) and e["sermaye_d"] > 0:
        c, b = HAM_BOL[t]; g_ = df.index[j - 1]; bg = e["sermaye_gun"]
        x = c.asof(g_) if len(c) else np.nan
        if x == x and x > 0:
            k = float(b[b.index > bg].prod()) if len(b) else 1.0
            ara = c[(c.index > bg - pd.Timedelta(days=5)) & (c.index <= g_)]
            r_ = (ara / ara.shift(1)).dropna()
            for q_ in r_[r_ < 0.75]:
                k /= float(q_); BOL_BILGI["elle"] += 1
            pd_ = float(x) * k * float(e["sermaye_d"])
            BOL_BILGI["var"] += 1; BOL_BILGI["son"][t] = (g_, pd_)
            h = HAM_FIYAT.get(t) if HAM_FIYAT is not None else None
            y = h.asof(g_) if h is not None and len(h) else np.nan
            if y == y and y > 0:
                BOL_BILGI["oran"].append((g_.year, float(y) * float(pay) / pd_))
            return pd_ / float(pay)
    if HAM_BOL is not None:
        BOL_BILGI["yok"] += 1
    p = float(df["close"].iloc[j - 1])
    if HAM_FIYAT is None:
        return p
    h = HAM_FIYAT.get(t)
    x = h.asof(df.index[j - 1]) if h is not None and len(h) else np.nan
    if not (x == x and x > 0):
        HAM_BILGI["yok"] += 1
        return p
    HAM_BILGI["var"] += 1; HAM_BILGI["oran"].append((df.index[j - 1].year, p / float(x)))
    return float(x)


def _ok(v):
    return v is not None and not (isinstance(v, float) and np.isnan(v))


PIT = False       # 25 Ara (test): siralama donem icinde degil, her hafta (ve her yeni bilancoda) O GUN BILINEN en son bilancolarla. Canli da boyle.
PIT_YAS = 400     # bu kadar gunden eski bilanco siralamaya hic girmez


def _pit_ac(A, px, kolonlar):
    """Olay satirlarini takvim gunlerine acar: her siralama gunu G icin sirketin giris <= G olan en son DONEMI. Deger olculeri G'den onceki kapanisla
    yenilenir (bilanco gunundeki piyasa degeri x fiyat degisimi). 'donem' siralama gunu, 'bdonem' asil donem, 'bilgi' bilancoyu ogrendigimiz gun."""
    gun = pd.DatetimeIndex(sorted(set().union(*[set(px[t].index) for t in list(A["t"].unique())])))
    hafta = pd.Series(gun, index=gun).groupby(gun - pd.to_timedelta(gun.weekday, unit="D")).first()
    G = pd.DatetimeIndex(sorted(set(hafta.values) | set(pd.DatetimeIndex(A["giris"].unique()).values)))
    G = G[G >= A["giris"].min()]
    Gv = G.values; par = []
    for t, a in A.sort_values(["giris", "donem"]).groupby("t", sort=False):
        a = a[a["donem"] >= a["donem"].cummax()]   # sonradan ogrenilen eski donem yeniyi ezmesin
        gv = a["giris"].values
        k = np.searchsorted(gv, Gv, side="right") - 1
        df = px[t]; iv = df.index.values; c = df["close"].values.astype(float)
        j = np.searchsorted(iv, Gv, side="left") - 1
        kk, jj = np.clip(k, 0, None), np.clip(j, 0, None)
        ok = (k >= 0) & (j >= 0) & ((Gv - gv[kk]) / np.timedelta64(1, "D") <= PIT_YAS) & ((Gv - iv[jj]) / np.timedelta64(1, "D") <= 15)
        if not ok.any():
            continue
        je = np.clip(np.searchsorted(iv, gv, side="left") - 1, 0, None)
        kk, jj = kk[ok], jj[ok]
        b = a.iloc[kk][["t", "donem", "giris", "pddd", "kaz_get", "_mcap"] + (["_nb"] if "_nb" in a else []) + kolonlar].copy()
        oran = c[jj] / c[je[kk]]
        b["bilgi"], b["bdonem"] = b["giris"].values, b["donem"].values
        b["giris"] = Gv[ok]
        b["pddd"] = b["pddd"].astype(float).values * oran
        b["kaz_get"] = b["kaz_get"].astype(float).values / oran
        b["_mcap"] = b["_mcap"].astype(float).values * oran
        par.append(b)
    X = pd.concat(par, ignore_index=True)
    X["donem"] = X["giris"].dt.strftime("%Y-%m-%d")
    if "_nb" in X:
        ev = X["_mcap"].astype(float) + pd.to_numeric(X["_nb"], errors="coerce")
        X["fav_get"] = np.where(ev > 0, pd.to_numeric(X["favok_ttm"], errors="coerce") / ev, np.nan)
        for f in ["fv_get", "fav_std_get", "sna_get", "nakit_kal", "roic", "kaz_pk", "kaz_pk2", "buyume3", "marj_deg", "capex_amort"]:
            X[f] = np.nan
    if "_nb" in X:
        PIT_BILGI.update({"gun": len(G), "satir": len(X), "sirket_gun": len(X) / max(1, len(G))})
    return X


PIT_BILGI = {}
KAYIT = None      # 27 Ara (yalniz test): dict verilirse siralamanin ham olculeri saklanir


def puanlar(O, px):
    """Her bilanco olayina giris gunu fiyatiyla deger olcutleri, sonra donem kesitinde siralama."""
    rows = []
    for _, e in O.iterrows():
        df = px.get(e["t"])
        if df is None or e["tip"] != "sanayi":
            continue
        j = df.index.searchsorted(e["yayin"], side="right")
        if j >= len(df) or j < 1:
            continue
        mcap = _mcap_fiyat(e["t"], df, j, e, e["sermaye_son"]) * (e["sermaye_son"] or np.nan)
        r = e.to_dict()
        r["giris"] = df.index[j]
        r["pddd"] = mcap / e["oz"] if e.get("oz") and e["oz"] > 0 else np.nan
        r["kaz_get"] = e["nk_ttm"] / mcap if e.get("nk_ttm") is not None and mcap > 0 else np.nan
        nb = e.get("netborc")
        ev = mcap + nb if nb is not None and not pd.isna(nb) else np.nan
        r["fv_get"] = e["fk_ttm"] / ev if e.get("fk_ttm") is not None and not pd.isna(e.get("fk_ttm")) and ev > 0 else np.nan
        r["fav_std_get"] = e["favok_std_ttm"] / ev if e.get("favok_std_ttm") is not None and not pd.isna(e.get("favok_std_ttm")) and ev > 0 else np.nan
        r["fav_get"] = e["favok_ttm"] / ev if e.get("favok_ttm") is not None and not pd.isna(e.get("favok_ttm")) and ev > 0 else np.nan
        r["sna_get"] = e["sna_ttm"] / ev if _ok(e.get("sna_ttm")) and ev > 0 else np.nan
        nk_, fn_, va_ = e.get("nk_ttm"), e.get("fnakit_ttm"), e.get("varlik")
        r["nakit_kal"] = (fn_ - nk_) / va_ if _ok(nk_) and _ok(fn_) and _ok(va_) and va_ > 0 else np.nan
        ic = (e.get("oz") or np.nan) + (nb if _ok(nb) else np.nan)
        r["roic"] = e["favok_ttm"] / ic if _ok(e.get("favok_ttm")) and ic > 0 else np.nan
        s0, s1, s3, t3 = e.get("satis_ttm"), e.get("satis1_ttm"), e.get("satis3_ttm"), e.get("tufe3")
        r["buyume3"] = (s0 / s3 / t3) ** (1 / 3) - 1 if _ok(s0) and _ok(s3) and _ok(t3) and s0 > 0 and s3 > 0 else np.nan
        f0, f1 = e.get("favok_ttm"), e.get("favok1_ttm")
        r["marj_deg"] = f0 / s0 - f1 / s1 if _ok(f0) and _ok(f1) and _ok(s0) and _ok(s1) and s0 > 0 and s1 > 0 else np.nan
        am = (f0 - e["fk_ttm"]) if _ok(f0) and _ok(e.get("fk_ttm")) else np.nan
        cx = e.get("capex_ttm")
        r["capex_amort"] = cx / am if _ok(cx) and _ok(am) and am > 0 else np.nan
        r["sektor"] = SEKTOR_MAP.get(e["t"], "?")
        for k_ in ("pk_ttm", "pk2_ttm"):
            pk = e.get(k_)
            r["kaz_" + k_[:-4]] = (e["nk_ttm"] - 0.75 * (pk if _ok(pk) else 0.0)) / mcap if _ok(e.get("nk_ttm")) and mcap > 0 else np.nan
        r["_mcap"], r["_nb"] = mcap, nb
        rows.append(r)
    A = pd.DataFrame(rows)
    if PIT:
        A = _pit_ac(A, px, ["sue_nk", "sue_faal", "satis_reel", "roe_ivme", "roe", "F", "nk_ttm", "fnakit_ttm", "favok_ttm", "sektor"])
    g = A.groupby("donem")
    if SEKTOR:  # deger olcutleri sektor icinde siralanir (sektorde 5'ten az sirket varsa tum piyasa)
        gs = A.groupby(["donem", "sektor"])
        n = gs["t"].transform("count")
    q = {}
    for f in ["sue_nk", "sue_faal", "satis_reel", "roe_ivme", "kaz_get", "roe", "F", "fv_get", "fav_get", "fav_std_get", "sna_get", "nakit_kal", "roic", "kaz_pk", "kaz_pk2"]:
        q[f] = g[f].rank(pct=True)
    for f in ["buyume3", "marj_deg", "capex_amort"]:
        q[f] = g[f].rank(pct=True)
    q["pddd"] = 1 - g["pddd"].rank(pct=True)
    if SEKTOR:
        for f in ["fav_get", "kaz_get", "kaz_pk"]:
            q[f] = gs[f].rank(pct=True).where(n >= 5, q[f])
        q["pddd"] = (1 - gs["pddd"].rank(pct=True)).where(n >= 5, q["pddd"])
    H4 = pd.concat([q["sue_nk"], q["sue_faal"], q["satis_reel"], q["roe_ivme"]], axis=1)
    h = H4.mean(axis=1).where(H4.notna().sum(axis=1) >= 2)
    k = pd.concat([q[x] for x in KALITELER[KALITE]], axis=1).mean(axis=1)
    d = pd.concat([q[k] for k in DEGERLER[DEGER]], axis=1).mean(axis=1) if DEGERLER[DEGER] else None
    wh, wk = HAREKET_AGIRLIK, KALITE_AGIRLIK   # 20 Ara: agirlik testi (canli 1 / 1 / 1)
    A["v3"] = (wh * h + wk * k) / (wh + wk) if d is None or DEGER_AGIRLIK == 0 else (wh * h + wk * k + DEGER_AGIRLIK * d) / (wh + wk + DEGER_AGIRLIK)
    if POTANSIYEL:
        p = pd.concat([q["buyume3"], q["marj_deg"], q["capex_amort"]], axis=1).mean(axis=1)
        A["v3"] = (A["v3"] * 3 + p.fillna(0.5)) / 4
    if DOVPOZ == "A" and "dovpoz" in A:
        qd = g["dovpoz"].rank(pct=True)
        w_ = 0 if d is None else DEGER_AGIRLIK
        A["v3"] = (A["v3"] * (2 + w_) + qd.fillna(0.5)) / (3 + w_)
    A["v3r"] = A["v3"].groupby(A["donem"]).rank(pct=True)
    if DOVPOZ == "B" and "dovpoz" in A:
        A.loc[g["dovpoz"].rank(pct=True) <= 0.2, "v3r"] = 0.0
    if GYO_GRUP and GYO_SET:  # 23 Kas: GYO'lar kendi icinde (ama tum piyasada en az %60 sirada olmali)
        g_ = A["t"].isin(GYO_SET)
        rg = A.loc[g_, "v3"].groupby(A.loc[g_, "donem"]).rank(pct=True)
        A.loc[g_, "v3r"] = np.where(A.loc[g_, "v3r"] >= GYO_TABAN, rg, A.loc[g_, "v3r"])
    A["kotu"] = (q["sue_nk"] <= 0.2) & (q["sue_faal"] <= 0.2)
    if HAM_DONDUR:
        return A
    # 24 Ara (dis gorus 1, fikir 2): tahakkuk kapisi. Yalniz kayit; canli puana girmez.
    nk_a, fn_a = pd.to_numeric(A["nk_ttm"], errors="coerce"), pd.to_numeric(A["fnakit_ttm"], errors="coerce")
    TAHAKKUK["A"] = pd.DataFrame({"t": A["t"], "giris": A["giris"], "veto": (q["nakit_kal"] <= 0.2) | ((fn_a < 0) & (nk_a > 0))})
    out = A[["t", "donem", "giris", "v3r", "kotu"] + (["bilgi", "bdonem"] if PIT else [])]
    if KAYIT is not None and PIT:   # 27 Ara: bilanco karnesi
        K_ = A[["t", "giris", "bilgi", "bdonem", "v3r", "sue_nk", "sue_faal", "satis_reel", "roe_ivme", "F", "roe", "fav_get", "pddd"]].copy()
        e_ = O.drop_duplicates(["t", "donem"]).set_index(["t", "donem"])[["k_nakit", "k_efk", "k_marj", "k_borc", "oz", "gercek"]]
        KAYIT["A"] = K_.join(e_, on=["t", "bdonem"])
    if PIT:   # bagimsiz kontrol icin: her sirket-donem siralamada ILK hangi gun kullanildi
        PIT_BILGI["ilk"] = A.groupby(["t", "bdonem"])["giris"].min()
    if DONUK is not None:
        out = out.copy(); rf = out[out["donem"] == DONUK[1]].drop_duplicates("t").set_index("t"); m_ = out["donem"].isin(DONUK[0])
        out.loc[m_, "v3r"] = out.loc[m_, "t"].map(rf["v3r"]).values
        out["kotu"] = out["kotu"].astype(bool); out.loc[m_, "kotu"] = out.loc[m_, "t"].map(rf["kotu"].astype(bool)).fillna(False).astype(bool).values
    if BANKA_TAB:
        bn_ = _banka_v3(O, px); out = pd.concat([out, bn_], ignore_index=True)
        if KAYIT is not None:
            KAYIT["banka"] = bn_.copy()
    return out


def _banka_v3(O, px):
    """16 Ara: canli scan._temel_v3(tip='banka') ile ayni formul, gecmis bilanco olaylarinda. Bankalar kendi icinde siralanir
    (donemde en az 8 banka). hareket (sue_nk, satis_reel, roe_ivme; >=2), kalite (F, roe), deger (net kar/PD, PD/DD);
    banka = NIM degisimi, maliyet/gelir (dusuk iyi), risk maliyeti (dusuk iyi), komisyon reel buyume (>=2);
    toplam = (h+k+d)/3 x 5/9 + banka x 4/9; v3r = toplamin donem ici sirasi; kotu = sue_nk ve satis_reel alt %20."""
    from . import temel as T_
    cols = ["nim_deg", "maliyet_gelir", "risk_maliyeti", "komisyon_reel"]
    rows = []
    for _, e in O[O["tip"] == "banka"].iterrows():
        t = e["t"]
        sig_ = SIGORTA_DAHIL and t in SIGORTA
        if (t not in BANKA_TAB and not sig_) or t in BANKA_HARIC or px.get(t) is None:
            continue
        df = px[t]
        j = df.index.searchsorted(e["yayin"], side="right")
        if j >= len(df) or j < 1:
            continue
        sm_ = e["sermaye_son"] if e.get("sermaye_son") and e["sermaye_son"] == e["sermaye_son"] else (SERMAYE_YEDEK.get(t) if BANKA_GRUP else None)
        mcap = _mcap_fiyat(t, df, j, e, sm_) * (sm_ or np.nan)
        y, m = map(int, e["donem"].split("/"))
        try:
            bo = T_.banka_olculer(BANKA_TAB[t], (y, m)) if t in BANKA_TAB and (y, m) in BANKA_TAB[t] else {}
        except Exception:
            bo = {}
        r = {k: e.get(k) for k in ("t", "donem", "sue_nk", "satis_reel", "roe_ivme", "F", "roe")}
        r["giris"] = df.index[j]
        r["pddd"] = mcap / e["oz"] if e.get("oz") and e["oz"] > 0 and mcap > 0 else np.nan
        r["kaz_get"] = e["nk_ttm"] / mcap if _ok(e.get("nk_ttm")) and mcap > 0 else np.nan
        for c in cols:
            r[c] = bo.get(c)
        if BANKA_GRUP:
            r["satis_reel"] = bo.get("gelir_reel")
            r["tur"] = "sigorta" if sig_ else ("kalkinma" if t in KALKINMA else "mevduat")
        else:
            r["tur"] = "banka"
        r["_mcap"] = mcap
        rows.append(r)
    if not rows:
        return pd.DataFrame(columns=["t", "donem", "giris", "v3r", "kotu"])
    A = pd.DataFrame(rows)
    for c in ["sue_nk", "satis_reel", "roe_ivme", "F", "roe", "pddd", "kaz_get"] + cols:
        A[c] = pd.to_numeric(A[c], errors="coerce")
    if PIT:
        A = _pit_ac(A, px, ["sue_nk", "satis_reel", "roe_ivme", "F", "roe", "tur"] + cols)
    g = A.groupby(["donem", "tur"])
    n = g["t"].transform("count")
    r = {c: g[c].rank(pct=True) for c in ["sue_nk", "satis_reel", "roe_ivme", "F", "roe", "kaz_get"] + cols}
    r["pddd"] = 1 - g["pddd"].rank(pct=True)
    r["maliyet_gelir"] = 1 - r["maliyet_gelir"]; r["risk_maliyeti"] = 1 - r["risk_maliyeti"]
    H = pd.concat([r["sue_nk"], r["satis_reel"], r["roe_ivme"]], axis=1)
    har = H.mean(axis=1).where(H.notna().sum(axis=1) >= 2)
    kal = pd.concat([r["F"], r["roe"]], axis=1).mean(axis=1)
    deg = pd.concat([r["kaz_get"], r["pddd"]], axis=1).mean(axis=1)
    Bk = pd.concat([r[c] for c in cols], axis=1)
    bnk = Bk.mean(axis=1).where(Bk.notna().sum(axis=1) >= 2)
    hkd = (HAREKET_AGIRLIK * har + KALITE_AGIRLIK * kal + DEGER_AGIRLIK * deg) / (HAREKET_AGIRLIK + KALITE_AGIRLIK + DEGER_AGIRLIK)
    A["v3"] = (hkd * 5 + bnk.fillna(hkd) * 4) / 9
    A["v3r"] = A["v3"].groupby([A["donem"], A["tur"]]).rank(pct=True).where(n >= (2 if BANKA_GRUP else 8))
    A["kotu"] = (r["sue_nk"] <= 0.2) & (r["satis_reel"] <= 0.2)
    if BANKA_GRUP and KUCUK_MOD:
        kc = (n < KUCUK_N) & A["v3r"].notna()
        A.loc[kc, "v3r"] = (A.loc[kc, "v3r"] + 0.2).clip(upper=1.0) if KUCUK_MOD == "gevsek" else 1.0
    BANKA_BILGI.clear(); BANKA_BILGI.update({"olay": len(A), "banka": A.t.nunique(), "donem_banka": float(n.mean()),
                                             "v3_olan": int(A.v3r.notna().sum()), "ilk": str(A.donem.min())})
    A["hareket"], A["kalite"], A["deger"], A["banka"] = har, kal, deg, bnk
    BANKA_HAM["A"] = A
    return A[["t", "donem", "giris", "v3r", "kotu"] + (["bilgi", "bdonem"] if PIT else [])]


BANKA_BILGI = {}
TAHAKKUK = {}
BANKA_HAM = {}


def simule(t, idx, c, x, giris_m, cikis_f, maxb=126):
    """giris_m: bool dizi (o gun giris sinyali). cikis_f(i, j0) -> neden ya da None."""
    out = []
    i = 1
    n = len(c)
    while i < n - 1:
        if giris_m[i] and not giris_m[i - 1]:
            j0 = i + 1                      # ertesi kapanista al
            k = j0 + 1
            neden = None
            while k < n - 1:
                neden = cikis_f(k, j0)
                if neden or k - j0 >= maxb:
                    neden = neden or "sure"
                    break
                k += 1
            if k >= n - 1:
                break                         # acik islem, sayma
            s = k + 1                         # ertesi kapanista sat
            r = 100 * (c[s] / c[j0] - 1) - MALIYET
            xr = 100 * (x[s] / x[j0] - 1)
            out.append((t, idx[j0], s - j0, r, r - xr, neden))
            i = s
        i += 1
    return out


def main():
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    m3 = D.m3()
    O = B.olaylar(G, m3)
    px = D.prices(sorted(O["t"].unique()))
    xu = D.xu100()
    P = puanlar(O, px)
    print("puanli olay", len(P))
    ISL = {}
    SURE = []
    for n_, (t, df) in enumerate(sorted(px.items())):
        ev = P[P["t"] == t].sort_values("giris")
        if ev.empty or len(df) < 300:
            continue
        try:
            r46 = E.compute(df, xu, m3, "D")
            rfz = E.compute(df, xu, m3, "D", sig_mod="faz")
            rha = E.compute(df, xu, m3, "D", ha=True, sig_mod="faz")
        except Exception:
            continue
        idx = r46.index
        c = r46["close"].values.astype(float)
        x = xu.reindex(idx).ffill().values
        pct = r46["percentile"].values
        s46 = r46["sinyal"].values
        sfz = rfz["sinyal"].values
        vol = (df["close"] * df["volume"]).reindex(idx).rolling(20).mean().values
        # o gun bilinen son bilanco
        gv = ev["giris"].values.astype("datetime64[ns]")
        k = np.searchsorted(gv, idx.values.astype("datetime64[ns]"), side="right") - 1
        kk = np.clip(k, 0, None)
        v3r = np.where(k >= 0, ev["v3r"].values[kk].astype(float), np.nan)
        kotu = np.where(k >= 0, ev["kotu"].values[kk].astype(bool), False)
        yas = np.where(k >= 0, (idx.values.astype("datetime64[ns]") - gv[kk]) / np.timedelta64(1, "D"), 9999)
        guncel = yas <= 200
        cs = pd.Series(c)
        o5 = (100 * (cs / cs.shift(5) - 1)).values
        o20x = (100 * (cs / cs.shift(20) - 1) - 100 * (pd.Series(x) / pd.Series(x).shift(20) - 1)).values
        temel_ok = guncel & (v3r >= 0.8) & ~kotu
        o20 = (100 * (cs / cs.shift(20) - 1)).values
        gun = cs.pct_change()
        taban10 = (gun <= -0.095).rolling(10).sum().fillna(0).values
        tarih_ok = idx >= pd.Timestamp("2020-09-01")
        kacmamis = (o20x <= 10) & (o5 <= 15)
        cokus_ok = (o20 >= -25) & (taban10 < 2)                       # canlidaki filtre (12 Kas)
        cokus_rel = (o20x >= -25) & ~((taban10 >= 4) & (o20x < -15))   # oneri: endekse gore
        baz = temel_ok & (pct <= 20) & kacmamis & (vol > 5e6) & tarih_ok
        firsat = baz & cokus_ok
        firsat_rel = baz & cokus_rel
        firsat_yok = baz
        pct_ha = rha["percentile"].reindex(idx).values
        sha = rha["sinyal"].reindex(idx).values
        firsat_ha = temel_ok & (pct_ha <= 20) & kacmamis & (vol > 5e6) & tarih_ok & cokus_rel
        ha_al = np.isin(sha, AL)
        fz_al = np.isin(sfz, AL)
        v46_al = np.isin(s46, AL)
        bozuldu = lambda i: (not guncel[i]) or v3r[i] < 0.6 or kotu[i]
        var = {
            "A Firsat, 63 gun tut": (firsat, lambda i, j0: None, 63),
            "B Firsat, temel bozulunca ya da 126 gun": (firsat, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "C Firsat, -%15 stop + temel bozulma, 126 gun": (firsat, lambda i, j0: "stop" if c[i] < c[j0] * 0.85 else ("temel" if bozuldu(i) else None), 126),
            "D Firsat, faz DAGITIM/BEKLE cikisi": (firsat, lambda i, j0: sfz[i] if sfz[i] in ("DAGITIM", "BEKLE") else None, 126),
            "D2 Firsat, yalniz faz DAGITIM cikisi": (firsat, lambda i, j0: "DAGITIM" if sfz[i] == "DAGITIM" else None, 126),
            "D3 Firsat, faz DAGITIM ya da -%15 stop": (firsat, lambda i, j0: "stop" if c[i] < c[j0] * 0.85 else ("DAGITIM" if sfz[i] == "DAGITIM" else None), 126),
            "E2 Firsat + faz alim, yalniz faz DAGITIM cikisi": (firsat & fz_al, lambda i, j0: "DAGITIM" if sfz[i] == "DAGITIM" else None, 126),
            "G2 Firsat, yalniz gunluk v46 DAGITIM cikisi": (firsat, lambda i, j0: "DAGITIM" if s46[i] == "DAGITIM" else None, 126),
            "E Firsat + faz alim, faz cikisi": (firsat & fz_al, lambda i, j0: sfz[i] if sfz[i] in ("DAGITIM", "BEKLE") else None, 126),
            "F Firsat + faz alim, temel bozulunca/126": (firsat & fz_al, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "G Firsat, gunluk v46 DAGITIM/BEKLE cikisi": (firsat, lambda i, j0: s46[i] if s46[i] in ("DAGITIM", "BEKLE") else None, 126),
            "F-rel Firsat(cokus endekse gore) + faz alim, temel/126": (firsat_rel & fz_al, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "F-yok Firsat(cokus filtresiz) + faz alim, temel/126": (firsat_yok & fz_al, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "B-rel Firsat(cokus endekse gore), temel/126": (firsat_rel, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "HA1 Firsat(HA pct) + HA faz alim, temel/126": (firsat_ha & ha_al, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "HA2 Firsat(normal) + HA faz alim, temel/126": (firsat_rel & ha_al, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "HA3 Firsat(normal) + HA faz alim + normal faz alim, temel/126": (firsat_rel & ha_al & fz_al, lambda i, j0: "temel" if bozuldu(i) else None, 126),
            "HA4 Firsat(normal) + HA faz alim, HA DAGITIM cikisi": (firsat_rel & ha_al, lambda i, j0: "DAGITIM" if sha[i] == "DAGITIM" else None, 126),
            "H Temelsiz: faz alim, faz cikisi": (fz_al & tarih_ok & (vol > 5e6), lambda i, j0: sfz[i] if sfz[i] in ("DAGITIM", "BEKLE") else None, 126),
            "I Temelsiz: Percentile<=20 + fiyat kacmamis, 63 gun": ((pct <= 20) & (o20x <= 10) & (o5 <= 15) & tarih_ok & (vol > 5e6), lambda i, j0: None, 63),
            "J Temel ust %20 (ucuzluk sartsiz), 63 gun": (temel_ok & tarih_ok & (vol > 5e6) & (o20x <= 10) & (o5 <= 15), lambda i, j0: None, 63),
        }
        # --- 15 Kas: listede kalma suresi ve teknik cikislar
        dstop = r46["d_stop"].values if "d_stop" in r46 else np.zeros(len(idx))
        def kosu(arr):
            o = np.zeros(len(arr)); c_ = 0
            for i_, v_ in enumerate(arr):
                c_ = c_ + 1 if v_ else 0; o[i_] = c_
            return o
        fz_dag = kosu(sfz == "DAGITIM"); ha_dag = kosu(sha == "DAGITIM")
        fa = np.asarray(firsat_rel & fz_al, bool)
        fr = np.asarray(firsat_rel, bool)
        # listede kesintisiz kalma suresi (gun)
        k_ = kosu(fr)
        for i_ in range(1, len(fr)):
            if fr[i_ - 1] and not fr[i_]:
                SURE.append(k_[i_ - 1])
        stop_k = lambda i: dstop[i] <= -3.5
        tem = lambda i: bozuldu(i)
        var.update({
            "K1 Firsat+faz gir, Firsatlar'dan cikinca sat": (fa, lambda i, j0: "listeden cikti" if not fr[i] else None, 252),
            "K2 Firsat gir (fazsiz), Firsatlar'dan cikinca sat": (fr, lambda i, j0: "listeden cikti" if not fr[i] else None, 252),
            "K3 Firsat+faz gir, listeden 5 gun ust uste cikinca sat": (fa, lambda i, j0: "listeden 5g" if (i >= 5 and not fr[i - 4:i + 1].any()) else None, 252),
            "T1 F + Stop kirilinca (-%3.5) ya da temel": (fa, lambda i, j0: "stop" if stop_k(i) else ("temel" if tem(i) else None), 252),
            "T2 F + pahali bolge (Percentile>=80, kar al) ya da temel": (fa, lambda i, j0: "pahali" if pct[i] >= 80 else ("temel" if tem(i) else None), 252),
            "T3 F + faz DAGITIM 10 gun surerse ya da temel": (fa, lambda i, j0: "faz10" if fz_dag[i] >= 10 else ("temel" if tem(i) else None), 252),
            "T4 F + HA faz DAGITIM 10 gun surerse ya da temel": (fa, lambda i, j0: "ha10" if ha_dag[i] >= 10 else ("temel" if tem(i) else None), 252),
            "T5 F + faz DAGITIM 20 gun ya da temel": (fa, lambda i, j0: "faz20" if fz_dag[i] >= 20 else ("temel" if tem(i) else None), 252),
            "T6 F + stop ya da pahali ya da temel": (fa, lambda i, j0: "stop" if stop_k(i) else ("pahali" if pct[i] >= 80 else ("temel" if tem(i) else None)), 252),
            "T7 F + pahali ya da faz DAGITIM 10g ya da temel": (fa, lambda i, j0: "pahali" if pct[i] >= 80 else ("faz10" if fz_dag[i] >= 10 else ("temel" if tem(i) else None)), 252),
            "T8 F + temel ya da 252 gun (6 ay yerine 1 yil)": (fa, lambda i, j0: "temel" if tem(i) else None, 252),
        })
        for ad, (m, f, mb) in var.items():
            ISL.setdefault(ad, []).extend(simule(t, idx, c, x, np.asarray(m, bool), f, mb))
        if n_ % 100 == 0:
            print(n_, t, {k_[:1]: len(v) for k_, v in ISL.items()})
    L = ["FIRSATLAR + FAZ MOTORU ISLEM SIMULASYONU (12 Kas 2026)",
         "Sinyalin ertesi kapanisinda al, cikis sinyalinin ertesi kapanisinda sat; %0.3 maliyet dusuldu; fazla = BIST100'e gore.",
         "kirpik = en iyi/kotu %5 atilmis ortalama. 'gunluk' = islem basina fazla getiri / sure (islem gunu), yaklasik hiz.\n"]
    if SURE:
        sr = pd.Series(SURE)
        L.append(f"Firsatlar listesinde kesintisiz kalma suresi (islem gunu): n={len(sr)} medyan {sr.median():.0f} ort {sr.mean():.1f} | 1 gun %{100*(sr<=1).mean():.0f} | <=5 gun %{100*(sr<=5).mean():.0f} | >20 gun %{100*(sr>20).mean():.0f}\n")
    tum = []
    XU20 = (100 * (xu / xu.shift(20) - 1))
    kriz = XU20[XU20 <= -10]
    L.append("Kriz gunleri (BIST100 20 gunde -%10+): " + ", ".join(f"{p}: {n} gun" for p, n in kriz.groupby(kriz.index.to_period("M")).size().items()) + "\n")
    for ad, I in ISL.items():
        T = pd.DataFrame(I, columns=["t", "giris", "gun", "getiri", "fazla", "cikis"])
        T["varyant"] = ad
        tum.append(T)
        if len(T) < 10:
            L.append(f"{ad}: n={len(T)}"); continue
        lo, hi = T.fazla.quantile([.05, .95])
        kp = T.fazla[(T.fazla >= lo) & (T.fazla <= hi)].mean()
        L.append(f"{ad:48s} n={len(T):5d} sure {T.gun.mean():5.1f}g | fazla ort {T.fazla.mean():+6.2f} kirpik {kp:+6.2f} medyan {T.fazla.median():+6.2f} "
                 f"| kazanan %{100 * (T.fazla > 0).mean():4.1f} | ham getiri medyan {T.getiri.median():+6.2f} | gunluk kirpik {kp / max(T.gun.mean(), 1):+.3f}")
        yl = T.groupby(T.giris.dt.year).fazla.agg(["count", "median", lambda s: s.clip(s.quantile(.05), s.quantile(.95)).mean()])
        L.append("    yillar: " + " | ".join(f"{y}: n={int(r_['count'])} kirpik {r_.iloc[2]:+.1f} med {r_['median']:+.1f}" for y, r_ in yl.iterrows()))
        xr20 = T.giris.map(XU20)
        L.append("    piyasa (giris oncesi 20g BIST100): " + " | ".join(
            f"{nm} n={len(g_)} kirpik {g_.fazla.clip(g_.fazla.quantile(.05), g_.fazla.quantile(.95)).mean():+.1f} med {g_.fazla.median():+.1f} ham med {g_.getiri.median():+.1f}"
            for nm, g_ in [("kriz <=-10%", T[xr20 <= -10]), ("dusus -10..-3", T[(xr20 > -10) & (xr20 <= -3)]), ("normal >-3", T[xr20 > -3])] if len(g_) >= 5))
        L.append("    cikis: " + " | ".join(f"{k_} n={len(g_)} ort {g_.fazla.mean():+.1f}" for k_, g_ in T.groupby("cikis")))
    pd.concat(tum).to_csv(R / "fbt_islemler.csv.gz", index=False, compression="gzip")
    txt = "\n".join(L)
    (R / "fbt_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()

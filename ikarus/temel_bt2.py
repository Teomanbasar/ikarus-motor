"""Temel isaretler testi v2 (10 Kas 2026): hangi bilanco isaretleri hareketi onceden yakaliyor?

Olay = her hissenin her ceyrek bilancosunun YAYIMLANDIGI varsayilan gun (Q4 +100 gun, digerleri +75 gun;
gercek aciklama tarihlerini bilmedigimiz icin temkinli: gercekte cogu sirket daha erken aciklar,
yani olcululen getiri hareketin bir kismini kaciriyor olabilir ama gelecegi gorme hatasi yapmaz).
Giris = yayin gununden sonraki ilk islem gunu. Getiri = BIST100'e gore fazla getiri, 21/63/126 islem gunu.

Isaretler (her donemde ayni anda yayimlanan hisseler kendi aralarinda 5 dilime ayrilir):
  Kalite : F-skoru (mevcut 9 madde)
  Deger uretimi: ROE (son 4 ceyrek), ROE degisimi, ozkaynak M3'e gore buyume (1 ve 3 yil)
  Hareket: kar surprizi (ceyreklik net kar ve esas faaliyet kari, gecen yilin ayni ceyregine gore, M3 ile
           duzeltilmis, hissenin kendi oynakligiyla olceklenmis), kar ivmesi (ROE'nin bir ceyrekte degisimi),
           satis reel buyumesi, zarardan kara / nakit eksiden artiya donus
  Ucuzluk: PD/DD (kesitte ve hissenin kendi gecmisine gore), kazanc getirisi (kar / piyasa degeri),
           IKARUS Percentile (M3 bandi)
Piyasa degeri yaklasik: duzeltilmis fiyat x bugunku odenmis sermaye (1 TL nominal pay).
Cikti: temel/bt2_sonuc.txt, temel/bt2_olaylar.csv.gz
"""
from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd

from . import data as D
from . import engine as E
from . import temel as T

R = D.ROOT / "temel"
H = (21, 63, 126)


EK_GECIKME = {}   # 24 Ara (test): {(yil, ay): gun}; TMS 29 gecisinde gec aciklanan donemler


def yayin(y, m):
    son = pd.Timestamp(y, m, 1) + pd.offsets.MonthEnd(0)
    if (y, m) in EK_GECIKME:
        return son + pd.Timedelta(days=EK_GECIKME[(y, m)])
    return son + pd.Timedelta(days=100 if m == 12 else 75)


def onceki(d, n=1):
    y, m = d
    for _ in range(n):
        m -= 3
        if m <= 0:
            m += 12; y -= 1
    return (y, m)


def ceyreklik(tab, d, kod):
    """Yalniz o ceyregin akim degeri (tablolar yil ici kumulatif)."""
    y, m = d
    a = tab.get(d, {}).get(kod)
    if a is None:
        return None
    if m == 3:
        return a
    p = tab.get((y, m - 3), {}).get(kod)
    return None if p is None else a - p


_TF = None


def _tufe_oran(d1, d0):
    global _TF
    if _TF is None:
        _TF = D.tufe(update=False)
    a = _TF.get(pd.Timestamp(d1[0], d1[1], 1)); b = _TF.get(pd.Timestamp(d0[0], d0[1], 1))
    return a / b if a and b else None


VERI_BOSLUGU = True  # 5 Ara: nakit akis verisi bos donemlerde ROE ve olceklenmis F (olaylar icinde aciklama)
ILK_BIRIM = True  # 5 Ara: gecmis veriyi ilk aciklanan TL birimine cevir (TMS 29, temel.ilk_birim). False = eski davranis.


KAP_ILK = True    # 24 Ara: 2022/12 - 2023/09 olaylari KAP'ta ILK ACIKLANAN rakamlarla (data/kap_ilk.csv). False = eski (TUFE'ye bolunmus) hal
SIZDIRAN = {(2022, 12), (2023, 3), (2023, 6), (2023, 9)}
KAP_BILGI = {}
# Raporda birim hatasi olanlar (tum kalemler Is Yatirim'in bozulmamis rakaminin tam 1000 / 1.000.000 kati) ve KRDMA (Is Yatirim'da pay grubuna dusen kisim)
KAP_OLCEK = {("ATAGY", 2023, 1): 1e3, ("FADE", 2023, 1): 1e3, ("ISBIR", 2023, 2): 1e3, ("TDGYO", 2023, 3): 1e3, ("GWIND", 2022, 4): 1e6,
             ("KRDMA", 2022, 4): 4.744, ("KRDMA", 2023, 1): 4.744, ("KRDMA", 2023, 2): 4.744, ("KRDMA", 2023, 3): 4.744}


def kap_ilk_uygula(G):
    """Dort donemin gelir/nakit kalemleri ve 2022/12 bilancosu ilk aciklanan rakamla degisir. KAP'ta bulunamayan kalem / sirket BOS birakilir
    (sizinti kalmasin). 2023 ara donem bilancolari Is Yatirim'da zaten ilk haliyle duruyor; bosluk varsa KAP'tan dolar.
    Yalniz bu dort donemin OLAYLARINDA kullanilir: 2023/12 ve sonrasinda yeniden duzenlenmis karsilastirma rakamlari zaten aciklanmisti."""
    f = D.DATA / "kap_ilk.csv"
    if not f.exists():
        raise RuntimeError("data/kap_ilk.csv yok (temel kap_ilk_topla)")
    V = pd.read_csv(f, dtype={"t": str, "yil": int, "per": int})
    K_ = {(r["t"], (r["yil"], 3 * r["per"])): r for r in V.to_dict("records")}
    out, var, yok = {}, 0, 0
    for h, g in G.items():
        if g["grup"] == "UFRS":
            out[h] = g; continue
        yeni = {}
        for k, v in g["tab"].items():
            d = tuple(map(int, k.split("/")))
            if d not in SIZDIRAN:
                yeni[k] = v; continue
            r = K_.get((h, d)); var += r is not None; yok += r is None
            nv = {kod: x for kod, x in v.items() if kod[0] in "12" and d != (2022, 12) or kod == "2OA"}
            bol = KAP_OLCEK.get((h, d[0], d[1] // 3), 1.0)
            for c, x in (r or {}).items():
                if c.endswith("_c") and x == x and x is not None:
                    kod = c[:-2]
                    if kod[0] in "34" or d == (2022, 12) or nv.get(kod) is None:
                        nv[kod] = float(x) / bol
            yeni[k] = nv
        out[h] = dict(g, tab=yeni)
    KAP_BILGI.update({"var": var, "yok": yok})
    return out


BIRIM_DUZ = False   # 25 Ara (test): TMS 29 sirketlerinde her olay o gunun TL'sinde, tek muhasebe esasinda (birim_tablo)


def _tufe_ay():
    tf = D.tufe(update=False)
    return lambda y, m: float(tf[pd.Timestamp(y, m, 1)])


def birim_tablo(ham, nom, d, cp):
    """TMS 29 uygulayan sirket, olay donemi d >= 2023/12. Doner: (tablo, yo). Tablo: butun TL kalemleri CPI(d) biriminde, TMS 29 esasinda.
    ham: Is Yatirim (en son raporun birimi); nom: ilk aciklanan (kendi birimi). Bilgi kurali: 2023 ara donemin duzeltilmis hali ancak 2024'un ayni donemi
    aciklandiysa (<= d) bilinir; oncesinde nominal hali durur ve TMS 29 tutariyla cikarma yapilmaz."""
    cd = cp(*d); out, yo = {}, {}; anah = set(ham)
    for e in ham:
        if e > d:
            continue
        y, m = e; own = cp(y, m) if y >= 2022 else cd; v, n = ham[e], nom.get(e, {}); fb, fg, kb, kg = cd / own, cd / own, nom, nom
        if m == 12 and y >= 2022:
            son = 12 if y == 2022 else max([b for a, b in anah if a == y + 1], default=None)
            u = own if son is None else cp(y + 1, son); fb = fg = cd / u; kb = kg = ham
        elif y >= 2024 or (y == 2023 and (2024, m) <= d and (2024, m) in anah):
            fg = cd / (cp(y + 1, m) if (y + 1, m) in anah else own); kg = ham; kb = ham if y >= 2024 else nom
        r = {}
        for kod in set(v) | set(n):
            akim = kod[0] in "34"; x = (kg if akim else kb).get(e, {}).get(kod)
            r[kod] = x if x is None or kod in ("2OA", "3DD", "3DE", "4BE", "4BEB") else x * (fg if akim else fb)
        out[e] = r; yo[(e, "g")] = yo[(e, "b")] = cd / own
    y, m = d
    if y == 2024 and m < 12 and (2022, 12) in out and (2023, m) in out:   # gecen yilin son 12 ayi yalniz nominal esasta var: toplam ona esitlenir
        s = out.setdefault((2022, m), {})
        for kod in out[(2023, m)]:
            if kod[0] in "34":
                t_ = T._ttm(nom, (2023, m), kod); a, b = out[(2023, m)].get(kod), out[(2022, 12)].get(kod)
                s[kod] = None if None in (t_, a, b) else a + b - t_ * cd / cp(2023, m)
    return out, yo


KARNE = False   # 27 Ara (yalniz test): bilanco karnesinin dort yeni olcusu


def karne_olculeri(tab, d, tms):
    """Protokol: bilanco_karnesi_protokol_chatgpt_1227. tms: tablo birim_tablo'dan (butun tutarlar d biriminde). Karsilastirilamayan donem -> None.
      k_nakit: (12 ay faaliyet nakdi - 12 ay net kar) / ort. varlik. Veride konsolide net kar yok, ana ortaklik payi var: ikisi ancak azinlik payi
               ozkaynagin <= %5'iyse ayni kapsam sayilir; degilse olcu yok.
      k_efk  : 12 ay esas faaliyet kari / ort. varlik.   k_marj: son iki ceyrek EFK/hasilat - gecen yilin ayni iki ceyregi.   k_borc: net borc / 12 ay FAVOK (FAVOK > 0)."""
    y, m = d; d1 = (y - 1, m); o = dict(k_nakit=None, k_efk=None, k_marj=None, k_borc=None)
    esas = lambda e: "N" if not tms else "T" if e >= (2023, 12) or e == (2022, 12) or (e[0] == 2023 and (2024, e[1]) <= d and (2024, e[1]) in tab) else "N"
    b, b1 = tab.get(d, {}), tab.get(d1, {}); v, v1 = b.get("1BL"), b1.get("1BL")
    if v and v1 and v > 0 and v1 > 0 and (not tms or m == 12 or d1 >= (2024, 3)):   # 2023 ara donem bilancosunun TMS 29'lu hali yok
        ort = (v + v1) / 2; fk, nk, fn = (T._ttm(tab, d, k) for k in ("3DF", "3Z", "4C"))
        if fk is not None:
            o["k_efk"] = fk / ort
        n, a = b.get("2N"), b.get("2O")
        if None not in (nk, fn, n, a) and n > 0 and abs(n - a) <= 0.05 * n:
            o["k_nakit"] = (fn - nk) / ort
    onc = lambda e: (e[0], e[1] - 3) if e[1] > 3 else (e[0] - 1, 12)
    def marj(q):
        t = []
        for c in (q, onc(q)):
            if len({esas(c)} | ({esas(onc(c))} if c[1] > 3 else set())) > 1 or (tms and esas(c) != "T"):
                return None
            t += [T.ceyreklik(tab, c, "3DF"), T.ceyreklik(tab, c, "3C")]
        return None if None in t or t[1] + t[3] <= 0 else (t[0] + t[2]) / (t[1] + t[3])
    if not T.yarim_yillik(tab):
        a, c = marj(d), marj(d1); o["k_marj"] = None if a is None or c is None else a - c
    fk, am = T._ttm(tab, d, "3DF"), T._ttm(tab, d, "4B")
    if None not in (fk, am) and fk + am > 0 and any(b.get(k) is not None for k in ("2AA", "2BA", "1AA")):
        o["k_borc"] = ((b.get("2AA") or 0) + (b.get("2BA") or 0) - (b.get("1AA") or 0) - (b.get("1AB") or 0)) / (fk + am)
    return o


def olaylar(G, m3):
    G_ham = G; cp = _tufe_ay() if BIRIM_DUZ else None
    if ILK_BIRIM:
        G = T.ilk_birim(G)
    GO = kap_ilk_uygula(G) if KAP_ILK and ILK_BIRIM else None
    rows = []
    for h, g in G.items():
        tab = {tuple(map(int, k.split("/"))): v for k, v in g["tab"].items()}
        donem = sorted(tab)
        if len(donem) < 6:
            continue
        sermaye_son = None
        for d in reversed(donem):
            s = tab[d].get("2OA")
            if s and s > 0:
                sermaye_son = s; break
        tab_g = tab
        tab_o = {tuple(map(int, k.split("/"))): v for k, v in GO[h]["tab"].items()} if GO is not None else None
        for d in donem:
            tab = tab_o if tab_o is not None and d in SIZDIRAN else tab_g
            yo_, esas_ = None, None
            if BIRIM_DUZ and d >= (2023, 12) and g["grup"] != "UFRS" and h not in T.TMS29_MUAF:
                tab, yo_ = birim_tablo({tuple(map(int, k.split("/"))): v for k, v in G_ham[h]["tab"].items()}, tab_o, d, cp)
                esas_ = (lambda dd, a_=tab, b_=yo_, n_=tab_o: (n_, {}) if dd < (2023, 12) else None if dd == (2023, 12) else (a_, b_))
            alt = {k: v for k, v in tab.items() if k <= d}
            try:
                s = T.skor(g["grup"], alt, m3, d=d, yo=yo_)
            except Exception:
                s = None
            row = {"t": h, "donem": f"{d[0]}/{d[1]:02d}", "yayin": yayin(*d), "tip": "banka" if g["grup"] == "UFRS" else "sanayi"}
            if s and "maddeler" in s and s["olculen"] >= s["en_fazla"] - 1:
                o = s.get("oranlar", {})
                row.update({"F": s["puan"], "roe": o.get("roe"), "oz_reel1": o.get("ozkaynak_reel_buyume"),
                            "nk_reel": o.get("net_kar_reel_buyume")})
            elif s and "maddeler" in s and VERI_BOSLUGU:
                # 5 Ara: Is Yatirim'da 2013/3-2016/3 nakit akis tablosu cogu sirkette bos (temel/kalemler_eski.txt:
                # ayni sirkette bazi ceyrekler dolu, bazilari None). F-skoru olculemiyor, ROE de yaninda dusuyordu ->
                # 2014-17'de v3 yok, AL yok. Canli sistem (scan) ROE'yi ve olculen maddelerden F'yi her zaman kullanir.
                # Burada: ROE her zaman; F yalniz eksik olan iki nakit maddesiyse, olculen 7 madde 9'a olceklenerek.
                o = s.get("oranlar", {})
                row["roe"] = o.get("roe")
                bos = [m_["ad"] for m_ in s["maddeler"] if m_.get("gecti") is None]
                if len(bos) == 2 and all("akit" in b_ for b_ in bos) and s["olculen"] > 0:
                    row["F"] = s["puan"] * s["en_fazla"] / s["olculen"]
            d1 = (d[0] - 1, d[1])
            if esas_ is not None:
                c9 = sum(cp(2023, i) for i in range(1, 10)) / 9
                row.update(T.isaretler({**tab, "_c912": cp(2023, 12) / c9} if d == (2023, 12) else tab, m3, d, yo_, esas_))
            else:
                row.update(T.isaretler(tab, m3, d))
            # ozkaynak 3 yillik reel buyume (yillik ortalama)
            d3 = (d[0] - 3, d[1])
            oz0 = tab.get(T._bilanco_donemi(tab, d), {}).get("2O")
            oz3 = tab.get(T._bilanco_donemi(tab, d3), {}).get("2O") if d3 in tab else None
            m3_3 = T._m3_oran(m3, d, d3)
            if oz0 and oz3 and oz3 > 0 and oz0 > 0 and m3_3:
                row["oz_reel3"] = (oz0 / oz3 / m3_3) ** (1 / 3) - 1
            row["oz"] = oz0
            row["sermaye_son"] = sermaye_son
            sd_ = next(((k_, tab[k_]["2OA"]) for k_ in reversed([x for x in donem if x <= d]) if (tab[k_].get("2OA") or 0) > 0), None)
            row["sermaye_d"], row["sermaye_gun"] = (sd_[1], pd.Timestamp(sd_[0][0], sd_[0][1], 1) + pd.offsets.MonthEnd(0)) if sd_ else (None, None)
            # 22 Kas: "asil F/K" icin faaliyet kari ve net borc (parasal kazanc/kur/faiz faaliyet karinin altinda kalir)
            b = tab.get(T._bilanco_donemi(tab, d), {})
            if any(b.get(k) is not None for k in ("2AA", "2BA", "1AA")):
                row["netborc"] = (b.get("2AA") or 0) + (b.get("2BA") or 0) - (b.get("1AA") or 0) - (b.get("1AB") or 0)
            fk = T._ttm(tab, d, "3DF"); am = T._ttm(tab, d, "4B")
            row["fk_ttm"] = fk
            row["favok_ttm"] = fk + am if fk is not None and am is not None else None
            # 5 Ara: standart FAVOK = faaliyet kari - diger faaliyet gelir/gideri + amortisman (veri yoksa eski tanim)
            dd_, de_ = T._ttm(tab, d, "3DD"), T._ttm(tab, d, "3DE")
            row["favok_std_ttm"] = (row["favok_ttm"] - dd_ - de_) if row["favok_ttm"] is not None and dd_ is not None and de_ is not None else row["favok_ttm"]
            row["dig_var"] = dd_ is not None and de_ is not None
            # 22 Kas: nakit olcutleri
            row["sna_ttm"] = T._ttm(tab, d, "4CB")
            row["fnakit_ttm"] = T._ttm(tab, d, "4C")
            row["varlik"] = b.get("1BL")
            # 22 Kas: potansiyel/buyume olcutleri
            s0 = T._ttm(tab, d, "3C"); s1 = T._ttm(tab, (d[0] - 1, d[1]), "3C"); s3 = T._ttm(tab, (d[0] - 3, d[1]), "3C")
            f1 = None
            f1a, a1 = T._ttm(tab, (d[0] - 1, d[1]), "3DF"), T._ttm(tab, (d[0] - 1, d[1]), "4B")
            if f1a is not None and a1 is not None:
                f1 = f1a + a1
            row["satis_ttm"], row["satis1_ttm"], row["satis3_ttm"], row["favok1_ttm"] = s0, s1, s3, f1
            row["tufe3"] = _tufe_oran(d, (d[0] - 3, d[1]))
            c4, c4b = T._ttm(tab, d, "4C"), T._ttm(tab, d, "4CB")
            row["capex_ttm"] = (c4 - c4b) if c4 is not None and c4b is not None else None
            # 13 Ara: varlik buyumesi icin (nk_ttm isaretler icinden geliyor)
            row["varlik1"] = tab.get(T._bilanco_donemi(tab, (d[0] - 1, d[1])), {}).get("1BL") if (d[0] - 1, d[1]) in tab else None
            row["tufe1"] = _tufe_oran(d, (d[0] - 1, d[1]))
            if KARNE:
                row.update(karne_olculeri(tab, d, yo_ is not None))
            rows.append(row)
    return pd.DataFrame(rows)


def main():
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    m3 = D.m3()
    O = olaylar(G, m3)
    print("olay", len(O), "hisse", O["t"].nunique())
    px = D.prices(sorted(O["t"].unique()))
    xu = D.xu100()
    out = []
    for i, (t, df) in enumerate(sorted(px.items())):
        ev = O[O["t"] == t]
        if ev.empty or len(df) < 300:
            continue
        try:
            r = E.compute(df, xu, m3, "D")
            pct = r["percentile"]; sig = r["sinyal"]
        except Exception:
            pct = sig = None
        idx = df.index
        c = df["close"].values
        x = xu.reindex(idx).ffill().values
        tl = (df["close"] * df["volume"]).rolling(20).mean().values
        for _, e in ev.iterrows():
            j = idx.searchsorted(e["yayin"], side="right")
            if j >= len(idx) or j < 250:
                continue
            row = e.to_dict()
            row["giris"] = idx[j]
            row["hacim_tl"] = tl[j - 1]
            # giristen onceki yukselis: "zaten fiyatlandi mi?"
            row["o5"] = 100 * (c[j - 1] / c[j - 6] - 1)
            row["o20"] = 100 * (c[j - 1] / c[j - 21] - 1)
            row["o20_x"] = row["o20"] - 100 * (x[j - 1] / x[j - 21] - 1)
            gun = c[j - 10:j] / c[j - 11:j - 1] - 1
            row["tavan10"] = int((gun >= 0.095).sum())
            mcap = c[j - 1] * (e["sermaye_son"] or np.nan)
            if e.get("oz") and e["oz"] > 0:
                row["pddd"] = mcap / e["oz"]
            if e.get("nk_ttm") is not None and mcap > 0:
                row["kaz_get"] = e["nk_ttm"] / mcap
            if pct is not None:
                k = pct.index.searchsorted(idx[j - 1], side="right") - 1
                if k >= 0:
                    row["ik_pct"] = float(pct.iloc[k]); row["ik_sinyal"] = sig.iloc[k]
            for hh in H:
                if j + hh < len(c):
                    row[f"r{hh}"] = 100 * (c[j + hh] / c[j - 1] - 1)
                    row[f"a{hh}"] = 100 * (c[j + hh] / c[j - 1] - x[j + hh] / x[j - 1])
            out.append(row)
        if i % 100 == 0:
            print(i, t, len(out))
    A = pd.DataFrame(out)
    A = A[(A["hacim_tl"] > 5e6) & (A["giris"] >= "2020-06-01")].copy()
    # PD/DD hissenin kendi gecmisine gore (yalniz o gune kadarki olaylar)
    A = A.sort_values(["t", "giris"])
    def kendi_pct(s):
        v = s.values; o = np.full(len(v), np.nan)
        for k in range(len(v)):
            g = v[:k + 1]; g = g[~np.isnan(g)]
            if len(g) >= 8 and not np.isnan(v[k]):
                o[k] = 100 * (g < v[k]).mean()
        return pd.Series(o, index=s.index)
    A["pddd_kendi"] = A.groupby("t", group_keys=False)["pddd"].apply(kendi_pct)
    A.to_csv(R / "bt2_olaylar.csv.gz", index=False, compression="gzip")
    rapor(A)


def rapor(A):
    L = []
    sn = A[A["tip"] == "sanayi"].copy()
    L.append("TEMEL ISARETLER TESTI v2 — BIST100'e gore fazla getiri (%), giris = varsayilan bilanco yayin gunu (Q4 +100, diger +75 gun)")
    L.append(f"Olay {len(A)} (sanayi {len(sn)}), hisse {A['t'].nunique()}, donem {A['donem'].min()}..{A['donem'].max()}, gunluk hacim > 5 mn TL")
    L.append("Her donemde hisseler isarete gore 5 dilime ayrildi (D1 en dusuk, D5 en yuksek). kirpik = en iyi/kotu %5 atilmis ortalama.")
    L.append("D5-D1 = ust dilim ile alt dilimin farki, donem donem; '+%' = farkin pozitif oldugu donem orani.\n")

    def dilim(X, f):
        X = X.dropna(subset=[f]).copy()
        X["q"] = X.groupby("donem")[f].transform(lambda s: pd.qcut(s.rank(method="first"), 5, labels=False) + 1 if len(s) >= 25 else np.nan)
        return X.dropna(subset=["q"])

    def kirp(a):
        a = a.dropna()
        if len(a) < 10:
            return np.nan
        lo, hi = a.quantile([0.05, 0.95])
        return a[(a >= lo) & (a <= hi)].mean()

    def faktor(ad, f, X=sn):
        Q = dilim(X, f)
        if Q.empty:
            L.append(f"{ad:30s} veri yok"); return
        s = [f"{ad:30s} n={len(Q):5d}"]
        for hh in (63, 126):
            parca = []
            for q in range(1, 6):
                a = Q[Q["q"] == q][f"a{hh}"]
                parca.append(f"{kirp(a):+5.1f}")
            fark = Q.groupby("donem").apply(lambda g: kirp(g[g["q"] == 5][f"a{hh}"]) - kirp(g[g["q"] == 1][f"a{hh}"])).dropna()
            s.append(f"{hh}g kirpik D1..D5: {' '.join(parca)} | D5-D1 {fark.mean():+5.1f} (+%{100 * (fark > 0).mean():3.0f}, {len(fark)} donem)")
        L.append(" | ".join(s))

    L.append("== Tek tek isaretler (sanayi/hizmet)")
    for ad, f in [("F-skoru (kalite)", "F"), ("ROE seviyesi", "roe"), ("ROE yillik degisim", "roe_deg"),
                  ("ROE ivmesi (1 ceyrek)", "roe_ivme"), ("Kar surprizi (net kar)", "sue_nk"),
                  ("Kar surprizi (esas faaliyet)", "sue_faal"), ("Satis reel buyume", "satis_reel"),
                  ("Ozkaynak reel buyume 1y", "oz_reel1"), ("Ozkaynak reel buyume 3y", "oz_reel3"),
                  ("Kazanc getirisi (kar/PD)", "kaz_get"), ("PD/DD (yuksek=pahali)", "pddd"),
                  ("PD/DD kendi gecmisine gore", "pddd_kendi"), ("IKARUS Percentile (M3 bandi)", "ik_pct")]:
        faktor(ad, f)

    def grup(ad, X):
        s = [f"{ad:46s} n={len(X):5d}"]
        for hh in (21, 63, 126):
            a = X[f"a{hh}"].dropna()
            if len(a) < 15:
                s.append(f"{hh}g -"); continue
            ay = X.dropna(subset=[f"a{hh}"]).groupby("donem")[f"a{hh}"].median()
            s.append(f"{hh}g kirpik {kirp(a):+5.1f} medyan {a.median():+5.1f} kazanma %{100 * (a > 0).mean():3.0f} "
                     f"(donem medyanlarinin %{100 * (ay > 0).mean():3.0f}'i +)")
        L.append(" | ".join(s))

    L.append("\n== Donusler")
    grup("hepsi (karsilastirma)", sn)
    grup("zarardan kara donus", sn[sn["kara_donus"] == 1])
    grup("faaliyet nakdi eksiden artiya", sn[sn["nakit_donus"] == 1])

    # birlesimler: donem ici siralamalar
    sn["r_sue"] = sn.groupby("donem")["sue_faal"].rank(pct=True)
    sn["r_suen"] = sn.groupby("donem")["sue_nk"].rank(pct=True)
    sn["r_ivme"] = sn.groupby("donem")["roe_ivme"].rank(pct=True)
    hareket = (sn["r_sue"] >= 0.8) | (sn["r_suen"] >= 0.8)
    guclu_hareket = (sn["r_sue"] >= 0.8) & (sn["r_suen"] >= 0.8)
    kalite = sn["F"] >= 6
    zayif = sn["F"] <= 3
    ucuz = (sn["pddd_kendi"] <= 30) | (sn["ik_pct"] <= 20)
    pahali = (sn["pddd_kendi"] >= 80) & (sn["ik_pct"] >= 70)
    L.append("\n== Birlesimler (sanayi). Hareket = esas faaliyet ya da net kar surprizi donemin en iyi %20'sinde")
    grup("hepsi", sn)
    grup("Hareket", sn[hareket])
    grup("Guclu hareket (iki surpriz de ust %20)", sn[guclu_hareket])
    grup("Hareket + kalite (F>=6)", sn[hareket & kalite])
    grup("Hareket + zayif (F<=3)", sn[hareket & zayif])
    grup("Hareket + ucuz", sn[hareket & ucuz])
    grup("Hareket + kalite + ucuz", sn[hareket & kalite & ucuz])
    grup("Guclu hareket + kalite + ucuz", sn[guclu_hareket & kalite & ucuz])
    grup("Hareket + pahali", sn[hareket & pahali])
    grup("Hareketsiz + kalite + ucuz (bekleyen)", sn[~hareket & kalite & ucuz])
    grup("Kotu surpriz (iki surpriz de alt %20)", sn[(sn["r_sue"] <= 0.2) & (sn["r_suen"] <= 0.2)])
    grup("Kotu surpriz + kalite + ucuz", sn[(sn["r_sue"] <= 0.2) & (sn["r_suen"] <= 0.2) & kalite & ucuz])
    L.append("\n== IKARUS sinyaliyle (giris gunu ALINABILIR/TOPLANIYOR/YAKIN)")
    al = sn["ik_sinyal"].isin(["ALINABILIR", "TOPLANIYOR", "YAKIN"])
    grup("IKARUS al-yakin hepsi", sn[al])
    grup("IKARUS al-yakin + hareket", sn[al & hareket])
    grup("IKARUS al-yakin + hareket + kalite", sn[al & hareket & kalite])
    grup("IKARUS al-yakin + kotu surpriz", sn[al & (sn["r_sue"] <= 0.2) & (sn["r_suen"] <= 0.2)])
    L.append("\n== Yillara gore: Hareket + kalite vs hepsi (63g kirpik)")
    for y in sorted(set(sn["giris"].dt.year)):
        Y = sn[sn["giris"].dt.year == y]
        L.append(f"{y}: hepsi {kirp(Y['a63']):+5.1f} (n={Y['a63'].notna().sum()}) | hareket+kalite {kirp(Y[hareket & kalite]['a63']):+5.1f} "
                 f"(n={Y[hareket & kalite]['a63'].notna().sum()}) | kotu surpriz {kirp(Y[(Y['r_sue'] <= 0.2) & (Y['r_suen'] <= 0.2)]['a63']):+5.1f}")
    # ---- 12 Kas: zaten fiyatlandi mi? Firsatlar testi, agirlik karsilastirmasi
    g = sn.groupby("donem")
    for f in ["sue_nk", "sue_faal", "satis_reel", "roe_ivme", "kaz_get", "roe", "F"]:
        sn["q_" + f] = g[f].rank(pct=True)
    sn["q_pddd"] = 1 - g["pddd"].rank(pct=True)
    H4 = sn[["q_sue_nk", "q_sue_faal", "q_satis_reel", "q_roe_ivme"]]
    sn["v_h"] = H4.mean(axis=1).where(H4.notna().sum(axis=1) >= 2)
    sn["v_k"] = sn[["q_F", "q_roe"]].mean(axis=1)
    sn["v_d"] = sn[["q_kaz_get", "q_pddd"]].mean(axis=1)
    def dil(v):
        return v.groupby(sn["donem"]).rank(pct=True)
    L.append("\n== Agirlik karsilastirmasi (ivme/kalite/deger): toplamin en ust %20'si")
    for ad, w in [("50/25/25 (su anki)", (.5, .25, .25)), ("33/33/33", (1 / 3, 1 / 3, 1 / 3)), ("25/25/50", (.25, .25, .5)),
                  ("25/50/25", (.25, .5, .25)), ("0/50/50 (ivmesiz)", (0, .5, .5))]:
        t = w[0] * sn["v_h"].fillna(0.5 if w[0] == 0 else np.nan) + w[1] * sn["v_k"] + w[2] * sn["v_d"]
        r = dil(t)
        grup(ad + " ust %20", sn[r >= 0.8])
    sn["v3"] = 0.5 * sn["v_h"] + 0.25 * sn["v_k"] + 0.25 * sn["v_d"]
    sn["v3r"] = dil(sn["v3"])
    kotu2 = (sn["r_sue"] <= 0.2) & (sn["r_suen"] <= 0.2)
    firsat = (sn["v3r"] >= 0.8) & al & ~kotu2
    L.append("\n== Firsatlar (temel ust %20 + IKARUS ALINABILIR/TOPLANIYOR/YAKIN + kotu surpriz degil)")
    grup("Firsatlar", sn[firsat])
    grup("Temel ust %20 + IKARUS DAGITIM/BEKLE", sn[(sn["v3r"] >= 0.8) & ~al & ~kotu2])
    L.append("\n== Zaten fiyatlandi mi? Giristen onceki 20 gunluk getiri (BIST100'e gore) dilimleri")
    for ad, m in [("Temel ust %20", sn["v3r"] >= 0.8), ("Ivme ust %20", sn["v_h"].groupby(sn["donem"]).rank(pct=True) >= 0.8), ("Firsatlar", firsat), ("hepsi", sn["v3r"].notna())]:
        X = sn[m]
        for a2, m2 in [("onceden dusmus (<-10)", X["o20_x"] < -10), ("yatay (-10..+10)", X["o20_x"].between(-10, 10)),
                       ("yukselmis (+10..+30)", X["o20_x"].between(10, 30, inclusive="right")), ("cok yukselmis (>+30)", X["o20_x"] > 30),
                       ("son 10 gunde 2+ tavan", X["tavan10"] >= 2)]:
            grup(f"{ad}: {a2}", X[m2])
    bk = A[A["tip"] == "banka"]
    L.append("\n== Bankalar")
    for ad, f in [("Kar surprizi (net kar)", "sue_nk"), ("ROE ivmesi", "roe_ivme"), ("PD/DD", "pddd")]:
        Q = bk.dropna(subset=[f])
        if len(Q) > 50:
            Q = Q.assign(ust=Q.groupby("donem")[f].rank(pct=True) >= 0.5)
            L.append(f"{ad:30s} ust yari 63g kirpik {kirp(Q[Q['ust']]['a63']):+5.1f} | alt yari {kirp(Q[~Q['ust']]['a63']):+5.1f} (n={len(Q)})")
    txt = "\n".join(L)
    (R / "bt2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()

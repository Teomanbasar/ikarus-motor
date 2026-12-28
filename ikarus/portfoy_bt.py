"""Portfoy simulasyonu (16 Kas 2026, Teoman: "site son haliyle islem yapilsaydi gercekten kar getirir miydi?").

Sitenin karar kutusu kurallari birebir, gercek para hesabiyla:
  - Baslangic 100.000 TL, en fazla N hisse, her yeni alima hesabin 1/N'i (nakit yetmezse kalan nakit).
  - Al: kutu AL (✓✓ once, sonra ✓; esitlikte temel sirasi yuksek olan). Sinyal gunu kapanistan sonra karar,
    ERTESI gun kapanistan islem.
  - Sat: PAHALI (Percentile >= 80, kar al) ya da bilanco bozuldu (temel sirasi < %60, kotu surpriz, 200 gunden
    yeni bilanco yok). Ertesi gun kapanistan.
  - Maliyet: her alim ve satimda %0.2 (komisyon + kayma).
  - Bostaki nakit: (a) faiz yok, (b) TCMB politika faizi kadar (mevduata yakin, yaklasik).
Karsilastirma: BIST100 (fiyat endeksi), politika faiziyle mevduat (yaklasik), M3 para arzi.
Cikti: temel/portfoy_sonuc.txt, temel/portfoy_egri.csv, temel/portfoy.png
"""
from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd

from . import data as D
from . import engine as E
from . import temel_bt2 as B
from .firsat_bt import puanlar, AL
from .karar_bt import durumlar

R = D.ROOT / "temel"
MAL = 0.002
KILIT = {"n": 0, "satis": 0}
BAS = 100_000.0

# TCMB politika faizi (yillik %), degisim tarihleri. Mevduat icin yaklasik olcu.
# 23 Kas: 2013-2020 yaklasik etkin TCMB fonlama faizi (2016-2018 gec likidite penceresi donemi etkin fonlama, yaklasik)
FAIZ_ESKI = [("2013-01-01", 6.0), ("2014-01-29", 10.0), ("2014-05-23", 9.5), ("2014-06-25", 8.75), ("2014-07-18", 8.25),
             ("2015-01-21", 7.75), ("2015-02-25", 7.5), ("2015-09-01", 8.8), ("2016-06-01", 8.3), ("2017-01-11", 9.5),
             ("2017-03-01", 11.0), ("2017-04-27", 12.0), ("2017-12-15", 12.75), ("2018-05-24", 16.5), ("2018-06-08", 17.75),
             ("2018-09-14", 24.0), ("2019-07-26", 19.75), ("2019-09-13", 16.5), ("2019-10-25", 14.0), ("2019-12-13", 12.0),
             ("2020-01-17", 11.25), ("2020-02-20", 10.75), ("2020-03-18", 9.75), ("2020-04-23", 8.75), ("2020-05-22", 8.25)]
FAIZ = FAIZ_ESKI + [("2020-09-24", 10.25), ("2020-11-19", 15.0), ("2020-12-24", 17.0), ("2021-03-18", 19.0), ("2021-09-23", 18.0),
        ("2021-10-21", 16.0), ("2021-11-18", 15.0), ("2021-12-16", 14.0), ("2022-08-18", 13.0), ("2022-09-22", 12.0),
        ("2022-10-20", 10.5), ("2022-11-24", 9.0), ("2023-02-23", 8.5), ("2023-06-22", 15.0), ("2023-07-20", 17.5),
        ("2023-08-24", 25.0), ("2023-09-21", 30.0), ("2023-10-26", 35.0), ("2023-11-23", 40.0), ("2023-12-21", 42.5),
        ("2024-01-25", 45.0), ("2024-03-21", 50.0), ("2024-12-26", 47.5), ("2025-01-23", 45.0), ("2025-04-17", 46.0),
        ("2025-07-24", 43.0), ("2025-09-11", 40.5), ("2025-10-23", 39.5), ("2025-12-11", 38.0), ("2026-01-22", 37.0),
        ("2026-10-22", 36.0)]


OLAY_EK = None  # 22 Kas: olaylara ek alan (parasal kazanc tahmini)


def faiz_serisi(idx):
    s = pd.Series({pd.Timestamp(d): v for d, v in FAIZ}).sort_index()
    return s.reindex(idx.union(s.index)).ffill().reindex(idx).fillna(10.25).values / 100.0


UZUN = False  # 23 Kas: 2014'ten baslayan uzun test


def _xu_duzelt(xu):
    """BIST100 27 Tem 2020'de 100'e bolundu; Yahoo serisinde kirilma varsa onceki kismi olcekle."""
    r = xu / xu.shift(1)
    k = r[r < 0.05]
    for t in k.index:
        xu.loc[xu.index < t] = xu.loc[xu.index < t] / 100.0
    return xu


TRENDLER = set()   # 12 Ara: 52 haftalik zirve stratejisiyle alinan pozisyonlar (kar al muaf)
IZLEME = None   # 12 Ara: nakit teshisi icin gunluk (gun, elde, stop sonrasi bos tutulan yer, satis bekleyen)
LIKIT_MOD = "piyasa"   # 15 Ara (piyasa: 5 mn TL x piyasa hacmi orani): "goreli" = 5 mn TL'nin son 1 yildaki kesit yuzdeligi her gun ayni yuzdelikle; "m3" = eski (5e6 x M3 orani)
LIKIT_BILGI = {}
MOTOR_ONBELLEK = None   # 16 Ara: dict verilirse panel() motor sonuclarini saklar (yalniz test icinde)
BANKA = False   # 16 Ara: True ise bankalar da (uygulamadaki banka puaniyla) teste girer
SPREAD_KAYDET = False   # 16 Ara: panelde tahmini spread matrisi (EKSTRA["SP"])
KOSUL_KAYDET = False   # 23 Ara: teknik sart olcumu (teknik_sart)
EKSTRA = {}   # 24 Kas: stop testleri icin IKARUS ic durumlari (d_stop, eksik sart sayisi, DAGITIM)


def cs_spread(df):
    """16 Ara. Corwin-Schultz (2012) yuksek-dusuk fiyattan tahmini alis-satis farki (oran). Negatifler 0, 20 gun ortalama, en cok %10."""
    h, l = df["high"].astype(float), df["low"].astype(float)
    ok = (h > 0) & (l > 0) & (h >= l)
    h, l = h.where(ok), l.where(ok)
    b = np.log(h / l) ** 2
    beta = b + b.shift(1)
    h2 = pd.concat([h, h.shift(1)], axis=1).max(axis=1); l2 = pd.concat([l, l.shift(1)], axis=1).min(axis=1)
    gam = np.log(h2 / l2) ** 2
    k = 3 - 2 * np.sqrt(2)
    alfa = (np.sqrt(2 * beta) - np.sqrt(beta)) / k - np.sqrt(gam / k)
    sp = 2 * (np.exp(alfa) - 1) / (1 + np.exp(alfa))
    return sp.clip(lower=0).rolling(20, min_periods=10).mean().clip(upper=0.10)


def panel(ham: dict | None = None):
    if UZUN:
        from . import temel as _T
        G = _T.gecmis_birlesik()
    else:
        G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    m3 = D.m3()
    O = B.olaylar(G, m3)
    if OLAY_EK is not None:
        O = OLAY_EK(O, G)
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01" if UZUN else D.START)
    xu = _xu_duzelt(D.xu100(start="2013-01-01" if UZUN else D.START))
    from . import firsat_bt as _FB
    _FB.BANKA_TAB = None
    if BANKA:
        _bk = json.loads((R / "bankalar.json").read_text(encoding="utf-8"))
        _FB.BANKA_TAB = {h: {tuple(map(int, k.split("/"))): v for k, v in tab.items()} for h, tab in _bk.items()}
        if _FB.BANKA_GRUP:
            _b = D.bist_list().set_index("ticker")
            _FB.SERMAYE_YEDEK = {t: float(_b.at[t, "mcap"]) / float(df_["close"].iloc[-1]) for t, df_ in px.items()
                                 if t in _b.index and _b.at[t, "mcap"] == _b.at[t, "mcap"] and float(df_["close"].iloc[-1]) > 0}
    try:
        P = puanlar(O, px)
    finally:
        _FB.BANKA_TAB = None
    idx = xu.index[xu.index >= pd.Timestamp("2014-06-01" if UZUN else "2020-09-01")]
    m3g = m3.copy(); m3g.index = m3g.index + pd.offsets.MonthBegin(1)
    m3_ref = float(m3[m3.index <= pd.Timestamp("2021-01-01")].iloc[-1])
    C, S, PC, VR, TK = {}, {}, {}, {}, {}
    # 15 Ara: goreli likidite esigi. Borsa islem hacmi M3'ten cok hizli buyudu; M3 ile kucultulen sabit esik eski yillarda
    # AL'lerin cogunu siliyordu (al_hunisi). Bugunku 5 mn TL'nin kesitteki yuzdeligi (son 250 gun ortalamasi) her gun uygulanir.
    ESIK = None
    if UZUN and LIKIT_MOD == "goreli":
        VV = pd.DataFrame({t: (df["close"] * df["volume"]).rolling(20).mean() for t, df in px.items()}).sort_index()
        VV = VV[VV.index >= "2013-06-01"]
        son = VV.iloc[-250:]
        p_ = float((son <= 5e6).sum(axis=1).div(son.notna().sum(axis=1)).mean())
        ESIK = VV.quantile(p_, axis=1)
        LIKIT_BILGI.update({"p": p_, "esik": ESIK, "esik_yil": ESIK.groupby(ESIK.index.year).median().to_dict()})
    if UZUN and LIKIT_MOD == "piyasa":
        # 15 Ara: esik = 5 mn TL x (piyasa toplam islem hacmi / son 1 yilin ortalamasi); hacmi sifir kuyruktan etkilenmez
        VV = pd.DataFrame({t: (df["close"] * df["volume"]).rolling(20).mean() for t, df in px.items()}).sort_index()
        VV = VV[VV.index >= "2013-06-01"]
        Mt = VV.sum(axis=1).rolling(250, min_periods=60).median()
        ESIK = 5e6 * Mt / float(Mt.iloc[-250:].mean())
        ESIK = ESIK.clip(upper=5e6 * 1.5)
        LIKIT_BILGI.update({"esik": ESIK, "esik_yil_piyasa": ESIK.groupby(ESIK.index.year).median().to_dict()})
    PG_ = {t: g_.sort_values("giris") for t, g_ in P.groupby("t")}; bos_ = P.iloc[:0]
    for n_, (t, df) in enumerate(sorted(px.items())):
        ev = PG_.get(t, bos_)
        if ev.empty or len(df) < 300:
            continue
        _k = (t, len(df), E.DEFAULTS.get("ha_hafta_duz"), E.DEFAULTS.get("c1_esik"), E.DEFAULTS.get("m3_gecikme_gun"), str(E.DEFAULTS.get("faz_yok")), str(E.DEFAULTS.get("faz_zorunlu")), E.DEFAULTS.get("faz_grup"), E.DEFAULTS.get("comp_from"), E.DEFAULTS.get("macro_mod"))
        if MOTOR_ONBELLEK is not None and _k in MOTOR_ONBELLEK:
            rfz, rha = MOTOR_ONBELLEK[_k]
        else:
            try:
                rfz = E.compute(df, xu, m3, "D", sig_mod="faz")
                rha = E.compute(df, xu, m3, "D", ha=True, sig_mod="faz")
            except Exception:
                continue
            if MOTOR_ONBELLEK is not None:   # 16 Ara: ayni motor ayarlariyla tekrar kurulan panellerde motor yeniden hesaplanmaz
                rfz = rfz[["close", "percentile", "sinyal", "d_stop", "eksik"]].copy(); rha = rha[["sinyal"]].copy()
                MOTOR_ONBELLEK[_k] = (rfz, rha)
        ix = rfz.index
        c = rfz["close"].values.astype(float)
        x = xu.reindex(ix).ffill().values
        pct = rfz["percentile"].values
        fz = np.isin(rfz["sinyal"].values, AL)
        ha = np.isin(rha["sinyal"].reindex(ix).values, AL)
        vol = (df["close"] * df["volume"]).reindex(ix).rolling(20).mean().values
        gv = ev["giris"].values.astype("datetime64[ns]")
        k = np.searchsorted(gv, ix.values.astype("datetime64[ns]"), side="right") - 1
        kk = np.clip(k, 0, None)
        v3r = np.where(k >= 0, ev["v3r"].values[kk].astype(float), np.nan)
        kotu = np.where(k >= 0, ev["kotu"].values[kk].astype(bool), False)
        gb_ = ev["bilgi"].values.astype("datetime64[ns]") if "bilgi" in ev else gv   # 25 Ara: yas, bilancoyu ogrendigimiz gunden
        yas = np.where(k >= 0, (ix.values.astype("datetime64[ns]") - gb_[kk]) / np.timedelta64(1, "D"), 9999)
        cs, xs = pd.Series(c), pd.Series(x)
        o5 = (100 * (cs / cs.shift(5) - 1)).values
        o20x = (100 * (cs / cs.shift(20) - 1) - 100 * (xs / xs.shift(20) - 1)).values
        taban10 = (cs.pct_change() <= -0.095).rolling(10).sum().fillna(0).values
        if ham is not None:
            ham[t] = (ix, v3r, kotu, yas <= 200, pct, o5, o20x, taban10, fz, ha, vol)
        d = durumlar(v3r, kotu, yas <= 200, pct, o5, o20x, taban10, fz, ha)
        if ESIK is not None:
            esik = ESIK.reindex(ix).ffill().fillna(5e6).values
        else:
            esik = 5e6 * np.minimum(1.0, m3g.reindex(ix, method="ffill").values / m3_ref) if UZUN else 5e6  # likidite esigi M3 ile (2021 oncesi)
        d = np.where(vol > esik, d, np.where(np.char.startswith(d.astype(str), "AL"), "AL likit degil", d))
        boz = (yas > 200) | np.isnan(v3r) | (v3r < 0.6) | kotu
        f = lambda a: pd.Series(a, index=ix).reindex(idx)
        C[t], S[t], PC[t] = f(c), f(d), f(pct)
        EKSTRA.setdefault("DS", {})[t] = f(rfz["d_stop"].values.astype(float))
        EKSTRA.setdefault("EK", {})[t] = f(rfz["eksik"].values.astype(float))
        EKSTRA.setdefault("DG", {})[t] = f((rfz["sinyal"].values == "DAGITIM").astype(float))
        EKSTRA.setdefault("LK", {})[t] = f((vol > esik).astype(float))   # 12 Ara: likidite (bos yer doldurma testi)
        EKSTRA.setdefault("VOL", {})[t] = f(vol)   # 24 Ara: 20 gun ort. islem tutari (TL)
        if KOSUL_KAYDET:   # 23 Ara: faz motorunun 6 sarti gun gun (yalniz MOTOR_ONBELLEK kapaliyken)
            for k_ in ("c1", "c2", "c3", "c4", "c5", "c6"):
                EKSTRA.setdefault("K_" + k_, {})[t] = f(rfz[k_].values.astype(float))
        if SPREAD_KAYDET:
            EKSTRA.setdefault("SP", {})[t] = f(cs_spread(df).reindex(ix).values)
        VR[t] = f(np.where(boz, -1.0, np.nan_to_num(v3r, nan=-1.0)))
        TK[t] = f(fz.astype(int) + ha.astype(int))
        if "bdonem" in ev:   # 25 Ara (test): o gun bilinen son bilanconun donemi ve 'eski / puansiz' isareti
            bo_ = ev["bdonem"].str[:4].astype(int).values * 12 + ev["bdonem"].str[5:].astype(int).values
            EKSTRA.setdefault("BD", {})[t] = f(np.where(k >= 0, bo_[kk].astype(float), np.nan))
            EKSTRA.setdefault("ES", {})[t] = f(((yas > 200) | np.isnan(v3r)).astype(float))
        if n_ % 100 == 0:
            print("panel", n_, t)
    return idx, pd.DataFrame(C), pd.DataFrame(S), pd.DataFrame(PC), pd.DataFrame(VR), pd.DataFrame(TK), xu.reindex(idx).ffill(), m3


def sim(idx, C, S, PC, VR, TK, N=10, faizli=True, sadece_cift=False, iz=None, karal=80, iz_vol=None, agirlik=None, sert=False, sira=None, al_set=None,
        ek_stop=None, alim_kontrol=False, p5_oncelik=False, haric=None, geri_gir=None, slot_tut=False, bekle_max=120,
        iz_geri=False, boyut=None, grup=None, grup_max=None, taban_kilit=False, max_gun=None, doldur_son=False, nakit_endeks=None, trend_muaf=False, yer_ac=False, spread=None, batma=None, dagit=None,
        cikis_ek=None, cift_oncelik=False, hafta_max=None, kendi_bilanco=None, kosullu_ka=None, ka_kayit=None, tavan_kilit=False):
    """kosullu_ka (25 Ara)=0.80: TEK aktif satis nedeni P >= karal iken v3 sirasi >= esik ise o kapanista satis emri uretilmez (ertesi kapanis yeniden bakilir).
    ka_kayit: liste verilirse her P >= karal karari yazilir (gun no, hisse no, alis gun no, v3, baska neden var mi, fiyat, maliyet, tutuldu mu).
    kendi_bilanco (25 Ara)=(BD, ES): 'bilanco bozuldu' satisi yalniz sirket alistan SONRA yeni bilanco acikladiysa (ya da bilanco eskidiyse / puan yoksa).
    hafta_max (23 Ara): ayni takvim haftasinda en fazla bu kadar YENI alim karari (geri girisler haric).
    yer_ac=True (16 Ara): gercek AL var ama yer yoksa en az kazandiran trend pozisyonu satilip yer acilir.
    geri_gir(i, j, p, cikis_fiyat, cikis_gun, gun) -> True: ek_stop ile satilan hisse 'duzeltince' yeniden alinir (oncelikli).
    slot_tut=True: stoplanan hissenin yeri en fazla bekle_max gun nakitte bekler (yerine baska hisse alinmaz)."""
    """iz=(aktif, geri): fiyat girisin aktif kadar ustune ciktiktan sonra, girişten beri gorulen en yuksek
    kapanisin 'geri' kadar altina inerse sat (takip eden stop). karal: kar al Percentile esigi."""
    r = faiz_serisi(idx)
    cash = BAS
    poz = {}   # t -> (adet, giris_fiyat, giris_tarih)
    bek_al, bek_sat = [], []
    egri, isl = [], []
    Cv = C.values; Sv = S.values; PCv = PC.values; VRv = VR.values; TKv = TK.values
    SPv = None if spread is None else np.nan_to_num(spread.values, nan=0.0)   # 16 Ara: islem basina ek maliyet = spread / 2
    hs_ = (lambda i, j: 0.0) if SPv is None else (lambda i, j: 0.5 * SPv[i, j])
    kv = np.broadcast_to(np.asarray(karal, dtype=float), (len(idx),))   # 24 Kas: kar al esigi gun gun olabilir
    # iz_vol=(aktif, k): geri payi = k x (60 gunluk gunluk getiri oynakligi x kok 20), %8-%35 arasi
    if iz_vol:
        sig = (C.pct_change().rolling(60, min_periods=20).std() * np.sqrt(20)).values
    col = {t: j for j, t in enumerate(C.columns)}
    son_fiyat = {}
    tepe = {}
    bekleyen = {}   # stoplanan hisse -> (cikis fiyati, cikis gunu)
    _hafta = [None, 0]
    for i, gun in enumerate(idx):
        if i > 0 and faizli:
            fz_ = 1 + r[i] * (gun - idx[i - 1]).days / 365.0
            if nakit_endeks is not None:   # 12 Ara: bos nakdin w payi endekste (nakit endekslenmesi / cash equitization)
                w_, xv_ = nakit_endeks
                ex_ = xv_[i] / xv_[i - 1] if xv_[i - 1] > 0 and xv_[i] == xv_[i] else 1.0
                fz_ = w_ * ex_ + (1 - w_) * fz_
            cash *= fz_
        # dunku kararlari bugun kapanistan uygula
        kalan_sat = []
        satildi = False
        for t, neden in bek_sat:
            p = Cv[i, col[t]]
            if taban_kilit and t in poz and i > 0 and not np.isnan(p) and Cv[i - 1, col[t]] > 0 and p / Cv[i - 1, col[t]] - 1 <= -0.095:
                kalan_sat.append((t, neden)); KILIT["n"] += 1; continue   # 5 Ara: tabana kilitli, satilamaz -> ertesi gun
            if t in poz and not np.isnan(p):
                a, gf, gt = poz.pop(t); tepe.pop(t, None)
                if trend_muaf and t in TRENDLER:
                    TRENDLER.discard(t); neden = neden + " [trend]"
                hsv = hs_(i, col[t])
                cash += a * p * (1 - MAL - hsv)
                isl.append((t, gt, gun, gf, p, 100 * (p * (1 - MAL - hsv) / (gf * (1 + MAL)) - 1), neden))
                if geri_gir is not None and (neden.startswith("STOP") or (iz_geri and neden == "takip eden stop")):
                    bekleyen[t] = (p, gun)
                KILIT["satis"] += 1
                satildi = True
        bek_sat = kalan_sat
        eq0 = cash + sum(a * son_fiyat.get(t, gf) for t, (a, gf, _) in poz.items())
        if dagit and (satildi or bek_al):
            # 16 Ara (Teoman): para nakitte durmasin. Elde/alinacak hisse sayisi degisince hepsi esit agirliga cekilir:
            # hedef = deger / max(k, dagit), k = elde + yeni alim (+ stop sonrasi bekleyen yer). Fazla kirpilir, eksik tamamlanir.
            yeni = []
            for t in bek_al:
                if t in poz or t in yeni or len(poz) + len(yeni) >= N:
                    continue
                p = Cv[i, col[t]]
                if not np.isnan(p) and p > 0:
                    yeni.append(t)
            k = len(poz) + len(yeni) + (len(bekleyen) if slot_tut else 0)
            if len(poz) + len(yeni) > 0:
                hedef = eq0 / max(k, dagit)
                for t in list(poz):
                    a, gf, gt = poz[t]; p = Cv[i, col[t]]
                    if np.isnan(p) or a * p <= hedef * 1.05:
                        continue
                    sat = (a * p - hedef) / p
                    cash += sat * p * (1 - MAL - hs_(i, col[t])); poz[t] = (a - sat, gf, gt)
                for t in yeni:
                    p = Cv[i, col[t]]; tutar = min(hedef, cash)
                    if tutar < 1000:
                        break
                    hsv = hs_(i, col[t]); a = tutar / (p * (1 + MAL + hsv)); cash -= a * p * (1 + MAL + hsv)
                    poz[t] = (a, p, gun); tepe[t] = p
                for t in list(poz):
                    if t in yeni:
                        continue
                    a, gf, gt = poz[t]; p = Cv[i, col[t]]
                    if np.isnan(p) or a * p >= hedef * 0.95 or cash < 1000:
                        continue
                    tutar = min(hedef - a * p, cash); hsv = hs_(i, col[t])
                    a2 = tutar / (p * (1 + MAL + hsv)); cash -= a2 * p * (1 + MAL + hsv)
                    poz[t] = (a + a2, (a * gf + a2 * p) / (a + a2), gt)
            bek_al = []
        for t in bek_al:
            if len(poz) >= N or t in poz:
                continue
            if alim_kontrol and Sv[i, col[t]] not in ("AL cift tik", "AL tek tik"):
                continue   # 24 Kas: alim gunu sinyal hala AL mi
            p = Cv[i, col[t]]
            if np.isnan(p) or p <= 0:
                continue
            if tavan_kilit and i > 0 and Cv[i - 1, col[t]] > 0 and p / Cv[i - 1, col[t]] - 1 >= 0.095:
                continue   # 28 Ara: kapanista tavana kilitli, alinamaz
            kat = 1.0
            if boyut == "ucuz":      # 24 Kas: cok ucuz (P<=5) hisseye 1.4 pay, digerlerine 0.8
                kat = 1.4 if PCv[i, col[t]] <= 5 else 0.8
            elif boyut == "tik":     # cift tik (iki faz da alimda) 1.4, tek tik 0.8
                kat = 1.4 if TKv[i, col[t]] >= 2 else 0.8
            tutar = min(eq0 / N * kat, cash)
            if tutar < 1000:
                break
            hsv = hs_(i, col[t])
            a = tutar / (p * (1 + MAL + hsv))
            cash -= a * p * (1 + MAL + hsv)
            poz[t] = (a, p, gun); tepe[t] = p
            if trend_muaf and i > 0 and Sv[i - 1, col[t]] == "AL trend":
                TRENDLER.add(t)
        bek_al = []
        for t, j in col.items():
            p = Cv[i, j]
            if not np.isnan(p):
                son_fiyat[t] = p
        eq = cash + sum(a * son_fiyat.get(t, gf) for t, (a, gf, _) in poz.items())
        egri.append((gun, eq, len(poz), cash))
        if IZLEME is not None:
            IZLEME.append((gun, len(poz), len(bekleyen), len(bek_sat)))
        if batma is not None:   # 16 Ara senaryo: elde tutulan hisseye gunluk olasilikla ani kayip (islem durdurma/batma)
            oran_, kayip_, brng = batma
            for t in list(poz):
                if brng.random() < oran_ / 252.0:
                    a, gf, gt = poz.pop(t); tepe.pop(t, None)
                    p0 = son_fiyat.get(t, gf) * (1 - kayip_)
                    cash += a * p0 * (1 - MAL)
                    isl.append((t, gt, gun, gf, p0, 100 * (p0 * (1 - MAL) / (gf * (1 + MAL)) - 1), "batma senaryosu"))
        # bugunun kapanisina gore yarin icin karar
        for t in list(poz):
            j = col[t]
            p = Cv[i, j]
            if not np.isnan(p):
                tepe[t] = max(tepe.get(t, p), p)
            gf = poz[t][1]
            if PCv[i, j] >= kv[i] and not (trend_muaf and t in TRENDLER):
                tut_ = False
                if kosullu_ka is not None or ka_kayit is not None:
                    bs_ = VRv[i, j] < 0 or bool(iz and not np.isnan(p) and tepe[t] >= gf * (1 + iz[0]) and p <= tepe[t] * (1 - iz[1])) \
                        or bool(ek_stop is not None and not np.isnan(p) and ek_stop(i, j, p, gf, poz[t][2], gun))
                    tut_ = kosullu_ka is not None and not bs_ and VRv[i, j] >= kosullu_ka
                    if ka_kayit is not None:
                        ka_kayit.append((i, j, idx.get_loc(poz[t][2]), VRv[i, j], bs_, p, gf, tut_))
                if not tut_:
                    bek_sat.append((t, "pahali (kar al)"))
            elif max_gun is not None and (gun - poz[t][2]).days >= max_gun:
                bek_sat.append((t, "zaman doldu"))   # 5 Ara: azami tutma suresi (takvim gunu)
            elif VRv[i, j] < 0 and (kendi_bilanco is None or kendi_bilanco[1][i, j] > 0 or np.isnan(kendi_bilanco[0][i, j])
                                    or not (kendi_bilanco[0][i, j] <= kendi_bilanco[0][idx.get_loc(poz[t][2]), j])):
                bek_sat.append((t, "bilanco bozuldu"))
            elif iz and not np.isnan(p) and tepe[t] >= gf * (1 + iz[0]) and p <= tepe[t] * (1 - iz[1]):
                bek_sat.append((t, "takip eden stop"))
            elif iz_vol and not np.isnan(p) and not np.isnan(sig[i, j]) and tepe[t] >= gf * (1 + iz_vol[0]) \
                    and p <= tepe[t] * (1 - min(0.35, max(0.08, iz_vol[1] * sig[i, j]))):
                bek_sat.append((t, "takip eden stop"))
            elif cikis_ek is not None and not np.isnan(p) and cikis_ek(i, j, p, gf, poz[t][2], gun):
                bek_sat.append((t, "ek cikis"))   # 20 Ara: DAGITIM n gun / yatay kalma (yeniden_test2)
            elif ek_stop is not None and not np.isnan(p):
                nd = ek_stop(i, j, p, gf, poz[t][2], gun)
                if nd:
                    bek_sat.append((t, nd))
        # agirlik: o gun hisseye ayrilacak en fazla pay (borsa/mevduat kurali). sert=True ise fazlasi satilir.
        w = 1.0 if agirlik is None else float(agirlik[i])
        if sert and w < 1.0 and poz:
            hisse_deger = sum(a * son_fiyat.get(t, gf) for t, (a, gf, _) in poz.items())
            fazla = hisse_deger - w * (cash + hisse_deger)
            if fazla > 0:
                satilacak = {x for x, _ in bek_sat}
                for t in sorted(poz, key=lambda t: (PCv[i, col[t]] if not np.isnan(PCv[i, col[t]]) else 0), reverse=True):
                    if fazla <= 0:
                        break
                    if t not in satilacak:
                        bek_sat.append((t, "borsa agirligi azaldi"))
                        fazla -= poz[t][0] * son_fiyat.get(t, poz[t][1])
        geri = []
        if geri_gir is not None:
            for t in list(bekleyen):
                j = col[t]; p = Cv[i, j]; cp, cg = bekleyen[t]
                if (gun - cg).days > bekle_max or VRv[i, j] < 0:
                    bekleyen.pop(t); continue
                if not np.isnan(p) and PCv[i, j] < kv[i] and geri_gir(i, j, p, cp, cg, gun):
                    geri.append(t); bekleyen.pop(t)
        taban = int(np.floor(N * w + 1e-9)) - len(poz) + len(bek_sat) - (len(bekleyen) if slot_tut else 0)
        geri = geri[:max(0, taban)]
        bos = taban - len(geri)
        bek_al = []
        if bos > 0:
            ad = []
            for t, j in col.items():
                if t in poz or t in bekleyen or t in geri:
                    continue
                s_ = Sv[i, j]
                if haric is not None and haric(i, t):
                    continue
                if (s_ in al_set) if al_set else (s_ == "AL cift tik" or (s_ == "AL tek tik" and not sadece_cift)):
                    if sira is not None:
                        k_ = sira[i, j]
                        on = (0 if PCv[i, j] <= 5 else 1) if p5_oncelik else 0
                        if cift_oncelik:   # 20 Ara: ayni gun birden cok AL varsa once iki faz da alimda olanlar
                            on = 0 if TKv[i, j] >= 2 else 1
                        if doldur_son:   # 12 Ara: "AL doldur" yalniz gercek AL'ler yetmezse; 16 Ara duzeltme: "AL trend" de ikinci oncelik
                            on = 1 if s_ in ("AL doldur", "AL trend") else 0
                        ad.append((on, -(k_ if not np.isnan(k_) else -1e18), t))
                    else:
                        ad.append((-TKv[i, j], -VRv[i, j], t))
            if yer_ac and trend_muaf:
                gercek = sum(1 for o_, *_ in ad if o_ == 0)
                eksik_ = gercek - max(bos, 0)
                if eksik_ > 0:
                    satilacak = {x for x, _ in bek_sat}
                    tr_ = sorted((Cv[i, col[t]] / poz[t][1], t) for t in poz if t in TRENDLER and t not in satilacak and not np.isnan(Cv[i, col[t]]))
                    for _, t in tr_[:eksik_]:
                        bek_sat.append((t, "yer ac")); bos += 1
            if grup is not None and grup_max:
                say = {}
                for t in list(poz) + list(bekleyen) + geri:
                    if t not in {x for x, _ in bek_sat}:
                        say[grup.get(t, t)] = say.get(grup.get(t, t), 0) + 1
                bek_al = []
                for *_, t in sorted(ad):
                    if len(bek_al) >= bos:
                        break
                    g = grup.get(t, t)
                    if say.get(g, 0) < grup_max:
                        bek_al.append(t); say[g] = say.get(g, 0) + 1
            else:
                bek_al = [t for *_, t in sorted(ad)][:bos]
        if hafta_max is not None and bek_al:
            hf_ = tuple(gun.isocalendar())[:2]
            if hf_ != _hafta[0]:
                _hafta[0], _hafta[1] = hf_, 0
            bek_al = bek_al[:max(0, hafta_max - _hafta[1])]; _hafta[1] += len(bek_al)
        if geri:
            bek_al = geri + bek_al
    E_ = pd.DataFrame(egri, columns=["tarih", "deger", "hisse", "nakit"]).set_index("tarih")
    T = pd.DataFrame(isl, columns=["t", "giris", "cikis", "gf", "cf", "getiri", "neden"])
    return E_, T, poz


def ozet(ad, E_, T, xu, faizli_ref):
    v = E_["deger"]
    yil = v.groupby(v.index.year).last()
    bas = v.groupby(v.index.year).first()
    xy = xu.groupby(xu.index.year)
    dd = (v / v.cummax() - 1).min()
    ys = (v.index[-1] - v.index[0]).days / 365.25
    L = [f"\n== {ad} ==",
         f"Toplam: 100.000 -> {v.iloc[-1]:,.0f} TL (x{v.iloc[-1] / BAS:.2f}, yillik %{100 * ((v.iloc[-1] / BAS) ** (1 / ys) - 1):.1f}) | en buyuk dusus %{100 * dd:.1f} | ortalama dolu hisse {E_['hisse'].mean():.1f}",
         f"Islem: {len(T)} kapandi, kazanan %{100 * (T.getiri > 0).mean():.0f}, medyan %{T.getiri.median():+.1f}, ortalama %{T.getiri.mean():+.1f}, ort sure {((T.cikis - T.giris).dt.days).mean():.0f} gun"
         + " | cikis: " + ", ".join(f"{k} {n}" for k, n in T.neden.value_counts().items())]
    for y in yil.index:
        g = v[v.index.year == y]
        prev = v[v.index.year == y - 1]
        b0 = prev.iloc[-1] if len(prev) else g.iloc[0]
        xg = xu[xu.index.year == y]; xp = xu[xu.index.year == y - 1]
        x0 = xp.iloc[-1] if len(xp) else xg.iloc[0]
        rf = faizli_ref[faizli_ref.index.year == y]; rp = faizli_ref[faizli_ref.index.year == y - 1]
        f0 = rp.iloc[-1] if len(rp) else rf.iloc[0]
        L.append(f"  {y}: sistem %{100 * (g.iloc[-1] / b0 - 1):+6.1f} | BIST100 %{100 * (xg.iloc[-1] / x0 - 1):+6.1f} | mevduat~ %{100 * (rf.iloc[-1] / f0 - 1):+6.1f}")
    return L


def main():
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    r = faiz_serisi(idx)
    mev = pd.Series(BAS * np.cumprod(np.r_[1.0, 1 + r[1:] * np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0]), index=idx)
    xuv = BAS * xu / xu.iloc[0]
    m3s = m3.reindex(idx.union(m3.index)).ffill().reindex(idx)
    m3v = BAS * m3s / m3s.iloc[0]
    ys = (idx[-1] - idx[0]).days / 365.25
    L = ["PORTFOY SIMULASYONU: sitenin karar kutusu kurallari (16 Kas 2026)",
         f"Donem {idx[0]:%d.%m.%Y} - {idx[-1]:%d.%m.%Y} ({ys:.1f} yil). Baslangic 100.000 TL. Maliyet her islemde %0.2.",
         "Al: kutu AL (✓✓ once). Sat: Percentile >= 80 (kar al) ya da bilanco bozuldu. Sinyalin ertesi gunu kapanistan islem.",
         f"Karsilastirma (ayni donem): BIST100 x{xuv.iloc[-1] / BAS:.2f} (yillik %{100 * ((xuv.iloc[-1] / BAS) ** (1 / ys) - 1):.1f}) | "
         f"mevduat~ (politika faizi) x{mev.iloc[-1] / BAS:.2f} (yillik %{100 * ((mev.iloc[-1] / BAS) ** (1 / ys) - 1):.1f}) | "
         f"M3 x{m3v.iloc[-1] / BAS:.2f} (yillik %{100 * ((m3v.iloc[-1] / BAS) ** (1 / ys) - 1):.1f})",
         "Not: BIST100 fiyat endeksi (temettusuz); hisse fiyatlari veri kaynagina gore temettu duzeltmeli olabilir. Mevduat stopajsiz, yaklasik."]
    egriler = {"BIST100": xuv, "Mevduat~": mev, "M3": m3v}
    for ad, kw in [("A. 10 hisse, bos nakit faizde", dict(N=10, faizli=True)),
                   ("B. 10 hisse, bos nakit faizsiz", dict(N=10, faizli=False)),
                   ("C. 5 hisse, bos nakit faizde", dict(N=5, faizli=True)),
                   ("D. 10 hisse, yalniz ✓✓, nakit faizde", dict(N=10, faizli=True, sadece_cift=True)),
                   ("E. 20 hisse, bos nakit faizde", dict(N=20, faizli=True))]:
        E_, T, acik = sim(idx, C, S, PC, VR, TK, **kw)
        L += ozet(ad, E_, T, xu, mev)
        L.append(f"  su an acik: {', '.join(sorted(acik)) or '-'}")
        egriler[ad[:1] + " sistem"] = E_["deger"]
        if ad.startswith("A."):
            T.to_csv(R / "portfoy_islemler.csv", index=False)
    pd.DataFrame(egriler).to_csv(R / "portfoy_egri.csv")
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(10, 5.5))
        for k_, st_ in [("A sistem", dict(lw=2.4, color="#1f5fd6", label="Sistem (10 hisse, boş nakit faizde)")),
                        ("D sistem", dict(lw=1.4, color="#7aa7f0", label="Sistem, yalnız ✓✓")),
                        ("BIST100", dict(lw=1.6, color="#444", label="BIST100")),
                        ("Mevduat~", dict(lw=1.6, color="#c28a00", ls="--", label="Mevduat (politika faizi, yaklaşık)")),
                        ("M3", dict(lw=1.2, color="#999", ls=":", label="M3 para arzı"))]:
            ax.plot(pd.DataFrame(egriler)[k_] / 1000, **st_)
        ax.set_yscale("log"); ax.set_ylabel("Bin TL (log ölçek)"); ax.grid(alpha=.25)
        ax.set_title("100.000 TL ile başlasaydı: sitenin kuralları vs BIST100 ve mevduat")
        ax.legend(loc="upper left", fontsize=9, frameon=False)
        for s_ in ("top", "right"):
            ax.spines[s_].set_visible(False)
        fig.tight_layout(); fig.savefig(R / "portfoy.png", dpi=130)
    except Exception as e:
        print("grafik hatasi", e)
    txt = "\n".join(L)
    (R / "portfoy_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()


def zar(kosu: int = 2000, seed: int = 7):
    """17 Kas (Teoman): 2025 ve 2026'ya ayri ayri 1 milyon TL ile basla; sistemin AL dediklerinden RASTGELE sec
    (kullanici her AL'i almiyor). Binlerce kosu: en kotu / en iyi / ortanca sonuc."""
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    r = faiz_serisi(idx)
    Cv = C.values; Sv = S.values
    ALm = (Sv == "AL cift tik") | (Sv == "AL tek tik")
    CIFT = (Sv == "AL cift tik")
    CIK = (PC.values >= 80) | (VR.values < 0)
    rng = np.random.default_rng(seed)
    L = ["ZAR ATIMI SIMULASYONU (17 Kas 2026): sistemin AL dediklerinden rastgele secim",
         "Her yil 1.000.000 TL ile ayri baslar. Bos yer acildikca o gun AL (✓ ya da ✓✓) olan hisselerden RASTGELE secilir.",
         "Satis: Percentile >= 80 (kar al) ya da bilanco bozuldu. Islem ertesi gun kapanistan, %0.2 maliyet. Bos nakit politika faizinde.",
         "Yil sonunda acik hisseler o gunku fiyatla degerlenir.\n"]
    for yil in (2025, 2026):
        ii = np.flatnonzero((idx.year == yil))
        i0, i1 = ii[0], ii[-1]
        xu_g = 100 * (xu.iloc[i1] / xu.iloc[i0 - 1] - 1)
        mev = 1e6 * np.prod(1 + r[i0:i1 + 1] * np.diff(idx.values[i0 - 1:i1 + 1]).astype("timedelta64[D]").astype(float) / 365.0)
        L.append(f"===== {yil} ({idx[i0]:%d.%m} - {idx[i1]:%d.%m.%Y}) | BIST100 %{xu_g:+.1f} -> {1e6 * (1 + xu_g / 100):,.0f} | mevduat~ -> {mev:,.0f}")
        for N, secici, ad in ((10, 1.0, "10 hisse, her bos yere rastgele AL"), (5, 1.0, "5 hisse, her bos yere rastgele AL"),
                              (10, 0.3, "10 hisse, AL'lerin yalniz %30'una bakar (secici kullanici)"),
                              (10, 1.0, "10 hisse, yalniz ✓✓ arasindan rastgele")):
            yalniz_cift = ad.endswith("✓✓ arasindan rastgele")
            son = []
            for _ in range(kosu):
                cash, poz, bek_al, bek_sat = 1e6, {}, [], []
                for i in range(i0, i1 + 1):
                    cash *= 1 + r[i] * (idx[i] - idx[i - 1]).days / 365.0
                    for j in bek_sat:
                        p = Cv[i, j]
                        if j in poz and not np.isnan(p):
                            cash += poz.pop(j) * p * (1 - MAL)
                    eq = cash + sum(a * (Cv[i, j] if not np.isnan(Cv[i, j]) else 0) for j, a in poz.items())
                    for j in bek_al:
                        p = Cv[i, j]
                        if len(poz) >= N or j in poz or np.isnan(p) or p <= 0:
                            continue
                        tutar = min(eq / N, cash)
                        if tutar < 1000:
                            break
                        poz[j] = tutar / (p * (1 + MAL)); cash -= tutar
                    bek_sat = [j for j in poz if CIK[i, j]]
                    bos = N - len(poz) + len(bek_sat)
                    bek_al = []
                    if bos > 0 and i < i1:
                        ad_ = np.flatnonzero((CIFT[i] if yalniz_cift else ALm[i]))
                        ad_ = [j for j in ad_ if j not in poz]
                        if secici < 1.0:
                            ad_ = [j for j in ad_ if rng.random() < secici]
                        if ad_:
                            bek_al = list(rng.permutation(ad_)[:bos])
                fiyat = lambda j: Cv[i1, j] if not np.isnan(Cv[i1, j]) else np.nan
                deger = cash + sum(a * np.nan_to_num(fiyat(j), nan=0.0) for j, a in poz.items())
                son.append(deger)
            s = np.array(son)
            q = np.percentile(s, [0, 5, 25, 50, 75, 95, 100])
            L.append(f"  {ad}:")
            L.append(f"     en kotu {q[0]:,.0f} | %5 {q[1]:,.0f} | %25 {q[2]:,.0f} | ORTANCA {q[3]:,.0f} | %75 {q[4]:,.0f} | %95 {q[5]:,.0f} | en iyi {q[6]:,.0f}")
            L.append(f"     BIST100'u gecen kosu %{100 * (s > 1e6 * (1 + xu_g / 100)).mean():.0f} | mevduati gecen %{100 * (s > mev).mean():.0f} | zarar eden %{100 * (s < 1e6).mean():.0f}")
        L.append("")
    txt = "\n".join(L)
    (R / "zar_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def iz_test():
    """17 Kas (Teoman): 'Kar al olmali ama takip eden stop sistemi de sart.' Varyantlar ayni panel uzerinde."""
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    r = faiz_serisi(idx)
    mev = pd.Series(BAS * np.cumprod(np.r_[1.0, 1 + r[1:] * np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0]), index=idx)
    L = ["TAKIP EDEN STOP TESTI (17 Kas 2026). 10 hisse, bos nakit faizde, sitenin AL kurallari. Satis: kar al (Percentile esigi) / bilanco bozuldu / takip eden stop.",
         "iz=(aktif, geri): fiyat girisin 'aktif' kadar ustune ciktiktan sonra, gorulen en yuksek kapanisin 'geri' kadar altina inerse ertesi gun sat.\n"]
    import os
    if os.environ.get("IZ_IZGARA") == "1":
        var = [(f"kar al P>={ka if ka < 101 else 'yok'} | iz {iz}", iz, ka) for ka in (80, 85, 90, 95, 101)
               for iz in (None, (0.15, 0.15), (0.20, 0.15), (0.20, 0.20), (0.10, 0.20), (0.0, 0.25))]
    else:
      var = [("Mevcut (stop yok, kar al P>=80)", None, 80),
           ("Iz %0 aktif / %15 geri (klasik)", (0.0, 0.15), 80), ("Iz %0 / %20", (0.0, 0.20), 80), ("Iz %0 / %25", (0.0, 0.25), 80),
           ("Iz %10 aktif / %12 geri", (0.10, 0.12), 80), ("Iz %15 / %15", (0.15, 0.15), 80), ("Iz %20 / %15", (0.20, 0.15), 80),
           ("Iz %20 / %20", (0.20, 0.20), 80), ("Iz %30 / %20", (0.30, 0.20), 80),
           ("Iz %15 / %15 + kar al P>=90", (0.15, 0.15), 90), ("Iz %20 / %20 + kar al yok (P>=101)", (0.20, 0.20), 101)]
    cikti = "iz_izgara.txt" if os.environ.get("IZ_IZGARA") == "1" else "iz_sonuc.txt"
    for ad, iz, ka in var:
        E_, T, acik = sim(idx, C, S, PC, VR, TK, N=10, faizli=True, iz=iz, karal=ka)
        v = E_["deger"]
        dd = (v / v.cummax() - 1).min()
        def yg(y):
            g = v[v.index.year == y]; p = v[v.index.year == y - 1]
            return 100 * (g.iloc[-1] / (p.iloc[-1] if len(p) else g.iloc[0]) - 1)
        x23 = v.iloc[-1] / v[v.index >= "2023-01-01"].iloc[0]
        m23 = mev.iloc[-1] / mev[mev.index >= "2023-01-01"].iloc[0]
        cik = ", ".join(f"{k} {n}" for k, n in T.neden.value_counts().items())
        L.append(f"{ad:38s} toplam x{v.iloc[-1] / BAS:5.2f} | 2023'ten x{x23:4.2f} (mevduat x{m23:4.2f}) | en buyuk dusus %{100 * dd:5.1f} | "
                 f"2023 {yg(2023):+5.0f} 2024 {yg(2024):+5.0f} 2025 {yg(2025):+5.0f} 2026 {yg(2026):+5.0f} | islem {len(T)}, kazanan %{100 * (T.getiri > 0).mean():.0f}, medyan %{T.getiri.median():+.1f} | {cik}")
    L.append(f"\nMevduat yillari: 2023 {100 * (mev[mev.index.year == 2023].iloc[-1] / mev[mev.index.year == 2022].iloc[-1] - 1):+.0f} 2024 {100 * (mev[mev.index.year == 2024].iloc[-1] / mev[mev.index.year == 2023].iloc[-1] - 1):+.0f} "
             f"2025 {100 * (mev[mev.index.year == 2025].iloc[-1] / mev[mev.index.year == 2024].iloc[-1] - 1):+.0f} 2026 {100 * (mev.iloc[-1] / mev[mev.index.year == 2025].iloc[-1] - 1):+.0f}")
    txt = "\n".join(L)
    (R / cikti).write_text(txt, encoding="utf-8")
    print(txt)


def piyasa_kar_verimi(idx):
    """Gunluk piyasa kar verimi = toplam TTM net kar / toplam piyasa degeri (o gun bilinen son bilancolarla).
    Sanayi + banka; piyasa degeri = kapanis x son odenmis sermaye (bolunme duzeltmeli fiyatla yaklasik)."""
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    m3 = D.m3()
    O = B.olaylar(G, m3)
    px = D.prices(sorted(O["t"].unique()))
    nk = {}; mc = {}
    for t, g in O.groupby("t"):
        df = px.get(t)
        if df is None or g["sermaye_son"].isna().all() or "nk_ttm" not in g:
            continue
        g = g.dropna(subset=["nk_ttm"]).sort_values("yayin")
        if g.empty:
            continue
        s_nk = pd.Series(g["nk_ttm"].values, index=pd.DatetimeIndex(g["yayin"])).groupby(level=0).last()
        nk[t] = s_nk.reindex(idx.union(s_nk.index)).ffill().reindex(idx)
        mc[t] = df["close"].reindex(idx).ffill() * float(g["sermaye_son"].dropna().iloc[-1])
    nk = pd.DataFrame(nk); mc = pd.DataFrame(mc)
    ok = nk.notna() & mc.notna() & (mc > 0)
    ep = nk.where(ok).sum(axis=1) / mc.where(ok).sum(axis=1)
    return ep.rolling(5, min_periods=1).mean()


def iz_test2():
    """17 Kas aksam (Teoman: 'once baska ayarlar da dene') + borsa/mevduat agirlik kurali."""
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    r = faiz_serisi(idx)
    mev = pd.Series(BAS * np.cumprod(np.r_[1.0, 1 + r[1:] * np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0]), index=idx)
    m23 = mev.iloc[-1] / mev[mev.index >= "2023-01-01"].iloc[0]

    def ozet(ad, E_, T):
        v = E_["deger"]; dd = (v / v.cummax() - 1).min()
        def yg(y):
            g = v[v.index.year == y]; p = v[v.index.year == y - 1]
            return 100 * (g.iloc[-1] / (p.iloc[-1] if len(p) else g.iloc[0]) - 1)
        x23 = v.iloc[-1] / v[v.index >= "2023-01-01"].iloc[0]
        cik = ", ".join(f"{k} {n}" for k, n in T.neden.value_counts().items())
        return (f"{ad:52s} x{v.iloc[-1] / BAS:5.2f} | 2023'ten x{x23:4.2f} | dusus %{100 * dd:5.1f} | "
                f"22 {yg(2022):+4.0f} 23 {yg(2023):+4.0f} 24 {yg(2024):+4.0f} 25 {yg(2025):+4.0f} 26 {yg(2026):+4.0f} | ort.hisse {E_['hisse'].mean():.1f} | islem {len(T)} med %{T.getiri.median():+.1f} | {cik}")
    L = ["SATIS KURALI ve BORSA/MEVDUAT TESTI (17 Kas 2026 aksam). 10 hisse (aksi yazilmadikca), bos nakit faizde.",
         f"Mevduat 2023'ten x{m23:.2f}. Yillar: " + " ".join(f"{y} {100 * (mev[mev.index.year == y].iloc[-1] / mev[mev.index.year == y - 1].iloc[-1] - 1):+.0f}" for y in (2022, 2023, 2024, 2025)) + f" 2026 {100 * (mev.iloc[-1] / mev[mev.index.year == 2025].iloc[-1] - 1):+.0f}", ""]
    L.append("== A. Takip eden stop ayarlari (yuzde)")
    for ka in (90, 95):
        for iz in ((0.20, 0.15), (0.20, 0.10), (0.20, 0.12), (0.15, 0.10), (0.25, 0.15), (0.30, 0.15), (0.25, 0.20), (0.30, 0.25)):
            E_, T, _ = sim(idx, C, S, PC, VR, TK, iz=iz, karal=ka)
            L.append(ozet(f"kar al {ka} | aktif %{int(iz[0] * 100)} geri %{int(iz[1] * 100)}", E_, T))
    L.append("\n== B. Oynakliga gore takip eden stop (geri = k x 20 gunluk oynaklik, %8-%35)")
    for ka in (90, 95):
        for iv in ((0.20, 2.0), (0.20, 2.5), (0.20, 3.0), (0.15, 2.5), (0.30, 2.5)):
            E_, T, _ = sim(idx, C, S, PC, VR, TK, iz_vol=iv, karal=ka)
            L.append(ozet(f"kar al {ka} | aktif %{int(iv[0] * 100)} k={iv[1]}", E_, T))
    L.append("\n== C. Hisse sayisi (kar al 90, aktif %20 geri %15)")
    for N in (5, 8, 12, 15):
        E_, T, _ = sim(idx, C, S, PC, VR, TK, N=N, iz=(0.20, 0.15), karal=90)
        L.append(ozet(f"{N} hisse", E_, T))
    ep = piyasa_kar_verimi(idx)
    oran = ep.values / r
    yo = pd.Series(oran, index=idx)
    L.append("\n== D. Borsa/mevduat: oran = piyasa kar verimi (TTM net kar / piyasa degeri) / politika faizi")
    L.append("   yil sonlari (kar verimi / faiz = oran): " + " ".join(
        f"{y}: %{100 * ep[ep.index.year == y].iloc[-1]:.1f}/%{100 * r[np.flatnonzero(idx.year == y)[-1]]:.0f}={yo[yo.index.year == y].iloc[-1]:.2f}" for y in range(2021, 2027)))
    for ad, f in [("oran<0.5 ise %50 borsa", lambda o: np.where(o < 0.5, 0.5, 1.0)),
                  ("oran<0.5 ise %0 borsa", lambda o: np.where(o < 0.5, 0.0, 1.0)),
                  ("oran<0.35 ise %50 borsa", lambda o: np.where(o < 0.35, 0.5, 1.0)),
                  ("kademeli: borsa payi = oran (0.3-1)", lambda o: np.clip(o, 0.3, 1.0)),
                  ("kademeli: borsa payi = 1.5 x oran (0.3-1)", lambda o: np.clip(1.5 * o, 0.3, 1.0))]:
        w = f(np.nan_to_num(oran, nan=1.0))
        for sert in (False, True):
            E_, T, _ = sim(idx, C, S, PC, VR, TK, iz=(0.20, 0.15), karal=90, agirlik=w, sert=sert)
            L.append(ozet(f"{ad}{' (fazla satilir)' if sert else ' (yeni alim durur)'}", E_, T) + f" | ort. borsa payi %{100 * w[idx >= pd.Timestamp('2022-01-01')].mean():.0f}")
    E_, T, _ = sim(idx, C, S, PC, VR, TK, iz=(0.20, 0.15), karal=90)
    L.append(ozet("karsilastirma: agirlik kurali yok", E_, T))
    txt = "\n".join(L)
    (R / "iz2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def az_hisse():
    """17 Kas aksam (Teoman: 'genelde 2-5 hisse tutuyorum; 3 yil mevduatta kalamam'). Az hisse + borsa payi kurali,
    yeni satis kuraliyla (kar al 90 + iz 20/15). Borsa payi: en az %30 -> az hissede de her zaman en az 1 hisse."""
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    r = faiz_serisi(idx)
    ep = piyasa_kar_verimi(idx)
    oran = np.nan_to_num(ep.values / r, nan=1.0)
    L = ["AZ HISSE TESTI (17 Kas 2026 aksam). Satis: kar al P>=90 + iz %20/%15 (aksi yazilmadikca). Bos nakit faizde. ✓✓ once secilir.", ""]
    for N in (2, 3, 4, 5, 8):
        for ad, w, iz, ka in (("eski satis kurali (P>=80, stop yok)", None, None, 80), ("yeni satis kurali", None, (0.20, 0.15), 90),
                              ("yeni satis + borsa payi (en az %30, en az 1 hisse)", np.maximum(np.clip(oran, 0.3, 1.0), 1.0 / N), (0.20, 0.15), 90)):
            E_, T, _ = sim(idx, C, S, PC, VR, TK, N=N, iz=iz, karal=ka, agirlik=w)
            v = E_["deger"]; dd = (v / v.cummax() - 1).min()
            yg = lambda y: 100 * (v[v.index.year == y].iloc[-1] / v[v.index.year == y - 1].iloc[-1] - 1) if y > idx[0].year else np.nan
            x23 = v.iloc[-1] / v[v.index >= "2023-01-01"].iloc[0]
            L.append(f"{N} hisse | {ad:52s} 2023'ten x{x23:4.2f} | dusus %{100 * dd:5.1f} | 23 {yg(2023):+4.0f} 24 {yg(2024):+4.0f} 25 {yg(2025):+4.0f} 26 {100 * (v.iloc[-1] / v[v.index.year == 2025].iloc[-1] - 1):+4.0f} | ort.dolu {E_['hisse'].mean():.1f} | islem {len(T)}, kazanan %{100 * (T.getiri > 0).mean():.0f}")
        L.append("")
    mev = np.cumprod(np.r_[1.0, 1 + r[1:] * np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0])
    i23 = np.flatnonzero(idx >= pd.Timestamp("2023-01-01"))[0]
    L.append(f"Mevduat 2023'ten x{mev[-1] / mev[i23]:.2f}")
    txt = "\n".join(L)
    (R / "az_hisse.txt").write_text(txt, encoding="utf-8")
    print(txt)


def _durum2(v3r, kotu, guncel, pct, o5, o20x, taban10, fz, ha, ust=0.8, ucuz=20.0):
    """karar_bt.durumlar ile ayni; yalniz 'temel ust esigi' ve 'ucuz esigi' degistirilebilir (orneklem disi test)."""
    ok = guncel & ~np.isnan(v3r) & (v3r >= max(0.6, ust)) & ~kotu & ~((o20x < -25) | ((taban10 >= 4) & (o20x < -15)))
    ok &= (pct < 80) & ~((o20x > 10) | (o5 > 15)) & (pct <= ucuz)
    d = np.full(len(pct), "X", dtype=object)
    d[ok & fz & ha] = "AL cift tik"
    d[ok & (fz ^ ha)] = "AL tek tik"
    return d


def oos():
    """18 Kas (Teoman: 'sistem hazir diyemeyiz'). ORNEKLEM DISI TEST: ayarlar yalniz 2021-2024'e bakarak secilir,
    sonra hic bakilmamis 2025-2026'da (sifirdan baslayarak) denenir. Ezber mi, gercek mi?"""
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    egit = (idx >= "2021-01-01") & (idx <= "2024-12-31")
    test = idx >= "2025-01-01"
    r = faiz_serisi(idx)

    def mev(m):
        ii = np.flatnonzero(m)
        return float(np.prod(1 + r[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))

    def kos(m, S_=S, karal=80, iz=None, N=10):
        E_, T, _ = sim(idx[m], C[m], S_[m], PC[m], VR[m], TK[m], N=N, faizli=True, iz=iz, karal=karal)
        v = E_["deger"]
        return v.iloc[-1] / BAS, (v / v.cummax() - 1).min(), len(T)

    xg = lambda m: xu[m].iloc[-1] / xu[m].iloc[0]
    L = ["ORNEKLEM DISI TEST (18 Kas 2026)",
         "Egitim: 2021-01 .. 2024-12 (ayar burada secilir). Test: 2025-01 .. bugun (hic bakilmadan, sifirdan 100.000 TL).",
         f"Egitim: mevduat x{mev(egit):.2f}, BIST100 x{xg(egit):.2f} | Test: mevduat x{mev(test):.2f}, BIST100 x{xg(test):.2f}",
         "Not: temel puanin formulu (v3) tum veriye bakilarak kuruldu; bu test onu sinamaz, yalniz esikleri ve cikis ayarlarini sinar.\n"]

    # 1) CIKIS AYARLARI
    izler = [None, (0.15, 0.15), (0.20, 0.15), (0.20, 0.20), (0.10, 0.20), (0.0, 0.25)]
    sat = []
    for ka in (80, 85, 90, 95, 101):
        for iz in izler:
            e = kos(egit, karal=ka, iz=iz); t_ = kos(test, karal=ka, iz=iz)
            sat.append((f"kar al {'P>=' + str(ka) if ka < 101 else 'yok'} | iz {iz}", ka, iz, e, t_))
            print("cikis", sat[-1][0], e[0], t_[0])
    sec = max(sat, key=lambda x: x[3][0])
    tsira = sorted(sat, key=lambda x: -x[4][0])
    L.append("1) CIKIS AYARLARI (10 hisse, giris kurallari sitedeki gibi). Egitimde en iyiye gore siralı:")
    for ad, ka, iz, e, t_ in sorted(sat, key=lambda x: -x[3][0]):
        L.append(f"  {ad:34s} egitim x{e[0]:5.2f} (dusus %{100 * e[1]:5.1f}) | TEST x{t_[0]:5.2f} (dusus %{100 * t_[1]:5.1f}, islem {t_[2]}) | test sirasi {tsira.index((ad, ka, iz, e, t_)) + 1}/{len(sat)}")
    tv = np.array([x[4][0] for x in sat])
    L.append(f"  -> Egitimde SECILEN: {sec[0]} | testte x{sec[4][0]:.2f}, sira {tsira.index(sec) + 1}/{len(sat)}; test ortancasi x{np.median(tv):.2f}; "
             f"mevduat x{mev(test):.2f} | mevduati gecen ayar {int((tv > mev(test)).sum())}/{len(sat)}\n")

    # 2) GIRIS ESIKLERI (cikis = egitimde secilen)
    def S_yap(ust, ucuz):
        out = {}
        for t, (ix, v3r, kotu, gun, pct, o5, o20x, tb, fz, ha, vol) in ham.items():
            d = _durum2(v3r, kotu, gun, pct, o5, o20x, tb, fz, ha, ust=ust, ucuz=ucuz)
            d = np.where(vol > 5e6, d, "X")
            out[t] = pd.Series(d, index=ix).reindex(idx)
        return pd.DataFrame(out)[S.columns]
    gr = []
    for ust in (0.7, 0.8, 0.9):
        for ucuz in (10.0, 20.0, 30.0):
            S2 = S_yap(ust, ucuz)
            e = kos(egit, S2, sec[1], sec[2]); t_ = kos(test, S2, sec[1], sec[2])
            gr.append((f"temel ust %{100 - 100 * ust:.0f} | Percentile <= {ucuz:.0f}", e, t_))
            print("giris", gr[-1][0], e[0], t_[0])
    gsec = max(gr, key=lambda x: x[1][0]); gts = sorted(gr, key=lambda x: -x[2][0])
    L.append(f"2) GIRIS ESIKLERI (cikis: {sec[0]}):")
    for ad, e, t_ in sorted(gr, key=lambda x: -x[1][0]):
        L.append(f"  {ad:32s} egitim x{e[0]:5.2f} (dusus %{100 * e[1]:5.1f}) | TEST x{t_[0]:5.2f} (dusus %{100 * t_[1]:5.1f}, islem {t_[2]}) | test sirasi {gts.index((ad, e, t_)) + 1}/{len(gr)}")
    gv = np.array([x[2][0] for x in gr])
    L.append(f"  -> Egitimde SECILEN: {gsec[0]} | testte x{gsec[2][0]:.2f}, sira {gts.index(gsec) + 1}/{len(gr)}; mevduati gecen {int((gv > mev(test)).sum())}/{len(gr)}\n")

    # 3) AZ HISSE (Teoman 2-5 hisse tutuyor) - secilen ayarlar, test donemi
    L.append("3) HISSE SAYISI, test donemi (secilen cikis, sitedeki giris):")
    for N in (3, 5, 8, 10):
        t_ = kos(test, karal=sec[1], iz=sec[2], N=N)
        L.append(f"  {N:2d} hisse: TEST x{t_[0]:.2f} (dusus %{100 * t_[1]:.1f}) | mevduat x{mev(test):.2f}")
    txt = "\n".join(L)
    (R / "oos_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def oos2():
    """18 Kas aksam (Teoman: 'mevduati gecemedikce anlami yok'). (A) Ucuzluk esigi canli cikis kuraliyla;
    (B) borsa payi kurali (piyasa kar verimi / faiz) orneklem disi donemde."""
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    egit = (idx >= "2021-01-01") & (idx <= "2024-12-31")
    test = idx >= "2025-01-01"
    r = faiz_serisi(idx)

    def mev(m):
        ii = np.flatnonzero(m)
        return float(np.prod(1 + r[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))

    def kos(m, S_=S, karal=90, iz=(0.20, 0.15), N=10, w=None):
        E_, T, _ = sim(idx[m], C[m], S_[m], PC[m], VR[m], TK[m], N=N, faizli=True, iz=iz, karal=karal,
                       agirlik=None if w is None else w[m])
        v = E_["deger"]
        yil = {y: 100 * (v[v.index.year == y].iloc[-1] / (v[v.index.year == y - 1].iloc[-1] if (v.index.year == y - 1).any() else BAS) - 1)
               for y in sorted(set(v.index.year))}
        return v.iloc[-1] / BAS, (v / v.cummax() - 1).min(), len(T), yil

    def S_yap(ust, ucuz):
        out = {}
        for t, (ix, v3r, kotu, gun, pct, o5, o20x, tb, fz, ha, vol) in ham.items():
            d = _durum2(v3r, kotu, gun, pct, o5, o20x, tb, fz, ha, ust=ust, ucuz=ucuz)
            out[t] = pd.Series(np.where(vol > 5e6, d, "X"), index=ix).reindex(idx)
        return pd.DataFrame(out)[S.columns]

    xg = lambda m: xu[m].iloc[-1] / xu[m].iloc[0]
    L = ["ORNEKLEM DISI TEST 2 (18 Kas 2026 aksam)",
         f"Egitim 2021-24: mevduat x{mev(egit):.2f}, BIST100 x{xg(egit):.2f} | Test 2025-bugun: mevduat x{mev(test):.2f}, BIST100 x{xg(test):.2f}",
         "Mevduat = politika faizi, gunluk bilesik, stopajsiz (gercek mevduat daha dusuk).\n",
         "A) UCUZLUK ESIGI, canli cikis kuraliyla (kar al 90 / 95 + takip eden stop %20/%15), temel ust %20:"]
    for ka in (90, 95):
        for N in (10, 5):
            for ucuz in (20.0, 25.0, 30.0, 40.0):
                S2 = S_yap(0.8, ucuz)
                e = kos(egit, S2, ka, N=N); t_ = kos(test, S2, ka, N=N)
                L.append(f"  kar al {ka} | {N:2d} hisse | Percentile <= {ucuz:.0f}: egitim x{e[0]:5.2f} (dusus %{100 * e[1]:5.1f}) | TEST x{t_[0]:4.2f} (dusus %{100 * t_[1]:5.1f}, islem {t_[2]}) | test yillar " + " ".join(f"{y} {g:+.0f}" for y, g in t_[3].items()))
                print(L[-1])
    ep = piyasa_kar_verimi(idx)
    oran = np.nan_to_num(ep.values / r, nan=1.0)
    yo = pd.Series(oran, index=idx)
    L.append("\nB) BORSA PAYI: oran = piyasa kar verimi / politika faizi. Ayar 2021-24'te degil, 17 Kas'ta secildi (yani bu da tam orneklem disi degil).")
    L.append("   oran ortalamalari: " + " ".join(f"{y} {yo[yo.index.year == y].mean():.2f}" for y in range(2021, 2027)))
    S30 = S_yap(0.8, 30.0)
    for ad, w in [("kural yok", None), ("borsa payi = oran (en az %30)", np.clip(oran, 0.3, 1.0)),
                  ("borsa payi = oran (en az %50)", np.clip(oran, 0.5, 1.0)), ("borsa payi = 2 x oran (en az %30)", np.clip(2 * oran, 0.3, 1.0))]:
        for ad2, S_ in (("P<=20", S), ("P<=30", S30)):
            for N in (10, 5):
                e = kos(egit, S_, N=N, w=w); t_ = kos(test, S_, N=N, w=w)
                L.append(f"  {ad:36s} {ad2} {N:2d} hisse: egitim x{e[0]:5.2f} (dusus %{100 * e[1]:5.1f}) | TEST x{t_[0]:4.2f} (dusus %{100 * t_[1]:5.1f}) | test yillar " + " ".join(f"{y} {g:+.0f}" for y, g in t_[3].items())
                         + ("" if w is None else f" | test ort. borsa payi %{100 * w[test].mean():.0f}"))
                print(L[-1])
    txt = "\n".join(L)
    (R / "oos2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def secim_test():
    """20 Kas (Teoman): 'Firsatlar listesinden en yuksek hacimli / en buyuk sirketleri 3-4-5 tane alsin, guvenli liman
    olarak. Yillari ayri ayri test et.' Siralama yontemleri karsilastirmasi; cikis canli kural (kar al 90 + iz 20/15)."""
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    r = faiz_serisi(idx)
    # piyasa degeri ~ duzeltmeli kapanis x son odenmis sermaye
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    O = B.olaylar(G, D.m3())
    ser = O.dropna(subset=["sermaye_son"]).groupby("t")["sermaye_son"].last()
    MC = C.copy() * np.nan
    for t in C.columns:
        if t in ser.index:
            MC[t] = C[t] * float(ser[t])
    VOL = pd.DataFrame({t: pd.Series(ham[t][10], index=ham[t][0]).reindex(idx) for t in C.columns if t in ham})[C.columns]
    yontem = {"site sirasi (✓✓ once, sonra temel)": None,
              "en buyuk sirket (piyasa degeri)": MC.values,
              "en yuksek hacim (20g TL)": VOL.values,
              "en yuksek temel puan": VR.values}
    yillar = [y for y in range(2021, 2027)]
    def mev(m):
        ii = np.flatnonzero(m)
        return float(np.prod(1 + r[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
    def kos(m, sira, N, al_set=None):
        si = None if sira is None else sira[m]
        E_, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, faizli=True, iz=(0.20, 0.15), karal=90, sira=si, al_set=al_set)
        v = E_["deger"]
        return v.iloc[-1] / BAS, (v / v.cummax() - 1).min()
    rng = np.random.default_rng(11)
    L = ["HISSE SECIM YONTEMI TESTI (20 Kas 2026). AL (✓ ya da ✓✓) listesinden hangi hisseler alinsin?",
         "Her yil 100.000 TL ile AYRI baslar (yil sonunda acik hisseler o gunku fiyatla). Cikis: kar al 90 + takip eden stop %20/%15 + bilanco bozulursa.",
         "Bos para faizde. Piyasa degeri = fiyat x son sermaye (yaklasik). Rastgele = 30 kosunun ortancasi.\n"]
    bas = "  " + f"{'':40s}" + "".join(f"{y:>8d}" for y in yillar) + "   2021-26 tek parca"
    for N in (3, 5, 10):
        L.append(f"== {N} hisse ==")
        L.append(bas)
        tum = idx >= "2021-01-01"
        L.append("  " + f"{'BIST100':40s}" + "".join(f"{100 * (xu[idx.year == y].iloc[-1] / xu[idx.year == y].iloc[0] - 1):+8.0f}" for y in yillar) + f"   x{xu[tum].iloc[-1] / xu[tum].iloc[0]:.2f}")
        L.append("  " + f"{'mevduat (stopajsiz)':40s}" + "".join(f"{100 * (mev(idx.year == y) - 1):+8.0f}" for y in yillar) + f"   x{mev(tum):.2f}")
        for ad, sira in list(yontem.items()) + [("RASTGELE (ortanca)", "rnd")]:
            satir = []
            for m in [idx.year == y for y in yillar] + [tum]:
                if isinstance(sira, str):
                    v = np.median([kos(m, rng.random(C.shape), N)[0] for _ in range(30)])
                else:
                    v = kos(m, sira, N)[0]
                satir.append(v)
            dd = "" if isinstance(sira, str) else f" (dusus %{100 * kos(tum, sira, N)[1]:.0f})"
            L.append("  " + f"{ad:40s}" + "".join(f"{100 * (v - 1):+8.0f}" for v in satir[:-1]) + f"   x{satir[-1]:.2f}{dd}")
            print(L[-1])
        # Firsatlarin tumu (teknik donmemis dahil), en buyuk sirket
        satir = [kos(m, MC.values, N, al_set={"AL cift tik", "AL tek tik", "BEKLE TEKNIK"})[0] for m in [idx.year == y for y in yillar] + [tum]]
        L.append("  " + f"{'Firsatlar TUMU (faz sartsiz), en buyuk':40s}" + "".join(f"{100 * (v - 1):+8.0f}" for v in satir[:-1]) + f"   x{satir[-1]:.2f}")
        L.append("")
    txt = "\n".join(L)
    (R / "secim_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def deger_test():
    """22 Kas (Teoman: 'net parasal pozisyon net kari bozuyor, asil F/K'). Temel puandaki deger bileseninde net kar/PD
    yerine faaliyet kari / firma degeri (FD = PD + net borc). Parasal kazanc, kur farki ve faiz faaliyet karinin altinda."""
    from . import firsat_bt as FB
    L = ["DEGER OLCUSU TESTI (22 Kas 2026): net kar mi, faaliyet kari mi?",
         "kar      = (net kar / PD) + PD/DD   [CANLI]",
         "faal     = (esas faaliyet kari / FD) + PD/DD       FD = piyasa degeri + net borc",
         "kar+faal = ucu birlikte",
         "favok    = (FAVOK / FD) + PD/DD",
         "faal_tek = yalniz faaliyet kari / FD",
         "Cikis canli kural (kar al 90 + takip eden stop %20/%15 + bilanco bozulursa). Egitim 2021-24, test 2025-bugun (sifirdan).\n"]
    for ad in ("kar", "faal", "kar+faal", "favok", "faal_tek"):
        FB.DEGER = ad
        idx, C, S, PC, VR, TK, xu, m3 = panel()
        r = faiz_serisi(idx)
        egit = (idx >= "2021-01-01") & (idx <= "2024-12-31"); test = idx >= "2025-01-01"; tum = idx >= "2021-01-01"
        def mev(m):
            ii = np.flatnonzero(m)
            return float(np.prod(1 + r[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
        if ad == "kar":
            L.append(f"mevduat: egitim x{mev(egit):.2f}, test x{mev(test):.2f}, tum x{mev(tum):.2f} | BIST100 test x{xu[test].iloc[-1] / xu[test].iloc[0]:.2f}\n")
        al_gun = ((S.values == "AL cift tik") | (S.values == "AL tek tik")).sum(axis=1)
        for N in (10, 5):
            o = []
            for m in (egit, test, tum):
                E_, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90)
                v = E_["deger"]
                o.append((v.iloc[-1] / BAS, (v / v.cummax() - 1).min(), len(T), T.getiri.median() if len(T) else np.nan))
            yil = []
            for y in range(2022, 2027):
                m = idx.year == y
                E_, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90)
                yil.append(100 * (E_["deger"].iloc[-1] / BAS - 1))
            L.append(f"{ad:9s} {N:2d} hisse | egitim x{o[0][0]:5.2f} (dusus %{100 * o[0][1]:4.0f}) | TEST x{o[1][0]:4.2f} (dusus %{100 * o[1][1]:4.0f}, islem {o[1][2]}, medyan %{o[1][3]:+.1f}) | "
                     f"tum x{o[2][0]:5.2f} | yillar " + " ".join(f"{y} {g:+.0f}" for y, g in zip(range(2022, 2027), yil)) + f" | gunluk ort. AL {al_gun[tum].mean():.0f}")
            print(L[-1])
    txt = "\n".join(L)
    (R / "deger_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def nakit_test():
    """22 Kas: serbest nakit verimi (SNA/FD), kar nakit kalitesi ((faaliyet nakdi - net kar) / varlik), ROIC (FAVOK / (ozkaynak + net borc))."""
    from . import firsat_bt as FB
    L = ["NAKIT / ROIC TESTI (22 Kas 2026). Taban = canli (deger: FAVOK/FD + PD/DD; kalite: F-skoru + ROE).",
         "Cikis canli kural. Egitim 2021-24, test 2025-bugun (sifirdan). 10 ve 5 hisse.\n"]
    for ad, dg, kl in (("TABAN (canli)", "favok", "canli"), ("+ serbest nakit verimi (deger)", "favok+sna", "canli"),
                       ("ROE yerine ROIC (kalite)", "favok", "roic"), ("+ nakit kalitesi (kalite)", "favok", "nakit"),
                       ("ROIC + nakit kalitesi", "favok", "roic+nakit"), ("hepsi", "favok+sna", "roic+nakit")):
        FB.DEGER, FB.KALITE = dg, kl
        idx, C, S, PC, VR, TK, xu, m3 = panel()
        r = faiz_serisi(idx)
        egit = (idx >= "2021-01-01") & (idx <= "2024-12-31"); test = idx >= "2025-01-01"; tum = idx >= "2021-01-01"
        if ad.startswith("TABAN"):
            def mev(m):
                ii = np.flatnonzero(m)
                return float(np.prod(1 + r[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
            L.append(f"mevduat: egitim x{mev(egit):.2f}, test x{mev(test):.2f} | BIST100 test x{xu[test].iloc[-1] / xu[test].iloc[0]:.2f}\n")
        for N in (10, 5):
            o = []
            for m in (egit, test, tum):
                E_, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90)
                v = E_["deger"]
                o.append((v.iloc[-1] / BAS, (v / v.cummax() - 1).min(), len(T), T.getiri.median() if len(T) else np.nan))
            yil = []
            for y in range(2022, 2027):
                m = idx.year == y
                E_, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90)
                yil.append(100 * (E_["deger"].iloc[-1] / BAS - 1))
            L.append(f"{ad:32s} {N:2d} hisse | egitim x{o[0][0]:5.2f} (dusus %{100 * o[0][1]:4.0f}) | TEST x{o[1][0]:4.2f} (dusus %{100 * o[1][1]:4.0f}, islem {o[1][2]}, medyan %{o[1][3]:+.1f}) | "
                     f"tum x{o[2][0]:5.2f} | yillar " + " ".join(f"{y} {g:+.0f}" for y, g in zip(range(2022, 2027), yil)))
            print(L[-1])
    FB.DEGER, FB.KALITE = "favok", "canli"
    txt = "\n".join(L)
    (R / "nakit_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def denetim():
    """22 Kas (Teoman: 'testlerde hata yapmis olabilirsin, emin ol'). Bagimsiz denetim:
    1) her olcunun kapsami ve ornek degerler (elle kontrol icin),
    2) TEK OLCU olay testi: her bilanco aciklamasindan sonra 63/126 islem gunu, piyasa ortancasina gore fazla getiri;
       olcunun donem ici dilimine (5'li) gore. Binlerce olay -> portfoy simulasyonundan cok daha az gurultulu.
    3) portfoy: AL listesinden RASTGELE secimle 25 kosu (tek bir secim sirasinin sansini ortadan kaldirir)."""
    from . import firsat_bt as FB
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    O = B.olaylar(G, D.m3())
    px = D.prices(sorted(O["t"].unique()))
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    L = ["DENETIM (22 Kas 2026)\n", "1) KAPSAM (dolu oran, sanayi olaylari):"]
    olc = ["kaz_get", "fav_get", "fv_get", "sna_get", "roic", "roe", "nakit_kal", "pddd", "F"]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    for f in olc:
        L.append(f"  {f:10s} " + " ".join(f"{y}:%{100 * A.loc[A.yil == y, f].notna().mean():.0f}" for y in sorted(A.yil.unique())))
    L.append("\n   ornek (son donem):")
    for t in ("TTKOM", "BIMAS", "ARCLK", "THYAO", "TUPRS", "ASELS"):
        x = A[A.t == t].sort_values("giris").tail(1)
        if len(x):
            x = x.iloc[0]
            L.append(f"  {t} {x['donem']} giris {str(x['giris'])[:10]} | F/K={1 / x['kaz_get'] if x['kaz_get'] else np.nan:.1f} FD/FAVOK={1 / x['fav_get'] if x['fav_get'] else np.nan:.1f} "
                     f"PD/DD={x['pddd']:.2f} ROIC={x['roic']:.2f} ROE={x['roe']:.2f} SNA/FD={x['sna_get']:.3f} nakit_kal={x['nakit_kal']:.3f} netborc={(x.get('netborc') or np.nan) / 1e9:.1f}mr")
    # 2) olay testi
    hepsi = {t: df["close"] for t, df in px.items()}
    Cx = pd.DataFrame(hepsi).sort_index()
    def ileri(h):
        r = Cx.shift(-h) / Cx - 1
        return r.sub(r.median(axis=1), axis=0)
    F63, F126 = ileri(63), ileri(126)
    def fg(F, t, g):
        try:
            return F.at[pd.Timestamp(g), t]
        except KeyError:
            return np.nan
    A["f63"] = [fg(F63, t, g) for t, g in zip(A.t, A.giris)]
    A["f126"] = [fg(F126, t, g) for t, g in zip(A.t, A.giris)]
    L.append("\n2) TEK OLCU OLAY TESTI: donem ici 5 dilim (5 = en ucuz/en iyi). Deger: 126 gun fazla getiri ortalamasi % (kirpik %5) | ortanca. Egitim <2025, test >=2025 (test 126g icin 2025 ortasina kadar olaylar).")
    yon = {"pddd": -1}
    for f in olc:
        for ad, m in (("egitim", A.yil < 2025), ("TEST", A.yil >= 2025)):
            a = A[m & A[f].notna() & A.f126.notna()].copy()
            if len(a) < 100:
                continue
            a["dl"] = (yon.get(f, 1) * a[f]).groupby(a["donem"]).rank(pct=True).mul(5).clip(upper=4.999).astype(int) + 1
            def km(v):
                v = v.clip(v.quantile(0.05), v.quantile(0.95)); return 100 * v.mean()
            st = a.groupby("dl")["f126"].agg([km, "median", "count"])
            fark = st.loc[5, "km"] - st.loc[1, "km"]
            # t istatistigi (5. dilim - 1. dilim, kirpik)
            v5, v1 = a.loc[a.dl == 5, "f126"], a.loc[a.dl == 1, "f126"]
            v5 = v5.clip(v5.quantile(.05), v5.quantile(.95)); v1 = v1.clip(v1.quantile(.05), v1.quantile(.95))
            tst = (v5.mean() - v1.mean()) / np.sqrt(v5.var() / len(v5) + v1.var() / len(v1))
            L.append(f"  {f:10s} {ad:6s} n={len(a):5d} | " + " ".join(f"D{i} {st.loc[i, 'km']:+5.1f}" for i in range(1, 6))
                     + f" | D5-D1 {fark:+5.1f} (t={tst:+.1f}) | ortanca D1 {100 * st.loc[1, 'median']:+.1f} D5 {100 * st.loc[5, 'median']:+.1f}")
        print(L[-1])
    # 3) rastgele secimli portfoy
    L.append("\n3) PORTFOY, AL listesinden RASTGELE secim, 25 kosu ortancasi (cikis canli). Test 2025-bugun, 10 ve 5 hisse:")
    rng = np.random.default_rng(5)
    for ad, dg, kl in (("kar (eski canli)", "kar", "canli"), ("favok (YENI canli)", "favok", "canli"), ("faal", "faal", "canli"),
                       ("favok+sna", "favok+sna", "canli"), ("roic", "favok", "roic"), ("nakit", "favok", "nakit")):
        FB.DEGER, FB.KALITE = dg, kl
        idx, C, S, PC, VR, TK, xu, m3 = panel()
        for per, m in (("egitim", (idx >= "2021-01-01") & (idx <= "2024-12-31")), ("TEST", idx >= "2025-01-01")):
            for N in (10, 5):
                v = []
                for _ in range(25):
                    E_, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))
                    v.append(E_["deger"].iloc[-1] / BAS)
                v = np.array(v)
                L.append(f"  {ad:20s} {per:6s} {N:2d} hisse: ortanca x{np.median(v):.2f} (alt %25 x{np.quantile(v, .25):.2f}, ust %25 x{np.quantile(v, .75):.2f})")
                print(L[-1])
    FB.DEGER, FB.KALITE = "favok", "canli"
    txt = "\n".join(L)
    (R / "denetim_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def _pk_tablo():
    """Her (hisse, ceyrek) icin tahmini net parasal pozisyon kazanci / toplam varlik.
    Kazanc ~ ortalama net parasal yukumluluk x ceyrek TUFE. Net parasal yukumluluk = parasal yukumlulukler - parasal varliklar.
    pk  = tum parasal kalemler (arkadasin yontemi: net kardan tamamen cikar)
    pk2 = finansal borclar haric (dengeli: finansal borcun eriyen kismi zaten sisen faiz giderini karsiliyor)."""
    P = json.loads(gzip.decompress((R / "gecmis_pk.json.gz").read_bytes()))
    tf = D.tufe()
    def pi(y, m):
        a = tf.get(pd.Timestamp(y, m, 1)); y0, m0 = (y, m - 3) if m > 3 else (y - 1, m + 9)
        b = tf.get(pd.Timestamp(y0, m0, 1))
        return a / b - 1 if a and b else None
    out = {}
    for t, g in P.items():
        if g["grup"] != "XI_29":
            continue
        rat = {}
        for k, v in g["tab"].items():
            y, m = map(int, k.split("/"))
            z = lambda c: v.get(c) or 0.0
            va = v.get("1BL")
            if not va or va <= 0 or v.get("2A") is None:
                continue
            pv = sum(z(c) for c in ("1AA", "1AB", "1AC", "1AD", "1AE", "1B", "1BA", "1BB", "1BC"))
            py = z("2A") + z("2B") - z("2AAGAC") - z("2BBBA") - z("2BG") - z("2AAGCA") - z("2BDA")
            fb = z("2AA") + z("2BA")
            rat[(y, m)] = ((py - pv) / va, (py - fb - pv) / va, va)
        for (y, m), (r1, r2, va) in rat.items():
            onc = (y, m - 3) if m > 3 else (y - 1, 12)
            p = pi(y, m)
            if p is None:
                continue
            a1, a2 = (r1, r2) if onc not in rat else ((r1 + rat[onc][0]) / 2, (r2 + rat[onc][1]) / 2)
            out[(t, y, m)] = (a1 * p, a2 * p, va)
    return out


DENEMELER = (("klasik F/K (eski canli)", "kar", 1.0), ("parasal kazanc cikmis F/K", "kar_pk", 1.0), ("dengeli parasal F/K", "kar_pk2", 1.0),
             ("asil F/K FAVOK/FD (CANLI)", "favok", 1.0), ("deger YOK (yalniz hareket+kalite)", "yok", 0.0),
             ("deger = yalniz PD/DD", "pddd", 1.0), ("asil F/K, deger agirligi 2 kat", "favok", 2.0))


def parasal_test():
    """22 Kas (Teoman): 'parasal kazanci cikarip test edelim; F/K'ya ne kadar agirlik veriyoruz, sonucu ne kadar etkiliyor?'"""
    from . import firsat_bt as FB
    global OLAY_EK
    PK = _pk_tablo()
    L = ["PARASAL KAZANC VE DEGER AGIRLIGI TESTI (22 Kas 2026)\n",
         "1) TAHMIN KONTROLU: tahmini parasal kazanc (yil ici kumulatif, milyar TL, Is Yatirim'in o donem birimiyle) vs aciklanan:"]
    gercek = {("TTKOM", 2025, 3): 7.75, ("TTKOM", 2025, 6): 12.40, ("TTKOM", 2025, 9): 16.91, ("TTKOM", 2025, 12): 19.65,
              ("TTKOM", 2026, 3): 13.99, ("TTKOM", 2026, 9): 46.8, ("BIMAS", 2024, 12): 28.3, ("BIMAS", 2025, 12): 18.2}
    for (t, y, m), gv in gercek.items():
        tah = sum(PK[(t, y, mm)][0] * PK[(t, y, mm)][2] for mm in range(3, m + 1, 3) if (t, y, mm) in PK)
        tah2 = sum(PK[(t, y, mm)][1] * PK[(t, y, mm)][2] for mm in range(3, m + 1, 3) if (t, y, mm) in PK)
        L.append(f"  {t} {y}/{m}: aciklanan {gv:6.1f} | tahmin (tum) {tah / 1e9:6.1f} | tahmin (fin. borc haric) {tah2 / 1e9:6.1f}")
    print("\n".join(L))

    def ek(O, G):
        O = O.copy()
        p1, p2 = [], []
        for t, d in zip(O["t"], O["donem"]):
            y, m = map(int, str(d).split("/"))
            if (y, m) < (2023, 12):
                p1.append(0.0); p2.append(0.0); continue
            s1 = s2 = 0.0; ok = True
            for i in range(4):
                yy, mm = (y, m - 3 * i) if m - 3 * i > 0 else (y - 1, m - 3 * i + 12)
                x = PK.get((t, yy, mm))
                va_eski = (G.get(t, {}).get("tab", {}).get(f"{yy}/{mm}", {}) or {}).get("1BL")
                if x is None or not va_eski:
                    ok = False; break
                s1 += x[0] * va_eski; s2 += x[1] * va_eski
            p1.append(s1 if ok else np.nan); p2.append(s2 if ok else np.nan)
        O["pk_ttm"], O["pk2_ttm"] = p1, p2
        return O
    OLAY_EK = ek
    # 2) tek olcu olay testi (kar / kar_pk / kar_pk2 / favok) - yalniz 2024+ olaylari (parasal kazanc o zaman var)
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    O = ek(B.olaylar(G, D.m3()), G)
    L.append(f"\n   olaylarda parasal kazanc tahmini dolu: %{100 * O.loc[O.donem >= '2023/12', 'pk_ttm'].notna().mean():.0f} (2023/12 sonrasi)")
    sa = O[(O.donem >= "2024/03") & O.pk_ttm.notna() & O.nk_ttm.notna()]
    oran = (0.75 * sa.pk_ttm / sa.nk_ttm.abs()).clip(-5, 5)
    L.append(f"   parasal kazanc (vergi sonrasi) / |net kar| ortancasi: %{100 * oran.median():.0f}; net kari parasal kazanctan buyuk olmayan (yani kazanc cikinca zarara donen) olay orani %{100 * ((sa.nk_ttm - 0.75 * sa.pk_ttm) < 0).mean():.0f} (ham net kar < 0 orani %{100 * (sa.nk_ttm < 0).mean():.0f})")
    px = D.prices(sorted(O["t"].unique()))
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    r = Cx.shift(-126) / Cx - 1
    F126 = r.sub(r.median(axis=1), axis=0)
    A["f126"] = [F126.at[pd.Timestamp(g), t] if pd.Timestamp(g) in F126.index and t in F126.columns else np.nan for t, g in zip(A.t, A.giris)]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    L.append("\n2) TEK OLCU OLAY TESTI, 2024 ve sonrasi bilancolar (126 gun, piyasa ortancasina gore fazla getiri %, kirpik):")
    A["birlesik"] = pd.concat([A[c].groupby(A["donem"]).rank(pct=True) for c in ("fav_get", "kaz_pk")], axis=1).mean(axis=1)
    for f in ("kaz_get", "kaz_pk", "kaz_pk2", "fav_get", "birlesik"):
        a = A[(A.yil >= 2024) & A[f].notna() & A.f126.notna()].copy()
        a["dl"] = a[f].groupby(a["donem"]).rank(pct=True).mul(5).clip(upper=4.999).astype(int) + 1
        def km(v):
            v = v.clip(v.quantile(0.05), v.quantile(0.95)); return 100 * v.mean()
        st = a.groupby("dl")["f126"].agg(km)
        v5, v1 = a.loc[a.dl == 5, "f126"], a.loc[a.dl == 1, "f126"]
        v5 = v5.clip(v5.quantile(.05), v5.quantile(.95)); v1 = v1.clip(v1.quantile(.05), v1.quantile(.95))
        tst = (v5.mean() - v1.mean()) / np.sqrt(v5.var() / len(v5) + v1.var() / len(v1))
        ad = {"kaz_get": "net kar/PD (klasik F/K)", "kaz_pk": "parasal kazanc cikmis", "kaz_pk2": "dengeli (fin. borc haric)", "fav_get": "FAVOK/FD (asil F/K)", "birlesik": "FAVOK/FD + parasalsiz F/K"}[f]
        L.append(f"  {ad:28s} n={len(a):5d} | " + " ".join(f"D{i} {st.loc[i]:+5.1f}" for i in range(1, 6)) + f" | D5-D1 {st.loc[5] - st.loc[1]:+5.1f} (t={tst:+.1f})")
    print("\n".join(L[-5:]))
    # 3) portfoy: rastgele secim, 25 kosu; yil yil
    L.append("\n3) PORTFOY (AL listesinden rastgele secim, ortanca; cikis canli). Egitim 2021-24 / TEST 2025-bugun / yillar (her yil sifirdan, 5 hisse):")
    rng = np.random.default_rng(7)
    for ad, dg, w in DENEMELER:
        FB.DEGER, FB.DEGER_AGIRLIK = dg, w
        idx, C, S, PC, VR, TK, xu, m3 = panel()
        sat = []
        for per, m in (("egitim", (idx >= "2021-01-01") & (idx <= "2024-12-31")), ("TEST", idx >= "2025-01-01")):
            for N in (10, 5):
                v = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(25)]
                sat.append(f"{per} {N}h x{np.median(v):.2f}")
        yil = []
        for y in (2022, 2023, 2024, 2025, 2026):
            m = idx.year == y
            v = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(15)]
            yil.append(f"{y} {100 * (np.median(v) - 1):+.0f}")
        L.append(f"  {ad:36s} " + " | ".join(sat) + " || " + " ".join(yil))
        print(L[-1])
    FB.DEGER, FB.DEGER_AGIRLIK = "favok", 1.0
    OLAY_EK = None
    txt = "\n".join(L)
    (R / "parasal_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def geri_alim_test():
    """22 Kas (Teoman: 'pay geri alimi yapan sirket degerlenecegini dusunuyordur; onemli bir yer etmeli').
    KAP 'Paylarin Geri Alinmasina Iliskin Bildirim' (gerceklesen alimlar) 2021-bugun."""
    from . import kap
    from . import firsat_bt as FB
    g = kap.geri_alim_topla(bas="2021-01-01", gun=3, butce_dk=110)
    g = g[g["konu"].str.contains("Geri Alınmasına", na=False)].copy()
    g["t"] = pd.to_datetime(g["tarih"].str[:10], format="%d.%m.%Y", errors="coerce")
    g["hisse"] = g["hisse"].fillna("").str.split(",").str[0].str.strip()
    g = g.dropna(subset=["t"])
    g = g[g.hisse != ""]
    L = ["PAY GERI ALIMI TESTI (22 Kas 2026)", f"KAP gerceklesen geri alim bildirimi: {len(g)} adet, {g.hisse.nunique()} sirket, {g.t.min():%Y-%m} .. {g.t.max():%Y-%m}",
         "yillara gore bildirim / sirket: " + " ".join(f"{y}:{len(x)}/{x.hisse.nunique()}" for y, x in g.groupby(g.t.dt.year)), ""]
    px = D.prices(sorted(g.hisse.unique().tolist() + ["THYAO"]))
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    hep = D.prices(sorted(G.keys()))
    Cx = pd.DataFrame({t: df["close"] for t, df in hep.items()}).sort_index()
    gun = Cx.index
    def fazla(h):
        r = Cx.shift(-h) / Cx - 1
        return r.sub(r.median(axis=1), axis=0)
    F = {h: fazla(h) for h in (5, 21, 63, 126)}
    # yeni geri alim dalgasi: sirketin 90 gun once bildirimi yoksa
    g = g.sort_values("t")
    ilk = []
    son = {}
    for _, r in g.iterrows():
        if r.hisse not in son or (r.t - son[r.hisse]).days > 90:
            ilk.append(r)
        son[r.hisse] = r.t
    E = pd.DataFrame(ilk)
    def giris(t):
        j = gun.searchsorted(t, side="right")  # bildirim aksam: ertesi gun kapanis
        return gun[j] if j < len(gun) else None
    E["giris"] = E.t.map(giris)
    E = E.dropna(subset=["giris"])
    for h in (5, 21, 63, 126):
        E[f"f{h}"] = [F[h].at[gi, t] if t in F[h].columns else np.nan for t, gi in zip(E.hisse, E.giris)]
    def ozet(x, ad):
        o = []
        for h in (5, 21, 63, 126):
            v = x[f"f{h}"].dropna()
            if len(v) < 10:
                o.append(f"{h}g n<10"); continue
            k = v.clip(v.quantile(.05), v.quantile(.95))
            o.append(f"{h}g ort %{100 * k.mean():+.1f} ortanca %{100 * v.median():+.1f} kazanan %{100 * (v > 0).mean():.0f} (n={len(v)}, t={k.mean() / (k.std() / np.sqrt(len(k))):+.1f})")
        L.append(f"  {ad:28s} " + " | ".join(o))
    L.append("1) YENI GERI ALIM DALGASI (90 gun sessizlikten sonra ilk bildirim), ertesi gun kapanistan, piyasa ortancasina gore fazla getiri:")
    ozet(E, "tum")
    for y, x in E.groupby(E.giris.dt.year):
        ozet(x, str(y))
    sub = E[(E.giris >= "2023-02-06") & (E.giris <= "2023-03-31")]
    ozet(sub, "Subat-Mart 2023 (deprem)")
    ozet(E[~E.index.isin(sub.index)], "deprem donemi haric")
    # 2) devam eden geri alim (son 30 gunde bildirimi olan) - gunluk portfoy, 21 gun ileri
    L.append("\n2) SURDUREN ALICI: bildirim sayisi (bir dalgadaki toplam) yuksek olanlar vs tek-iki kez alanlar (126g):")
    cnt = []
    for _, r in E.iterrows():
        cnt.append(((g.hisse == r.hisse) & (g.t >= r.t) & (g.t <= r.t + pd.Timedelta(days=60))).sum())
    E["n60"] = cnt
    ozet(E[E.n60 >= 10], "60 gunde 10+ bildirim")
    ozet(E[(E.n60 >= 3) & (E.n60 < 10)], "60 gunde 3-9")
    ozet(E[E.n60 < 3], "60 gunde 1-2")
    # 3) sistemle birlikte: AL listesinde, son 30 gunde geri alim yapanlari one alan rastgele portfoy
    L.append("\n3) PORTFOY: AL listesinden secimde son 30 gunde geri alim yapani ONE AL (yoksa rastgele). 25 kosu ortancasi, cikis canli:")
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    GA = pd.DataFrame(0.0, index=idx, columns=C.columns)
    for _, r in g.iterrows():
        if r.hisse in GA.columns:
            m = (idx > r.t) & (idx <= r.t + pd.Timedelta(days=30))
            GA.loc[m, r.hisse] = 1.0
    al = (S.values == "AL cift tik") | (S.values == "AL tek tik")
    L.append(f"   AL gunlerinde geri alim yapan orani: %{100 * (GA.values[al] > 0).mean():.1f}")
    rng = np.random.default_rng(3)
    for per, m in (("2021-24", (idx >= "2021-01-01") & (idx <= "2024-12-31")), ("2025-bugun", idx >= "2025-01-01"), ("2024", idx.year == 2024), ("2025", idx.year == 2025), ("2026", idx.year == 2026)):
        for N in (5, 10):
            a = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(25)]
            b = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=GA.values[m] + 0.5 * rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(25)]
            L.append(f"   {per:10s} {N:2d} hisse: rastgele x{np.median(a):.2f} | geri alim yapani one al x{np.median(b):.2f}")
            print(L[-1])
    txt = "\n".join(L)
    (R / "geri_alim_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def _pas_yon(ozet: str) -> str:
    """Ozetten alim/satim: 'al' / 'sat' / '?'."""
    o = ozet.lower().replace("İ", "i").replace("ı", "i")
    sat = any(k in o for k in ("satis", "satiş", "satış", "satim", "satım", "sattı", "satti", "elden cikar"))
    sat = sat and "alım satım" not in o.replace("i", "ı") or ("satış" in o) or ("satis" in o)
    al = any(k in o for k in ("alim", "alım", "alımı", "alimi", "aldı", "aldi", "edinim", "satın al", "satin al", "pay alım işlem", "pay alimi"))
    genel = o.strip().startswith("pay alım satım bildirimi") or o.strip().startswith("pay alim satim bildirimi")
    if genel or (al and sat and "alım satım" in o):
        return "?"
    if sat and not al:
        return "sat"
    if al and not sat:
        return "al"
    return "?"


def icerden_test():
    """22 Kas: iceriden / ortak pay alimlari (KAP 'Pay Alim Satim Bildirimi'), geri alimla ayni olay testi."""
    from . import kap
    P = kap.pas_topla()
    P["t"] = pd.to_datetime(P["tarih"].str[:10], format="%d.%m.%Y", errors="coerce")
    P["hisse"] = np.where(P["ilgili"].fillna("").str.len() > 1, P["ilgili"].fillna(""), P["gonderen"].fillna(""))
    P["hisse"] = P["hisse"].str.split(",").str[0].str.strip()
    P["yon"] = P["ozet"].fillna("").map(_pas_yon)
    P = P.dropna(subset=["t"])
    L = ["ICERIDEN / ORTAK PAY ALIMI TESTI (22 Kas 2026)",
         f"KAP 'Pay Alim Satim Bildirimi': {len(P)} adet, {P.hisse.nunique()} hisse. Yon (ozetten): " + " ".join(f"{k}:{v}" for k, v in P.yon.value_counts().items()),
         "gonderen sinifi: " + " ".join(f"{k}:{v}" for k, v in P.sinif.value_counts().items()),
         "ozet ornekleri (al): " + " | ".join(P[P.yon == "al"].ozet.head(8).tolist()),
         "ozet ornekleri (sat): " + " | ".join(P[P.yon == "sat"].ozet.head(8).tolist()),
         "ozet ornekleri (?): " + " | ".join(P[P.yon == "?"].ozet.sample(min(10, (P.yon == "?").sum()), random_state=1).tolist()), ""]
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    hep = D.prices(sorted(G.keys()))
    Cx = pd.DataFrame({t: df["close"] for t, df in hep.items()}).sort_index()
    gun = Cx.index
    F = {}
    for h in (5, 21, 63, 126):
        r = Cx.shift(-h) / Cx - 1
        F[h] = r.sub(r.median(axis=1), axis=0)
    def olaylar(x):
        x = x.sort_values("t"); ilk, son = [], {}
        for _, r in x.iterrows():
            if r.hisse not in son or (r.t - son[r.hisse]).days > 90:
                ilk.append(r)
            son[r.hisse] = r.t
        E = pd.DataFrame(ilk)
        if E.empty:
            return E
        E["giris"] = [gun[j] if (j := gun.searchsorted(t, side="right")) < len(gun) else pd.NaT for t in E.t]
        E = E.dropna(subset=["giris"])
        for h in F:
            E[f"f{h}"] = [F[h].at[gi, t] if t in F[h].columns else np.nan for t, gi in zip(E.hisse, E.giris)]
        return E
    def ozet(x, ad):
        o = []
        for h in (5, 21, 63, 126):
            v = x[f"f{h}"].dropna() if len(x) else pd.Series(dtype=float)
            if len(v) < 10:
                o.append(f"{h}g n<10"); continue
            k = v.clip(v.quantile(.05), v.quantile(.95))
            o.append(f"{h}g ort %{100 * k.mean():+.1f} ortanca %{100 * v.median():+.1f} kaz %{100 * (v > 0).mean():.0f} (n={len(v)}, t={k.mean() / (k.std() / np.sqrt(len(k))):+.1f})")
        L.append(f"  {ad:30s} " + " | ".join(o))
    L.append("YENI DALGA (90 gun sessizlikten sonra ilk bildirim), ertesi gun kapanistan piyasa ortancasina gore fazla getiri:")
    for yon in ("al", "sat", "?"):
        E = olaylar(P[P.yon == yon])
        ozet(E, f"yon={yon}")
        if yon == "al" and len(E):
            for y, x in E.groupby(E.giris.dt.year):
                ozet(x, f"  al {y}")
            yk = E.ozet.str.lower().str.contains("yönetim kurulu|genel müdür|ceo|başkan|yonetim kurulu|genel mudur|baskan", regex=True)
            ozet(E[yk], "  al: yonetici (YK/GM)")
            ozet(E[~yk], "  al: diger (ortak/sirket)")
    txt = "\n".join(L)
    (R / "icerden_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def potansiyel_test():
    """22 Kas (Teoman: 'sistem amator; kucuk firmanin potansiyelini/buyumesini nasil olcecek; PD/DD basit').
    (1) tek olcu olay testi: 3 yillik reel satis buyumesi, FAVOK marji degisimi, yatirim/amortisman;
    (2) portfoy: deger olcutlerini SEKTOR ICINDE siralamak; temel puana POTANSIYEL bileseni eklemek."""
    from . import firsat_bt as FB
    FB.SEKTOR_MAP = dict(zip(D.bist_list()["ticker"], D.bist_list()["sektor"]))
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    O = B.olaylar(G, D.m3())
    px = D.prices(sorted(O["t"].unique()))
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    r = Cx.shift(-126) / Cx - 1
    F126 = r.sub(r.median(axis=1), axis=0)
    A["f126"] = [F126.at[pd.Timestamp(g), t] if pd.Timestamp(g) in F126.index and t in F126.columns else np.nan for t, g in zip(A.t, A.giris)]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    L = ["POTANSIYEL / SEKTOR TESTI (22 Kas 2026)\n", "1) TEK OLCU OLAY TESTI (126 gun, piyasa ortancasina gore fazla %, 5 dilim; 5 = en yuksek):"]
    for f in ("buyume3", "marj_deg", "capex_amort"):
        L.append(f"  {f}: dolu %{100 * A[f].notna().mean():.0f}, ortanca {A[f].median():.3f}")
        for ad, m in (("2021-24", A.yil < 2025), ("2025+", A.yil >= 2025)):
            a = A[m & A[f].notna() & A.f126.notna()].copy()
            if len(a) < 200:
                continue
            a["dl"] = a[f].groupby(a["donem"]).rank(pct=True).mul(5).clip(upper=4.999).astype(int) + 1
            km = lambda v: 100 * v.clip(v.quantile(.05), v.quantile(.95)).mean()
            st = a.groupby("dl")["f126"].agg(km)
            v5, v1 = a.loc[a.dl == 5, "f126"], a.loc[a.dl == 1, "f126"]
            v5 = v5.clip(v5.quantile(.05), v5.quantile(.95)); v1 = v1.clip(v1.quantile(.05), v1.quantile(.95))
            tst = (v5.mean() - v1.mean()) / np.sqrt(v5.var() / len(v5) + v1.var() / len(v1))
            L.append(f"    {ad:8s} n={len(a):5d} | " + " ".join(f"D{i} {st.loc[i]:+5.1f}" for i in range(1, 6)) + f" | D5-D1 {st.loc[5] - st.loc[1]:+5.1f} (t={tst:+.1f})")
        print("\n".join(L[-3:]))
    L.append("\n2) PORTFOY (AL'dan rastgele secim, 25 kosu ortancasi, cikis canli): egitim 2021-24 / TEST 2025-bugun / yillar (5 hisse)")
    rng = np.random.default_rng(9)
    for ad, sek, pot in (("CANLI", False, False), ("deger SEKTOR ICINDE", True, False), ("+ POTANSIYEL bileseni", False, True), ("sektor ici + potansiyel", True, True)):
        FB.SEKTOR, FB.POTANSIYEL = sek, pot
        idx, C, S, PC, VR, TK, xu, m3 = panel()
        sat = []
        for per, m in (("egitim", (idx >= "2021-01-01") & (idx <= "2024-12-31")), ("TEST", idx >= "2025-01-01")):
            for N in (10, 5):
                v = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(25)]
                sat.append(f"{per} {N}h x{np.median(v):.2f}")
        yil = []
        for y in (2022, 2023, 2024, 2025, 2026):
            m = idx.year == y
            v = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(15)]
            yil.append(f"{y} {100 * (np.median(v) - 1):+.0f}")
        L.append(f"  {ad:26s} " + " | ".join(sat) + " || " + " ".join(yil))
        print(L[-1])
    FB.SEKTOR, FB.POTANSIYEL = False, False
    txt = "\n".join(L)
    (R / "potansiyel_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def icerden2_test():
    """22 Kas: MKK 'Pay Alim Satim Bildirimi' PDF'lerinden ayristirilan gercek alim/satimlar (kim, ne kadar)."""
    from . import kap
    _icerden2_hesap(kismi=True)  # once eldeki veriyle test (hizli), sonra okumaya devam
    kalan = kap.pas_detay_topla(butce_dk=150)
    if kalan > 0:
        print(f"KALAN {kalan}: okuma suruyor"); return
    _icerden2_hesap(kismi=False)


def _icerden2_hesap(kismi=False):
    P = pd.read_csv(D.DATA / "kap_pas.csv", dtype=str)
    X = pd.read_csv(D.DATA / "kap_pas_detay.csv", dtype=str).merge(P[["index", "tarih", "ilgili", "gonderen"]], on="index", how="left")
    for c in ("alim_nom", "satim_nom", "net_nom", "oran_bas", "oran_son", "satir"):
        X[c] = pd.to_numeric(X[c], errors="coerce")
    X["t"] = pd.to_datetime(X["tarih"].str[:10], format="%d.%m.%Y", errors="coerce")
    X["hisse"] = X["ilgili"].fillna(X["gonderen"]).fillna("").str.split(",").str[0].str.strip()
    konu = X["konu"].fillna("").str.lower()
    X["devir"] = konu.str.contains("devir|devri|hediye|miras|teminat|bağış|bagis|intikal|birleşme|bedelsiz", regex=True)
    g = X["gorev"].fillna("").str.lower()
    X["yonetici"] = g.str.contains("yönetim|yonetim|müdür|mudur|başkan|baskan|üye|uye|ceo|cfo|direkt", regex=True)
    X["d_oran"] = X["oran_son"] - X["oran_bas"]
    ok = X[(X.satir > 0) & X.t.notna() & (X.hisse != "")]
    L = ["ICERIDEN ALIM-SATIM (PDF'ten ayristirilmis), 22-23 Kas 2026" + (" [KISMI VERI: okuma suruyor]" if kismi else ""),
         f"bildirim tarih araligi: {X.t.min():%Y-%m-%d} .. {X.t.max():%Y-%m-%d}",
         f"ayristirilan DKB bildirimi {len(X)}, islem tablosu okunan {len(ok)} (%{100 * len(ok) / max(len(X), 1):.0f}); devir/hediye vb. {int(ok.devir.sum())} cikarildi",
         f"yonetici (gorevi yazan) {int(ok.yonetici.sum())}, diger (ortak/sirket/kisi) {int((~ok.yonetici).sum())}",
         "en sik konular: " + " | ".join(f"{k}:{v}" for k, v in ok.konu.value_counts().head(8).items()),
         "en sik gorevler: " + " | ".join(f"{k}:{v}" for k, v in ok[ok.yonetici].gorev.value_counts().head(8).items()), ""]
    ok = ok[~ok.devir]
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    hep = D.prices(sorted(G.keys()))
    Cx = pd.DataFrame({t: df["close"] for t, df in hep.items()}).sort_index()
    gun = Cx.index
    F = {}
    for h in (5, 21, 63, 126):
        r = Cx.shift(-h) / Cx - 1
        F[h] = r.sub(r.median(axis=1), axis=0)
    def olay(x):
        x = x.sort_values("t"); ilk, son = [], {}
        for _, r in x.iterrows():
            if r.hisse not in son or (r.t - son[r.hisse]).days > 90:
                ilk.append(r)
            son[r.hisse] = r.t
        E = pd.DataFrame(ilk)
        if E.empty:
            return E
        E["giris"] = [gun[j] if (j := gun.searchsorted(t, side="right")) < len(gun) else pd.NaT for t in E.t]
        E = E.dropna(subset=["giris"])
        for h in F:
            E[f"f{h}"] = [F[h].at[gi, t] if t in F[h].columns else np.nan for t, gi in zip(E.hisse, E.giris)]
        return E
    def oz(E, ad):
        o = []
        for h in (5, 21, 63, 126):
            v = E[f"f{h}"].dropna() if len(E) else pd.Series(dtype=float)
            if len(v) < 15:
                o.append(f"{h}g n<15"); continue
            k = v.clip(v.quantile(.05), v.quantile(.95))
            o.append(f"{h}g ort %{100 * k.mean():+.1f} ortanca %{100 * v.median():+.1f} kaz %{100 * (v > 0).mean():.0f} (n={len(v)}, t={k.mean() / (k.std() / np.sqrt(len(k))):+.1f})")
        L.append(f"  {ad:38s} " + " | ".join(o))
        print(L[-1])
    L.append("YENI DALGA (hisse bazinda 90 gun sessizlikten sonra ilk bildirim), ertesi gun kapanistan piyasa ortancasina gore fazla getiri (kirpik ort.):")
    al, sat = ok[ok.net_nom > 0], ok[ok.net_nom < 0]
    Ea, Es = olay(al), olay(sat)
    oz(Ea, "NET ALIM (hepsi)")
    oz(Es, "NET SATIM (hepsi)")
    oz(olay(al[al.yonetici]), "alim: YONETICI")
    oz(olay(al[~al.yonetici]), "alim: ortak / diger")
    oz(olay(sat[sat.yonetici]), "satim: YONETICI")
    oz(olay(al[al.d_oran >= 0.5]), "alim: paya etkisi >= 0.5 puan")
    oz(olay(al[(al.d_oran > 0) & (al.d_oran < 0.5)]), "alim: paya etkisi < 0.5 puan")
    # kume: 30 gunde 2+ farkli alici
    kume = []
    for h, x in al.groupby("hisse"):
        x = x.sort_values("t")
        for i, r in x.iterrows():
            w = x[(x.t >= r.t - pd.Timedelta(days=30)) & (x.t <= r.t)]
            if w.kisi.nunique() >= 2:
                kume.append(r)
    oz(olay(pd.DataFrame(kume)) if kume else pd.DataFrame(), "alim: 30 gunde 2+ farkli alici")
    for y, x in Ea.groupby(Ea.giris.dt.year):
        oz(x, f"  net alim {y}")
    txt = "\n".join(L)
    (R / "icerden2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def grup_listesi():
    """22 Kas: sektor gruplari (TradingView 'sector' cok kaba: Finance 137 sirket). Unvandan."""
    b = D.bist_list()
    a = b["ad"].fillna("").str.upper().str.replace("İ", "I")
    return {"GYO": set(b.ticker[a.str.contains("GAYRIMENKUL YATIRIM")]),
            "HOLDING": set(b.ticker[a.str.contains("HOLDING") & ~a.str.contains("GAYRIMENKUL YATIRIM ORT")]),
            "SIGORTA": set(b.ticker[a.str.contains("SIGORTA|EMEKLILIK", regex=True)]),
            "FAKTORING/LEASING": set(b.ticker[a.str.contains("FAKTORING|FINANSAL KIRALAMA|FINANSMAN", regex=True)]),
            "ARACI KURUM": set(b.ticker[a.str.contains("MENKUL DEGER")])}


def gyo_test():
    """22 Kas (Teoman: 'acilen sektore ayarlama; GYO hesaplamalari uygun olmali'). GYO'lar icinde hangi olcu 6 ayi aciklar?"""
    from . import firsat_bt as FB
    GR = grup_listesi()
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    O = B.olaylar(G, D.m3())
    px = D.prices(sorted(O["t"].unique()))
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    F = {}
    for h in (63, 126):
        r = Cx.shift(-h) / Cx - 1
        F[h] = r.sub(r.median(axis=1), axis=0)
    for h in F:
        A[f"f{h}"] = [F[h].at[pd.Timestamp(g), t] if pd.Timestamp(g) in F[h].index and t in F[h].columns else np.nan for t, g in zip(A.t, A.giris)]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    if "netborc" not in A or "varlik" not in A:
        nb = O.drop_duplicates(["t", "donem"]).set_index(["t", "donem"])[["netborc", "varlik"]]
        A = A.drop(columns=[c for c in ("netborc", "varlik") if c in A]).join(nb, on=["t", "donem"])
    A["ltv"] = pd.to_numeric(A["netborc"], errors="coerce") / pd.to_numeric(A["varlik"], errors="coerce")
    L = ["SEKTOR GRUPLARI ICINDE OLCU TESTI (22 Kas 2026)",
         "Her grup icinde, ayni bilanco donemindeki sirketler 3 dilime ayrilir (3 = olcuye gore en iyi). 126 gun, piyasa ortancasina gore fazla getiri (kirpik ort. / ortanca).",
         "pddd ve ltv'de dusuk iyi; digerlerinde yuksek iyi. v3 = sistemin bugunku temel puani.\n"]
    yon = {"pddd": -1, "ltv": -1}
    for grup in ("GYO", "HOLDING", "SIGORTA", "FAKTORING/LEASING"):
        g = A[A.t.isin(GR[grup])].copy()
        L.append(f"== {grup}: {g.t.nunique()} sirket, {len(g)} bilanco olayi (sistemde puan alan)")
        for f in ("v3", "pddd", "kaz_get", "fav_get", "ltv", "roe", "F", "sue_nk", "satis_reel"):
            if f not in g:
                continue
            for ad, m in (("tum", g.yil >= 2021), ("2025+", g.yil >= 2025)):
                a = g[m & g[f].notna() & g.f126.notna()].copy()
                if len(a) < 60:
                    continue
                a["dl"] = (yon.get(f, 1) * a[f]).groupby(a["donem"]).rank(pct=True).mul(3).clip(upper=2.999).astype(int) + 1
                def km(v):
                    return 100 * v.clip(v.quantile(.05), v.quantile(.95)).mean()
                st = a.groupby("dl")["f126"].agg(km=km, median="median")
                v3_, v1_ = a.loc[a.dl == 3, "f126"], a.loc[a.dl == 1, "f126"]
                v3_ = v3_.clip(v3_.quantile(.05), v3_.quantile(.95)); v1_ = v1_.clip(v1_.quantile(.05), v1_.quantile(.95))
                tst = (v3_.mean() - v1_.mean()) / np.sqrt(v3_.var() / len(v3_) + v1_.var() / len(v1_))
                L.append(f"  {f:10s} {ad:5s} n={len(a):4d} | " + " ".join(f"D{i} {st.loc[i, 'km']:+5.1f}/{100 * st.loc[i, 'median']:+5.1f}" for i in (1, 2, 3)) + f" | D3-D1 {st.loc[3, 'km'] - st.loc[1, 'km']:+5.1f} (t={tst:+.1f})")
        L.append("")
        print("\n".join(L[-12:]))
    txt = "\n".join(L)
    (R / "gyo_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def uzun_test():
    """23 Kas: sistemi 2014-2026'da yil yil sina (2014-2020 hic bakilmamis donem). Rastgele secimli portfoy + tek olcu olay testi."""
    global UZUN
    from . import firsat_bt as FB
    from . import temel as _T
    UZUN = True
    G = _T.gecmis_birlesik()
    O = B.olaylar(G, D.m3())
    L = ["UZUN TEST 2014-2026 (23 Kas 2026). 2014-2020 sistem kurulurken HIC bakilmamis donem.",
         "Uyari: yalniz bugun borsada olan sirketler var (batan/cikan sirketler yok -> sonuc biraz iyimser).",
         "bilanco olayi (yayin yili): " + " ".join(f"{y}:{n}" for y, n in pd.to_datetime(O["yayin"]).dt.year.value_counts().sort_index().items()), ""]
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    r = Cx.shift(-126) / Cx - 1
    F126 = r.sub(r.median(axis=1), axis=0)
    A["f126"] = [F126.at[pd.Timestamp(g), t] if pd.Timestamp(g) in F126.index and t in F126.columns else np.nan for t, g in zip(A.t, A.giris)]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    L.append("1) TEK OLCU OLAY TESTI (126 gun, piyasa ortancasina gore fazla %, 5 dilim; D5 = en iyi). Kirpik ort.:")
    yon = {"pddd": -1}
    for f in ("v3", "fav_get", "kaz_get", "pddd", "sue_nk", "satis_reel", "roe", "F"):
        for ad, m in (("2014-17", A.yil.between(2014, 2017)), ("2018-20", A.yil.between(2018, 2020)), ("2021-24", A.yil.between(2021, 2024)), ("2025+", A.yil >= 2025)):
            a = A[m & A[f].notna() & A.f126.notna()].copy()
            if len(a) < 150:
                L.append(f"  {f:10s} {ad:7s} n={len(a)} (az)"); continue
            a["dl"] = (yon.get(f, 1) * a[f]).groupby(a["donem"]).rank(pct=True).mul(5).clip(upper=4.999).astype(int) + 1
            def km(v):
                return 100 * v.clip(v.quantile(.05), v.quantile(.95)).mean()
            st = a.groupby("dl")["f126"].agg(km=km, med="median")
            v5, v1 = a.loc[a.dl == 5, "f126"], a.loc[a.dl == 1, "f126"]
            v5 = v5.clip(v5.quantile(.05), v5.quantile(.95)); v1 = v1.clip(v1.quantile(.05), v1.quantile(.95))
            tst = (v5.mean() - v1.mean()) / np.sqrt(v5.var() / len(v5) + v1.var() / len(v1))
            L.append(f"  {f:10s} {ad:7s} n={len(a):5d} | " + " ".join(f"D{i} {st.loc[i, 'km']:+5.1f}" for i in range(1, 6)) + f" | D5-D1 {st.loc[5, 'km'] - st.loc[1, 'km']:+5.1f} (t={tst:+.1f}) ortanca D5 {100 * st.loc[5, 'med']:+.1f} D1 {100 * st.loc[1, 'med']:+.1f}")
        print("\n".join(L[-4:]))
    # 23 Kas: sektor gruplari icinde v3 (GYO / HOLDING / digerleri), uc dilim, kirpik ort + ortanca
    GR = grup_listesi()
    L.append("\n1b) GRUP ICINDE v3 (ayni donemde grup icinde 3 dilim; 126g piyasa ortancasina gore). D3 = en iyi.")
    for gad, gm in (("GYO", A.t.isin(GR["GYO"])), ("HOLDING", A.t.isin(GR["HOLDING"])), ("DIGER", ~A.t.isin(GR["GYO"] | GR["HOLDING"]))):
        for ad, m in (("2014-17", A.yil.between(2014, 2017)), ("2018-20", A.yil.between(2018, 2020)), ("2021-24", A.yil.between(2021, 2024)), ("2025+", A.yil >= 2025), ("hepsi", A.yil >= 2014)):
            a = A[gm & m & A.v3.notna() & A.f126.notna()].copy()
            if len(a) < 60:
                L.append(f"  {gad:8s} {ad:7s} n={len(a)} (az)"); continue
            a["dl"] = a["v3"].groupby(a["donem"]).rank(pct=True).mul(3).clip(upper=2.999).astype(int) + 1
            km = lambda v: 100 * v.clip(v.quantile(.05), v.quantile(.95)).mean()
            st = a.groupby("dl")["f126"].agg(km=km, med="median")
            x3, x1 = a.loc[a.dl == 3, "f126"], a.loc[a.dl == 1, "f126"]
            x3 = x3.clip(x3.quantile(.05), x3.quantile(.95)); x1 = x1.clip(x1.quantile(.05), x1.quantile(.95))
            t = (x3.mean() - x1.mean()) / np.sqrt(x3.var() / len(x3) + x1.var() / len(x1))
            L.append(f"  {gad:8s} {ad:7s} n={len(a):5d} | " + " ".join(f"D{i} {st.loc[i, 'km']:+5.1f}/{100 * st.loc[i, 'med']:+5.1f}" for i in (1, 2, 3))
                     + f" | D3-D1 {st.loc[3, 'km'] - st.loc[1, 'km']:+5.1f} (t={t:+.1f})")
    (R / "uzun_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    L.append("\n2) PORTFOY (canli kurallar; AL listesinden rastgele secim 25 kosu ortancasi; her yil 100.000 TL ile sifirdan). Yillik getiri %:")
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    rr = faiz_serisi(idx)
    al = (S.values == "AL cift tik") | (S.values == "AL tek tik")
    rng = np.random.default_rng(14)
    L.append(f"  {'yil':5s} {'BIST100':>8s} {'mevduat':>8s} {'5 hisse':>8s} {'10 hisse':>9s} {'gunluk AL ort':>14s}")
    for y in range(2014, 2027):
        m = idx.year == y
        if m.sum() < 20:
            continue
        ii = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
        xg = xu[m].iloc[-1] / xu[m].iloc[0]
        res = []
        for N in (5, 10):
            v = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(25)]
            res.append(np.median(v))
        L.append(f"  {y:5d} {100 * (xg - 1):+8.0f} {100 * (mev - 1):+8.0f} {100 * (res[0] - 1):+8.0f} {100 * (res[1] - 1):+9.0f} {al[m].sum(axis=1).mean():14.1f}")
        print(L[-1])
    for per, m in (("2014-2020", (idx.year >= 2014) & (idx.year <= 2020)), ("2021-2026", idx.year >= 2021)):
        ii = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
        res = []
        for N in (5, 10):
            v = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(25)]
            res.append(np.median(v))
        L.append(f"  {per}: BIST100 x{xu[m].iloc[-1] / xu[m].iloc[0]:.2f} | mevduat x{mev:.2f} | sistem 5 hisse x{res[0]:.2f}, 10 hisse x{res[1]:.2f}")
        print(L[-1])
    UZUN = False
    txt = "\n".join(L)
    (R / "uzun_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def gyo_grup_test():
    """23 Kas: GYO'lari kendi icinde siralamak (iki sartli) portfoyu iyilestiriyor mu?"""
    from . import firsat_bt as FB
    FB.GYO_SET = grup_listesi()["GYO"]
    L = ["GYO GRUP ICI SIRALAMA TESTI (23 Kas 2026). AL'dan rastgele secim, 25 kosu ortancasi, cikis canli."]
    rng = np.random.default_rng(21)
    for ad, on, taban in (("CANLI (GYO tum piyasayla)", False, 0.6), ("GYO kendi icinde, taban %60", True, 0.6), ("GYO kendi icinde, taban %40", True, 0.4)):
        FB.GYO_GRUP, FB.GYO_TABAN = on, taban
        idx, C, S, PC, VR, TK, xu, m3 = panel()
        al = (S.values == "AL cift tik") | (S.values == "AL tek tik")
        gy = np.array([c in FB.GYO_SET for c in S.columns])
        sat = [f"AL gunlerinde ort. GYO sayisi {al[:, gy].sum(axis=1).mean():.1f} / tum AL {al.sum(axis=1).mean():.1f}"]
        for per, m in (("egitim", (idx >= "2021-01-01") & (idx <= "2024-12-31")), ("TEST", idx >= "2025-01-01")):
            for N in (10, 5):
                v = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))[0]["deger"].iloc[-1] / BAS for _ in range(25)]
                sat.append(f"{per} {N}h x{np.median(v):.2f}")
        L.append(f"  {ad:30s} " + " | ".join(sat))
        print(L[-1])
    FB.GYO_GRUP = False
    txt = "\n".join(L)
    (R / "gyo_grup_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def gyo_kontrol():
    """23 Kas (Teoman: 'GYO duzgun mu emin ol'). GYO karinda deger artis kazanci (kagit kar) puani yaniltiyor mu?
    Gecmis veride ayri kalem yok; vekil: faaliyet kari - brut kar (GYO'da gider kucuk; buyuk artı = deger artisi faaliyet
    karinda), net kar - faaliyet kari (yatirim faaliyeti gelirleri / finansman / vergi). Nakit (isletme nakit akisi) kagit kari icermez."""
    from . import firsat_bt as FB
    from . import temel as T
    GR = grup_listesi()
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    O = B.olaylar(G, D.m3())
    ek = {}
    for h, g in G.items():
        if h not in GR["GYO"]:
            continue
        tab = {tuple(map(int, k.split("/"))): v for k, v in g["tab"].items()}
        for d in tab:
            ek[(h, f"{d[0]}/{d[1]:02d}")] = {"brut_ttm": T._ttm(tab, d, "3D"), "nk2_ttm": T._ttm(tab, d, "3Z")}
    px = D.prices(sorted(O["t"].unique()))
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    r = Cx.shift(-126) / Cx - 1
    F = r.sub(r.median(axis=1), axis=0)
    A["f126"] = [F.at[pd.Timestamp(g), t] if pd.Timestamp(g) in F.index and t in F.columns else np.nan for t, g in zip(A.t, A.giris)]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    A["v3r_piyasa"] = A["v3"].groupby(A["donem"]).rank(pct=True)
    g = A[A.t.isin(GR["GYO"])].copy()
    g["brut_ttm"] = [ek.get((t, d), {}).get("brut_ttm") for t, d in zip(g.t, g.donem)]
    num = lambda c: pd.to_numeric(g[c], errors="coerce")
    va = num("varlik")
    g["kagit_faal"] = (num("fk_ttm") - num("brut_ttm")) / va            # buyuk = faaliyet karinda deger artisi
    g["kagit_net"] = (num("nk_ttm") - num("fk_ttm")) / va                # buyuk = faaliyet disi kazanc (yatirim geliri vb.)
    g["kagit_pay"] = (num("fk_ttm") - num("brut_ttm")) / num("fk_ttm").abs()
    mc = num("pddd") * num("oz")
    ev = mc + num("netborc")
    g["cekirdek_get"] = (num("brut_ttm") + num("favok_ttm") - num("fk_ttm")) / ev   # brut kar + amortisman (deger artisi haric)
    g["nakit_get"] = num("fnakit_ttm") / ev
    L = ["GYO KONTROL: deger artis kazanci puani yaniltiyor mu? (23 Kas 2026)",
         "126 gun, piyasa ortancasina gore fazla getiri; GYO'lar kendi icinde ayni donemde 3 dilim (3 = olcuye gore yuksek). kirpik ort / ortanca.",
         f"GYO olay sayisi {len(g)}, sirket {g.t.nunique()}. Faaliyet karinin yarisindan fazlasi 'kagit' (faaliyet-brut>0.5*|faaliyet|) olan olay orani: "
         f"%{100 * (g.kagit_pay > 0.5).mean():.0f}", ""]

    def dilim(f, yon=1, maske=None):
        out = []
        for ad, m in (("tum", g.yil >= 2021), ("2025+", g.yil >= 2025)):
            a = g[m & g[f].notna() & g.f126.notna()].copy()
            if maske is not None:
                a = a[maske.reindex(a.index).fillna(False)]
            if len(a) < 60:
                out.append(f"  {f:14s} {ad:5s} n={len(a)} (az)"); continue
            a["dl"] = (yon * a[f]).groupby(a["donem"]).rank(pct=True).mul(3).clip(upper=2.999).astype(int) + 1
            km = lambda v: 100 * v.clip(v.quantile(.05), v.quantile(.95)).mean()
            st = a.groupby("dl")["f126"].agg(km=km, med="median")
            x3, x1 = a.loc[a.dl == 3, "f126"], a.loc[a.dl == 1, "f126"]
            x3 = x3.clip(x3.quantile(.05), x3.quantile(.95)); x1 = x1.clip(x1.quantile(.05), x1.quantile(.95))
            t = (x3.mean() - x1.mean()) / np.sqrt(x3.var() / len(x3) + x1.var() / len(x1))
            out.append(f"  {f:14s} {ad:5s} n={len(a):4d} | " + " ".join(f"D{i} {st.loc[i, 'km']:+5.1f}/{100 * st.loc[i, 'med']:+5.1f}" for i in (1, 2, 3))
                       + f" | D3-D1 {st.loc[3, 'km'] - st.loc[1, 'km']:+5.1f} (t={t:+.1f})")
        return out
    L.append("1) Kagit kar olculeri (yuksek = karin daha cok kagit kismi):")
    for f in ("kagit_faal", "kagit_net"):
        L += dilim(f)
    L.append("\n2) Deger olculeri (yuksek = ucuz):")
    for f in ("fav_get", "cekirdek_get", "nakit_get", "kaz_get"):
        L += dilim(f)
    L.append("\n3) v3 (bugunku puan) GYO icinde, ve kagit kari yuksek/dusuk GYO'larda ayri:")
    L += dilim("v3")
    yuk = g["kagit_faal"] > g.groupby("donem")["kagit_faal"].transform("median")
    L.append("  -- kagit kari YUKSEK yari:")
    L += dilim("v3", maske=yuk)
    L.append("  -- kagit kari DUSUK yari:")
    L += dilim("v3", maske=~yuk)
    L.append("\n4) Bilanco ivmesi bilesenleri GYO icinde (net kar surprizi deger artisindan etkilenir):")
    for f in ("sue_nk", "sue_faal", "satis_reel", "roe", "F"):
        if f in g:
            L += dilim(f)
    L.append("\n5) Sistemin en iyi %20'sine (piyasa geneli v3) giren GYO olaylari: kagit kari yuksek olanlar vs dusuk olanlar (126g):")
    top = g[(g.v3r_piyasa >= 0.8) & g.f126.notna()]
    for ad, m in (("kagit yuksek", top.kagit_faal > g.kagit_faal.median()), ("kagit dusuk", top.kagit_faal <= g.kagit_faal.median())):
        v = top[m]["f126"]
        L.append(f"  {ad:13s} n={len(v):4d} ort {100 * v.clip(v.quantile(.05), v.quantile(.95)).mean():+5.1f} ortanca {100 * v.median():+5.1f} kazanma %{100 * (v > 0).mean():.0f}")
    txt = "\n".join(L)
    (R / "gyo_kontrol.txt").write_text(txt, encoding="utf-8")
    print(txt)


def otopsi():
    """24 Kas (Teoman: 'son yillarda sistem tanimis'): 2025-2026'da canli kurallarla 5 hisselik portfoy nerede para kaybetti?
    25 rastgele secim kosusunun butun islemleri: hisse, grup, cikis nedeni, tutma suresi, giris anindaki v3/P/faz;
    ay ay portfoy - mevduat - BIST100; nakitte gecen sure; AL sinyali sayisi."""
    from . import firsat_bt as FB
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    GR = grup_listesi()
    grp = lambda t: next((g for g, v in GR.items() if t in v), "diger")
    rr = faiz_serisi(idx)
    rng = np.random.default_rng(24)
    L = ["OTOPSI 2025-2026: canli kurallar, 5 hisse, 25 rastgele kosu (24 Kas 2026)", ""]
    for bas, son in (("2025-01-01", "2025-12-31"), ("2026-01-01", "2026-12-31"), ("2025-01-01", "2026-12-31")):
        m = (idx >= bas) & (idx <= son)
        ii = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
        xg = xu.reindex(idx[m]).ffill()
        xg = float(xg.iloc[-1] / xg.iloc[0])
        egr, isl = [], []
        for k in range(25):
            e, tr, pz = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape))
            egr.append(e.assign(kosu=k))
            isl += [(*x, k) for x in tr.itertuples(index=False, name=None)]
            Cm = C[m]
            for t, (a_, gf, gt) in pz.items():   # donem sonunda elde kalanlar: son kapanisla
                cf = Cm[t].dropna().iloc[-1]
                isl.append((t, gt, Cm.index[-1], gf, cf, 100 * (cf * (1 - MAL) / (gf * (1 + MAL)) - 1), "donem sonu elde", k))
        E_ = pd.concat(egr)
        son_d = E_.groupby("kosu")["deger"].last() / BAS
        L.append(f"== {bas[:4]}-{son[:4]}: sistem ortanca {100 * (son_d.median() - 1):+.0f}% (en kotu kosu {100 * (son_d.min() - 1):+.0f}, en iyi {100 * (son_d.max() - 1):+.0f}) | mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xg - 1):+.0f}%")
        nak = (E_["nakit"] / E_["deger"]).mean()
        L.append(f"   ortalama nakit payi %{100 * nak:.0f}; ortalama hisse sayisi {E_['hisse'].mean():.1f}; gunluk AL sinyali ort "
                 f"{((S[m].values == 'AL cift tik') | (S[m].values == 'AL tek tik')).sum(axis=1).mean():.1f}")
        if bas == "2025-01-01" and son == "2026-12-31":
            T_ = pd.DataFrame(isl, columns=["t", "giris", "cikis", "gf", "cf", "getiri", "neden", "kosu"])
            T_["gun"] = (pd.to_datetime(T_.cikis) - pd.to_datetime(T_.giris)).dt.days
            xs = xu.reindex(pd.to_datetime(T_.giris)).values, xu.reindex(pd.to_datetime(T_.cikis)).values
            T_["endeks"] = 100 * (xs[1] / xs[0] - 1)
            T_["fazla"] = T_.getiri - T_.endeks
            T_["grup"] = T_.t.map(grp)
            L.append(f"\n   ISLEMLER (25 kosu toplam {len(T_)}; kosu basina {len(T_) / 25:.1f}). getiri %, endeks ayni sure %, fazla = getiri - endeks")
            L.append(f"   tum islemler: ort getiri {T_.getiri.mean():+.1f} ortanca {T_.getiri.median():+.1f} kazanan %{100 * (T_.getiri > 0).mean():.0f} | ort fazla {T_.fazla.mean():+.1f} | ort gun {T_.gun.mean():.0f}")
            for ad, g in T_.groupby("neden"):
                L.append(f"   cikis '{ad}': n {len(g)} ort getiri {g.getiri.mean():+.1f} ortanca {g.getiri.median():+.1f} kazanan %{100 * (g.getiri > 0).mean():.0f} ort gun {g.gun.mean():.0f}")
            for ad, g in T_.groupby("grup"):
                L.append(f"   grup {ad:16s}: n {len(g)} ort getiri {g.getiri.mean():+.1f} kazanan %{100 * (g.getiri > 0).mean():.0f}")
            T_["tutma"] = pd.cut(T_.gun, [-1, 30, 90, 180, 9999], labels=["<=30g", "31-90g", "91-180g", ">180g"])
            for ad, g in T_.groupby("tutma", observed=True):
                L.append(f"   tutma {ad:8s}: n {len(g)} ort getiri {g.getiri.mean():+.1f} kazanan %{100 * (g.getiri > 0).mean():.0f}")
            # acik pozisyonlar (donem sonunda elde kalanlar) islem listesinde yok: son gun degerlemesi
            hs = T_.groupby("t").agg(n=("getiri", "size"), ort=("getiri", "mean"), toplam=("getiri", "sum")).sort_values("toplam")
            L.append("\n   EN COK KAYBETTIREN 12 hisse (25 kosu toplami; n = islem sayisi): " + ", ".join(f"{t} n{r.n} ort{r.ort:+.0f}" for t, r in hs.head(12).iterrows()))
            L.append("   EN COK KAZANDIRAN 12 hisse: " + ", ".join(f"{t} n{r.n} ort{r.ort:+.0f}" for t, r in hs.tail(12)[::-1].iterrows()))
            # giris anindaki ozellikler
            v3v = pd.DataFrame(VR).reindex(idx) if not isinstance(VR, pd.DataFrame) else VR
            pcv = PC
            def at(df, t, g):
                try:
                    return float(df.at[pd.Timestamp(g), t])
                except Exception:
                    return np.nan
            T_["v3_giris"] = [at(v3v, t, g) for t, g in zip(T_.t, T_.giris)]
            T_["p_giris"] = [at(pcv, t, g) for t, g in zip(T_.t, T_.giris)]
            T_["sinyal"] = [S.at[pd.Timestamp(g), t] if pd.Timestamp(g) in S.index else None for t, g in zip(T_.t, T_.giris)]
            for ad, m_ in (("v3 >= 0.9", T_.v3_giris >= 0.9), ("v3 0.8-0.9", T_.v3_giris.between(0.8, 0.9, inclusive="left")), ("v3 < 0.8", T_.v3_giris < 0.8)):
                g = T_[m_]
                L.append(f"   giriste {ad:10s}: n {len(g)} ort getiri {g.getiri.mean():+.1f} kazanan %{100 * (g.getiri > 0).mean():.0f}")
            for ad, m_ in (("P <= 5", T_.p_giris <= 5), ("P 5-20", T_.p_giris > 5)):
                g = T_[m_]
                L.append(f"   giriste {ad:7s}: n {len(g)} ort getiri {g.getiri.mean():+.1f} kazanan %{100 * (g.getiri > 0).mean():.0f}")
            for ad, g in T_.groupby("sinyal"):
                L.append(f"   giris sinyali {ad}: n {len(g)} ort getiri {g.getiri.mean():+.1f} kazanan %{100 * (g.getiri > 0).mean():.0f}")
            # ay ay
            E1 = E_[E_.kosu == E_.groupby("kosu")["deger"].last().sub(BAS * son_d.median()).abs().idxmin()]
            ay = E1["deger"].resample("ME").last()
            xa = xu.reindex(idx[m]).ffill().resample("ME").last()
            L.append("\n   ortanca kosu ay ay (portfoy % / BIST100 %): " + " | ".join(f"{d:%y-%m} {100 * (ay.iloc[i] / (ay.iloc[i - 1] if i else BAS) - 1):+.0f}/{100 * (xa.iloc[i] / xa.iloc[i - 1] - 1) if i else 0:+.0f}" for i, d in enumerate(ay.index)))
            T_.to_csv(R / "otopsi_islemler.csv", index=False)
    txt = "\n".join(L)
    (R / "otopsi_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def faiz_rejim_test():
    """24 Kas (Teoman: 'mevduati gecmek'): reel faiz POZITIF (siki) donemlerde hangi hisseler kazanir?
    Reel faiz = politika faizi (FAIZ; 2020 oncesi yaklasik) - yillik TUFE. Her bilanco olayi giris gunundeki rejime atanir.
    Olculer bilanco olaylarinda (2014-2026, gecmis_birlesik): net nakit/varlik, borc (net borc/FAVOK), FAVOK/FD, kar/PD, PD/DD,
    bilanco surprizi, ROE, F, v3, buyukluk (piyasa degeri), son 6 ay fiyat gucu, oynaklik.
    Getiri: sonraki 126 gun piyasa ortancasina gore VE mevduata gore (ayni 126 gunun faizi)."""
    global UZUN
    from . import firsat_bt as FB
    from . import temel as _T
    UZUN = True
    G = _T.gecmis_birlesik()
    O = B.olaylar(G, D.m3())
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    UZUN = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    Cx = Cx[Cx.index >= "2013-06-01"]
    r126 = Cx.shift(-126) / Cx - 1
    F126 = r126.sub(r126.median(axis=1), axis=0)
    gun = Cx.index
    fz = pd.Series({pd.Timestamp(d): v for d, v in FAIZ}).sort_index()
    fzg = fz.reindex(fz.index.union(gun)).ffill().reindex(gun)
    tufe = D.tufe(update=False)
    ty = (tufe / tufe.shift(12) - 1) * 100
    tyg = ty.reindex(ty.index.union(gun)).ffill().reindex(gun)
    reel = fzg - tyg
    mev126 = pd.Series([(1 + fzg.iloc[i] / 100) ** (126 / 252) - 1 for i in range(len(gun))], index=gun)
    mom = Cx / Cx.shift(126) - 1
    vol = Cx.pct_change().rolling(60).std()
    def at(df, t, g):
        try:
            return float(df.at[g, t])
        except Exception:
            return np.nan
    A = A.copy()
    A["giris"] = pd.to_datetime(A["giris"])
    A = A[A.giris.isin(gun) & A.t.isin(Cx.columns)]
    A["f126"] = [at(F126, t, g) for t, g in zip(A.t, A.giris)]
    A["ham126"] = [at(r126, t, g) for t, g in zip(A.t, A.giris)]
    A["mev_fazla"] = A["ham126"] - A.giris.map(mev126)
    A["reel"] = A.giris.map(reel)
    A["mom"] = [at(mom, t, g) for t, g in zip(A.t, A.giris)]
    A["oyn"] = [at(vol, t, g) for t, g in zip(A.t, A.giris)]
    num = lambda c: pd.to_numeric(A[c], errors="coerce") if c in A else pd.Series(np.nan, index=A.index)
    A["net_nakit"] = -num("netborc") / num("varlik")
    A["borc"] = num("netborc") / num("favok_ttm").where(num("favok_ttm") > 0)
    A["mcap"] = num("pddd") * num("oz")
    A["rejim"] = np.where(A.reel > 0, "SIKI (reel faiz > 0)", "GEVSEK (reel faiz <= 0)")
    A["yil"] = A.giris.dt.year
    L = ["FAIZ REJIMI TESTI (24 Kas 2026): reel faiz pozitifken hangi hisseler kazandi?",
         "reel faiz = politika faizi - yillik TUFE (2020 oncesi politika faizi yaklasik). Gozlem: bilanco olaylari 2014-2026 (yalniz bugun borsada olanlar).",
         "f126 = sonraki 6 ay piyasa ortancasina gore %; mev = ayni 6 ayda mevduata gore %. Her olcu her donemde ucte birlere bolunur; iyi = olcuye gore yuksek (borc, PD/DD, oynaklikta dusuk).", ""]
    for rj, X in A.groupby("rejim"):
        L.append(f"== {rj}: olay {len(X)}, yillar {', '.join(str(y) for y in sorted(X.yil.unique()))}")
        L.append(f"   tum hisseler: 6 ayda mevduata gore ortanca {100 * X.mev_fazla.median():+.1f}% (mevduati gecen %{100 * (X.mev_fazla > 0).mean():.0f})")
    L.append("")
    yon = {"borc": -1, "pddd": -1, "oyn": -1}
    for c, ad in (("net_nakit", "net nakit / varlik"), ("borc", "net borc / FAVOK"), ("fav_get", "FAVOK / FD"), ("kaz_get", "kar / PD"),
                  ("pddd", "PD/DD"), ("sue_nk", "bilanco surprizi"), ("roe", "ROE"), ("F", "F skoru"), ("v3", "v3 (sistem puani)"),
                  ("mcap", "buyukluk (piyasa degeri)"), ("mom", "son 6 ay fiyat gucu"), ("oyn", "oynaklik (60g)")):
        if c not in A:
            continue
        row = [f"  {ad:26s}"]
        for rj in ("SIKI (reel faiz > 0)", "GEVSEK (reel faiz <= 0)"):
            X = A[(A.rejim == rj) & num(c).notna() & A.f126.notna()].copy()
            if len(X) < 90:
                row.append(f"{rj[:5]} az"); continue
            rk = (yon.get(c, 1) * pd.to_numeric(X[c], errors="coerce")).groupby(X["donem"]).rank(pct=True)
            u, l_ = X[rk >= 2 / 3], X[rk <= 1 / 3]
            fu, fl = u.f126.dropna(), l_.f126.dropna()
            fu2, fl2 = fu.clip(fu.quantile(.05), fu.quantile(.95)), fl.clip(fl.quantile(.05), fl.quantile(.95))
            t = (fu2.mean() - fl2.mean()) / np.sqrt(fu2.var() / len(fu2) + fl2.var() / len(fl2))
            row.append(f"{rj[:5]}: iyi 1/3 ort.ca {100 * fu.median():+5.1f} (mevduata gore {100 * u.mev_fazla.median():+5.1f}, gecen %{100 * (u.mev_fazla > 0).mean():.0f}) "
                       f"kotu {100 * fl.median():+5.1f} | fark t {t:+.1f}")
        L.append(" | ".join(row))
    # siki donemde birlesim: v3 ust %20 + net nakit / dusuk borc
    X = A[(A.rejim == "SIKI (reel faiz > 0)") & A.f126.notna()].copy()
    X["v3r_"] = pd.to_numeric(X["v3"], errors="coerce").groupby(X["donem"]).rank(pct=True)
    X["nn_r"] = X["net_nakit"].groupby(X["donem"]).rank(pct=True)
    L.append("\nSIKI donemde birlesimler (6 ay, ortanca piyasaya gore / mevduata gore / mevduati gecen %):")
    for ad, m in (("v3 ust %20 (bugunku kural)", X.v3r_ >= 0.8), ("v3 ust %20 + net nakit ust yari", (X.v3r_ >= 0.8) & (X.nn_r >= 0.5)),
                  ("v3 ust %20 + net nakit alt yari", (X.v3r_ >= 0.8) & (X.nn_r < 0.5)), ("hepsi", X.v3r_.notna())):
        g = X[m]
        L.append(f"  {ad:34s} n {len(g):4d} | {100 * g.f126.median():+5.1f} / {100 * g.mev_fazla.median():+5.1f} / %{100 * (g.mev_fazla > 0).mean():.0f}")
    L.append(f"\nbugun reel faiz: {reel.dropna().iloc[-1]:+.1f} puan (politika %{fzg.iloc[-1]:.1f}, yillik TUFE %{tyg.dropna().iloc[-1]:.1f})")
    txt = "\n".join(L)
    (R / "faiz_rejim_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def stop_test(uzun=False):
    """24 Kas (Teoman: 'stop kurali onemli; IKARUS'ta eksik sartlara gore mi, baska yontem mi; her yerde %20 yiyip cikmak
    da parayi bitirir; stop olmadan da iyi kazaniyor'). Canli kurallar (P>=90 kar al, +%20 sonra %15 takip, bilanco bozulunca sat)
    UZERINE ek cikis kurallari ve alis secenekleri. 5 hisse; her donem ayni 15 rastgele secim dizisi tum varyantlarda kullanilir."""
    global UZUN
    UZUN = uzun
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    cols = list(C.columns)
    DS = pd.DataFrame(EKSTRA["DS"]).reindex(index=idx, columns=cols)
    EK = pd.DataFrame(EKSTRA["EK"]).reindex(index=idx, columns=cols)
    DG = pd.DataFrame(EKSTRA["DG"]).reindex(index=idx, columns=cols)
    GR = grup_listesi()
    riskli = GR["GYO"] | GR.get("ARACI KURUM", set())
    fz = pd.Series({pd.Timestamp(d): v for d, v in FAIZ}).sort_index()
    fzg = fz.reindex(fz.index.union(idx)).ffill().reindex(idx)
    tufe = D.tufe(update=False)
    ty = (tufe / tufe.shift(12) - 1) * 100
    reel = (fzg - ty.reindex(ty.index.union(idx)).ffill().reindex(idx)).values
    rr = faiz_serisi(idx)
    donemler = ([("2014-17", "2014-06-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31")]
                if uzun else [("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31"), ("2021-26", "2021-01-01", "2026-12-31")])

    def varyantlar(m):
        ds, ek, dg = DS.values[m], EK.values[m], DG.values[m]
        xv = xu.values[m]
        xi = {d: k for k, d in enumerate(idx[m])}
        reel_m = reel[m]
        def sabit(x):
            return lambda i, j, p, gf, gt, gun: f"zarar %{int(100 * x)}" if p <= gf * (1 - x) else None
        def zaman(dd):
            return lambda i, j, p, gf, gt, gun: f"{dd} gun karsiz" if (gun - gt).days >= dd and p < gf else None
        def goreli(x, dd=None):
            def f(i, j, p, gf, gt, gun):
                k0 = xi.get(gt)
                if k0 is None:
                    return None
                g = (p / gf) / (xv[i] / xv[k0]) - 1
                if g <= -x:
                    return f"endekse gore -%{int(100 * x)}"
                if dd and (gun - gt).days >= dd and p < gf:
                    return f"{dd} gun karsiz"
                return None
            return f
        V = {"YOK (bugunku)": {},
             "sabit -%15": {"ek_stop": sabit(0.15)}, "sabit -%20": {"ek_stop": sabit(0.20)}, "sabit -%25": {"ek_stop": sabit(0.25)},
             "120 gun karsizsa": {"ek_stop": zaman(120)}, "180 gun karsizsa": {"ek_stop": zaman(180)},
             "IKARUS stop kirildi (zarardayken)": {"ek_stop": lambda i, j, p, gf, gt, gun: "IKARUS stop" if ds[i, j] <= -3.5 and p < gf else None},
             "IKARUS stop kirildi (her zaman)": {"ek_stop": lambda i, j, p, gf, gt, gun: "IKARUS stop" if ds[i, j] <= -3.5 else None},
             "eksik sart >= 4 (zarardayken)": {"ek_stop": lambda i, j, p, gf, gt, gun: "eksik sart" if ek[i, j] >= 4 and p < gf else None},
             "eksik sart >= 5 (zarardayken)": {"ek_stop": lambda i, j, p, gf, gt, gun: "eksik sart" if ek[i, j] >= 5 and p < gf else None},
             "DAGITIM (zarardayken)": {"ek_stop": lambda i, j, p, gf, gt, gun: "dagitim" if dg[i, j] >= 1 and p < gf else None},
             "endekse gore -%20": {"ek_stop": goreli(0.20)}, "endekse gore -%25": {"ek_stop": goreli(0.25)},
             "endekse gore -%20 + 180 gun": {"ek_stop": goreli(0.20, 180)},
             "ALIS: alim gunu kontrol": {"alim_kontrol": True},
             "ALIS: P<=5 oncelik": {"p5_oncelik": True},
             "ALIS: GYO+araci kurum yok": {"haric": lambda i, t: t in riskli},
             "ALIS: GYO+araci yok (yalniz siki faiz)": {"haric": lambda i, t: t in riskli and reel_m[i] > 0}}
        return V
    L = [f"STOP VE ALIS KURALLARI TESTI ({'2014-2026 uzun veri' if uzun else '2021-2026'}) - 24 Kas 2026",
         "Hepsi bugunku kurallarin UZERINE eklenir. 5 hisse, 15 rastgele secim kosusu (her varyantta ayni diziler). Deger: donem toplam getirisi %, ortanca kosu.",
         ""]
    rng = np.random.default_rng(31)
    sonuc = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        if m.sum() < 50:
            continue
        ii = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
        xg = float(xu.values[m][-1] / xu.values[m][0])
        siralar = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}: mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xg - 1):+.0f}%")
        for ad_v, kw in varyantlar(m).items():
            v, nstop, gstop = [], 0, []
            for sr in siralar:
                e, tr, pz = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=sr, **kw)
                v.append(e["deger"].iloc[-1] / BAS)
                ek_ = tr[~tr.neden.isin(["pahali (kar al)", "bilanco bozuldu", "takip eden stop"])]
                nstop += len(ek_); gstop += list(ek_.getiri)
            v = np.array(v)
            sonuc[(ad_d, ad_v)] = np.median(v)
            L.append(f"  {ad_v:40s} ortanca {100 * (np.median(v) - 1):+6.0f}% | ort {100 * (v.mean() - 1):+6.0f}% | en kotu {100 * (v.min() - 1):+5.0f}% | "
                     f"ek cikis/kosu {nstop / 15:4.1f}" + (f" (ort {np.mean(gstop):+.0f}%)" if gstop else ""))
            print(L[-1])
        L.append("")
    txt = "\n".join(L)
    (R / ("stop_uzun_sonuc.txt" if uzun else "stop_sonuc.txt")).write_text(txt, encoding="utf-8")
    print(txt)


def stop2_test(uzun=True):
    """24 Kas (Teoman: 'illa stop olmali; stop oldugu hisse duzeltirse tekrar girmeli; yerine daha sorunlu hisse alinip
    gideceği kaciriliyor olabilir; full nakit/hep hissede olmak da sorun'). Stop + YENIDEN GIRIS testi.
    Tetik: sabit -%15, -%20, IKARUS stop kirildi (zarardayken), endekse gore -%20.
    Yeniden giris: (a) cikis fiyatinin %10 ustu, (b) IKARUS AL sinyali geri geldi, (c) fiyat IKARUS stop cizgisinin ustune dondu ve cikis fiyatinin ustunde.
    Yer: 'tut' = stoplanan hissenin yeri en fazla 120 gun nakitte bekler (baska hisse alinmaz); 'serbest' = yerine yeni AL alinir, duzeltince bos yer varsa geri girer."""
    global UZUN
    UZUN = uzun
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    cols = list(C.columns)
    DS = pd.DataFrame(EKSTRA["DS"]).reindex(index=idx, columns=cols)
    rr = faiz_serisi(idx)
    donemler = [("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31")]
    if uzun:
        donemler = [("2014-17", "2014-06-01", "2017-12-31")] + donemler
    L = ["STOP + YENIDEN GIRIS TESTI (24 Kas 2026). Bugunku kurallarin uzerine. 5 hisse, 15 rastgele secim (her varyantta ayni diziler). Donem toplam getirisi %, ortanca kosu.", ""]
    rng = np.random.default_rng(41)
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        if m.sum() < 50:
            continue
        ds, sv, xv = DS.values[m], S.values[m], xu.values[m]
        xi = {d: k for k, d in enumerate(idx[m])}
        def tet_sabit(x):
            return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
        def tet_ikarus(i, j, p, gf, gt, gun):
            return "STOP IKARUS" if ds[i, j] <= -3.5 and p < gf else None
        def tet_endeks(i, j, p, gf, gt, gun):
            k0 = xi.get(gt)
            return "STOP endeks" if k0 is not None and (p / gf) / (xv[i] / xv[k0]) - 1 <= -0.20 else None
        TET = {"-%15": tet_sabit(0.15), "-%20": tet_sabit(0.20), "IKARUS stop (zararda)": tet_ikarus, "endekse gore -%20": tet_endeks}
        GG = {"fiyat cikisin %10 ustu": lambda i, j, p, cp, cg, gun: p >= cp * 1.10,
              "IKARUS AL geri geldi": lambda i, j, p, cp, cg, gun: sv[i, j] in ("AL cift tik", "AL tek tik"),
              "stop cizgisi ustu + cikis ustu": lambda i, j, p, cp, cg, gun: ds[i, j] > 0 and p > cp}
        V = {"YOK (bugunku)": {}}
        for tn, tf in TET.items():
            V[f"{tn} | geri girmez"] = {"ek_stop": tf}
            for gn, gf_ in GG.items():
                V[f"{tn} | {gn} | yer tut"] = {"ek_stop": tf, "geri_gir": gf_, "slot_tut": True}
                V[f"{tn} | {gn} | serbest"] = {"ek_stop": tf, "geri_gir": gf_, "slot_tut": False}
        ii = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
        siralar = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}: mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xv[-1] / xv[0] - 1):+.0f}%")
        for ad_v, kw in V.items():
            v, nst, ngg, nak = [], 0, 0, []
            for sr in siralar:
                e, tr, pz = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=sr, **kw)
                v.append(e["deger"].iloc[-1] / BAS)
                nst += int(tr.neden.str.startswith("STOP").sum())
                nak.append(float((e["nakit"] / e["deger"]).mean()))
            v = np.array(v)
            L.append(f"  {ad_v:58s} ortanca {100 * (np.median(v) - 1):+6.0f}% | en kotu {100 * (v.min() - 1):+6.0f}% | stop/kosu {nst / 15:4.1f} | nakit %{100 * np.mean(nak):.0f}")
            print(L[-1])
        L.append("")
    txt = "\n".join(L)
    (R / "stop2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def opt_test():
    """24 Kas (Teoman: 'basla, 4'u de kat'). Canli kural = zarar stopu -%20 + yer tut 120 gun + satisin %10 ustunde geri gir.
    1) saglamlik: hisse sayisi 3/5/7/10 (stoplu ve stopsuz), stop -%18/-%22, geri giris %5/%15
    2) takip eden stoptan sonra da geri giris
    3) kar al esigi P 85/90/95
    4) pozisyon buyuklugu: cok ucuza (P<=5) / cift tike 1.4 pay. 2014-2026 uzun veri, 15 rastgele secim."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    rr = faiz_serisi(idx)
    donemler = [("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31")]
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    def geri_x(x):
        return lambda i, j, p, cp, cg, gun: p >= cp * (1 + x)
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": geri_x(0.10), "slot_tut": True}
    V = {"CANLI (stop -20, geri +10, yer tut)": dict(CANLI), "stopsuz (eski)": {}}
    for n in (3, 7, 10):
        V[f"{n} hisse CANLI"] = {**CANLI, "N": n}
        V[f"{n} hisse stopsuz"] = {"N": n}
    V["stop -%18"] = {**CANLI, "ek_stop": stop_x(0.18)}
    V["stop -%22"] = {**CANLI, "ek_stop": stop_x(0.22)}
    V["geri giris +%5"] = {**CANLI, "geri_gir": geri_x(0.05)}
    V["geri giris +%15"] = {**CANLI, "geri_gir": geri_x(0.15)}
    V["+ takip eden stop sonrasi da geri gir"] = {**CANLI, "iz_geri": True}
    V["kar al P>=85"] = {**CANLI, "karal": 85}
    V["kar al P>=95"] = {**CANLI, "karal": 95}
    V["boyut: P<=5'e 1.4 pay"] = {**CANLI, "boyut": "ucuz"}
    V["boyut: cift tike 1.4 pay"] = {**CANLI, "boyut": "tik"}
    L = ["OPTIMIZASYON TESTI (24 Kas 2026). Uzun veri, 15 rastgele secim (ayni diziler). Donem toplam getirisi %, ortanca kosu (en kotu kosu).", ""]
    rng = np.random.default_rng(51)
    tablo = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        ii = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii[1:]] * np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0))
        siralar = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}: mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xu.values[m][-1] / xu.values[m][0] - 1):+.0f}%")
        for ad_v, kw in V.items():
            kw = dict(kw); N = kw.pop("N", 5); karal = kw.pop("karal", 90)
            v, nak = [], []
            for sr in siralar:
                e, tr, pz = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, iz=(0.20, 0.15), karal=karal, sira=sr, **kw)
                v.append(e["deger"].iloc[-1] / BAS); nak.append(float((e["nakit"] / e["deger"]).mean()))
            v = np.array(v)
            tablo[(ad_v, ad_d)] = (np.median(v), v.min())
            L.append(f"  {ad_v:40s} ortanca {100 * (np.median(v) - 1):+6.0f}% (en kotu {100 * (v.min() - 1):+5.0f}%) | nakit %{100 * np.mean(nak):.0f}")
            print(L[-1])
        L.append("")
    # carpim (uc donem art arda, ortancalar): kaba toplam
    L.append("KABA TOPLAM (uc donem ortancalari carpimi, x kat) ve en kotu kosular carpimi:")
    for ad_v in V:
        c = np.prod([tablo[(ad_v, d)][0] for d, *_ in donemler]); w = np.prod([tablo[(ad_v, d)][1] for d, *_ in donemler])
        L.append(f"  {ad_v:40s} x{c:6.1f} | en kotu x{w:6.1f}")
    txt = "\n".join(L)
    (R / "opt_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def _sektor_haritasi():
    """24 Kas: TradingView sektoru; Finance ayrica GYO/holding/sigorta/faktoring/araci kurum/banka-diger."""
    b = D.bist_list()
    g = dict(zip(b.ticker, b.sektor.fillna("?")))
    for ad, ts in grup_listesi().items():
        for t in ts:
            g[t] = ad
    return g


def secim2_test():
    """24 Kas (Teoman onay). AL adaylari arasindan HANGISI alinsin? Canli kural (stop -20, geri +10, yer tut, kar al 90,
    iz 20/15), 5 hisse, 2014-2026 uzun veri.
    A) Aday kalitesi: AL'a giris gunlerinde olcut siralamasi (o gunku tum hisseler icinde yuzdelik) ile sonraki 60/120 islem
       gunu BIST100'e gore getiri arasindaki iliski (dilimler + sira korelasyonu), iki donemde ayri.
    B) Portfoy: olcute gore 'yumusak' egilim (yuzdelik + 0.5 x rastgele, 15 kosu) ve 'kati' sira (1 kosu); sektor siniri."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    UZUN = False
    rr = faiz_serisi(idx)
    cols = list(C.columns)
    def hamdf(k):
        return pd.DataFrame({t: pd.Series(ham[t][k], index=ham[t][0]).reindex(idx) for t in cols if t in ham}).reindex(columns=cols)
    VOL = hamdf(10)
    ret = C.pct_change(fill_method=None)
    K = {
        "temel puan (v3) yuksek": VR.where(VR >= 0),
        "ucuz (P dusuk)": -PC,
        "cift tik": TK.astype(float),
        "momentum 6 ay yuksek": C / C.shift(120) - 1,
        "momentum 6 ay dusuk": -(C / C.shift(120) - 1),
        "son 1 ay dusen (geri donus)": -(C / C.shift(20) - 1),
        "son 1 ay guclu": C / C.shift(20) - 1,
        "1 yillik zirveye yakin": C / C.rolling(250, min_periods=120).max(),
        "1 yillik zirveden uzak": -(C / C.rolling(250, min_periods=120).max()),
        "dusuk oynaklik": -ret.rolling(60, min_periods=30).std(),
        "yuksek oynaklik": ret.rolling(60, min_periods=30).std(),
        "yuksek hacim": VOL,
        "dusuk hacim": -VOL,
    }
    RK = {a: k.rank(axis=1, pct=True) for a, k in K.items()}
    RK["karma: temel + ucuz + 6ay momentum"] = (RK["temel puan (v3) yuksek"].fillna(0.5) + RK["ucuz (P dusuk)"].fillna(0.5)
                                              + RK["momentum 6 ay yuksek"].fillna(0.5)) / 3
    RK["karma: temel + ucuz"] = (RK["temel puan (v3) yuksek"].fillna(0.5) + RK["ucuz (P dusuk)"].fillna(0.5)) / 2
    L = ["HISSE SECIM SIRASI TESTI 2 (24 Kas 2026). Uzun veri 2014-2026, canli kural, 5 hisse.", ""]
    # ---------- A) aday kalitesi ----------
    Sv = S.values
    al = np.isin(Sv, ["AL cift tik", "AL tek tik"])
    onc = np.vstack([np.zeros((1, al.shape[1]), bool), al[:-1]])
    giris = al & ~onc
    Cv = C.values; xv = xu.values
    def ileri(h):
        f = np.full(Cv.shape, np.nan)
        f[:-h - 1] = Cv[h + 1:] / Cv[1:-h] - 1
        fx = np.full(len(xv), np.nan); fx[:-h - 1] = xv[h + 1:] / xv[1:-h] - 1
        return f - fx[:, None]
    F = {h: ileri(h) for h in (60, 120)}
    ii, jj = np.nonzero(giris)
    L.append(f"A) ADAY KALITESI: AL'a giris olayi {len(ii)} adet. Olcut dilimine gore sonraki getiri (BIST100'e gore, ortanca %).")
    L.append("   D1 = olcutte en dusuk %20, D5 = en yuksek %20 (o gunku TUM hisseler icinde). rho = sira korelasyonu.")
    don = [("2014-20", idx < "2021-01-01"), ("2021-26", idx >= "2021-01-01")]
    for h in (60, 120):
        L.append(f"  -- {h} islem gunu sonrasi --")
        L.append(f"  {'olcut':38s}" + "".join(f"{d:>36s}" for d, _ in don))
        L.append(f"  {'':38s}" + "  D1   D2   D3   D4   D5   rho  n  " * 2)
        for a, R_ in RK.items():
            rv = R_.values
            satir = f"  {a:38s}"
            for d, mk in don:
                sel = mk[ii]
                x = rv[ii[sel], jj[sel]]; y = F[h][ii[sel], jj[sel]]
                ok = ~np.isnan(x) & ~np.isnan(y)
                x, y = x[ok], y[ok]
                if len(x) < 50:
                    satir += " " * 36; continue
                q = np.clip((x * 5).astype(int), 0, 4)
                med = [np.median(y[q == k]) * 100 if (q == k).sum() >= 5 else np.nan for k in range(5)]
                rho = float(pd.Series(x).rank().corr(pd.Series(y).rank()))
                satir += "".join(f"{v:+5.0f}" for v in med) + f" {rho:+5.2f} {len(x):4d}"
            L.append(satir)
            print(satir)
    L.append("")
    # ---------- B) portfoy ----------
    grup = _sektor_haritasi()
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    donemler = [("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31")]
    V = [("RASTGELE (canli, karsilastirma)", None, "rnd", {}),
         ("site sirasi (cift tik once, sonra temel)", None, "site", {}),
         ("sektor siniri: ayni sektorden en fazla 1", None, "rnd", {"grup": grup, "grup_max": 1}),
         ("sektor siniri: ayni sektorden en fazla 2", None, "rnd", {"grup": grup, "grup_max": 2})]
    for a in RK:
        V.append((a, a, "yumusak", {}))
    tablo = {}
    rng = np.random.default_rng(61)
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        ii_ = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii_[1:]] * np.diff(idx.values[ii_]).astype("timedelta64[D]").astype(float) / 365.0))
        U = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}: mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xu.values[m][-1] / xu.values[m][0] - 1):+.0f}%")
        for ad_v, a, tip, kw in V:
            def kos(sr):
                e, _, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=sr, **CANLI, **kw)
                return e["deger"].iloc[-1] / BAS
            if tip == "site":
                v = np.array([kos(None)]); kati = v[0]
            elif tip == "rnd":
                v = np.array([kos(u) for u in U]); kati = np.nan
            else:
                rv = np.nan_to_num(RK[a].values[m], nan=0.0)
                v = np.array([kos(rv + 0.5 * u) for u in U]); kati = kos(rv + 1e-6 * U[0])
            tablo[(ad_v, ad_d)] = (np.median(v), v.min(), kati)
            L.append(f"  {ad_v:40s} ortanca {100 * (np.median(v) - 1):+6.0f}% (en kotu {100 * (v.min() - 1):+5.0f}%)"
                     + ("" if np.isnan(kati) else f" | kati sira {100 * (kati - 1):+6.0f}%"))
            print(L[-1])
        L.append("")
    L.append("KABA TOPLAM (uc donem carpimi): yumusak egilim ortancasi | en kotu kosular | kati sira")
    for ad_v, *_ in V:
        c = np.prod([tablo[(ad_v, d)][0] for d, *_ in donemler]); w = np.prod([tablo[(ad_v, d)][1] for d, *_ in donemler])
        k = np.prod([tablo[(ad_v, d)][2] for d, *_ in donemler])
        L.append(f"  {ad_v:40s} x{c:6.1f} | en kotu x{w:6.1f}" + ("" if np.isnan(k) else f" | kati x{k:6.1f}"))
    txt = "\n".join(L)
    (R / "secim2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def secim3_test():
    """24 Kas: secim2'de 'dusuk hacim' one cikti. Saglamlik: (1) yil yil (her yil ayri baslar), rastgele vs dusuk hacim,
    3 tohum x 15 kosu; (2) likidite esigi 3 kat (en sig hisseler aday olamaz) altinda ayni karsilastirma;
    (3) hacim yerine 'devir hizi' (hacim / piyasa degeri) dusuk; (4) dusuk hacim kati sira."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    UZUN = False
    rr = faiz_serisi(idx)
    cols = list(C.columns)
    VOL = pd.DataFrame({t: pd.Series(ham[t][10], index=ham[t][0]).reindex(idx) for t in cols if t in ham}).reindex(columns=cols)
    RH = (-VOL).rank(axis=1, pct=True)
    b = D.bist_list()
    mc = dict(zip(b.ticker, b.mcap))
    # devir hizi ~ 20g hacim / (bugunku piyasa degeri x fiyat orani): sermaye degisimini yok sayar (yaklasik)
    MC = pd.DataFrame({t: C[t] / C[t].dropna().iloc[-1] * mc[t] for t in cols if t in mc and C[t].notna().any() and mc[t] == mc[t]}).reindex(columns=cols)
    RD = (-(VOL / MC)).rank(axis=1, pct=True)
    m3g = m3.copy(); m3g.index = m3g.index + pd.offsets.MonthBegin(1)
    m3_ref = float(m3[m3.index <= pd.Timestamp("2021-01-01")].iloc[-1])
    esik = 5e6 * np.minimum(1.0, m3g.reindex(idx, method="ffill").values / m3_ref)
    VOLv = VOL.values; cj = {t: j for j, t in enumerate(cols)}
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    rng = np.random.default_rng(71)
    L = ["SECIM 3: DUSUK HACIM SAGLAMLIK (24 Kas 2026). Canli kural, 5 hisse, 45 kosu (3 tohum x 15).", ""]
    def kos(m, sr, haric=None):
        e, _, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=sr, haric=haric, **CANLI)
        return e["deger"].iloc[-1] / BAS
    def blok(m, haric_fn=None):
        o = np.flatnonzero(m)[0]
        h = None if haric_fn is None else (lambda i, t: haric_fn(o + i, t))
        U = [rng.random(C[m].shape) for _ in range(45)]
        r_ = np.array([kos(m, u, h) for u in U])
        hv = np.nan_to_num(RH.values[m], nan=0.0)
        d_ = np.array([kos(m, hv + 0.5 * u, h) for u in U])
        dv = np.nan_to_num(RD.values[m], nan=0.0)
        dd = np.array([kos(m, dv + 0.5 * u, h) for u in U[:15]])
        k_ = kos(m, hv + 1e-6 * U[0], h)
        return r_, d_, dd, k_
    L.append("1) YIL YIL (her yil 100.000 TL ile ayri). Ortanca % | dusuk hacim rastgeleyi gecen kosu orani (ayni rastgele dizi ile)")
    L.append(f"  {'yil':6s}{'rastgele':>10s}{'dus.hacim':>11s}{'kati':>8s}{'dus.devir':>11s}{'gecen':>8s}")
    kazan = 0; yil_n = 0
    for y in range(2015, 2027):
        m = idx.year == y
        if m.sum() < 60:
            continue
        r_, d_, dd, k_ = blok(m)
        gec = float((d_ > r_).mean())
        kazan += np.median(d_) > np.median(r_); yil_n += 1
        L.append(f"  {y:<6d}{100 * (np.median(r_) - 1):+10.0f}{100 * (np.median(d_) - 1):+11.0f}{100 * (k_ - 1):+8.0f}{100 * (np.median(dd) - 1):+11.0f}{100 * gec:7.0f}%")
        print(L[-1])
    L.append(f"  -> dusuk hacim {kazan}/{yil_n} yilda rastgeleden iyi (ortanca).\n")
    L.append("2) DONEMLER, normal esik ve 3 KAT likidite esigi (en sig hisseler aday olamaz). Ortanca % (en kotu %)")
    def sig3(i, t):
        v = VOLv[i, cj[t]]
        return not (v == v) or v < 3 * esik[i]
    for ad_d, b0, b1 in [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31")]:
        m = (idx >= b0) & (idx <= b1)
        for et, hf in (("normal esik", None), ("3 kat esik", sig3)):
            r_, d_, dd, k_ = blok(m, hf)
            L.append(f"  {ad_d} {et:12s} rastgele {100 * (np.median(r_) - 1):+6.0f} ({100 * (r_.min() - 1):+5.0f}) | dusuk hacim {100 * (np.median(d_) - 1):+6.0f} ({100 * (d_.min() - 1):+5.0f})"
                     f" | kati {100 * (k_ - 1):+6.0f} | dusuk devir {100 * (np.median(dd) - 1):+6.0f} | dusuk hacim gecen kosu %{100 * (d_ > r_).mean():.0f}")
            print(L[-1])
    txt = "\n".join(L)
    (R / "secim3_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def reel_faiz(idx):
    """Gun gun reel faiz = politika faizi - yillik TUFE. TUFE bir ay gecikmeli (ayin 3'unde aciklanir)."""
    fz = pd.Series({pd.Timestamp(d): v for d, v in FAIZ}).sort_index()
    fzg = fz.reindex(fz.index.union(idx)).ffill().reindex(idx)
    tufe = D.tufe(update=False)
    ty = (tufe / tufe.shift(12) - 1) * 100
    ty.index = ty.index + pd.offsets.MonthBegin(1) + pd.Timedelta(days=3)
    tyg = ty.reindex(ty.index.union(idx)).ffill().reindex(idx)
    return (fzg - tyg).values


def rejim2_test():
    """24 Kas (Teoman 'baslayalim'): siki para doneminde (reel faiz > 0) hangi AL'lar kaybettiriyor?
    A) canli kuralla 2015-2026 tek parca 15 rastgele kosunun ISLEMLERI; giris anindaki ozelliklere gore, rejime gore,
       islemin getirisi - ayni surenin mevduati. Siki donem ayrica bolumlere (episod) ayrilir: tutarlilik.
    B) yalniz SIKI rejimde devreye giren kurallar, portfoy (3 donem x 15 kosu)."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    UZUN = False
    rr = faiz_serisi(idx)
    reel = reel_faiz(idx)
    siki = np.nan_to_num(reel, nan=-1) > 0
    cols = list(C.columns); cj = {t: j for j, t in enumerate(cols)}
    # siki bolumler
    ep = []; bas = None
    for i in range(len(idx)):
        if siki[i] and bas is None:
            bas = i
        if (not siki[i] or i == len(idx) - 1) and bas is not None:
            if i - bas > 40:
                ep.append((idx[bas], idx[i]))
            bas = None
    L = ["SIKI PARA DONEMI TESTI (24 Kas 2026). reel faiz = politika faizi - yillik TUFE (1 ay gecikmeli). Canli kural, 5 hisse.",
         "Siki bolumler: " + "; ".join(f"{a:%Y-%m}..{b:%Y-%m}" for a, b in ep), ""]
    def ep_ad(g):
        for a, b in ep:
            if a <= g <= b:
                return f"{a:%y%m}-{b:%y%m}"
        return "gevsek"
    VOL = pd.DataFrame({t: pd.Series(ham[t][10], index=ham[t][0]).reindex(idx) for t in cols if t in ham}).reindex(columns=cols)
    RH = VOL.rank(axis=1, pct=True).values
    MOM = (C / C.shift(120) - 1).values
    O20 = (C / C.shift(20) - 1).values
    xs = pd.Series(xu.values, index=idx)
    TREND = (xs > xs.rolling(200, min_periods=150).mean()).values
    EKv = pd.DataFrame(EKSTRA["EK"]).reindex(index=idx, columns=cols).values if "EK" in EKSTRA else None
    GR = grup_listesi()
    grp = lambda t: next((g for g, v in GR.items() if t in v), "diger")
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    # ---------- A) islemler ----------
    m = idx >= "2015-01-01"
    o = np.flatnonzero(m)[0]
    rng = np.random.default_rng(81)
    isl = []
    for k in range(15):
        e, tr, pz = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=rng.random(C[m].shape), **CANLI)
        isl += [x for x in tr.itertuples(index=False, name=None)]
        for t, (a_, gf, gt) in pz.items():
            cf = C[t][m].dropna().iloc[-1]
            isl.append((t, gt, idx[-1], gf, cf, 100 * (cf * (1 - MAL) / (gf * (1 + MAL)) - 1), "donem sonu elde"))
    T_ = pd.DataFrame(isl, columns=["t", "giris", "cikis", "gf", "cf", "getiri", "neden"])
    pos = {d: i for i, d in enumerate(idx)}
    gi = T_.giris.map(pos).values; ci = T_.cikis.map(pos).values
    karar = np.maximum(gi - 1, 0)
    cum = np.concatenate([[1.0], np.cumprod(1 + rr[1:] * np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0)])
    T_["mevduat"] = 100 * (cum[ci] / cum[gi] - 1)
    T_["endeks"] = 100 * (xu.values[ci] / xu.values[gi] - 1)
    T_["fazla_mev"] = 100 * ((1 + T_.getiri / 100) / (1 + T_.mevduat / 100) - 1)
    T_["gun"] = (ci - gi)
    T_["rejim"] = np.where(siki[karar], "SIKI", "GEVSEK")
    T_["bolum"] = [ep_ad(idx[k]) for k in karar]
    jj = T_.t.map(cj).values
    T_["P"] = PC.values[karar, jj]; T_["v3"] = VR.values[karar, jj]; T_["tik"] = TK.values[karar, jj]
    T_["mom6"] = MOM[karar, jj]; T_["ay1"] = O20[karar, jj]; T_["hacim_r"] = RH[karar, jj]
    T_["trend"] = TREND[karar]; T_["grup"] = T_.t.map(grp)
    T_["reel"] = reel[karar]
    if EKv is not None:
        T_["eksik"] = EKv[karar, jj]
    T_.to_csv(R / "rejim2_islemler.csv", index=False)
    def satir(ad, g):
        if len(g) < 15:
            return f"  {ad:34s} n {len(g):4d}"
        return (f"  {ad:34s} n {len(g):4d} | getiri ort {g.getiri.clip(-60, 200).mean():+6.1f} | mevduata gore ortanca {g.fazla_mev.median():+6.1f} ort {g.fazla_mev.clip(-80, 200).mean():+6.1f}"
                f" | mevduati gecen %{100 * (g.fazla_mev > 0).mean():3.0f} | ort gun {g.gun.mean():4.0f}")
    L.append(f"A) ISLEMLER (15 kosu, 2015-2026 tek parca; {len(T_)} islem). Getiri %, 'mevduata gore' = islem suresince mevduata gore fazla %.")
    for rj in ("GEVSEK", "SIKI"):
        X = T_[T_.rejim == rj]
        L.append(f"\n== {rj} rejimde alinanlar ==")
        L.append(satir("TUMU", X))
        for b_, g in X.groupby("bolum"):
            if rj == "SIKI":
                L.append(satir(f"bolum {b_}", g))
        kos = [("cikis: " + n_, X.neden == n_) for n_ in sorted(X.neden.unique())]
        kos += [("P <= 5", X.P <= 5), ("P 5-20", X.P > 5),
                ("v3 >= 0.9", X.v3 >= 0.9), ("v3 0.8-0.9", X.v3 < 0.9),
                ("cift tik", X.tik >= 2), ("tek tik", X.tik < 2),
                ("6 ay momentum > 0", X.mom6 > 0), ("6 ay momentum <= 0", X.mom6 <= 0),
                ("son 1 ay > 0", X.ay1 > 0), ("son 1 ay <= 0", X.ay1 <= 0),
                ("hacim ust yari", X.hacim_r >= 0.5), ("hacim alt yari", X.hacim_r < 0.5),
                ("endeks 200g ortalama ustunde", X.trend), ("endeks 200g ortalama altinda", ~X.trend)]
        if "eksik" in X:
            kos += [("IKARUS eksik = 0", X.eksik == 0), ("IKARUS eksik >= 1", X.eksik >= 1)]
        kos += [(f"grup {g_}", X.grup == g_) for g_ in sorted(X.grup.unique())]
        if rj == "SIKI":
            kos += [("reel faiz 0-5", X.reel <= 5), ("reel faiz > 5", X.reel > 5)]
        for ad, mk in kos:
            L.append(satir(ad, X[mk]))
            if rj == "SIKI" and not ad.startswith("cikis"):
                # bolum bolum ayni kosul (tutarlilik)
                parca = []
                for b_, g in X[mk].groupby("bolum"):
                    if len(g) >= 10:
                        parca.append(f"{b_}: {g.fazla_mev.median():+.0f} (n{len(g)})")
                L.append("      bolumlerde ortanca: " + " | ".join(parca))
    L.append("")
    # ---------- B) portfoy: yalniz siki rejimde devreye giren kurallar ----------
    VRv = VR.values; PCv = PC.values; TKv = TK.values; GRv = {t: grp(t) for t in cols}
    def h_(f):
        return lambda o_: (lambda i, t: siki[o_ + i] and f(o_ + i, cj[t], t))
    def stop_rj(x):
        def f(i, j, p, gf, gt, gun):
            x_ = x if siki[o_glob[0] + i] else 0.20
            return f"STOP zarar {int(100 * x_)}" if p <= gf * (1 - x_) else None
        return f
    o_glob = [0]
    V = [("CANLI (karsilastirma)", {}, None),
         ("SIKI: yalniz P <= 5 al", {}, h_(lambda i, j, t: not PCv[i, j] <= 5)),
         ("SIKI: yalniz cift tik al", {}, h_(lambda i, j, t: TKv[i, j] < 2)),
         ("SIKI: GYO ve araci kurum alma", {}, h_(lambda i, j, t: GRv[t] in ("GYO", "ARACI KURUM"))),
         ("SIKI: v3 >= 0.9 alma", {}, h_(lambda i, j, t: VRv[i, j] >= 0.9)),
         ("SIKI: endeks 200g altindaysa alma", {}, h_(lambda i, j, t: not TREND[i])),
         ("SIKI: 6 ay momentum <= 0 alma", {}, h_(lambda i, j, t: not MOM[i, j] > 0)),
         ("SIKI: zarar stopu -%15", {"ek_stop": stop_rj(0.15)}, None),
         ("SIKI: kar al P >= 80", {"karal_rj": 80}, None),
         ("SIKI: kar al P >= 95", {"karal_rj": 95}, None)]
    donemler = [("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31")]
    L.append("B) PORTFOY: yalniz SIKI rejimde devreye giren kurallar (gevsekte canli kural). 15 kosu ortancasi % (en kotu).")
    tablo = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        o_ = np.flatnonzero(m)[0]; o_glob[0] = o_
        ii_ = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii_[1:]] * np.diff(idx.values[ii_]).astype("timedelta64[D]").astype(float) / 365.0))
        U = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}: mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xu.values[m][-1] / xu.values[m][0] - 1):+.0f}% | siki gun payi %{100 * siki[m].mean():.0f}")
        for ad_v, kw, hf in V:
            kw = {**CANLI, **kw}
            ka = kw.pop("karal_rj", None)
            karal = 90 if ka is None else np.where(siki[m], ka, 90)
            v = np.array([sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=karal, sira=u,
                              haric=None if hf is None else hf(o_), **kw)[0]["deger"].iloc[-1] / BAS for u in U])
            tablo[(ad_v, ad_d)] = (np.median(v), v.min())
            L.append(f"  {ad_v:38s} ortanca {100 * (np.median(v) - 1):+6.0f}% (en kotu {100 * (v.min() - 1):+5.0f}%)")
            print(L[-1])
        L.append("")
    L.append("KABA TOPLAM (uc donem carpimi) | en kotu kosular:")
    for ad_v, *_ in V:
        c = np.prod([tablo[(ad_v, d)][0] for d, *_ in donemler]); w = np.prod([tablo[(ad_v, d)][1] for d, *_ in donemler])
        L.append(f"  {ad_v:38s} x{c:6.1f} | en kotu x{w:6.1f} | 2025-26 {100 * (tablo[(ad_v, '2025-26')][0] - 1):+.0f}%")
    txt = "\n".join(L)
    (R / "rejim2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def cok_kat_test():
    """24 Kas (Teoman: 'potansiyelli etiketi belirli standartlari karsilayana verilmeli, test edilmeli').
    ONCEDEN SABITLENEN TEST (sonuca bakarak degistirilmedi). Kaynak: Yartseva (2025) 'The Alchemy of Multibagger Stocks'.
    Gozlem: sanayi bilanco olaylari 2014-2024 (giris = yayin sonrasi ilk gun), likidite esigi (M3'e gore).
    BASARI: 2 yil (504 islem gunu) sonra hisse / BIST100 >= 2 (endeksi en az 2 kat gecmek). Ek: 2 yil icinde nominal en az 3 kat (en yuksek kapanis).
    SARTLAR (her donemin kesitinde siralama):
      K1 kucuk: firma degeri (PD + net borc) alt %40   K2 nakit: serbest nakit akisi / PD > 0 ve ust %40
      K3 ucuz: PD/DD alt %40 (> 0)                      K4 karli: FAVOK > 0 ve ROE > 0
      K5 yatirim disiplini: yillik varlik buyumesi <= yillik FAVOK buyumesi (gecen yil FAVOK > 0)
      K6 dibe yakin: fiyat 12 aylik (252g) en dusuk-en yuksek araliginin alt %30'unda
    POTANSIYEL = K4 zorunlu ve 6 sartin en az 5'i.
    KABUL: potansiyelde basari olasiligi tabanin >= 1.5 kati, 2014-17 / 2018-20 / 2021-24 donemlerinin HER BIRINDE ve
           SIKI/GEVSEK rejimlerin her birinde; ortalama goreli getiri tabandan iyi."""
    global UZUN
    from . import firsat_bt as FB
    from . import temel as _T
    UZUN = True
    G = _T.gecmis_birlesik()
    m3 = D.m3()
    O = B.olaylar(G, m3)
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    UZUN = False
    xu = _xu_duzelt(D.xu100(start="2013-01-01"))
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    Vx = pd.DataFrame({t: (df["close"] * df["volume"]).rolling(20).mean() for t, df in px.items()}).reindex(Cx.index)
    gun = Cx.index
    X = xu.reindex(gun).ffill()
    H = 504
    rel = (Cx.shift(-H) / Cx).div(X.shift(-H) / X, axis=0)
    mx3 = Cx[::-1].rolling(H, min_periods=H // 2).max()[::-1].shift(-1) / Cx
    lo, hi = Cx.rolling(252, min_periods=200).min(), Cx.rolling(252, min_periods=200).max()
    konum = (Cx - lo) / (hi - lo)
    m3g = m3.copy(); m3g.index = m3g.index + pd.offsets.MonthBegin(1)
    m3_ref = float(m3[m3.index <= pd.Timestamp("2021-01-01")].iloc[-1])
    esik = pd.Series(5e6 * np.minimum(1.0, m3g.reindex(gun, method="ffill").values / m3_ref), index=gun)
    reel = pd.Series(reel_faiz(gun), index=gun)
    A = A.copy()
    A["giris"] = pd.to_datetime(A["giris"])
    A = A[A.giris.isin(gun) & A.t.isin(Cx.columns) & (A.get("tip", "sanayi") == "sanayi")]
    A = A[(A.giris >= "2014-06-01") & (A.giris <= gun[-H - 1])]
    def at(df, t, g):
        try:
            return float(df.at[g, t])
        except Exception:
            return np.nan
    num = lambda c: pd.to_numeric(A[c], errors="coerce") if c in A else pd.Series(np.nan, index=A.index)
    A["vol"] = [at(Vx, t, g) for t, g in zip(A.t, A.giris)]
    A = A[A.vol > A.giris.map(esik)].copy()
    num = lambda c: pd.to_numeric(A[c], errors="coerce") if c in A else pd.Series(np.nan, index=A.index)
    A["rel"] = [at(rel, t, g) for t, g in zip(A.t, A.giris)]
    A["mx"] = [at(mx3, t, g) for t, g in zip(A.t, A.giris)]
    A["konum"] = [at(konum, t, g) for t, g in zip(A.t, A.giris)]
    A = A[A.rel.notna()].copy()
    num = lambda c: pd.to_numeric(A[c], errors="coerce") if c in A else pd.Series(np.nan, index=A.index)
    mcap = num("pddd") * num("oz")
    fd = mcap + num("netborc").fillna(0)
    A["fd"] = fd
    A["fcf_y"] = num("sna_ttm") / mcap
    # gecen yilin ayni donemi varlik
    A["donem_s"] = A["donem"].astype(str)
    vmap = {(t, d): v for t, d, v in zip(A.t, A.donem_s, num("varlik"))}
    onceki = lambda d: f"{int(d[:4]) - 1}{d[4:]}"
    A["varlik1"] = [vmap.get((t, onceki(d)), np.nan) for t, d in zip(A.t, A.donem_s)]
    vb = num("varlik") / A["varlik1"] - 1
    f0, f1 = num("favok_ttm"), num("favok1_ttm")
    fb = np.where(f1 > 0, f0 / f1 - 1, np.nan)
    rk = lambda s: s.groupby(A["donem_s"]).rank(pct=True)
    K = pd.DataFrame(index=A.index)
    K["K1 kucuk"] = rk(A.fd.where(A.fd > 0)) <= 0.4
    K["K2 nakit"] = (A.fcf_y > 0) & (rk(A.fcf_y) >= 0.6)
    K["K3 ucuz PD/DD"] = (num("pddd") > 0) & (rk(num("pddd").where(num("pddd") > 0)) <= 0.4)
    K["K4 karli"] = (f0 > 0) & (num("roe") > 0)
    K["K5 yatirim disiplini"] = pd.Series(np.where(np.isnan(fb) | vb.isna(), False, vb <= fb), index=A.index)
    K["K6 dibe yakin"] = A.konum <= 0.3
    A["skor"] = K.sum(axis=1)
    A["pot"] = K["K4 karli"] & (A.skor >= 5)
    A["basari"] = A.rel >= 2
    A["kat3"] = A.mx >= 3
    A["donem_g"] = pd.cut(A.giris.dt.year, [2013, 2017, 2020, 2024], labels=["2014-17", "2018-20", "2021-24"])
    A["rejim"] = np.where(A.giris.map(reel) > 0, "SIKI", "GEVSEK")
    v3r = rk(num("v3"))
    L = ["COK KATLI HISSE TESTI (24 Kas 2026) — onceden sabitlenen tanim (docstring). Yartseva (2025) sartlari, BIST sanayi.",
         "Not: veri yalniz bugun borsada olan hisseleri kapsiyor (batip cikanlar yok) -> kucuk/ucuz hisseler lehine hafif yanli.", "",
         f"Gozlem {len(A)} bilanco olayi, {A.t.nunique()} hisse. TABAN: 2 yilda endeksi 2 kat gecen %{100 * A.basari.mean():.1f} | "
         f"2 yilda nominal 3 kat %{100 * A.kat3.mean():.1f} | goreli getiri ortanca x{A.rel.median():.2f}", ""]
    def sat(ad, g, taban=None):
        if len(g) < 20:
            return f"  {ad:30s} n {len(g):5d}"
        p = g.basari.mean(); oran = "" if taban is None or taban == 0 else f" ({p / taban:.1f} kat)"
        return (f"  {ad:30s} n {len(g):5d} | endeksi 2x gecen %{100 * p:5.1f}{oran} | nominal 3x %{100 * g.kat3.mean():5.1f}"
                f" | goreli ortanca x{g.rel.median():.2f} ort x{g.rel.clip(0, 10).mean():.2f} | endeksin gerisinde kalan %{100 * (g.rel < 1).mean():.0f}")
    tb = A.basari.mean()
    L.append("1) TEK TEK SARTLAR (bilgi; secim icin kullanilmadi)")
    for c in K.columns:
        L.append(sat(c, A[K[c]], tb))
    L.append("\n2) KAC SART SAGLANIYOR")
    for s_ in range(7):
        L.append(sat(f"{s_} sart", A[A.skor == s_], tb))
    L.append("\n3) POTANSIYEL (K4 zorunlu + en az 5/6) — KABUL TESTI")
    L.append(sat("TABAN (hepsi)", A, None))
    L.append(sat("POTANSIYEL", A[A.pot], tb))
    ok = []
    for ad, kol in (("donem", "donem_g"), ("rejim", "rejim")):
        for k_, g in A.groupby(kol, observed=True):
            t_ = g.basari.mean(); p_ = g[g.pot]
            L.append(f"  {ad} {k_}: taban %{100 * t_:.1f} (ort x{g.rel.clip(0, 10).mean():.2f}) | " + sat("potansiyel", p_, t_).strip())
            if len(p_) >= 20:
                ok.append(p_.basari.mean() >= 1.5 * t_ and p_.rel.clip(0, 10).mean() > g.rel.clip(0, 10).mean())
            else:
                ok.append(False)
    L.append(f"  -> KABUL SARTI: {'SAGLANDI' if all(ok) else 'SAGLANMADI'} ({sum(ok)}/{len(ok)} alt grup)")
    L.append("\n4) SISTEMIN ADAYLARI ICINDE (v3 ust %20): potansiyel ek bilgi veriyor mu?")
    S2 = A[v3r >= 0.8]
    L.append(sat("v3 ust %20", S2, tb))
    L.append(sat("v3 ust %20 + POTANSIYEL", S2[S2.pot], S2.basari.mean()))
    L.append(sat("v3 ust %20, potansiyel DEGIL", S2[~S2.pot], S2.basari.mean()))
    txt = "\n".join(L)
    (R / "cok_kat_sonuc.txt").write_text(txt, encoding="utf-8")
    A[["t", "donem_s", "giris", "rel", "mx", "skor", "pot"] + []].join(K).to_csv(R / "cok_kat_olaylar.csv.gz", index=False, compression="gzip")
    print(txt)


def _xu_df(start="2013-01-01"):
    """BIST100 gunluk OHLCV (IKARUS motoru icin). 2020 bolunmesi tum fiyat kolonlarina uygulanir."""
    import yfinance as yf
    raw = yf.download("XU100.IS", start=start, auto_adjust=True, progress=False)
    if isinstance(raw.columns, pd.MultiIndex):
        raw = raw.droplevel(1, axis=1)
    df = D._norm(raw).copy()
    r = df["close"] / df["close"].shift(1)
    for t in r[r < 0.05].index:
        for c in ("open", "high", "low", "close"):
            if c in df:
                df.loc[df.index < t, c] = df.loc[df.index < t, c] / 100.0
    if "volume" not in df or df["volume"].fillna(0).sum() == 0:
        df["volume"] = 1.0
    df["volume"] = df["volume"].fillna(0).replace(0, np.nan).ffill().fillna(1.0)
    return df


def endeks_test():
    """24 Kas (Teoman: 'endeks sictiginda komple nakit, toparlayana kadar; alarm versin, karar kisinin').
    ONCEDEN SABITLENEN TEST. Canli kural (stop -20, geri +10, yer tut, kar al 90, iz 20/15), 5 hisse, 15 rastgele kosu.
    Endeks disi gunlerde: elde ne varsa ertesi gun satilir, yeni alim yok, para faizde (para piyasasi fonu varsayimi).
      A) 200 GUN: BIST100 kapanisi 200 gunluk ortalamanin altindaysa disarida, ustundeyse iceride (gunluk).
      B) IKARUS FAZ (BIST100'e uygulanmis): sinyal DAGITIM olunca disari, AL (alim) olunca iceri; arada onceki durum surer.
      Ek bilgi (secim icin degil): A'nin ay sonu kontrollu hali (Faber 10 ay).
    KABUL: her donemde (2015-17, 2018-20, 2021-24, 2025-26) en buyuk dusus ortancasi en az 1/3 azalir (taban dusus > %20 olan
           donemlerde) VE 2015-2026 tek parca toplam getiri tabanin en az %90'i."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    rr = faiz_serisi(idx)
    xs = pd.Series(xu.values, index=idx)
    ma = xs.rolling(200, min_periods=150).mean()
    disA = (xs < ma).values
    ay_son = xs.groupby(xs.index.to_period("M")).transform(lambda s: s.index == s.index.max()).astype(bool).values
    ma10 = xs.resample("ME").last().rolling(10).mean()
    disF = np.zeros(len(idx), bool); dur = False
    for i, g in enumerate(idx):
        if ay_son[i]:
            m_ = ma10.get(g.to_period("M").to_timestamp("M"), np.nan)
            m_ = ma10[ma10.index <= g].iloc[-1] if (ma10.index <= g).any() else np.nan
            if m_ == m_:
                dur = xs.iloc[i] < m_
        disF[i] = dur
    L = ["ENDEKS CIKIS TESTI (24 Kas 2026) — onceden sabitlenen tanim (docstring).", ""]
    try:
        xdf = _xu_df()
        rx = E.compute(xdf, xdf["close"], m3, "D", sig_mod="faz")
        sg = rx["sinyal"].reindex(idx).ffill().values
        disB = np.zeros(len(idx), bool); dur = False
        for i in range(len(idx)):
            if sg[i] == "DAGITIM":
                dur = True
            elif sg[i] in AL:
                dur = False
            disB[i] = dur
        L.append("IKARUS faz BIST100: sinyal dagilimi " + ", ".join(f"{k} {v}" for k, v in pd.Series(sg).value_counts().items()))
    except Exception as e:
        disB = None
        L.append(f"IKARUS faz BIST100 hesaplanamadi: {e}")
    def gecis(d):
        return int((np.diff(d.astype(int)) != 0).sum())
    V = [("TABAN (canli, hep iceride)", None), ("A) 200 gun ortalama", disA)]
    if disB is not None:
        V.append(("B) IKARUS faz (BIST100)", disB))
    V.append(("ek: Faber ay sonu 10 ay", disF))
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    donemler = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
                ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026 TEK PARCA", "2015-01-01", "2026-12-31")]
    rng = np.random.default_rng(91)
    tablo = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        ii_ = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii_[1:]] * np.diff(idx.values[ii_]).astype("timedelta64[D]").astype(float) / 365.0))
        xm = xs.values[m]
        xdd = float((xm / np.maximum.accumulate(xm) - 1).min())
        L.append(f"== {ad_d}: mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xm[-1] / xm[0] - 1):+.0f}% (en buyuk dusus %{100 * xdd:.0f})")
        U = [rng.random(C[m].shape) for _ in range(15)]
        for ad_v, dis in V:
            ag = None if dis is None else np.where(dis[m], 0.0, 1.0)
            v, dd = [], []
            for u in U:
                e, _, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=u, agirlik=ag, sert=True, **CANLI)
                d_ = e["deger"]
                v.append(d_.iloc[-1] / BAS); dd.append(float((d_ / d_.cummax() - 1).min()))
            v, dd = np.array(v), np.array(dd)
            tablo[(ad_v, ad_d)] = (np.median(v), np.median(dd), v.min())
            ek = "" if dis is None else f" | disarida gun %{100 * dis[m].mean():.0f}, gecis {gecis(dis[m])}"
            L.append(f"  {ad_v:30s} ortanca {100 * (np.median(v) - 1):+7.0f}% (en kotu {100 * (v.min() - 1):+6.0f}%) | en buyuk dusus ortanca %{100 * np.median(dd):.0f}{ek}")
            print(L[-1])
        L.append("")
    L.append("KABUL KONTROLU:")
    for ad_v, dis in V[1:]:
        ok = []
        for ad_d, *_ in donemler[:-1]:
            t_dd = tablo[(V[0][0], ad_d)][1]; v_dd = tablo[(ad_v, ad_d)][1]
            if t_dd < -0.20:
                ok.append(v_dd >= t_dd * (2 / 3))
        top = tablo[(ad_v, donemler[-1][0])][0] >= 0.9 * tablo[(V[0][0], donemler[-1][0])][0]
        L.append(f"  {ad_v:30s} dusus 1/3 azaldi: {sum(ok)}/{len(ok)} donem | toplam tabanin %90'i ustunde: {'EVET' if top else 'HAYIR'}"
                 f" -> {'KABUL' if all(ok) and top else 'RET'}")
    # bugunku durum
    L.append(f"\nBUGUN ({idx[-1]:%Y-%m-%d}): BIST100 {xs.iloc[-1]:.0f}, 200g ort {ma.iloc[-1]:.0f} -> A {'DISARI' if disA[-1] else 'ICERI'}"
             + ("" if disB is None else f" | B {'DISARI' if disB[-1] else 'ICERI'} (son sinyal {sg[-1]})"))
    txt = "\n".join(L)
    (R / "endeks_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def saglikli_test():
    """24 Kas (Teoman: 'son 2 yilda cok gitmis ama spekulasyonsuz, taban taban cakilmamis hisselerin ortak noktalari').
    ONCEDEN SABITLENEN TEST.
    SAGLIKLI KAZANAN (2 yillik pencere, 504 islem gunu): hisse/BIST100 >= 2 VE art arda 3+ tavan yok VE art arda 3+ taban yok
      VE pencere icinde en buyuk dusus -%45'ten az. Evren: pencere basinda likidite esigi ustu, fiyati olan hisseler.
    OZELLIKLER pencere BASINDA olculur (son bilanco olayi, en fazla 200 gun once; fiyat ozellikleri o gun).
    KESIF: son 2 yil (bugun - 504 gun -> bugun). Her ozellik icin kazanan olma orani ust 1/3 / alt 1/3.
      En buyuk etkili 3 ozellik (her ucte birde n >= 30) secilir; yonu kesifte belirlenir.
      ADAY = secilen 3 ozelligin en az 2'sinde iyi ucte birde.
    DOGRULAMA (hic bakilmamis): 2016-11, 2018-11, 2020-11, 2022-11 baslangicli 2 yillik pencereler.
    KABUL: ADAY'in kazanan orani / taban >= 1.5, 4 pencerenin en az 3'unde VE 4'unde de > 1.0."""
    global UZUN
    from . import firsat_bt as FB
    from . import temel as _T
    UZUN = True
    EKSTRA.clear()
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    G = _T.gecmis_birlesik()
    O = B.olaylar(G, m3)
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    UZUN = False
    cols = list(C.columns)
    A = A[A.t.isin(cols)].copy(); A["giris"] = pd.to_datetime(A["giris"])
    num = lambda c: pd.to_numeric(A[c], errors="coerce") if c in A else pd.Series(np.nan, index=A.index)
    A["mcap"] = num("pddd") * num("oz")
    A["borc"] = num("netborc") / num("favok_ttm").where(num("favok_ttm") > 0)
    VOL = pd.DataFrame({t: pd.Series(ham[t][10], index=ham[t][0]).reindex(idx) for t in cols if t in ham}).reindex(columns=cols)
    ret = C.pct_change(fill_method=None)
    XS = pd.Series(xu.values, index=idx)
    m3g = m3.copy(); m3g.index = m3g.index + pd.offsets.MonthBegin(1)
    m3_ref = float(m3[m3.index <= pd.Timestamp("2021-01-01")].iloc[-1])
    esik = pd.Series(5e6 * np.minimum(1.0, m3g.reindex(idx, method="ffill").values / m3_ref), index=idx)
    TEMEL = ["v3", "fav_get", "pddd", "kaz_get", "roe", "F", "sue_nk", "sue_faal", "satis_reel", "roe_ivme", "sna_get",
             "borc", "mcap", "marj_deg", "buyume3", "nakit_kal"]
    def ardisik(b):
        m_ = 0; k = 0
        for x in b:
            k = k + 1 if x else 0; m_ = max(m_, k)
        return m_
    def pencere(i0):
        i1 = i0 + 504
        g0, g1 = idx[i0], idx[i1]
        c0, c1 = C.iloc[i0], C.iloc[i1]
        ok = c0.notna() & c1.notna() & (VOL.iloc[i0] > esik.iloc[i0])
        F_ = pd.DataFrame(index=[t for t in cols if ok[t]])
        rel = (c1 / c0) / (XS.iloc[i1] / XS.iloc[i0])
        F_["rel"] = rel.reindex(F_.index)
        w = ret.iloc[i0 + 1:i1 + 1]
        cw = C.iloc[i0:i1 + 1]
        F_["tavan3"] = [ardisik((w[t] >= 0.095).values) for t in F_.index]
        F_["taban3"] = [ardisik((w[t] <= -0.095).values) for t in F_.index]
        F_["dd"] = [float((cw[t] / cw[t].cummax() - 1).min()) for t in F_.index]
        F_["kazanan"] = (F_.rel >= 2) & (F_.tavan3 < 3) & (F_.taban3 < 3) & (F_.dd > -0.45)
        F_["kaba_kazanan"] = F_.rel >= 2
        # ozellikler (pencere basinda)
        son = A[(A.giris <= g0) & (A.giris >= g0 - pd.Timedelta(days=200))].sort_values("giris").groupby("t").last()
        for c in TEMEL:
            F_[c] = pd.to_numeric(son[c], errors="coerce").reindex(F_.index) if c in son else np.nan
        F_["P (IKARUS ucuzluk)"] = PC.iloc[i0].reindex(F_.index)
        F_["tik"] = TK.iloc[i0].reindex(F_.index)
        F_["mom6"] = (C.iloc[i0] / C.iloc[max(0, i0 - 120)] - 1).reindex(F_.index)
        F_["mom12"] = (C.iloc[i0] / C.iloc[max(0, i0 - 250)] - 1).reindex(F_.index)
        lo, hi = C.iloc[max(0, i0 - 250):i0 + 1].min(), C.iloc[max(0, i0 - 250):i0 + 1].max()
        F_["konum12"] = ((C.iloc[i0] - lo) / (hi - lo)).reindex(F_.index)
        F_["oynaklik"] = ret.iloc[max(0, i0 - 60):i0 + 1].std().reindex(F_.index)
        F_["hacim"] = VOL.iloc[i0].reindex(F_.index)
        return g0, g1, F_
    OZ = TEMEL + ["P (IKARUS ucuzluk)", "tik", "mom6", "mom12", "konum12", "oynaklik", "hacim"]
    def ucte(F_, c):
        r = F_[c].rank(pct=True)
        return r >= 2 / 3, r <= 1 / 3
    L = ["SAGLIKLI KAZANAN TESTI (24 Kas 2026) — onceden sabitlenen tanim (docstring).", ""]
    i_k = len(idx) - 1 - 504
    g0, g1, K = pencere(i_k)
    p0 = K.kazanan.mean()
    L.append(f"KESIF penceresi {g0:%Y-%m-%d} -> {g1:%Y-%m-%d}: evren {len(K)} hisse, saglikli kazanan {int(K.kazanan.sum())} (%{100 * p0:.1f}); "
             f"kaba (yalniz endeksi 2x gecen) {int(K.kaba_kazanan.sum())}")
    kz = K[K.kazanan].sort_values("rel", ascending=False)
    L.append("  saglikli kazananlar (endekse gore kat): " + ", ".join(f"{t} x{r:.1f}" for t, r in kz.rel.items()))
    elenen = K[K.kaba_kazanan & ~K.kazanan]
    L.append("  endeksi 2x gecip SPEKULATIF/cakilmali sayilanlar: " + ", ".join(f"{t}(tavan{int(r.tavan3)} taban{int(r.taban3)} dd%{100 * r.dd:.0f})" for t, r in elenen.iterrows()))
    L.append("\n  Ozellik: kazanan orani ust 1/3 | alt 1/3 | oran (ust/alt) | kazananlarin ortanca siralamasi")
    etki = []
    for c in OZ:
        if K[c].notna().sum() < 90:
            L.append(f"  {c:20s} veri az"); continue
        u, a = ucte(K, c)
        if u.sum() < 30 or a.sum() < 30:
            continue
        pu, pa = K.kazanan[u].mean(), K.kazanan[a].mean()
        rk = K[c].rank(pct=True)[K.kazanan].median()
        o = (pu + 0.005) / (pa + 0.005)
        etki.append((abs(np.log(o)), c, o > 1))
        L.append(f"  {c:20s} %{100 * pu:5.1f} | %{100 * pa:5.1f} | {o:5.2f} | {rk:.2f}")
    etki.sort(reverse=True)
    sec = [(c, yuk) for _, c, yuk in etki[:3]]
    L.append("\n  SECILEN 3 ozellik: " + ", ".join(f"{c} ({'yuksek' if y else 'dusuk'} iyi)" for c, y in sec))
    def aday(F_):
        say = pd.Series(0, index=F_.index)
        for c, y in sec:
            u, a = ucte(F_, c)
            say += (u if y else a).astype(int)
        return say >= 2
    ad_k = aday(K)
    L.append(f"  kesifte ADAY: n {int(ad_k.sum())}, kazanan %{100 * K.kazanan[ad_k].mean():.1f} (taban %{100 * p0:.1f}) — kesif verisi, kanit degil")
    L.append("\nDOGRULAMA (hic bakilmamis pencereler):")
    oranlar = []
    for bas in ("2016-11-24", "2018-11-24", "2020-11-24", "2022-11-24"):
        i0 = int(idx.searchsorted(pd.Timestamp(bas)))
        if i0 + 504 >= len(idx):
            continue
        g0, g1, F_ = pencere(i0)
        t_ = F_.kazanan.mean(); ad = aday(F_)
        pa_ = F_.kazanan[ad].mean() if ad.sum() else np.nan
        o = pa_ / t_ if t_ > 0 else np.nan
        oranlar.append(o)
        tek = []
        for c, y in sec:
            u, a = ucte(F_, c); m_ = u if y else a
            tek.append(f"{c} %{100 * F_.kazanan[m_].mean():.1f}")
        L.append(f"  {g0:%Y-%m}..{g1:%Y-%m}: evren {len(F_)}, taban %{100 * t_:.1f} | ADAY n {int(ad.sum())} kazanan %{100 * pa_:.1f} -> {o:.2f} kat"
                 f" | tek tek: {'; '.join(tek)} | aday endekse gore ortanca x{F_.rel[ad].median():.2f} (hepsi x{F_.rel.median():.2f})")
    o = np.array(oranlar, dtype=float)
    kabul = len(o) == 4 and (o >= 1.5).sum() >= 3 and (o > 1.0).all()
    L.append(f"  -> KABUL: {'SAGLANDI' if kabul else 'SAGLANMADI'} (>=1.5 kat: {int((o >= 1.5).sum())}/4, >1: {int((o > 1).sum())}/4)")
    txt = "\n".join(L)
    (R / "saglikli_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def endeks2_test():
    """24 Kas (Teoman: 'ikisini de dene'). ONCEDEN SABITLENEN, endeks_test ile ayni kurulum ve KABUL sartlari.
      C) IKARUS faz BIST100'e UYARLANMIS: goreli guc BIST100'e gore degil MEVDUATA gore (mevduat birikim endeksi).
         DAGITIM -> disari, alim grubu (ALINABILIR/TOPLANIYOR/YAKIN) -> iceri, BEKLE -> onceki durum.
      D) Zaman serisi momentumu (Moskowitz-Ooi-Pedersen 2012): ay sonunda BIST100'un son 12 ay getirisi ayni 12 ayin
         mevduatini geciyorsa sonraki ay iceride, gecmiyorsa disarida."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    rr = faiz_serisi(idx)
    xs = pd.Series(xu.values, index=idx)
    L = ["ENDEKS CIKIS TESTI 2 (24 Kas 2026) — onceden sabitlenen tanim (docstring). Kabul sartlari endeks_test ile ayni.", ""]
    # C) IKARUS, mevduata gore guc
    xdf = _xu_df()
    gx = xdf.index
    fz = pd.Series({pd.Timestamp(d): v for d, v in FAIZ}).sort_index()
    fzg = fz.reindex(fz.index.union(gx)).ffill().reindex(gx).bfill().values / 100.0
    mev_ix = pd.Series(np.concatenate([[1.0], np.cumprod(1 + fzg[1:] * np.diff(gx.values).astype("timedelta64[D]").astype(float) / 365.0)]), index=gx)
    try:
        rx = E.compute(xdf, mev_ix * float(xdf["close"].iloc[0]), m3, "D", sig_mod="faz")
        sg = rx["sinyal"].reindex(idx).ffill().values
        disC = np.zeros(len(idx), bool); dur = False
        for i in range(len(idx)):
            if sg[i] == "DAGITIM":
                dur = True
            elif sg[i] in AL:
                dur = False
            disC[i] = dur
        L.append("C) sinyal dagilimi: " + ", ".join(f"{k} {v}" for k, v in pd.Series(sg).value_counts().items()))
    except Exception as e:
        disC = None; sg = None
        L.append(f"C hesaplanamadi: {e}")
    # D) 12 ay momentum, mevduata gore, ay sonu
    cum = np.concatenate([[1.0], np.cumprod(1 + rr[1:] * np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0)])
    MV = pd.Series(cum, index=idx)
    ay = xs.groupby(xs.index.to_period("M")).tail(1).index
    disD = np.zeros(len(idx), bool); dur = False
    aylar = set(ay)
    for i, g in enumerate(idx):
        disD[i] = dur
        if g in aylar:
            j = idx.searchsorted(g - pd.DateOffset(months=12))
            if j < i:
                dur = (xs.iloc[i] / xs.iloc[j]) <= (MV.iloc[i] / MV.iloc[j])
    def gecis(d):
        return int((np.diff(d.astype(int)) != 0).sum())
    V = [("TABAN (canli, hep iceride)", None)]
    if disC is not None:
        V.append(("C) IKARUS faz, mevduata gore", disC))
    V.append(("D) 12 ay momentum (mevduata gore)", disD))
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    donemler = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
                ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026 TEK PARCA", "2015-01-01", "2026-12-31")]
    rng = np.random.default_rng(91)
    tablo = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        ii_ = np.flatnonzero(m)
        mev = float(np.prod(1 + rr[ii_[1:]] * np.diff(idx.values[ii_]).astype("timedelta64[D]").astype(float) / 365.0))
        xm = xs.values[m]
        L.append(f"== {ad_d}: mevduat {100 * (mev - 1):+.0f}% | BIST100 {100 * (xm[-1] / xm[0] - 1):+.0f}% (en buyuk dusus %{100 * float((xm / np.maximum.accumulate(xm) - 1).min()):.0f})")
        U = [rng.random(C[m].shape) for _ in range(15)]
        for ad_v, dis in V:
            ag = None if dis is None else np.where(dis[m], 0.0, 1.0)
            v, dd = [], []
            for u in U:
                e, _, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=u, agirlik=ag, sert=True, **CANLI)
                d_ = e["deger"]
                v.append(d_.iloc[-1] / BAS); dd.append(float((d_ / d_.cummax() - 1).min()))
            v, dd = np.array(v), np.array(dd)
            tablo[(ad_v, ad_d)] = (np.median(v), np.median(dd))
            ek = "" if dis is None else f" | disarida gun %{100 * dis[m].mean():.0f}, gecis {gecis(dis[m])}"
            L.append(f"  {ad_v:34s} ortanca {100 * (np.median(v) - 1):+7.0f}% (en kotu {100 * (v.min() - 1):+6.0f}%) | en buyuk dusus ortanca %{100 * np.median(dd):.0f}{ek}")
            print(L[-1])
        L.append("")
    L.append("KABUL KONTROLU (her donemde dusus 1/3 azalir [taban dusus > %20 olanlarda] VE tek parca toplam >= tabanin %90'i):")
    for ad_v, dis in V[1:]:
        ok = [tablo[(ad_v, d)][1] >= tablo[(V[0][0], d)][1] * (2 / 3) for d, *_ in donemler[:-1] if tablo[(V[0][0], d)][1] < -0.20]
        top = tablo[(ad_v, donemler[-1][0])][0] >= 0.9 * tablo[(V[0][0], donemler[-1][0])][0]
        L.append(f"  {ad_v:34s} dusus azaldi {sum(ok)}/{len(ok)} | toplam %{100 * tablo[(ad_v, donemler[-1][0])][0] / tablo[(V[0][0], donemler[-1][0])][0]:.0f}"
                 f" -> {'KABUL' if all(ok) and top else 'RET'}")
    L.append(f"\nBUGUN ({idx[-1]:%Y-%m-%d}): " + ("" if disC is None else f"C {'DISARI' if disC[-1] else 'ICERI'} (son sinyal {sg[-1]}) | ")
             + f"D {'DISARI' if disD[-1] else 'ICERI'}")
    txt = "\n".join(L)
    (R / "endeks2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def favok_test():
    """5 Ara (Teoman: 'dogru FAVOK kullanmiyor muyuz'). ONCEDEN SABITLENEN TEST.
    Eski (canli): FAVOK = faaliyet kari (3DF, diger faaliyet gelir/gideri DAHIL) + amortisman.
    Standart: FAVOK = 3DF - diger faaliyet gelirleri (3DD) - diger faaliyet giderleri (3DE) + amortisman
              (sirketlerin, araci kurumlarin, veri sitelerinin ve literaturun (Compustat EBITDA) tanimi). Veri yoksa eski tanim.
    Deger bileseni: (FAVOK/FD + PD/DD) iki tanimla; geri kalan her sey ayni. Canli kural, 5 hisse, 15 kosu, uzun veri.
    KABUL (standarda gecis): 2015-2026 tek parca ortanca >= eskinin %95'i VE hicbir donemde eskinin %90'inin altinda degil.
    (Standart tanim literatur ve piyasa uyumu icin tercih; testin isi 'sistemi bozmadigini' gostermek.)"""
    global UZUN
    from . import firsat_bt as FB
    L = ["FAVOK TANIMI TESTI (5 Ara 2026) — onceden sabitlenen tanim (docstring).", ""]
    sonuc = {}
    rr = None
    for ad, deger in (("ESKI (canli)", "favok"), ("STANDART", "favok_std")):
        FB.DEGER = deger
        UZUN = True
        EKSTRA.clear()
        idx, C, S, PC, VR, TK, xu, m3 = panel()
        UZUN = False
        sonuc[ad] = (idx, C, S, PC, VR, TK, xu)
    FB.DEGER = "favok"
    # kapsam: olaylarda diger faaliyet verisi
    from . import temel as _T
    G = _T.gecmis_birlesik()
    O = B.olaylar(G, D.m3())
    if "dig_var" in O:
        s_ = O[O.tip == "sanayi"] if "tip" in O else O
        L.append(f"Kapsam: sanayi bilanco olaylarinin %{100 * s_.dig_var.mean():.0f}'inde diger faaliyet verisi var.")
        f0 = pd.to_numeric(s_.favok_ttm, errors="coerce"); f1 = pd.to_numeric(s_.favok_std_ttm, errors="coerce")
        ok = f0.notna() & f1.notna() & (f1.abs() > 0)
        oran = (f0[ok] / f1[ok])
        L.append(f"Eski/standart FAVOK orani: ortanca {oran.median():.2f}; %10'dan fazla farkli olay %{100 * ((oran - 1).abs() > 0.10).mean():.0f};"
                 f" isaret farkli (biri +, biri -) %{100 * ((f0[ok] > 0) != (f1[ok] > 0)).mean():.1f}")
        L.append("")
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    donemler = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
                ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026 TEK PARCA", "2015-01-01", "2026-12-31")]
    tablo = {}
    for ad_d, b0, b1 in donemler:
        L.append(f"== {ad_d}")
        rng = np.random.default_rng(101)
        U = None
        for ad, (idx, C, S, PC, VR, TK, xu) in sonuc.items():
            m = (idx >= b0) & (idx <= b1)
            if U is None:
                U = [rng.random(C[m].shape) for _ in range(15)]
            v, dd = [], []
            for u in U:
                e, _, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=u, **CANLI)
                d_ = e["deger"]; v.append(d_.iloc[-1] / BAS); dd.append(float((d_ / d_.cummax() - 1).min()))
            v = np.array(v)
            tablo[(ad, ad_d)] = np.median(v)
            L.append(f"  {ad:14s} ortanca {100 * (np.median(v) - 1):+7.0f}% (en kotu {100 * (v.min() - 1):+6.0f}%) | en buyuk dusus ortanca %{100 * np.median(dd):.0f}")
            print(L[-1])
        L.append("")
    e_, s_ = "ESKI (canli)", "STANDART"
    top = tablo[(s_, donemler[-1][0])] / tablo[(e_, donemler[-1][0])]
    don = [tablo[(s_, d)] / tablo[(e_, d)] for d, *_ in donemler[:-1]]
    kabul = top >= 0.95 and min(don) >= 0.90
    L.append(f"KABUL: tek parca standart/eski = {top:.2f} (>= 0.95), donemler {', '.join(f'{x:.2f}' for x in don)} (hepsi >= 0.90) -> {'KABUL' if kabul else 'RET'}")
    txt = "\n".join(L)
    (R / "favok_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def geri_alim2_test():
    """5 Ara (Teoman: tweet'teki geri alim takibi - 'sirket alimlarinda ortalama %49 zararda', 'ayrilan fon / piyasa degeri').
    ONCEDEN SABITLENEN TEST. Adet/fiyat KAP formundan okunmuyor; sirketin alim fiyati = bildirim gunu kapanisi (yaklasik).
    Dalga: ayni sirketin bildirimleri arasinda 90 gunden uzun ara yoksa ayni dalga.
    Her bildirimde: dalgadaki bildirim sayisi (n) ve sirketin dalgadaki ortalama alim maliyetine gore durumu
      KZ = kapanis / ortalama alim fiyati - 1.
    Gozlem: sirket-ay basina ilk bildirim (cakismayi azaltmak icin). Getiri: ertesi gun kapanistan, piyasa ortancasina gore 126g.
    GRUPLAR: KZ >= 0 (alimlari karda) | -%20 <= KZ < 0 | KZ < -%20 (tweet'teki durum); n: 1-2, 3-9, 10+.
    KABUL ('zararda almaya devam' ayri bir sinyal mi): KZ < -%20 grubunun ortancasi KZ >= 0 grubundan yuksek,
      her iki grupta n >= 10 olan yillarin en az %75'inde. Ters yonde (dusuk) cikarsa 'uyari' adayi olarak raporlanir."""
    g = pd.read_csv(R.parent / "data" / "geri_alim.csv")
    g = g[g["konu"].str.contains("Geri Alınmasına", na=False)].copy()
    g["t"] = pd.to_datetime(g["tarih"].str[:10], format="%d.%m.%Y", errors="coerce")
    g["hisse"] = g["hisse"].fillna("").str.split(",").str[0].str.strip()
    g = g.dropna(subset=["t"]); g = g[g.hisse != ""].sort_values(["hisse", "t"])
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    hep = D.prices(sorted(set(G.keys()) | set(g.hisse.unique())))
    Cx = pd.DataFrame({t: df["close"] for t, df in hep.items()}).sort_index()
    gun = Cx.index
    r126 = Cx.shift(-127) / Cx.shift(-1) - 1
    F = r126.sub(r126.median(axis=1), axis=0)
    satir = []
    for h, x in g.groupby("hisse"):
        if h not in Cx.columns:
            continue
        c = Cx[h]
        dalga, onceki, fiyatlar = 0, None, []
        for t in x.t:
            j = gun.searchsorted(t, side="right") - 1   # bildirim gunu (veya oncesi son islem gunu)
            if j < 0:
                continue
            p = c.iloc[j]
            if p != p:
                continue
            if onceki is None or (t - onceki).days > 90:
                dalga += 1; fiyatlar = []
            fiyatlar.append(p); onceki = t
            ort = float(np.mean(fiyatlar))
            satir.append({"hisse": h, "t": t, "g": gun[j], "dalga": dalga, "n": len(fiyatlar), "kz": p / ort - 1,
                          "f126": F.at[gun[j], h] if gun[j] in F.index else np.nan})
    E = pd.DataFrame(satir)
    E["ay"] = E.t.dt.to_period("M")
    E = E.sort_values("t").groupby(["hisse", "ay"]).head(1)
    E = E.dropna(subset=["f126"])
    L = ["GERI ALIM 2: SIRKETIN KENDI ALIMLARINDA KAR/ZARAR DURUMU (5 Ara 2026) — onceden sabitlenen tanim (docstring).",
         f"Gozlem (sirket-ay basina ilk bildirim, 126g sonucu belli): {len(E)}, {E.hisse.nunique()} sirket, {E.t.min():%Y-%m}..{E.t.max():%Y-%m}", ""]
    def oz(x, ad):
        v = x.f126
        if len(v) < 10:
            return f"  {ad:34s} n {len(v)}"
        k = v.clip(v.quantile(.05), v.quantile(.95))
        return (f"  {ad:34s} n {len(v):5d} | 126g fazla getiri ortanca %{100 * v.median():+5.1f} ort %{100 * k.mean():+5.1f}"
                f" (t {k.mean() / (k.std() / np.sqrt(len(k))):+.1f}) | kazanan %{100 * (v > 0).mean():.0f}")
    kz_g = {"KZ >= 0 (alimlari karda)": E.kz >= 0, "-%20 <= KZ < 0": (E.kz < 0) & (E.kz >= -0.2), "KZ < -%20 (zararda almaya devam)": E.kz < -0.2}
    n_g = {"n 1-2": E.n <= 2, "n 3-9": (E.n >= 3) & (E.n <= 9), "n 10+": E.n >= 10}
    L.append("1) SIRKETIN ALIMLARINDAKI DURUM")
    L.append(oz(E, "TUMU"))
    for a, m in kz_g.items():
        L.append(oz(E[m], a))
    L.append("\n2) DALGADAKI BILDIRIM SAYISI")
    for a, m in n_g.items():
        L.append(oz(E[m], a))
    L.append("\n3) IKISI BIRLIKTE (tweet'teki ornek: cok sik alim + derin zarar)")
    for a, m in n_g.items():
        for b, k in kz_g.items():
            L.append(oz(E[m & k], f"{a} & {b.split(' (')[0]}"))
    L.append("\n4) YIL YIL: KZ < -%20 ortanca vs KZ >= 0 ortanca")
    kaz = 0; say = 0
    for y, x in E.groupby(E.t.dt.year):
        a = x[x.kz < -0.2].f126; b = x[x.kz >= 0].f126
        if len(a) >= 10 and len(b) >= 10:
            say += 1; kaz += a.median() > b.median()
            L.append(f"  {y}: zararda %{100 * a.median():+.1f} (n {len(a)}) | karda %{100 * b.median():+.1f} (n {len(b)}) -> {'zararda iyi' if a.median() > b.median() else 'karda iyi'}")
        else:
            L.append(f"  {y}: yetersiz gozlem (zararda {len(a)}, karda {len(b)})")
    kabul = say > 0 and kaz / say >= 0.75
    L.append(f"  -> KABUL: {'SAGLANDI' if kabul else 'SAGLANMADI'} ({kaz}/{say} yil zararda devam eden alim daha iyi)")
    txt = "\n".join(L)
    (R / "geri_alim2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def sektor_favok_test():
    """5 Ara (Teoman: 'sektor bazinda incelersek'). ONCEDEN SABITLENEN TEST.
    Sanayi bilanco olaylari 2014-2026 (diger faaliyet verisi olanlar). Iki olcu: FAVOK/FD eski (diger faaliyet dahil, canli)
    ve standart (haric). Donem kesitinde tum piyasada siralanir. Sonuc: girisden 126 islem gunu, piyasa ortancasina gore fazla getiri.
    Sektor basina, donem basina (2014-17, 2018-20, 2021-24, 2025+) sira korelasyonu (olcu ile sonuc).
    KABUL (o sektor icin standarda gecis onerisi): standart korelasyon eskiden yuksek, olay sayisi >= 30 olan HER donemde
    (en az 3 donem) VE tum donem farki >= +0.05."""
    global UZUN
    from . import firsat_bt as FB
    from . import temel as _T
    UZUN = True
    G = _T.gecmis_birlesik()
    m3 = D.m3()
    O = B.olaylar(G, m3)
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    UZUN = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    r = Cx.shift(-126) / Cx - 1
    F = r.sub(r.median(axis=1), axis=0)
    A = A.copy(); A["giris"] = pd.to_datetime(A["giris"])
    A = A[(A.get("tip", "sanayi") == "sanayi") & A.giris.isin(F.index) & A.t.isin(F.columns)]
    if "dig_var" in A:
        A = A[A.dig_var.astype(bool)]
    A["f"] = [F.at[g, t] for t, g in zip(A.t, A.giris)]
    A = A.dropna(subset=["f", "fav_get", "fav_std_get"])
    A["r_eski"] = A.groupby("donem")["fav_get"].rank(pct=True)
    A["r_std"] = A.groupby("donem")["fav_std_get"].rank(pct=True)
    sek = _sektor_haritasi()
    A["sektor"] = A.t.map(lambda t: sek.get(t, "?"))
    A["per"] = pd.cut(A.giris.dt.year, [2013, 2017, 2020, 2024, 2030], labels=["2014-17", "2018-20", "2021-24", "2025+"])
    def ic(x, c):
        return float(x[c].rank().corr(x["f"].rank())) if len(x) >= 30 else np.nan
    L = ["SEKTOR BAZINDA FAVOK TANIMI (5 Ara 2026) — onceden sabitlenen tanim (docstring).",
         f"Olay: {len(A)}, {A.t.nunique()} sirket. Sira korelasyonu (olcu yuksek = ucuz) ile 126g fazla getiri; eski | standart.", ""]
    def satir(ad, x):
        s = f"  {ad:28s} n {len(x):5d} | TUM {ic(x, 'r_eski'):+.3f} | {ic(x, 'r_std'):+.3f} ||"
        for p, y in x.groupby("per", observed=False):
            a, b = ic(y, "r_eski"), ic(y, "r_std")
            s += f" {p}: " + ("  n<30        " if np.isnan(a) else f"{a:+.2f}|{b:+.2f}")
        return s
    L.append(satir("TUM PIYASA", A))
    L.append("")
    oneri = []
    for s_, x in sorted(A.groupby("sektor"), key=lambda z: -len(z[1])):
        if len(x) < 120:
            continue
        L.append(satir(s_, x))
        per = [(ic(y, "r_eski"), ic(y, "r_std")) for _, y in x.groupby("per", observed=False)]
        per = [(a, b) for a, b in per if not np.isnan(a)]
        if len(per) >= 3 and all(b > a for a, b in per) and ic(x, "r_std") - ic(x, "r_eski") >= 0.05:
            oneri.append(s_)
    L.append("\nKABUL: standarda gecis onerilen sektorler: " + (", ".join(oneri) if oneri else "YOK"))
    txt = "\n".join(L)
    (R / "sektor_favok_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def gercekcilik_test():
    """5 Ara (Teoman onayi). Canli kural, 5 hisse, 15 kosu, uzun veri. Testteki kazancin gercege ne kadar yansidigi:
      maliyet %0.1 / %0.2 (taban) / %0.3 her islemde; taban kilidi (satis gunu tabandaysa ertesi gun); en cok kazandiran 5 hisse
      hic alinamasaydi; hepsi birlikte (kotumser). Sonuclar nominal, TUFE'den arindirilmis (reel) ve stopajli (%15) mevduatla."""
    global UZUN, MAL
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    rr = faiz_serisi(idx)
    tufe = D.tufe(update=False)
    def tf(g):
        s_ = tufe[tufe.index <= g]
        return float(s_.iloc[-1]) if len(s_) else np.nan
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    donemler = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
                ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026 TEK PARCA", "2015-01-01", "2026-12-31")]
    L = ["GERCEKCILIK TESTI (5 Ara 2026). Canli kural, 5 hisse, 15 kosu ortancasi. Reel = TUFE'den arindirilmis.", ""]
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        ii_ = np.flatnonzero(m)
        dt = np.diff(idx.values[ii_]).astype("timedelta64[D]").astype(float) / 365.0
        mev = float(np.prod(1 + rr[ii_[1:]] * dt)); mevn = float(np.prod(1 + rr[ii_[1:]] * 0.85 * dt))
        enf = tf(idx[ii_[-1]]) / tf(idx[ii_[0]])
        xm = xu.values[m]
        L.append(f"== {ad_d}: TUFE x{enf:.2f} | mevduat brut x{mev:.2f} (reel x{mev / enf:.2f}), stopajli x{mevn:.2f} (reel x{mevn / enf:.2f}) | BIST100 x{xm[-1] / xm[0]:.2f} (reel x{xm[-1] / xm[0] / enf:.2f})")
        rng = np.random.default_rng(111)
        U = [rng.random(C[m].shape) for _ in range(15)]
        def kos(u, haric=None, kilit=False, mal=0.002):
            global MAL
            MAL = mal
            e, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=u, haric=haric, taban_kilit=kilit, **CANLI)
            MAL = 0.002
            return e["deger"].iloc[-1] / BAS, T
        sonuc = {}
        KILIT["n"] = 0; KILIT["satis"] = 0
        taban_v, top5 = [], []
        for u in U:
            v, T = kos(u)
            taban_v.append(v)
            en = set(T.sort_values("getiri", ascending=False).t.head(5)) if len(T) else set()
            top5.append(en)
        sonuc["TABAN (maliyet %0.2)"] = taban_v
        sonuc["maliyet %0.1"] = [kos(u, mal=0.001)[0] for u in U]
        sonuc["maliyet %0.3"] = [kos(u, mal=0.003)[0] for u in U]
        KILIT["n"] = 0; KILIT["satis"] = 0
        sonuc["taban kilidi"] = [kos(u, kilit=True)[0] for u in U]
        kil = dict(KILIT)
        sonuc["en cok kazandiran 5 hisse yok"] = [kos(u, haric=(lambda i, t, s5=s5: t in s5))[0] for u, s5 in zip(U, top5)]
        sonuc["HEPSI (%0.3 + kilit + 5 hisse yok)"] = [kos(u, haric=(lambda i, t, s5=s5: t in s5), kilit=True, mal=0.003)[0] for u, s5 in zip(U, top5)]
        for ad, v in sonuc.items():
            v = np.array(v)
            L.append(f"  {ad:36s} nominal x{np.median(v):8.2f} (en kotu x{v.min():7.2f}) | reel x{np.median(v) / enf:6.2f} (en kotu x{v.min() / enf:5.2f})"
                     f" | stopajli mevduata gore x{np.median(v) / mevn:5.2f}")
            print(L[-1])
        L.append(f"  taban kilidi: {kil['satis']} satistan {kil['n']} kez satis ertesi gune kaldi (15 kosu toplam)")
        L.append("")
    txt = "\n".join(L)
    (R / "gercekcilik_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def dagilim_test():
    """5 Ara (Teoman: 1) en iyi kosulda ne kadar, 2) islem suresi kisalirsa 1-2 ayda ne kadar, 3) guvenli/potansiyel ayrimi).
    Canli kural, 5 hisse, uzun veri.
    1) 30 rastgele kosunun en kotu / ortanca / en iyisi; en buyuk tek islemler. Ust sinir (bilgi): her alimda AL listesinden
       sonradan en cok kazandiran secilse (gecmisi bilerek) - gercekte mumkun degil.
    2) Azami tutma 60 ve 90 takvim gunu (sonra satilir, yerine yeni AL) - aylik ortalama getiri.
    3) RISK ETIKETI (ONCEDEN SABITLENEN): AL'a giris olayinda
         GUVENLI = son 60g oynaklik alt 1/3 VE piyasa degeri ust 1/2 VE (net nakit ya da net borc/FAVOK < 2)
         RISKLI (potansiyel) = son 60g oynaklik ust 1/3 VE piyasa degeri alt 1/2
         ORTA = digerleri.
       Sonuc 126 islem gunu: getiri dagilimi, en buyuk dusus, +%50 ustu ve -%30 alti olma orani.
       KABUL (etiket risk bilgisi olarak gecerli): her donemde (2014-20, 2021-24, 2025+) GUVENLI'nin en buyuk dusus ortancasi
       ve -%30 alti orani RISKLI'dan dusuk VE RISKLI'nin +%50 ustu orani GUVENLI'den yuksek."""
    global UZUN
    from . import firsat_bt as FB
    from . import temel as _T
    UZUN = True
    EKSTRA.clear()
    ham = {}
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    G = _T.gecmis_birlesik()
    O = B.olaylar(G, m3)
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    UZUN = False
    def stop_x(x):
        return lambda i, j, p, gf, gt, gun: f"STOP zarar {int(100 * x)}" if p <= gf * (1 - x) else None
    CANLI = {"ek_stop": stop_x(0.20), "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    donemler = [("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"), ("2025-26", "2025-01-01", "2026-12-31"),
                ("2015-2026 TEK PARCA", "2015-01-01", "2026-12-31")]
    L = ["DAGILIM / KISA TUTMA / RISK ETIKETI (5 Ara 2026). Canli kural, 5 hisse.", ""]
    rng = np.random.default_rng(121)
    L.append("1-2) KOSU DAGILIMI (30 kosu) ve AZAMI TUTMA SURESI. Aylik = toplam getirinin aya bolunmus bilesik hali.")
    tum_T = []
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        ay = max(1.0, (idx[m][-1] - idx[m][0]).days / 30.44)
        U = [rng.random(C[m].shape) for _ in range(30)]
        L.append(f"== {ad_d} ({ay:.0f} ay)")
        for ad, mg in (("CANLI (sure siniri yok)", None), ("en fazla 90 gun tut", 90), ("en fazla 60 gun tut", 60)):
            v, sure = [], []
            for u in U:
                e, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, iz=(0.20, 0.15), karal=90, sira=u, max_gun=mg, **CANLI)
                v.append(e["deger"].iloc[-1] / BAS)
                if len(T):
                    sure.append(float((pd.to_datetime(T.cikis) - pd.to_datetime(T.giris)).dt.days.median()))
                    if mg is None and ad_d != "2015-2026 TEK PARCA":
                        tum_T.append(T)
            v = np.array(v)
            aylik = lambda x: 100 * (x ** (1 / ay) - 1)
            L.append(f"  {ad:26s} en kotu x{v.min():7.2f} | ortanca x{np.median(v):7.2f} | EN IYI x{v.max():7.2f} || aylik ortanca %{aylik(np.median(v)):.1f}"
                     f" (en kotu %{aylik(v.min()):.1f}, en iyi %{aylik(v.max()):.1f}) | islem suresi ortanca {np.median(sure) if sure else float('nan'):.0f} gun")
            print(L[-1])
        L.append("")
    if tum_T:
        TT = pd.concat(tum_T).drop_duplicates(subset=["t", "giris"])
        TT["gun"] = (pd.to_datetime(TT.cikis) - pd.to_datetime(TT.giris)).dt.days
        L.append(f"ISLEMLER (canli, tekil {len(TT)}): ortalama %{TT.getiri.mean():.1f}, ortanca %{TT.getiri.median():.1f}, kazanan %{100 * (TT.getiri > 0).mean():.0f}, ortanca sure {TT.gun.median():.0f} gun")
        L.append("  en buyuk 10 islem: " + ", ".join(f"{r.t} {pd.Timestamp(r.giris):%Y-%m} %{r.getiri:+.0f} ({r.gun}g)" for r in TT.sort_values("getiri", ascending=False).head(10).itertuples()))
        L.append("  getiri dagilimi: " + ", ".join(f"{a}: %{100 * ((TT.getiri > lo) & (TT.getiri <= hi)).mean():.0f}" for a, lo, hi in
                                                   (("< -20", -1e9, -20), ("-20..0", -20, 0), ("0..20", 0, 20), ("20..50", 20, 50), ("50..100", 50, 100), ("> 100", 100, 1e9))))
        L.append("")
    # 3) risk etiketi
    cols = list(C.columns)
    ret = C.pct_change(fill_method=None)
    VOL60 = ret.rolling(60, min_periods=40).std()
    Sv = S.values
    al = np.isin(Sv, ["AL cift tik", "AL tek tik"])
    onc = np.vstack([np.zeros((1, al.shape[1]), bool), al[:-1]])
    ii, jj = np.nonzero(al & ~onc)
    A = A.copy(); A["giris"] = pd.to_datetime(A["giris"])
    num = lambda c: pd.to_numeric(A[c], errors="coerce") if c in A else pd.Series(np.nan, index=A.index)
    A["mcap"] = num("pddd") * num("oz")
    A["borc"] = num("netborc") / num("favok_ttm").where(num("favok_ttm") > 0)
    A["netnakit"] = num("netborc") < 0
    Ag = {t: g.sort_values("giris") for t, g in A.groupby("t")}
    rows = []
    Cv = C.values
    for i, j in zip(ii, jj):
        if i + 127 >= len(idx):
            continue
        t = cols[j]; g = Ag.get(t)
        if g is None:
            continue
        k = g.giris.searchsorted(idx[i], side="right") - 1
        if k < 0:
            continue
        e = g.iloc[k]
        p0 = Cv[i + 1, j]
        yol = Cv[i + 1:i + 128, j]
        if not (p0 > 0) or np.isnan(yol).all():
            continue
        yol = pd.Series(yol).ffill().values
        rows.append({"t": t, "g": idx[i], "vol": VOL60.iat[i, j], "mcap": e.mcap, "borc": e.borc, "netnakit": e.netnakit,
                     "r": yol[-1] / p0 - 1, "dd": float((yol / np.maximum.accumulate(np.concatenate([[p0], yol]))[1:] - 1).min())})
    R_ = pd.DataFrame(rows).dropna(subset=["vol", "mcap"])
    R_["ay"] = R_.g.dt.to_period("Q")
    R_["vr"] = R_.groupby("ay").vol.rank(pct=True)
    R_["mr"] = R_.groupby("ay").mcap.rank(pct=True)
    saglam = R_.netnakit.fillna(False) | (R_.borc < 2)
    R_["etiket"] = np.where((R_.vr <= 1 / 3) & (R_.mr > 0.5) & saglam, "GUVENLI",
                            np.where((R_.vr > 2 / 3) & (R_.mr <= 0.5), "RISKLI", "ORTA"))
    R_["per"] = pd.cut(R_.g.dt.year, [2013, 2020, 2024, 2030], labels=["2014-20", "2021-24", "2025+"])
    L.append(f"3) RISK ETIKETI: AL'a giris olayi {len(R_)} (126 gun sonucu belli). Etiket dagilimi: " + ", ".join(f"{k} %{100 * v:.0f}" for k, v in R_.etiket.value_counts(normalize=True).items()))
    ok = []
    for p_, x in R_.groupby("per", observed=True):
        L.append(f"  -- {p_}")
        st = {}
        for et in ("GUVENLI", "ORTA", "RISKLI"):
            y = x[x.etiket == et]
            if len(y) < 15:
                L.append(f"    {et:8s} n {len(y)}"); continue
            st[et] = (y.dd.median(), (y.r <= -0.3).mean(), (y.r >= 0.5).mean())
            L.append(f"    {et:8s} n {len(y):4d} | 6 ay getiri ortanca %{100 * y.r.median():+5.1f} ort %{100 * y.r.clip(-1, 3).mean():+5.1f}"
                     f" | en buyuk dusus ortanca %{100 * y.dd.median():.0f} | -%30 alti %{100 * (y.r <= -0.3).mean():.0f} | +%50 ustu %{100 * (y.r >= 0.5).mean():.0f}")
        if "GUVENLI" in st and "RISKLI" in st:
            gv, rs = st["GUVENLI"], st["RISKLI"]
            ok.append(gv[0] > rs[0] and gv[1] < rs[1] and rs[2] > gv[2])
        else:
            ok.append(False)
    L.append(f"  -> KABUL (etiket risk bilgisi olarak gecerli): {'SAGLANDI' if all(ok) else 'SAGLANMADI'} ({sum(ok)}/{len(ok)} donem)")
    txt = "\n".join(L)
    (R / "dagilim_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def teshis_test():
    """12 Ara (Teoman). Teshis, kural degistirmez. Canli kural, 5 hisse, uzun veri.
      1) AL sinyali ne siklikla cikiyor? Yila gore gunluk AL sayisi ve hisselerin hangi durumda takildigi. Son 30 gun canliyla kiyas icin.
      2) Her yilin en cok kazandiran 25 hissesi icin sistem ne dedi: AL verdi mi, aldi mi, ne kadar tuttu, neden satti.
      3) Cikis nedenlerine gore islemler ve cikistan sonraki 126 gunde hisse ne yapti (kar al / stop erken mi?)."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    Sv = S.astype(str)
    isAL = Sv.apply(lambda c: c.str.startswith("AL") & ~c.str.contains("likit"))
    L = ["TESHIS (12 Ara 2026). Canli kural, 5 hisse, uzun veri.", "",
         "1) AL SIKLIGI. gun basina ortalama hisse sayisi (veri olan hisse, AL, AL likit degil) ve AL'li gun orani.",
         "   Son sutunlar: v3 sirasi >= 0,8 olan iyi bilancolu hisselerin gunluk ortalama durum dagilimi (nerede takiliyor?)."]
    yil = idx.year
    kats = ["AL cift tik", "AL tek tik", "BEKLE TEKNIK", "BEKLE UCUZ DEGIL", "BEKLE KACTI", "PAHALI (kar al)", "SERT DUSUS", "AL likit degil"]
    for y in sorted(set(yil)):
        m = yil == y
        veri = C[m].notna().sum(axis=1).mean()
        v3v = (~Sv[m].isin(["VERI YOK", "nan", "None"])).sum(axis=1).mean()
        al = isAL[m].sum(axis=1)
        dag = {k: (Sv[m] == k).sum(axis=1).mean() for k in kats}
        L.append(f"  {y}: fiyat verisi {veri:5.0f} | bilanco puani olan {v3v:5.0f} | AL/gun {al.mean():4.1f} | AL'li gun %{100 * (al > 0).mean():3.0f} | >=5 AL gun %{100 * (al >= 5).mean():3.0f} || "
                 + " ".join(f"{k.split(' (')[0]} {v:.1f}" for k, v in dag.items()))
    son = idx >= idx[-1] - pd.Timedelta(days=30)
    al = isAL[son].sum(axis=1)
    L.append(f"  SON 30 GUN ({idx[son][0].date()} - {idx[-1].date()}): AL/gun {al.mean():.1f}, AL'li gun %{100 * (al > 0).mean():.0f}; son gun AL: {', '.join(isAL.columns[isAL.iloc[-1].values])}")
    # 2) kazananlar
    rng = np.random.default_rng(7)
    CANLI = {"ek_stop": lambda i, j, p, gf, gt, gun: "STOP zarar 20" if p <= gf * 0.80 else None,
             "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    e, T, _ = sim(idx, C, S, PC, VR, TK, N=5, iz=(0.20, 0.15), karal=90, sira=rng.random(C.shape), **CANLI)
    T["giris"] = pd.to_datetime(T["giris"]); T["cikis"] = pd.to_datetime(T["cikis"])
    L += ["", f"2) YILIN EN COK KAZANDIRAN 25 HISSESI (yil ici en az 200 gun fiyat). Simulasyon: tek kosu, {len(T)} islem, sonuc x{e['deger'].iloc[-1] / e['deger'].iloc[0]:.1f}"]
    toplam = {"n": 0, "al": 0, "tut": 0}
    neden_kaz = {}
    for y in sorted(set(yil)):
        m = yil == y
        Cy = C[m]
        ok = Cy.notna().sum() >= 200
        r = (Cy.ffill().iloc[-1] / Cy.bfill().iloc[0] - 1)[ok].dropna().sort_values(ascending=False)
        top = list(r.index[:25])
        if not top:
            continue
        al_say = isAL[m][top].sum()
        Ty = T[(T.giris <= idx[m][-1]) & (T.cikis >= idx[m][0])]
        tut = set(Ty.t) & set(top)
        dur = Sv[m][top].stack().value_counts()
        dur = dur / dur.sum()
        yakalanan = []
        for t in tut:
            for _, x in Ty[Ty.t == t].iterrows():
                yakalanan.append(x.getiri)
                neden_kaz[x.neden] = neden_kaz.get(x.neden, 0) + 1
        toplam["n"] += len(top); toplam["al"] += int((al_say > 0).sum()); toplam["tut"] += len(tut)
        L.append(f"  {y}: ilk 25 ortanca yil getirisi %{100 * r.iloc[:25].median():.0f} | AL veren {int((al_say > 0).sum())}/25 (ort {al_say[al_say > 0].mean() if (al_say > 0).any() else 0:.0f} gun) | portfoye giren {len(tut)}/25"
                 + (f" (islem getirisi ort %{np.mean(yakalanan):.0f})" if yakalanan else "")
                 + " | yil boyu durum: " + ", ".join(f"{k} %{100 * v:.0f}" for k, v in dur.head(5).items()))
    L.append(f"  TOPLAM: {toplam['n']} kazanandan AL veren {toplam['al']}, portfoye giren {toplam['tut']}. Kazananlarda cikis nedenleri: {neden_kaz}")
    # 3) cikislar
    L += ["", "3) CIKIS NEDENLERINE GORE: islem sayisi, islem getirisi ortalama/ortanca, cikistan sonra 63 ve 126 gunde hisse (ortalama / ortanca / +%30 ustu orani)"]
    pos = {d: i for i, d in enumerate(idx)}
    def sonra(t, d, n):
        i = pos.get(d)
        if i is None or i + n >= len(idx) or t not in C:
            return np.nan
        a, b = C[t].iloc[i], C[t].iloc[i + n]
        return 100 * (b / a - 1) if a > 0 and b == b else np.nan
    T["s63"] = [sonra(t, d, 63) for t, d in zip(T.t, T.cikis)]
    T["s126"] = [sonra(t, d, 126) for t, d in zip(T.t, T.cikis)]
    for nd, g in T.groupby("neden"):
        L.append(f"  {nd:28s} n {len(g):4d} | getiri ort %{g.getiri.mean():+6.1f} ort. %{g.getiri.median():+6.1f} | sonra 63g ort %{g.s63.mean():+6.1f} ort. %{g.s63.median():+6.1f} | "
                 f"126g ort %{g.s126.mean():+6.1f} ort. %{g.s126.median():+6.1f} +%30 ustu %{100 * (g.s126 > 30).mean():.0f}")
    xr = [100 * (xu.iloc[min(pos[d] + 126, len(xu) - 1)] / xu.iloc[pos[d]] - 1) for d in T.cikis if d in pos]
    L.append(f"  Karsilastirma: ayni cikis gunlerinden sonra BIST100 126g ortalama %{np.nanmean(xr):+.1f}")
    T.to_csv(R / "teshis_islemler.csv", index=False)
    txt = "\n".join(L)
    (R / "teshis_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def teshis_faz():
    """12 Ara. Teshis 1b: eski yillarda ucuz + iyi hisselerde faz neden donmuyor? Ucuz gunlerde (Percentile <= 20) faz motorunun
    6 sartinin (c1 ucuz, c2 toparlanma, c3 kalite, c4 haftalik, c5 hacim, c6 makro) yillara gore gecme orani, eksik sayisi, hacim verisi."""
    from . import temel as _T
    G = _T.gecmis_birlesik()
    m3 = D.m3()
    O = B.olaylar(G, m3)
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    xu = _xu_duzelt(D.xu100(start="2013-01-01"))
    rows = []
    for t, df in sorted(px.items()):
        if len(df) < 300:
            continue
        try:
            r = E.compute(df, xu, m3, "D", sig_mod="faz")
        except Exception:
            continue
        r = r[r.index >= "2014-06-01"]
        v0 = (r["volume"].fillna(0) <= 0)
        u = r[r["percentile"] <= 20]
        if len(u):
            g = pd.DataFrame({"y": u.index.year, "c2": u.c2.astype(float), "c3": u.c3.astype(float), "c4": u.c4.astype(float),
                              "c5": u.c5.astype(float), "c6": u.c6.astype(float), "e2": (u.eksik <= 2).astype(float),
                              "alim": u.sinyal.isin(AL).astype(float), "hac0": v0[u.index].astype(float)})
            rows.append(g)
    A = pd.concat(rows)
    s = A.groupby("y").mean()
    s["n"] = A.groupby("y").size()
    mk = E.compute(px[sorted(px)[0]], xu, m3, "D")
    mb = mk[mk.index >= "2014-06-01"]["macro_base"]
    L = ["TESHIS FAZ (12 Ara 2026). Ucuz gunler (Percentile <= 20), tum hisseler. Sart gecme oranlari (%).",
         "c2 toparlanma>=6 | c3 kalite>=36 | c4 haftalik<=50 | c5 hacim>=1,2 | c6 makro GENISLEME/RISK-ON | eksik<=2 | faz alim | hacim verisi 0"]
    for y, x in s.iterrows():
        L.append(f"  {y}: n {int(x.n):6d} | c2 {100*x.c2:4.0f} c3 {100*x.c3:4.0f} c4 {100*x.c4:4.0f} c5 {100*x.c5:4.0f} c6 {100*x.c6:4.0f} | eksik<=2 {100*x.e2:4.0f} | alim {100*x.alim:4.1f} | hacim0 {100*x.hac0:4.1f}")
    L.append("")
    L.append("Makro (M3 tabanli) yillara gore gun dagilimi:")
    for y, g in mb.groupby(mb.index.year):
        vc = g.value_counts(normalize=True)
        L.append(f"  {y}: " + ", ".join(f"{k} %{100*v:.0f}" for k, v in vc.items()))
    txt = "\n".join(L)
    (R / "teshis_faz_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)



def doldur_iz_test():
    """12 Ara (Teoman onayi). Teshis_1212'den iki test. Canli kural, 5 hisse, 15 kosu (her varyantta ayni diziler), uzun veri.
    A) Takip eden stop: CANLI (+%20 sonra tepeden %15) / GENIS (tepeden %25) / YOK (yalniz kar al P>=90 + bilanco + zarar stopu).
    B) Bos yer doldurma (yukselis yillarinda nakit beklemesi): AL 5'ten azsa bos yerler, oncelik gercek AL'de olmak uzere,
       B1: iyi bilanco (v3 >= 0,8, durum 'BEKLE UCUZ DEGIL') + Percentile <= 40 + faz alim (en az bir tik) + likit;
       B2: ayni, ama ucuzluk goreli: o gun Percentile'i piyasanin en ucuz %20'sinde (mutlak P <= 20 sarti yerine).
    KABUL (veriye bakmadan): 2015-17, 2018-20, 2021-24, 2025-26 donemlerinin HER BIRINDE ortanca sonuc CANLI'dan iyi ve
    tek parca 2015-2026 sonucu CANLI'dan en az %10 iyi. Biri bile tutmazsa RET. A ve B ayri ayri degerlendirilir."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0) > 0
    Sv = S.astype(str)
    taban = (Sv == "BEKLE UCUZ DEGIL") & (TK >= 1) & LK & (VR >= 0.8)
    S1 = S.where(~(taban & (PC <= 40)), "AL doldur")
    prk = PC.rank(axis=1, pct=True)
    S2 = S.where(~(taban & (prk <= 0.20)), "AL doldur")
    stop20 = lambda i, j, p, gf, gt, gun: "STOP zarar 20" if p <= gf * 0.80 else None
    CANLI = {"ek_stop": stop20, "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True}
    ALS = {"AL cift tik", "AL tek tik", "AL doldur"}
    V = {
        "CANLI": (S, dict(iz=(0.20, 0.15))),
        "A1 iz tepeden %25": (S, dict(iz=(0.20, 0.25))),
        "A2 iz yok": (S, dict(iz=None)),
        "B1 doldur P<=40": (S1, dict(iz=(0.20, 0.15), al_set=ALS, doldur_son=True)),
        "B2 doldur goreli ucuz": (S2, dict(iz=(0.20, 0.15), al_set=ALS, doldur_son=True)),
    }
    donemler = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
                ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026", "2015-01-01", "2026-12-31")]
    L = ["BOS YER DOLDURMA + TAKIP EDEN STOP (12 Ara 2026). 5 hisse, 15 kosu ortancasi (en kotu), nominal carpan; nakit = ortalama nakit payi.", ""]
    sonuc = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        rng = np.random.default_rng(111)
        U = [rng.random(C[m].shape) for _ in range(15)]
        satir = []
        for ad, (SS, kw) in V.items():
            vals, nak = [], []
            for u in U:
                e, T, _ = sim(idx[m], C[m], SS[m], PC[m], VR[m], TK[m], N=5, karal=90, sira=u, **CANLI, **kw)
                vals.append(e["deger"].iloc[-1] / e["deger"].iloc[0])
                nak.append(float((e["nakit"] / e["deger"]).mean()))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            satir.append(f"  {ad:24s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | nakit %{100 * np.median(nak):.0f}")
        L.append(f"== {ad_d}"); L += satir
    L.append("")
    for ad in list(V)[1:]:
        ok = all(sonuc[(d, ad)] > sonuc[(d, "CANLI")] for d, *_ in donemler[:4]) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", "CANLI")]
        L.append(f"KARAR {ad}: {'KABUL' if ok else 'RET'}")
    txt = "\n".join(L)
    (R / "doldur_iz_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def bilesen_test():
    """12 Ara (Teoman: 'Percentile uzerinden cok sey yurutuyoruz, calismayan Zippo replikasina gore teknik sart koyuyoruz').
    AL kutusunun iki sartini tek tek cikar, gerisi ayni. Canli kural (takip stop 20/25), 5 hisse, 15 kosu, uzun veri.
      U0: ucuzluk sarti (Percentile <= 20) yok -> iyi bilanco + kacmamis + faz alim + Percentile < 80
      F0: faz sarti yok -> iyi bilanco + ucuz + kacmamis
      UF0: ikisi de yok -> iyi bilanco + kacmamis + Percentile < 80 (yalniz temel)
    YORUM KURALI (veriye bakmadan): bir sart, cikarildiginda 4 donemin en az 3'unde VE 2015-2026 tek parcada sonuc kotulesiyorsa
    'ise yariyor' sayilir; yoksa 'katkisi kanitlanmadi' denir (kaldirmak ayri karar ve ayri onay ister)."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0) > 0
    Sv = S.astype(str)
    ud = (Sv == "BEKLE UCUZ DEGIL") & LK
    tk = (Sv == "BEKLE TEKNIK") & LK
    S_u = S.where(~(ud & (TK >= 1)), "AL doldur")
    S_f = S.where(~tk, "AL doldur")
    S_uf = S.where(~(ud | tk), "AL doldur")
    stop20 = lambda i, j, p, gf, gt, gun: "STOP zarar 20" if p <= gf * 0.80 else None
    CANLI = {"ek_stop": stop20, "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True, "iz": (0.20, 0.25)}
    ALS = {"AL cift tik", "AL tek tik", "AL doldur"}
    V = {"CANLI": (S, {}), "U0 ucuzluk sarti yok": (S_u, dict(al_set=ALS)), "F0 faz sarti yok": (S_f, dict(al_set=ALS)),
         "UF0 ikisi de yok": (S_uf, dict(al_set=ALS))}
    donemler = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
                ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026", "2015-01-01", "2026-12-31")]
    L = ["BILESEN TESTI (12 Ara 2026). 5 hisse, 15 kosu ortancasi (en kotu), nominal carpan; nakit = ortalama nakit payi.", ""]
    sonuc = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        rng = np.random.default_rng(111)
        U = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}")
        for ad, (SS, kw) in V.items():
            vals, nak, nis = [], [], []
            for u in U:
                e, T, _ = sim(idx[m], C[m], SS[m], PC[m], VR[m], TK[m], N=5, karal=90, sira=u, **CANLI, **kw)
                vals.append(e["deger"].iloc[-1] / e["deger"].iloc[0]); nak.append(float((e["nakit"] / e["deger"]).mean())); nis.append(len(T))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            L.append(f"  {ad:24s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | nakit %{100 * np.median(nak):.0f} | islem {int(np.median(nis))}")
    L.append("")
    for ad in list(V)[1:]:
        kot = sum(sonuc[(d, ad)] < sonuc[(d, "CANLI")] for d, *_ in donemler[:4])
        tek = sonuc[("2015-2026", ad)] < sonuc[("2015-2026", "CANLI")]
        L.append(f"YORUM {ad}: cikarinca {kot}/4 donemde kotu, tek parcada {'kotu' if tek else 'iyi'} -> "
                 + ("cikarilan sart ISE YARIYOR" if kot >= 3 and tek else "cikarilan sartin katkisi KANITLANMADI"))
    txt = "\n".join(L)
    (R / "bilesen_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def potansiyel2_test():
    """12 Ara. 'Potansiyel' bolumu icin olay testi. Ana sistemin eledigi hisseler (v3 sirasi < 0,6) icinde bilanco ivmesi
    (kar surprizi, faaliyet kari surprizi, satis buyumesi, ROE ivmesi; en az 2'si dolu) en guclu %20 ile en zayif %20.
    Mantik: bilanco sonrasi fiyat suruklenmesi (PEAD), kucuk hisselerde guclu. 126 gun, piyasa ortancasina gore fazla getiri.
    KABUL (veriye bakmadan): 2014-17, 2018-20, 2021-24, 2025+ donemlerinin HER BIRINDE D5-D1 > 0 ve t >= 2, ve D5 kirpik
    ortalamasi > 0. Ek bilgi (karara girmez): zarardan kara donenler ve en guclu %20'nin ana sistemin en iyi %20'siyle kiyasi."""
    from . import firsat_bt as FB
    from . import temel as _T
    G = _T.gecmis_birlesik()
    O = B.olaylar(G, D.m3())
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    r = Cx.shift(-126) / Cx - 1
    F126 = r.sub(r.median(axis=1), axis=0)
    A["f126"] = [F126.at[pd.Timestamp(g), t] if pd.Timestamp(g) in F126.index and t in F126.columns else np.nan for t, g in zip(A.t, A.giris)]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    g = A.groupby("donem")
    H4 = pd.concat([g[f].rank(pct=True) for f in ("sue_nk", "sue_faal", "satis_reel", "roe_ivme")], axis=1)
    A["h"] = H4.mean(axis=1).where(H4.notna().sum(axis=1) >= 2)
    km = lambda v: 100 * v.clip(v.quantile(.05), v.quantile(.95)).mean()
    L = ["POTANSIYEL OLAY TESTI (12 Ara 2026). Evren: v3 sirasi < 0,6 (ana sistemin elediigi). 126g piyasa ortancasina gore fazla %, kirpik ort.", ""]
    gecti = True
    for ad, m in (("2014-17", A.yil.between(2014, 2017)), ("2018-20", A.yil.between(2018, 2020)), ("2021-24", A.yil.between(2021, 2024)), ("2025+", A.yil >= 2025)):
        a = A[m & (A.v3r < 0.6) & A.h.notna() & A.f126.notna()].copy()
        if len(a) < 150:
            L.append(f"  {ad}: n={len(a)} az"); gecti = False; continue
        a["dl"] = a["h"].groupby(a["donem"]).rank(pct=True).mul(5).clip(upper=4.999).astype(int) + 1
        v5, v1 = a.loc[a.dl == 5, "f126"], a.loc[a.dl == 1, "f126"]
        c5, c1 = v5.clip(v5.quantile(.05), v5.quantile(.95)), v1.clip(v1.quantile(.05), v1.quantile(.95))
        t_ = (c5.mean() - c1.mean()) / np.sqrt(c5.var() / len(c5) + c1.var() / len(c1))
        d5, d1 = km(v5), km(v1)
        ok = (d5 - d1 > 0) and (t_ >= 2) and (d5 > 0)
        gecti &= ok
        kd = a[a.get("kara_donus", pd.Series(0, index=a.index)).fillna(0) > 0]["f126"]
        ust = A[m & (A.v3r >= 0.8) & A.f126.notna()]["f126"]
        L.append(f"  {ad}: n={len(a):5d} | " + " ".join(f"D{i} {km(a.loc[a.dl == i, 'f126']):+5.1f}" for i in range(1, 6))
                 + f" | D5-D1 {d5 - d1:+5.1f} (t={t_:+.1f}) | D5 ortanca {100 * v5.median():+.1f} | {'TUTTU' if ok else 'TUTMADI'}"
                 + f" || zarardan kara n={len(kd)} {km(kd) if len(kd) > 20 else float('nan'):+.1f} | ana sistem en iyi %20: {km(ust):+.1f}")
    L += ["", f"KARAR: {'KABUL -> portfoy testi' if gecti else 'RET'}"]
    txt = "\n".join(L)
    (R / "potansiyel2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def bilesen2_test():
    """12 Ara, ikinci tur. Yeni CANLI (ucuzluk sarti yok, takip stop 20/25). Iki parca daha tek tek cikarilir:
      K0: kar al (Percentile >= 90) yok -> cikis yalniz takip stop + bilanco bozuldu + zarar stopu
      KC0: 'fiyat kacti' sarti (20 gunde endeksten +%10 / 5 gunde +%15) yok
    KARAR (veriye bakmadan, 12 Ara ilk turdaki kabul sartiyla ayni): degisiklik 2015-17, 2018-20, 2021-24, 2025-26 donemlerinin
    HER BIRINDE CANLI'dan iyi ve 2015-2026 tek parcada en az %10 iyiyse KABUL; degilse RET."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0) > 0
    Sv = S.astype(str)
    S_k = S.where(~((Sv == "BEKLE KACTI") & (TK >= 1) & LK), "AL doldur")
    stop20 = lambda i, j, p, gf, gt, gun: "STOP zarar 20" if p <= gf * 0.80 else None
    CANLI = {"ek_stop": stop20, "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True, "iz": (0.20, 0.25)}
    ALS = {"AL cift tik", "AL tek tik", "AL doldur"}
    V = {"CANLI": (S, dict(karal=90)), "K0 kar al yok": (S, dict(karal=101)), "KC0 kacti sarti yok": (S_k, dict(karal=90, al_set=ALS))}
    donemler = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
                ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026", "2015-01-01", "2026-12-31")]
    L = ["BILESEN TESTI 2 (12 Ara 2026). Yeni CANLI = ucuzluk sarti yok + takip stop 20/25. 5 hisse, 15 kosu ortancasi (en kotu).", ""]
    sonuc = {}
    for ad_d, b0, b1 in donemler:
        m = (idx >= b0) & (idx <= b1)
        rng = np.random.default_rng(111)
        U = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}")
        for ad, (SS, kw) in V.items():
            vals, nak, nis, dd = [], [], [], []
            for u in U:
                e, T, _ = sim(idx[m], C[m], SS[m], PC[m], VR[m], TK[m], N=5, sira=u, **CANLI, **kw)
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); nis.append(len(T))
                dd.append(float((d_ / d_.cummax() - 1).min()))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            L.append(f"  {ad:22s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | en buyuk dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f} | islem {int(np.median(nis))}")
    L.append("")
    for ad in list(V)[1:]:
        ok = all(sonuc[(d, ad)] > sonuc[(d, "CANLI")] for d, *_ in donemler[:4]) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", "CANLI")]
        L.append(f"KARAR {ad}: {'KABUL' if ok else 'RET'}")
    txt = "\n".join(L)
    (R / "bilesen2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


_DONEMLER = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
             ("2025-26", "2025-01-01", "2026-12-31"), ("2015-2026", "2015-01-01", "2026-12-31")]
_CANLI2 = {"ek_stop": lambda i, j, p, gf, gt, gun: "STOP zarar 20" if p <= gf * 0.80 else None,
           "geri_gir": lambda i, j, p, cp, cg, gun: p >= cp * 1.10, "slot_tut": True, "iz": (0.20, 0.25), "karal": 90,
           "faizli": False}   # 12 Ara (Teoman): bos nakit faiz kazanmaz, en kotu durumdan hesap


def _kos_tablo(idx, C, S, PC, VR, TK, V, baslik, dosya, taban="CANLI"):
    """V: {ad: (N, sira_fn | None)}; sira_fn(m) -> matris (yuksek once). None = 15 rastgele kosu ortancasi.
    KARAR: her donemde tabandan iyi ve tek parcada en az %10 iyi -> KABUL."""
    L = [baslik, ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        m = (idx >= b0) & (idx <= b1)
        rng = np.random.default_rng(111)
        U = [rng.random(C[m].shape) for _ in range(15)]
        L.append(f"== {ad_d}")
        for ad, (N, sf) in V.items():
            Us = U if sf is None else [sf(m)]
            vals, nak, dd = [], [], []
            for u in Us:
                e, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=N, sira=u, **_CANLI2)
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            L.append(f"  {ad:30s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | en buyuk dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f}")
    L.append("")
    for ad in V:
        if ad == taban:
            continue
        ok = all(sonuc[(d, ad)] > sonuc[(d, taban)] for d, *_ in _DONEMLER[:4]) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", taban)]
        L.append(f"KARAR {ad}: {'KABUL' if ok else 'RET'}")
    txt = "\n".join(L)
    (R / dosya).write_text(txt, encoding="utf-8")
    print(txt)


def secim_n_test():
    """12 Ara. Yeni CANLI (ucuzluk sarti yok, takip stop 20/25) ile:
      1) hisse sayisi 3 / 7 / 10 (taban 5, rastgele secim);
      2) AL 5'ten fazlayken secim sirasi: v3 yuksek once / cift tik once sonra v3 (sitedeki siralama) / Percentile dusuk once.
    KARAR (veriye bakmadan): her donemde 5 hisse rastgele secimden iyi ve 2015-2026'da en az %10 iyi -> KABUL."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    vr, tk, pc = VR.values, TK.fillna(0).values, PC.values
    V = {"CANLI": (5, None), "3 hisse": (3, None), "7 hisse": (7, None), "10 hisse": (10, None),
         "sira: v3 yuksek once": (5, lambda m: np.nan_to_num(vr[m], nan=-1)),
         "sira: cift tik once, sonra v3": (5, lambda m: 10 * tk[m] + np.nan_to_num(vr[m], nan=-1)),
         "sira: Percentile dusuk once": (5, lambda m: -np.nan_to_num(pc[m], nan=100))}
    _kos_tablo(idx, C, S, PC, VR, TK, V, "HISSE SAYISI VE SECIM SIRASI (12 Ara 2026). Yeni CANLI. Rastgele: 15 kosu ortancasi.", "secim_n_sonuc.txt")


def faz_m_test():
    """12 Ara (madde 3: nakitte bekleme). Faz motoru yeni sinyali faz_m bar surmeden degistirmiyor (canli 3).
    Daha erken donus: faz_m = 2 ve 1. Panel her ayar icin yeniden hesaplanir. 5 hisse, 15 kosu, yeni CANLI.
    KARAR (veriye bakmadan): her donemde faz_m=3'ten iyi ve 2015-2026'da en az %10 iyi -> KABUL."""
    global UZUN
    sonuc_L = []
    P_ = {}
    for fm in (3, 2, 1):
        E.DEFAULTS["faz_m"] = fm
        UZUN = True
        EKSTRA.clear()
        P_[fm] = panel()
        UZUN = False
    E.DEFAULTS["faz_m"] = 3
    L = ["FAZ KALICILIK (faz_m) TESTI (12 Ara 2026). Yeni CANLI, 5 hisse, 15 kosu ortancasi.", ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for fm in (3, 2, 1):
            idx, C, S, PC, VR, TK, xu, m3 = P_[fm]
            m = (idx >= b0) & (idx <= b1)
            rng = np.random.default_rng(111)
            vals, nak = [], []
            for _ in range(15):
                u = rng.random(C[m].shape)
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=u, **_CANLI2)
                vals.append(e["deger"].iloc[-1] / e["deger"].iloc[0]); nak.append(float((e["nakit"] / e["deger"]).mean()))
            sonuc[(ad_d, fm)] = float(np.median(vals))
            L.append(f"  faz_m={fm}{' (CANLI)' if fm == 3 else ''}   x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | nakit %{100 * np.median(nak):.0f}")
    L.append("")
    for fm in (2, 1):
        ok = all(sonuc[(d, fm)] > sonuc[(d, 3)] for d, *_ in _DONEMLER[:4]) and sonuc[("2015-2026", fm)] >= 1.10 * sonuc[("2015-2026", 3)]
        L.append(f"KARAR faz_m={fm}: {'KABUL' if ok else 'RET'}")
    txt = "\n".join(L)
    (R / "faz_m_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)



def nakit_test():
    """12 Ara (Teoman: 'nakitte bekleme sorunu ne yaratiyor, cozumu ne?').
    Teshis: faz motoru alim tarafini yalniz Percentile <= 35 iken veriyor (engine c1). Ucuzluk sarti kutudan kalkti ama faz icinde duruyor;
    yukseliste hisseler bu bolgeye inmedigi icin sistem nakitte bekliyor, dususte ise her sey ucuz oldugundan cok islem aciyor.
    A) faz ucuzluk esigi (c1): 35 (CANLI) / 50 / 65 / 100 (sartsiz). Panel her ayar icin yeniden hesaplanir.
    B) bos nakit: mevduat (CANLI) / BIST100 (nakit endekslenmesi, kurumsal fonlarin 'cash equitization' uygulamasi) / yari yariya.
    5 hisse, 15 kosu, yeni CANLI kural. KARAR (veriye bakmadan): her donemde CANLI'dan iyi ve 2015-2026'da en az %10 iyi -> KABUL."""
    global UZUN
    Pn = {}
    for c1 in (35, 50, 65, 100):
        E.DEFAULTS["c1_esik"] = c1
        UZUN = True
        EKSTRA.clear()
        Pn[c1] = panel()
        UZUN = False
    E.DEFAULTS["c1_esik"] = 35
    xv = Pn[35][6].values.astype(float)
    V = {"CANLI (c1 35, nakit mevduatta)": (35, None), "A c1 50": (50, None), "A c1 65": (65, None), "A c1 yok": (100, None),
         "B nakit endekste": (35, 1.0), "B nakit yari endeks": (35, 0.5)}
    L = ["NAKIT TESTI (12 Ara 2026). 5 hisse, 15 kosu ortancasi (en kotu), en buyuk dusus, nakit payi.", ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for ad, (c1, w) in V.items():
            idx, C, S, PC, VR, TK, xu, m3 = Pn[c1]
            m = (idx >= b0) & (idx <= b1)
            rng = np.random.default_rng(111)
            vals, nak, dd = [], [], []
            for _ in range(15):
                u = rng.random(C[m].shape)
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=u, nakit_endeks=None if w is None else (w, xv[m]), **_CANLI2)
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            L.append(f"  {ad:32s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | en buyuk dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f}")
    L.append("")
    tb = "CANLI (c1 35, nakit mevduatta)"
    for ad in list(V)[1:]:
        ok = all(sonuc[(d, ad)] > sonuc[(d, tb)] for d, *_ in _DONEMLER[:4]) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", tb)]
        L.append(f"KARAR {ad}: {'KABUL' if ok else 'RET'}")
    txt = "\n".join(L)
    (R / "nakit_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def faizsiz_test():
    """12 Ara (Teoman): bos nakit faiz kazanmasin (en kotu durum), sonuc nasil? Canli kural, 5 hisse, 15 kosu. Karar yok, bilgi."""
    global UZUN
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    rr = faiz_serisi(idx)
    L = ["FAIZSIZ NAKIT (12 Ara 2026). Canli kural, 5 hisse, 15 kosu ortancasi (en kotu). Bos nakit faiz kazanmiyor.", ""]
    for ad_d, b0, b1 in _DONEMLER:
        m = (idx >= b0) & (idx <= b1)
        ii = np.flatnonzero(m)
        dt = np.diff(idx.values[ii]).astype("timedelta64[D]").astype(float) / 365.0
        mevn = float(np.prod(1 + rr[ii[1:]] * 0.85 * dt))
        xm = xu.values[m]
        rng = np.random.default_rng(111)
        U = [rng.random(C[m].shape) for _ in range(15)]
        out = {}
        for faizli in (True, False):
            out[faizli] = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=u, **{**_CANLI2, "faizli": faizli})[0]["deger"].pipe(lambda d: d.iloc[-1] / d.iloc[0]) for u in U]
        L.append(f"== {ad_d}: stopajli mevduat x{mevn:.2f} | BIST100 x{xm[-1] / xm[0]:.2f}")
        L.append(f"  nakit faizde   x{np.median(out[True]):7.2f} (en kotu x{np.min(out[True]):6.2f})")
        L.append(f"  nakit faizsiz  x{np.median(out[False]):7.2f} (en kotu x{np.min(out[False]):6.2f})")
    txt = "\n".join(L)
    (R / "faizsiz_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)



def nakit_teshis():
    """12 Ara. Nakit nereden geliyor? Canli kural, 5 hisse, faizsiz, 15 kosu. Her gun bos yerler uce ayrilir:
      (a) stop sonrasi 120 gun bos tutulan yer (slot_tut), (b) AL veren aday yok, (c) aday var ama alinmadi (olmamali).
    Ayrica gunluk AL aday sayisi ve faz alim kosulunda hangi IKARUS sartlarinin takildigi (bilgi)."""
    global UZUN, IZLEME
    UZUN = True
    EKSTRA.clear()
    idx, C, S, PC, VR, TK, xu, m3 = panel()
    UZUN = False
    Sv = S.astype(str).values
    al = np.isin(Sv, ["AL cift tik", "AL tek tik"]).sum(axis=1)
    durum = {k: (Sv == k).sum(axis=1) for k in ["BEKLE TEKNIK", "BEKLE KACTI", "PAHALI (kar al)", "ORTA diger", "ORTA ucuz+faz alim", "ZAYIF", "VERI YOK"]}
    L = ["NAKIT TESHISI (12 Ara 2026). Canli kural, 5 hisse, faizsiz, 15 kosu. Gunluk ortalama bos yer (5 uzerinden) ve sebebi.", ""]
    for ad_d, b0, b1 in _DONEMLER:
        m = (idx >= b0) & (idx <= b1)
        rng = np.random.default_rng(111)
        bos, stp, adaysiz, elde_, gun_n = 0.0, 0.0, 0.0, 0.0, 0
        for _ in range(15):
            IZLEME = []
            sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), **_CANLI2)
            Z = pd.DataFrame(IZLEME, columns=["gun", "elde", "stop_bos", "sat"]).set_index("gun")
            IZLEME = None
            a = pd.Series(al[m], index=idx[m]).reindex(Z.index).fillna(0).values
            b = 5 - Z["elde"].values
            sb = np.minimum(Z["stop_bos"].values, b)
            kalan = b - sb
            ad_yok = np.where(a == 0, kalan, np.maximum(kalan - a, 0))
            bos += b.mean(); stp += sb.mean(); adaysiz += ad_yok.mean(); elde_ += Z["elde"].mean(); gun_n += 1
        mm = m
        L.append(f"== {ad_d}: bos yer {bos / gun_n:.2f}/5 = %{20 * bos / gun_n:.0f} nakit | stop sonrasi bos tutulan {stp / gun_n:.2f} | AL aday yok {adaysiz / gun_n:.2f}"
                 f" | gunluk AL aday ort {al[mm].mean():.1f}, AL'siz gun %{100 * (al[mm] == 0).mean():.0f}")
        L.append("   iyi bilancolu hisselerin gunluk durumu: " + ", ".join(f"{k} {v[mm].mean():.1f}" for k, v in durum.items()))
    txt = "\n".join(L)
    (R / "nakit_teshis_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def _panel_ayar(**ayar):
    global UZUN
    eski = {k: E.DEFAULTS[k] for k in ayar}
    E.DEFAULTS.update(ayar)
    UZUN = True
    EKSTRA.clear()
    try:
        return panel()
    finally:
        UZUN = False
        E.DEFAULTS.update(eski)


def _sim_tablo(V, baslik, dosya, taban):
    """V: {ad: panel tuple}. 5 hisse, 15 kosu, CANLI (faizsiz). KARAR: her donemde tabandan iyi + toplamda >= %10 iyi."""
    L = [baslik, ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for ad, (idx, C, S, PC, VR, TK, xu, m3) in V.items():
            m = (idx >= b0) & (idx <= b1)
            rng = np.random.default_rng(111)
            vals, nak, dd = [], [], []
            for _ in range(15):
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), **_CANLI2)
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            L.append(f"  {ad:34s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | en buyuk dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f}")
    L.append("")
    for ad in V:
        if ad == taban:
            continue
        ok = all(sonuc[(d, ad)] > sonuc[(d, taban)] for d, *_ in _DONEMLER[:4]) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", taban)]
        L.append(f"KARAR {ad}: {'KABUL' if ok else 'RET'}")
    txt = "\n".join(L)
    (R / dosya).write_text(txt, encoding="utf-8")
    print(txt)


def faz_ic_test():
    """12 Ara. Faz motorunun ic sartlari tek tek devre disi (c1 ucuzluk ayri test edildi):
    c2 toparlanma >= 6, c3 IKARUS toplam >= 36, c4 haftalik <= 50, c5 hacim >= 1,2, c6 makro GENISLEME/RISK-ON.
    Canli kural, 5 hisse, 15 kosu, bos nakit faizsiz. KARAR (veriye bakmadan): her donemde CANLI'dan iyi ve toplamda en az %10 iyi -> KABUL."""
    V = {"CANLI": _panel_ayar()}
    for k, ad in (("c2", "toparlanma"), ("c3", "IKARUS toplam"), ("c4", "haftalik"), ("c5", "hacim"), ("c6", "makro")):
        V[f"{k} {ad} sarti yok"] = _panel_ayar(faz_yok=(k,))
    _sim_tablo(V, "FAZ IC SARTLARI (12 Ara 2026). 5 hisse, 15 kosu ortancasi, bos nakit faizsiz.", "faz_ic_sonuc.txt", "CANLI")


def rejim_test():
    """12 Ara (Teoman: 'piyasanin durumuna gore degisken bir sey'). Onceden sabit TEK varyant:
    BIST100 200 gunluk ortalamasinin USTUNDEYSE (yukselis) faz ucuzluk esigi c1 = 50, ALTINDAYSA canli 35.
    Mantik: yukseliste hisseler 35'e inmiyor, nakit birikiyor; dususte sikilik korunur. Ortalama o gun bilinenle (bir gun gecikmeli).
    KARAR (veriye bakmadan): her donemde CANLI'dan iyi ve toplamda en az %10 iyi -> KABUL."""
    P35 = _panel_ayar()
    P50 = _panel_ayar(c1_esik=50)
    idx, C, S, PC, VR, TK, xu, m3 = P35
    x = xu.reindex(idx).ffill()
    yuk = (x > x.rolling(200).mean()).shift(1).fillna(False).values
    S2 = S.copy(); TK2 = TK.copy()
    S50 = P50[2].reindex(index=idx, columns=S.columns); TK50 = P50[5].reindex(index=idx, columns=S.columns)
    S2.loc[yuk] = S50.loc[yuk]; TK2.loc[yuk] = TK50.loc[yuk]
    V = {"CANLI": P35, "REJIM: yukseliste c1 50": (idx, C, S2, PC, VR, TK2, xu, m3)}
    _sim_tablo(V, f"REJIME GORE FAZ ESIGI (12 Ara 2026). Yukselis gunu orani %{100 * yuk.mean():.0f}. 5 hisse, 15 kosu, faizsiz.", "rejim_sonuc.txt", "CANLI")



def zirve52_test():
    """12 Ara. Ikinci strateji: 52 haftalik zirveye yakinlik (George ve Hwang 2004), yalniz ana sistemin bos biraktigi yerlere.
    Aday: iyi bilanco (v3 sirasi >= 0,8), likit, ana sistemde AL degil (bilanco/pahali/kacti/teknik durumlarindan biri),
    kapanis son 252 gunun en yuksek kapanisinin %95'i ya da ustunde. Oncelik her zaman gercek AL'de.
    Trend pozisyonuna kar al (P >= 90) uygulanmaz (zirvedeki hisse zaten pahali bolgede); cikis takip stop 20/25, bilanco bozuldu,
    zarar stopu -%20. 5 hisse, 15 kosu, bos nakit faizsiz.
    KARAR (veriye bakmadan): 2015-17, 2018-20, 2021-24, 2025-26 her birinde CANLI'dan iyi ve 2015-2026'da en az %10 iyi -> KABUL."""
    global TRENDLER
    idx, C, S, PC, VR, TK, xu, m3 = _panel_ayar()
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0) > 0
    zirve = C.ffill().rolling(252, min_periods=200).max()
    yakin = (C >= 0.95 * zirve) & C.notna()
    Sv = S.astype(str)
    aday = yakin & LK & (VR >= 0.8) & Sv.isin(["BEKLE TEKNIK", "BEKLE KACTI", "PAHALI (kar al)"])
    S2 = S.where(~aday, "AL trend")
    ALS = {"AL cift tik", "AL tek tik", "AL trend"}
    L = ["52 HAFTALIK ZIRVE (12 Ara 2026). Bos yerlere trend stratejisi. 5 hisse, 15 kosu ortancasi, faizsiz.",
         f"Gunluk trend aday ortalamasi: {aday.sum(axis=1).mean():.1f}", ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        m = (idx >= b0) & (idx <= b1)
        L.append(f"== {ad_d}")
        for ad, SS, kw in (("CANLI", S, {}), ("TREND bos yerlere", S2, dict(al_set=ALS, doldur_son=True, trend_muaf=True))):
            rng = np.random.default_rng(111)
            vals, nak, dd, tr = [], [], [], []
            for _ in range(15):
                TRENDLER = set()
                e, T, _x = sim(idx[m], C[m], SS[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), **_CANLI2, **kw)
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
                t_ = T[T["neden"].str.contains("trend", na=False)] if len(T) else T
                tr.append((len(t_), float(t_["getiri"].mean()) if len(t_) else float("nan")))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            ek = f" | trend islem {int(np.median([a for a, _ in tr]))}, ort getiri %{np.nanmedian([b for _, b in tr]):.1f}" if ad != "CANLI" else ""
            L.append(f"  {ad:20s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | en buyuk dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f}{ek}")
    ok = all(sonuc[(d, "TREND bos yerlere")] > sonuc[(d, "CANLI")] for d, *_ in _DONEMLER[:4]) and \
        sonuc[("2015-2026", "TREND bos yerlere")] >= 1.10 * sonuc[("2015-2026", "CANLI")]
    L += ["", f"KARAR TREND bos yerlere: {'KABUL' if ok else 'RET'}"]
    TRENDLER = set()
    txt = "\n".join(L)
    (R / "zirve52_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def yeni_olcu_test():
    """13 Ara (Teoman: 'Is Yatirim disinda, klasik F/K-PD/DD disinda yontemler'). VERIYE BAKMADAN sabitlendi.
    Not: kar kalitesi (tahakkuk, Sloan 1996) 22 Kas'ta 'nakit_kal' olarak denendi (egitimde iyi, testte ters) -> TEKRAR DENENMEZ.
    Olculer (sanayi/hizmet, her bilanco olayi; giris = varsayilan yayin gunu, 126 gun piyasa ortancasina gore fazla getiri):
      1) varlik_reel: toplam varligin 1 yillik reel (TUFE) buyumesi. DUSUK iyi. Cooper-Gulen-Schill (2008) 'asset growth';
         Turkiye dahil uluslararasi orneklerde de bulunmus (Watanabe vd. 2013).
      2) dovpoz: net yabanci para pozisyonu (4BE) / ozkaynak, ayni bilancodan ham degerler. YUKSEK iyi (doviz fazlasi olan
         sirket TL deger kaybindan kazanir; Turkiye'de kronik deger kaybi). Kur soku donemleri (2018, 2021) dogal test.
    Yontem: donem kesitinde 5 dilim (en az 25 hisse), D5 = olcude en iyi yon.
    KABUL: tum olaylarda t >= 2 VE 2014-17, 2018-20, 2021-24, 2025+ donemlerinin HER BIRINDE D5-D1 > 0.
    Kabul eden olcu v3'e eklenip canli kuralla portfoy testi ayrica yapilir. Ek bilgi (karara girmez): v3 >= 0,8 alt evreni."""
    from . import firsat_bt as FB
    from . import temel as _T
    G = _T.gecmis_birlesik()
    # doviz pozisyonu ham degerlerden (birim cevrimi oncesi; 4BE ve 2O ayni rapordan)
    DP = {}
    for h, g in G.items():
        tab = {tuple(map(int, k.split("/"))): v for k, v in g["tab"].items()}
        for d in tab:
            b = tab.get(_T._bilanco_donemi(tab, d), {})
            fx, oz = b.get("4BE"), b.get("2O")
            if fx is not None and oz and oz > 0:
                DP[(h, f"{d[0]}/{d[1]:02d}")] = fx / oz
    O = B.olaylar(G, D.m3())
    px = D.prices(sorted(O["t"].unique()), start="2013-01-01")
    FB.HAM_DONDUR = True
    A = FB.puanlar(O, px)
    FB.HAM_DONDUR = False
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    r = Cx.shift(-126) / Cx - 1
    F126 = r.sub(r.median(axis=1), axis=0)
    A["f126"] = [F126.at[pd.Timestamp(g), t] if pd.Timestamp(g) in F126.index and t in F126.columns else np.nan for t, g in zip(A.t, A.giris)]
    A["yil"] = pd.to_datetime(A["giris"]).dt.year
    v, v1, tf = (pd.to_numeric(A[c], errors="coerce") for c in ("varlik", "varlik1", "tufe1"))
    A["varlik_reel"] = (v / v1 / tf - 1).where((v > 0) & (v1 > 0) & (tf > 0))
    A["dovpoz"] = [DP.get((t, d), np.nan) for t, d in zip(A.t, A.donem)]
    A["dovpoz"] = A["dovpoz"].clip(-5, 5)
    km = lambda x: 100 * x.clip(x.quantile(.05), x.quantile(.95)).mean() if len(x) > 10 else np.nan
    def tt(a, b):
        a, b = a.clip(a.quantile(.05), a.quantile(.95)), b.clip(b.quantile(.05), b.quantile(.95))
        return (a.mean() - b.mean()) / np.sqrt(a.var() / len(a) + b.var() / len(b))
    donemler = (("2014-17", A.yil.between(2014, 2017)), ("2018-20", A.yil.between(2018, 2020)), ("2021-24", A.yil.between(2021, 2024)), ("2025+", A.yil >= 2025))
    L = ["YENI OLCULER OLAY TESTI (13 Ara 2026). Sanayi/hizmet, 126g piyasa ortancasina gore fazla %, kirpik ort. D5 = iyi yon.",
         "KABUL: tum olaylarda t >= 2 ve 4 donemin her birinde D5-D1 > 0.", ""]
    for ad, f, yon in (("varlik_reel (dusuk iyi)", "varlik_reel", -1), ("dovpoz (yuksek iyi)", "dovpoz", 1)):
        a = A[A[f].notna() & A.f126.notna()].copy()
        a["s"] = yon * a[f]
        a["dl"] = a.groupby("donem")["s"].transform(lambda s: (s.rank(pct=True) * 5).clip(upper=4.999).astype(int) + 1 if len(s) >= 25 else np.nan)
        a = a.dropna(subset=["dl"])
        if len(a) < 300:
            L.append(f"{ad}: az veri ({len(a)}) -> RET"); continue
        t_all = tt(a.loc[a.dl == 5, "f126"], a.loc[a.dl == 1, "f126"])
        gecti = t_all >= 2
        L.append(f"== {ad}: olay {len(a)}, hisse {a.t.nunique()}, donem {a.donem.min()}..{a.donem.max()} | D1..D5: "
                 + " ".join(f"{km(a.loc[a.dl == i, 'f126']):+5.1f}" for i in range(1, 6)) + f" | t {t_all:+.1f}")
        for p, m in donemler:
            b = a[m.reindex(a.index, fill_value=False)]
            if len(b) < 100:
                L.append(f"   {p}: n={len(b)} az"); gecti = False; continue
            fark = km(b.loc[b.dl == 5, "f126"]) - km(b.loc[b.dl == 1, "f126"])
            gecti &= fark > 0
            L.append(f"   {p}: n={len(b):5d} D5-D1 {fark:+5.1f} (t {tt(b.loc[b.dl == 5, 'f126'], b.loc[b.dl == 1, 'f126']):+.1f})")
        u = a[a.v3r >= 0.8]
        if len(u) > 100:
            L.append(f"   bilgi, v3 >= 0,8 icinde: D5 {km(u.loc[u.dl == 5, 'f126']):+.1f} D1 {km(u.loc[u.dl == 1, 'f126']):+.1f} (n {len(u)})")
        L.append(f"   KARAR: {'KABUL -> portfoy testi' if gecti else 'RET'}")
    txt = "\n".join(L)
    (R / "yeni_olcu_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def _dovpoz_ek(O, G):
    """OLAY_EK: olaylara doviz pozisyonu (4BE / 2O, ayni bilancodan ham degerler)."""
    from . import temel as _T
    DP = {}
    for h, g in G.items():
        tab = {tuple(map(int, k.split("/"))): v for k, v in g["tab"].items()}
        for d in tab:
            b = tab.get(_T._bilanco_donemi(tab, d), {})
            fx, oz = b.get("4BE"), b.get("2O")
            if fx is not None and oz and oz > 0:
                DP[(h, f"{d[0]}/{d[1]:02d}")] = max(-5.0, min(5.0, fx / oz))
    O = O.copy()
    O["dovpoz"] = [DP.get((t, d), np.nan) for t, d in zip(O.t, O.donem)]
    return O


def dovpoz_portfoy_test():
    """13 Ara. Doviz pozisyonu olay testinde KABUL (t 3,8, 4 donemin hepsi +). Portfoye katkisi var mi? VERIYE BAKMADAN sabit:
      A: v3'e dorduncu bilesen (doviz pozisyonu donem ici sirasi; hareket, kalite, deger ile esit agirlik; eksikse 0,5)
      B: doviz pozisyonu donem ici en kotu %20'lik dilimde v3r = 0 (AL alinmaz; eldeyse yeni bilancoda 'bilanco bozuldu' satilir)
    Canli kural (_CANLI2: bos nakit faizsiz), 5 hisse, 15 rastgele kosu ortancasi, uzun veri; M3 25 gun gecikmeli (temel.py).
    KARAR: 4 donemin her birinde CANLI'dan iyi VE 2015-2026'da en az %10 iyi -> KABUL (canliya almak Teoman onayi)."""
    global UZUN, OLAY_EK
    from . import firsat_bt as FB
    Pn = {}
    OLAY_EK = _dovpoz_ek
    for v in (None, "A", "B"):
        FB.DOVPOZ = v
        UZUN = True
        EKSTRA.clear()
        Pn[v] = panel()
        UZUN = False
    FB.DOVPOZ = None
    OLAY_EK = None
    V = {"CANLI": None, "A v3'e dorduncu bilesen": "A", "B en kotu %20 alinmaz": "B"}
    L = ["DOVIZ POZISYONU PORTFOY TESTI (13 Ara 2026). Canli kural, faizsiz nakit, 5 hisse, 15 kosu ortancasi (en kotu).", ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for ad, v in V.items():
            idx, C, S, PC, VR, TK, xu, m3 = Pn[v]
            m = (idx >= b0) & (idx <= b1)
            rng = np.random.default_rng(111)
            vals, nak, dd, nis = [], [], [], []
            for _ in range(15):
                u = rng.random(C[m].shape)
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=u, **_CANLI2)
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
                nis.append(len(T))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            L.append(f"  {ad:26s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | en buyuk dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f} | islem {int(np.median(nis))}")
    L.append("")
    for ad in list(V)[1:]:
        ok = all(sonuc[(d, ad)] > sonuc[(d, "CANLI")] for d, *_ in _DONEMLER[:4]) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", "CANLI")]
        L.append(f"KARAR {ad}: {'KABUL' if ok else 'RET'}")
    txt = "\n".join(L)
    (R / "dovpoz_portfoy_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def teshis_bolen():
    """15 Ara. Teoman: 'sistem sadece enflasyonist ortamda mi calisiyor? enflasyon 30'lara iniyor'.
    Faz motorunda fiyat M3'e bolunuyor (Percentile = M3'e gore son 200 barin neresi). Bolen degisirse sinyal sayisi
    yillara gore nasil degisir? GETIRIYE BAKILMAZ; yalniz sinyal sayisi (veri avi olmasin diye).
    Bolenler: M3 (canli), TUFE, BIST100 (aylik kapanis), SABIT (nominal). Makro (c6) hepsinde M3'te kalir.
    Donem 2006-2026 (M3 2005-12'den), bugun listelenen hisseler (batanlar yok; sayim icin onemsiz).
    ONCEDEN SABIT SECIM: kararlilik = dusuk enflasyon yillari (yillik TUFE < %12) gunluk alim-sinyal payi ortalamasi /
    yuksek enflasyon yillari (TUFE >= %30) ortalamasi. Aday = |log(kararlilik)| en kucuk olan bolen; sart: yuksek
    enflasyon yillarinda payi M3'un en az yarisi (bugunku firsatlar kaybolmasin). Secilen aday ayrica portfoy testine girer."""
    import gzip as _gz, json as _js
    from . import banka_zaman as BZ
    L0 = []
    m3 = D.m3()
    tf = BZ.tufe_uzun(L0)
    xu = _xu_duzelt(D.xu100(start="2005-01-01"))
    xum = xu.resample("MS").last()
    bolenler = {"M3": None, "TUFE": tf, "BIST100": xum, "SABIT": pd.Series(1.0, index=m3.index)}
    hs = sorted(_js.loads(_gz.decompress((R / "gecmis.json.gz").read_bytes())).keys())
    px = D.prices(hs, start="2005-01-01")
    print(f"teshis_bolen: {len(px)} hisse", flush=True)
    say = {k: [] for k in bolenler}
    for i, (t, df) in enumerate(sorted(px.items())):
        if len(df) < 300:
            continue
        for k, b in bolenler.items():
            try:
                r = E.compute(df, xu, m3, "D", sig_mod="faz", bolen=b)
            except Exception:
                continue
            r = r[r.index >= "2006-06-01"]
            say[k].append(pd.DataFrame({"al": r.sinyal.isin(AL).astype(float), "ucuz": (r.percentile <= 35).astype(float)}, index=r.index))
        if i % 100 == 0:
            print(f"  {i}/{len(px)}", flush=True)
    yil_tufe = (tf / tf.shift(12) - 1).groupby(tf.index.year).mean() * 100
    yil_m3 = (m3 / m3.shift(12) - 1).groupby(m3.index.year).mean() * 100
    xr = (xum / m3.reindex(xum.index)).dropna()
    yil_xr = (xr / xr.shift(12) - 1).groupby(xr.index.year).last() * 100
    T = {}
    for k, parts in say.items():
        A = pd.concat(parts)
        g = A.groupby(A.index.year)
        T[k] = pd.DataFrame({"al": 100 * g.al.mean(), "ucuz": 100 * g.ucuz.mean(), "n": g.size()})
    L = ["TESHIS BOLEN (15 Ara 2026). Faz alim sinyali payi (% hisse-gun) ve Percentile <= 35 payi, yillara gore. Getiri YOK.",
         "Sutunlar: TUFE yillik %, M3 yillik %, BIST100/M3 yillik % | her bolen icin alim% / ucuz%", ""]
    bas = f"{'yil':5s} {'TUFE':>6s} {'M3':>6s} {'XU/M3':>6s} | " + " | ".join(f"{k:>13s}" for k in bolenler)
    L.append(bas)
    for y in range(2006, 2027):
        satir = f"{y:5d} {yil_tufe.get(y, np.nan):6.1f} {yil_m3.get(y, np.nan):6.1f} {yil_xr.get(y, np.nan):6.1f} | "
        satir += " | ".join(f"{T[k].al.get(y, np.nan):5.2f} / {T[k].ucuz.get(y, np.nan):5.1f}" for k in bolenler)
        L.append(satir)
    L.append("")
    dus = [y for y in range(2006, 2027) if yil_tufe.get(y, 99) < 12]
    yuk = [y for y in range(2006, 2027) if yil_tufe.get(y, 0) >= 30]
    L.append(f"dusuk enflasyon yillari: {dus}")
    L.append(f"yuksek enflasyon yillari: {yuk}")
    m3_yuk = T["M3"].al.reindex(yuk).mean()
    secim = []
    for k in bolenler:
        d_, y_ = T[k].al.reindex(dus).mean(), T[k].al.reindex(yuk).mean()
        kr = d_ / y_ if y_ > 0 else np.nan
        uygun = y_ >= 0.5 * m3_yuk
        secim.append((abs(np.log(kr)) if kr and kr > 0 else 9, k, kr, uygun))
        L.append(f"  {k:8s}: dusuk {d_:.2f} / yuksek {y_:.2f} -> kararlilik {kr:.2f} | yuksekte M3'un yarisi kadar mi: {uygun}")
    aday = [x for x in sorted(secim) if x[3]]
    L.append(f"\nSECILEN ADAY (onceden sabit kural): {aday[0][1] if aday else 'yok'}")
    txt = "\n".join(L0 + L)
    (R / "teshis_bolen_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def al_hunisi():
    """15 Ara. Teshis: faz sinyali eski yillarda da bol (teshis_bolen) ama AL 2015-23'te gunde 0,2-0,8. Kayip hangi adimda?
    Getiriye bakilmaz. Gunluk ortalama hisse sayisi, yillara gore, AL kutusunun sirasiyla:
      tum -> v3 verisi var (guncel bilanco) -> v3 >= 0,8 ve kotu degil -> sert dusus degil -> P < 80 -> kacmadi -> faz/HA alim -> likit.
    Ayrica: faz alimdaki hisselerin bilanco durumu dagilimi; v3 iyi / digerlerinde faz alim orani (iliskili mi?)."""
    global UZUN
    ham = {}
    UZUN = True
    idx, C, S, PC, VR, TK, xu, m3 = panel(ham)
    UZUN = False
    m3g = m3.copy(); m3g.index = m3g.index + pd.offsets.MonthBegin(1)
    m3_ref = float(m3[m3.index <= pd.Timestamp("2021-01-01")].iloc[-1])
    rows = []
    for t, (ix, v3r, kotu, guncel, pct, o5, o20x, taban10, fz, ha, vol) in ham.items():
        esik = 5e6 * np.minimum(1.0, m3g.reindex(ix, method="ffill").values / m3_ref) if LIKIT_MOD != "goreli" or "esik" not in LIKIT_BILGI else LIKIT_BILGI["esik"].reindex(ix).ffill().fillna(5e6).values
        var = guncel & ~np.isnan(v3r)
        iyi = var & (np.nan_to_num(v3r) >= 0.8) & ~kotu
        sert = (o20x < -25) | ((taban10 >= 4) & (o20x < -15))
        a1 = iyi & ~sert
        a2 = a1 & (pct < 80)
        a3 = a2 & ~((o20x > 10) | (o5 > 15))
        tek = fz | ha
        a4 = a3 & tek
        a5 = a4 & (vol > esik)
        df = pd.DataFrame({"tum": 1.0, "var": var, "iyi": iyi, "a1": a1, "a2": a2, "a3": a3, "a4": a4, "a5": a5,
                           "faz": tek, "faz_var": tek & var, "faz_iyi": tek & iyi,
                           "faz_zayif": tek & var & (np.nan_to_num(v3r, nan=1) < 0.6),
                           "iyi_n": iyi, "digervar": var & ~iyi, "faz_digervar": tek & var & ~iyi}, index=ix).astype(float)
        rows.append(df[(df.index >= "2014-06-01")])
    A = pd.concat(rows)
    gun = A.groupby(A.index).sum()
    y = gun.groupby(gun.index.year).mean()
    L = ["AL HUNISI (15 Ara 2026). Gunluk ortalama hisse sayisi. Getiri yok.",
         "tum | v3 var | v3>=0,8 | sert dusus degil | P<80 | kacmadi | +faz/HA alim | +likit(=AL) || faz alimdaki: toplam / v3 var / v3 iyi / zayif",
         "      faz orani: v3 iyi hisselerde % | diger v3'lu hisselerde %"]
    for yy, r in y.iterrows():
        o1 = 100 * r.faz_iyi / r.iyi_n if r.iyi_n else np.nan
        o2 = 100 * r.faz_digervar / r.digervar if r.digervar else np.nan
        L.append(f"{yy}: {r.tum:5.0f} | {r['var']:5.0f} | {r.iyi:5.1f} | {r.a1:5.1f} | {r.a2:5.1f} | {r.a3:5.1f} | {r.a4:5.2f} | {r.a5:5.2f} || "
                 f"{r.faz:5.1f} / {r.faz_var:5.1f} / {r.faz_iyi:5.2f} / {r.faz_zayif:5.1f} || faz% iyi {o1:4.1f} | diger {o2:4.1f}")
    txt = "\n".join(L)
    (R / "al_hunisi_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)



def likidite_test():
    """15 Ara. Olcum duzeltmesi (kural degisikligi degil): test likidite esigi M3 olcekli sabit TL yerine goreli yuzdelik.
    Canli taramada likidite sarti yok. CANLI kural (_CANLI2, bos nakit faizsiz), 5 hisse, 15 rastgele kosu ortancasi.
    Iki olcum yan yana: ESKI (m3 olcekli) / YENI (goreli). Kabul sarti yok; yeni olcum testlerin varsayilani olur."""
    global UZUN, LIKIT_MOD
    Pn = {}
    for mod in ("m3", "goreli", "piyasa"):
        LIKIT_MOD = mod
        UZUN = True
        EKSTRA.clear()
        Pn[mod] = panel()
        UZUN = False
    LIKIT_MOD = "piyasa"
    L = ["LIKIDITE OLCUM DUZELTMESI (15 Ara 2026). Canli kural, faizsiz, 5 hisse, 15 kosu ortancasi (en kotu).",
         f"goreli esik yuzdeligi p = {LIKIT_BILGI.get('p', float('nan')):.3f}; yillara gore esik (mn TL, ortanca): "
         + ", ".join(f"{y} {v / 1e6:.2f}" for y, v in sorted(LIKIT_BILGI.get('esik_yil', {}).items())),
         "piyasa hacmi olcekli esik (mn TL, ortanca): " + ", ".join(f"{y} {v / 1e6:.2f}" for y, v in sorted(LIKIT_BILGI.get('esik_yil_piyasa', {}).items())), ""]
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for mod, ad in (("m3", "ESKI (M3 olcekli 5 mn TL)"), ("goreli", "goreli yuzdelik (gevsek)"), ("piyasa", "piyasa hacmi olcekli")):
            idx, C, S, PC, VR, TK, xu, m3 = Pn[mod]
            m = (idx >= b0) & (idx <= b1)
            rng = np.random.default_rng(111)
            vals, nak, dd, nis = [], [], [], []
            for _ in range(15):
                u = rng.random(C[m].shape)
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=u, **_CANLI2)
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
                nis.append(len(T))
            alg = (S[m].astype(str).apply(lambda c: c.str.startswith("AL") & ~c.str.contains("likit")).sum(axis=1)).mean()
            L.append(f"  {ad:28s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f} | islem {int(np.median(nis))} | gunluk AL {alg:.2f}")
    txt = "\n".join(L)
    (R / "likidite_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)



def yeniden_test():
    """16 Ara. Yeni likidite olcumu (LIKIT_MOD='piyasa') ile eski yillari karari belirlemis fikirlerin yeniden testi.
    Bu fikirler daha once GORULDU; kabul sarti gevsetilmez. KABUL: 2015-17, 2018-20, 2021-24, 2025-26 HER BIRINDE CANLI'dan iyi
    VE 2015-2026'da en az %10 iyi. Kabul eden once kagit portfoyde ikinci kural olarak izlenir (canliya Teoman onayi).
      V1 faz c1 = 50 (canli 35)                 V2 rejim: BIST100 200g ustundeyse c1 = 50, altindaysa 35
      (V3 bos yer doldurma cikarildi: ucuzluk sarti 12 Ara'da kalkinca bu adaylar zaten AL oluyor.)
      V4 trend + yer acma: 52h zirvenin %95'i, iyi bilanco, likit, AL degil; gercek AL oncelikli (12 Ara kodundaki oncelik hatasi
         duzeltildi); gercek AL gelip yer yoksa en az kazandiran trend pozisyonu satilir. Trendde kar al yok.
    Saglama (karar degil): S1 takip stop tepeden %15 (eski) / S2 ucuzluk sarti P<=20 (eski kutu)."""
    global TRENDLER
    from . import karar_bt as KB
    P35 = _panel_ayar()
    P50 = _panel_ayar(c1_esik=50)
    KB.UCUZ = 20
    try:
        P20 = _panel_ayar()
    finally:
        KB.UCUZ = 80
    idx, C, S, PC, VR, TK, xu, m3 = P35
    x = xu.reindex(idx).ffill()
    yuk = (x > x.rolling(200).mean()).shift(1).fillna(False).values
    S50 = P50[2].reindex(index=idx, columns=S.columns); TK50 = P50[5].reindex(index=idx, columns=S.columns)
    S_r = S.copy(); TK_r = TK.copy()
    S_r.loc[yuk] = S50.loc[yuk]; TK_r.loc[yuk] = TK50.loc[yuk]
    LK = pd.DataFrame(EKSTRA.get("LK", {})).reindex(index=idx, columns=C.columns).fillna(0) > 0
    Sv = S.astype(str)
    S_d = S.where(~((Sv == "BEKLE UCUZ DEGIL") & (TK >= 1) & LK & (VR >= 0.8) & (PC <= 40)), "AL doldur")
    zirve = C.ffill().rolling(252, min_periods=200).max()
    aday = (C >= 0.95 * zirve) & C.notna() & LK & (VR >= 0.8) & Sv.isin(["BEKLE TEKNIK", "BEKLE KACTI", "PAHALI (kar al)"])
    S_t = S.where(~aday, "AL trend")
    ALS = {"AL cift tik", "AL tek tik", "AL doldur", "AL trend"}
    V = {"CANLI": (P35, S, TK, {}),
         "V1 faz c1 50": (P50, None, None, {}),
         "V2 rejim (yukseliste c1 50)": (P35, S_r, TK_r, {}),
         "V4 trend + yer acma": (P35, S_t, TK, dict(al_set=ALS, doldur_son=True, trend_muaf=True, yer_ac=True)),
         "S1 saglama: takip stop %15": (P35, S, TK, dict(iz=(0.20, 0.15))),
         "S2 saglama: ucuzluk P<=20": (P20, None, None, {})}
    L = ["YENIDEN TEST (16 Ara 2026), yeni likidite olcumu. 5 hisse, 15 kosu ortancasi (en kotu), faizsiz.",
         f"yukselis gunu orani %{100 * yuk.mean():.0f}; gunluk trend adayi {aday.sum(axis=1).mean():.1f}; doldur adayi {(S_d.astype(str) == 'AL doldur').sum(axis=1).mean():.1f}", ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for ad, (Pn, SS, TT, kw) in V.items():
            ix_, C_, S_, PC_, VR_, TK_, _, _ = Pn
            if SS is not None:
                S_, TK_ = SS, TT
            m = (ix_ >= b0) & (ix_ <= b1)
            rng = np.random.default_rng(111)
            vals, nak, dd, tr = [], [], [], []
            for _ in range(15):
                TRENDLER = set()
                e, T, _x = sim(ix_[m], C_[m], S_[m], PC_[m], VR_[m], TK_[m], N=5, sira=rng.random(C_[m].shape), **{**_CANLI2, **kw})
                d_ = e["deger"]
                vals.append(d_.iloc[-1] / d_.iloc[0]); nak.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
                t_ = T[T["neden"].str.contains("trend|yer ac", na=False)] if len(T) else T
                tr.append((len(t_), float(t_["getiri"].mean()) if len(t_) else float("nan")))
            sonuc[(ad_d, ad)] = float(np.median(vals))
            ek = f" | trend islem {int(np.median([a for a, _ in tr]))}, ort %{np.nanmedian([b for _, b in tr]):.1f}" if "trend" in ad else ""
            L.append(f"  {ad:30s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f}) | dusus %{100 * np.median(dd):.0f} | nakit %{100 * np.median(nak):.0f}{ek}")
    TRENDLER = set()
    L.append("")
    for ad in list(V)[1:]:
        ok = all(sonuc[(d, ad)] > sonuc[(d, "CANLI")] for d, *_ in _DONEMLER[:4]) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", "CANLI")]
        L.append(f"KARAR {ad}: {'KABUL' if ok else 'RET'}" + (" (saglama: RET = canli karar dogru)" if ad.startswith("S") else ""))
    txt = "\n".join(L)
    (R / "yeniden_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def rejim_saglam_test():
    """16 Ara. V2 (BIST100 200g ustundeyse c1 50) KABUL aldi; canliya almadan saglamlik (Teoman: 'emin ol').
    Secim DEGISMEZ (200g / 50 kalir). Komsu ayarlar: ortalama 150/200/250 gun x esik 45/50/55; 40 rastgele kosu.
    ONCEDEN SABIT: komsu 9 ayarin en az 7'sinde 2015-2026 sonucu CANLI'dan iyi VE 200/50 her donemde CANLI'dan iyi (40 kosu)
    -> 'saglam'. Degilse canliya alinmaz, kagit portfoyde izlenir."""
    global UZUN
    Pc = {35: _panel_ayar()}
    for c in (45, 50, 55):
        Pc[c] = _panel_ayar(c1_esik=c)
    idx, C, S, PC, VR, TK, xu, m3 = Pc[35]
    x = xu.reindex(idx).ffill()
    L = ["REJIM SAGLAMLIK (16 Ara 2026). 5 hisse, 40 kosu ortancasi (en kotu), faizsiz, yeni likidite.", ""]
    V = {"CANLI": (S, TK)}
    for n in (150, 200, 250):
        yuk = (x > x.rolling(n).mean()).shift(1).fillna(False).values
        for c in (45, 50, 55):
            Sx = Pc[c][2].reindex(index=idx, columns=S.columns); Tx = Pc[c][5].reindex(index=idx, columns=S.columns)
            S2 = S.copy(); T2 = TK.copy(); S2.loc[yuk] = Sx.loc[yuk]; T2.loc[yuk] = Tx.loc[yuk]
            V[f"{n}g / c1 {c}"] = (S2, T2)
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        m = (idx >= b0) & (idx <= b1)
        rng = np.random.default_rng(222)
        U = [rng.random(C[m].shape) for _ in range(40)]
        for ad, (SS, TT) in V.items():
            vals = [sim(idx[m], C[m], SS[m], PC[m], VR[m], TT[m], N=5, sira=u, **_CANLI2)[0]["deger"].pipe(lambda d: d.iloc[-1] / d.iloc[0]) for u in U]
            sonuc[(ad_d, ad)] = (float(np.median(vals)), float(np.min(vals)), float(np.mean(np.array(vals) > 0)))
            L.append(f"  {ad:16s} x{np.median(vals):7.2f} (en kotu x{np.min(vals):6.2f})")
    iyi = [ad for ad in V if ad != "CANLI" and sonuc[("2015-2026", ad)][0] > sonuc[("2015-2026", "CANLI")][0]]
    ana = all(sonuc[(d, "200g / c1 50")][0] > sonuc[(d, "CANLI")][0] for d, *_ in _DONEMLER[:4])
    L += ["", f"Toplamda CANLI'dan iyi komsu ayar: {len(iyi)}/9 -> {iyi}",
          f"200g / c1 50 her donemde iyi (40 kosu): {ana}",
          f"KARAR: {'SAGLAM -> canliya alinabilir' if (len(iyi) >= 7 and ana) else 'SAGLAM DEGIL -> kagit portfoyde izle'}"]
    txt = "\n".join(L)
    (R / "rejim_saglam_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


HAM35 = {}
C1_UST = 50   # 25 Ara: yalniz rejim_curut testinde degisir (canli 50)


def _canli_rejim(**ayar):
    """16 Ara canli kural paneli: BIST100 200g ustundeyse c1 50, degilse 35 (scan.rejim_c1 ile ayni).
    20 Ara: ayar (faz_yok, faz_grup ...) iki panele de gecer; gunluk DAGITIM (EKSTRA['DG']) iki panelden rejime gore karistirilir."""
    P35 = _panel_ayar(**ayar)
    DG35 = dict(EKSTRA.get("DG", {}))
    P50 = _panel_ayar(c1_esik=C1_UST, **ayar)
    idx, C, S, PC, VR, TK, xu, m3 = P35
    x = xu.reindex(idx).ffill()
    yuk = (x > x.rolling(200).mean()).shift(1).fillna(False).values
    HAM35["P"] = (S, TK)   # 24 Ara: rejimsiz (hep c1 35) hali de sakla
    S50 = P50[2].reindex(index=idx, columns=S.columns); TK50 = P50[5].reindex(index=idx, columns=S.columns)
    HAM35["P50"] = (S50, TK50)   # 25 Ara: kosulsuz ust esik
    S2 = S.copy(); T2 = TK.copy(); S2.loc[yuk] = S50.loc[yuk]; T2.loc[yuk] = TK50.loc[yuk]
    if DG35 and "DG" in EKSTRA:
        a_ = pd.DataFrame(DG35).reindex(index=idx, columns=S.columns)
        b_ = pd.DataFrame(EKSTRA["DG"]).reindex(index=idx, columns=S.columns)
        a_.loc[yuk] = b_.loc[yuk]
        EKSTRA["DG_REJIM"] = a_
    return idx, C, S2, PC, VR, T2, xu, m3


def dayaniklilik_test():
    """16 Ara (Teoman: 'cok fazla kosu yapip bakalim, iyi denk gelmis olabilir mi'). Canli kural (rejimli), faizsiz, 5 hisse.
    1) 2015-2026, 200 rastgele secim: dagilim, mevduat/BIST100'u gecen kosu orani.
    2) Kayan baslangic: 2015-01..2024-10 her ceyrek basi, 2 yil tutma, 30 kosu ortancasi: mevduat/BIST100'u gecen pencere orani, en kotu.
    3) Plasebo: her hissenin sinyal (S, TK) takvimi 60-600 gun arasi rastgele dairesel kaydirilir (siklik ayni, zamanlama bozuk);
       30 plasebo x 8 kosu. Sistem plasebo dagiliminin neresinde? (yuzdelik)
    4) En cok kazandiran 5 hisse (200 kosunun toplam katkisi) disarida: 30 kosu.
    Bilgi testi; kural degismez."""
    idx, C, S, PC, VR, TK, xu, m3 = _canli_rejim()
    rr = faiz_serisi(idx)
    dt_ = np.r_[0, np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0]
    mev = np.cumprod(1 + rr * 0.85 * dt_)
    xv = xu.reindex(idx).ffill().values
    m = (idx >= "2015-01-01")
    ii = np.flatnonzero(m)
    L = ["DAYANIKLILIK TESTI (16 Ara 2026). Canli kural (rejimli faz esigi), 5 hisse, faizsiz nakit, yeni likidite.", ""]
    # 1
    rng = np.random.default_rng(7)
    vals, kat = [], {}
    for k in range(200):
        e, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), **_CANLI2)
        vals.append(e["deger"].iloc[-1] / e["deger"].iloc[0])
        for t, g in T.groupby("t"):
            kat[t] = kat.get(t, 0.0) + float(np.log1p(g.getiri / 100).sum())
    v = np.array(vals)
    mv = mev[ii[-1]] / mev[ii[0]]; bx = xv[ii[-1]] / xv[ii[0]]
    L.append(f"1) 2015-2026, 200 kosu: ortanca x{np.median(v):.1f} | %5 x{np.percentile(v, 5):.1f} | %95 x{np.percentile(v, 95):.1f} | en kotu x{v.min():.1f} | en iyi x{v.max():.1f}")
    L.append(f"   mevduat (stopajli) x{mv:.1f}, BIST100 x{bx:.1f} | mevduati gecen %{100 * (v > mv).mean():.0f}, BIST100'u gecen %{100 * (v > bx).mean():.0f}")
    # 2
    L.append("\n2) Kayan baslangic, 2 yil tutma (30 kosu ortancasi):")
    bas = pd.date_range("2015-01-01", "2024-10-01", freq="QS")
    pen = []
    for b in bas:
        mm = (idx >= b) & (idx < b + pd.DateOffset(years=2))
        jj = np.flatnonzero(mm)
        if len(jj) < 300:
            continue
        rng = np.random.default_rng(11)
        vv = [sim(idx[mm], C[mm], S[mm], PC[mm], VR[mm], TK[mm], N=5, sira=rng.random(C[mm].shape), **_CANLI2)[0]["deger"].pipe(lambda d: d.iloc[-1] / d.iloc[0]) for _ in range(30)]
        pen.append((b, float(np.median(vv)), mev[jj[-1]] / mev[jj[0]], xv[jj[-1]] / xv[jj[0]]))
    P_ = pd.DataFrame(pen, columns=["bas", "sistem", "mevduat", "bist"])
    L.append(f"   pencere {len(P_)} | mevduati gecen %{100 * (P_.sistem > P_.mevduat).mean():.0f} | BIST100'u gecen %{100 * (P_.sistem > P_.bist).mean():.0f} | "
             f"zarar eden (x<1) %{100 * (P_.sistem < 1).mean():.0f} | ortanca x{P_.sistem.median():.2f}")
    en = P_.sort_values("sistem").head(5)
    L.append("   en kotu 5 pencere: " + ", ".join(f"{r.bas:%Y-%m} x{r.sistem:.2f} (mev x{r.mevduat:.2f}, BIST x{r.bist:.2f})" for r in en.itertuples()))
    L.append("   tum pencereler: " + ", ".join(f"{r.bas:%y-%m} {r.sistem:.2f}" for r in P_.itertuples()))
    # 3
    L.append("\n3) Plasebo (sinyal takvimi rastgele kaydirilmis), 30 plasebo x 8 kosu ortancasi, 2015-2026:")
    rng = np.random.default_rng(99)
    plas = []
    Sv, Tv = S.values, TK.values
    for p in range(30):
        S2 = Sv.copy(); T2 = Tv.copy()
        for j in range(Sv.shape[1]):
            k = int(rng.integers(60, 600))
            S2[:, j] = np.roll(Sv[:, j], k); T2[:, j] = np.roll(Tv[:, j], k)
        S2 = pd.DataFrame(S2, index=idx, columns=S.columns); T2 = pd.DataFrame(T2, index=idx, columns=S.columns)
        r2 = np.random.default_rng(p)
        vv = [sim(idx[m], C[m], S2[m], PC[m], VR[m], T2[m], N=5, sira=r2.random(C[m].shape), **_CANLI2)[0]["deger"].pipe(lambda d: d.iloc[-1] / d.iloc[0]) for _ in range(8)]
        plas.append(float(np.median(vv)))
    pl = np.array(plas)
    L.append(f"   plasebo ortanca x{np.median(pl):.1f} | %95 x{np.percentile(pl, 95):.1f} | en iyi x{pl.max():.1f} | sistem (200 kosu ortancasi) x{np.median(v):.1f} "
             f"-> plaseboların %{100 * (pl < np.median(v)).mean():.0f}'inden iyi")
    # 4
    top = sorted(kat, key=lambda t: -kat[t])[:5]
    hset = set(top)
    rng = np.random.default_rng(13)
    vv = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), haric=lambda i, t: t in hset, **_CANLI2)[0]["deger"].pipe(lambda d: d.iloc[-1] / d.iloc[0]) for _ in range(30)]
    L.append(f"\n4) En cok kazandiran 5 hisse ({', '.join(top)}) disarida, 30 kosu: ortanca x{np.median(vv):.1f} (en kotu x{np.min(vv):.1f}) | mevduat x{mv:.1f}, BIST100 x{bx:.1f}")
    txt = "\n".join(L)
    (R / "dayaniklilik_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)



def gercekci_test():
    """16 Ara (Teoman: 'ne kadar altinda olur hesaplayabilir miyiz'). Canli kural (rejimli), 5 hisse, faizsiz, 2015-2026, 40 kosu.
    A) TABAN (komisyon %0,2)  B) + tahmini spread (Corwin-Schultz, islem basina yarim spread)
    C) B + batma senaryosu: elde tutulan hisseye yilda %1 olasilikla ani -%50 (veride batan sirket yok; kaba senaryo)
    D) Coklu deneme duzeltmesi (Bailey-Lopez de Prado 'deflated Sharpe'): bos hipotez = 40 plasebo (sinyal takvimi kaydirilmis)
       Sharpe dagilimi; N = 100 deneme icin beklenen en iyi plasebo Sharpe'i esik; sistemin bunu gecme olasiligi."""
    global SPREAD_KAYDET
    from scipy.stats import norm, skew, kurtosis
    SPREAD_KAYDET = True
    try:
        idx, C, S, PC, VR, TK, xu, m3 = _canli_rejim()
    finally:
        SPREAD_KAYDET = False
    SP = pd.DataFrame(EKSTRA.get("SP", {})).reindex(index=idx, columns=C.columns)
    m = idx >= "2015-01-01"
    ys = (idx[m][-1] - idx[m][0]).days / 365.25
    L = ["GERCEKCI BEKLENTI (16 Ara 2026). Canli kural (rejimli), 5 hisse, faizsiz, 2015-2026, 40 kosu ortancasi.", ""]
    def kos(kw, n=40, tohum=5):
        rng = np.random.default_rng(tohum); out = []; egri = None; isl = []
        for k in range(n):
            e, T, _ = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), **{**_CANLI2, **kw})
            out.append(e["deger"].iloc[-1] / e["deger"].iloc[0]); isl.append(T)
            if k == 0:
                egri = e["deger"]
        return np.array(out), egri, isl
    A, eA, iA = kos({})
    B, eB, iB = kos({"spread": SP[m]})
    Cc, _, _ = kos({"spread": SP[m], "batma": (0.01, 0.50, np.random.default_rng(3))})
    # islem basina ortalama tahmini spread (alim gunu)
    try:
        T0 = iA[0]
        sp_al = [SP.at[r.giris, r.t] for r in T0.itertuples() if r.t in SP.columns and r.giris in SP.index]
        sp_ort = 100 * np.nanmedian(sp_al)
    except Exception:
        sp_ort = float("nan")
    for ad, v in (("A taban (komisyon %0,2)", A), ("B + tahmini spread", B), ("C + spread + batma senaryosu", Cc)):
        L.append(f"  {ad:30s} ortanca x{np.median(v):6.1f} (yillik %{100 * (np.median(v) ** (1 / ys) - 1):.0f}) | %10 x{np.percentile(v, 10):.1f} | en kotu x{v.min():.1f}")
    L.append(f"  alim gunu tahmini spread ortancasi %{sp_ort:.2f} (islem basina maliyet bunun yarisi, alista ve satista)")
    # D) deflated Sharpe
    def sharpe(eq):
        r = eq.pct_change().dropna().values
        return r.mean() / r.std(), r
    srA, rA = sharpe(eA)
    Sv, Tv = S.values, TK.values
    rng = np.random.default_rng(42); null = []
    for p_ in range(40):
        S2 = Sv.copy(); T2 = Tv.copy()
        for j in range(Sv.shape[1]):
            k = int(rng.integers(60, 600)); S2[:, j] = np.roll(Sv[:, j], k); T2[:, j] = np.roll(Tv[:, j], k)
        S2 = pd.DataFrame(S2, index=idx, columns=S.columns); T2 = pd.DataFrame(T2, index=idx, columns=S.columns)
        e, _, _ = sim(idx[m], C[m], S2[m], PC[m], VR[m], T2[m], N=5, sira=np.random.default_rng(p_).random(C[m].shape), **_CANLI2)
        null.append(sharpe(e["deger"])[0])
    null = np.array(null)
    N = 100; ge = 0.5772156649
    sr0 = null.mean() + null.std() * ((1 - ge) * norm.ppf(1 - 1 / N) + ge * norm.ppf(1 - 1 / (N * np.e)))
    T_ = len(rA); g3 = skew(rA); g4 = kurtosis(rA, fisher=False)
    dsr = norm.cdf((srA - sr0) * np.sqrt(T_ - 1) / np.sqrt(1 - g3 * srA + (g4 - 1) / 4 * srA ** 2))
    an = np.sqrt(252)
    L += ["", f"D) Coklu deneme duzeltmesi: sistem yillik Sharpe {an * srA:.2f} | plasebo ort {an * null.mean():.2f}, sd {an * null.std():.2f} | "
          f"100 denemede beklenen en iyi plasebo {an * sr0:.2f} | DEFLATED SHARPE olasiligi %{100 * dsr:.1f} (sistemin ustunlugunun sanstan gelmeme olasiligi)"]
    xv = xu.reindex(idx).ffill()[m]
    rx = xv.pct_change().dropna().values
    L.append(f"   karsilastirma: BIST100 yillik Sharpe {an * rx.mean() / rx.std():.2f}")
    txt = "\n".join(L)
    (R / "gercekci_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def baslangic_yili_test():
    """16 Ara (Teoman: 'ortalama ve en kotu kosuda hangi yil baslasaydin simdi ne kadar'). Canli kural (rejimli), 5 hisse,
    faizsiz, tahmini spread dahil. Her yilin ilk islem gunu -> bugun, 30 kosu: ortanca ve en kotu; mevduat ve BIST100."""
    global SPREAD_KAYDET
    SPREAD_KAYDET = True
    try:
        idx, C, S, PC, VR, TK, xu, m3 = _canli_rejim()
    finally:
        SPREAD_KAYDET = False
    SP = pd.DataFrame(EKSTRA.get("SP", {})).reindex(index=idx, columns=C.columns)
    rr = faiz_serisi(idx)
    dt_ = np.r_[0, np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0]
    mev = np.cumprod(1 + rr * 0.85 * dt_)
    xv = xu.reindex(idx).ffill().values
    L = ["BASLANGIC YILI -> BUGUN (16 Ara 2026). Canli kural (rejimli), 5 hisse, faizsiz, spread dahil, 30 kosu.",
         "yil | sistem ortanca | sistem en kotu | mevduat | BIST100"]
    for y in range(2015, 2027):
        m = idx >= f"{y}-01-01"
        jj = np.flatnonzero(m)
        rng = np.random.default_rng(21)
        vv = [sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), spread=SP[m], **_CANLI2)[0]["deger"].pipe(lambda d: d.iloc[-1] / d.iloc[0]) for _ in range(30)]
        L.append(f"{y} | x{np.median(vv):7.2f} | x{np.min(vv):7.2f} | x{mev[jj[-1]] / mev[jj[0]]:5.2f} | x{xv[jj[-1]] / xv[jj[0]]:5.2f}")
    txt = "\n".join(L)
    (R / "baslangic_yili_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def borc_test():
    """16 Ara (Teoman: '2024'ten beri yuksek faizde zayif, duzeltilebilir'). VERIYE BAKMADAN sabit, TEK varyant:
    Siki para doneminde (reel faiz = politika faizi - yillik TUFE > 0, TUFE 1 ay gecikmeli) Firsatlar listesinden
    net borc / FAVOK > 3 olan (ya da FAVOK <= 0 iken net borclu) hisseler ALINMAZ. Eldekiler satilmaz.
    Mantik: yuksek reel faiz borclu sirketin karini faize aktarir, borc cevirmeyi zorlastirir.
    Bilgi: veride ayri siki bolumler (2015-17'den bu yana) ayrica raporlanir; tek bolume uydurma riski icin bakilir.
    Canli kural (rejimli), 5 hisse, faizsiz, spread dahil, 30 kosu.
    KABUL: 2015-17, 2018-20, 2021-24, 2025-26 HER BIRINDE CANLI'dan kotu degil (>=) VE 2015-2026'da en az %10 iyi."""
    global SPREAD_KAYDET
    from . import banka_zaman as BZ
    from . import temel as _T
    SPREAD_KAYDET = True
    try:
        idx, C, S, PC, VR, TK, xu, m3 = _canli_rejim()
    finally:
        SPREAD_KAYDET = False
    SP = pd.DataFrame(EKSTRA.get("SP", {})).reindex(index=idx, columns=C.columns)
    # reel faiz (uzun TUFE)
    tf = BZ.tufe_uzun([])
    ty = (tf / tf.shift(12) - 1) * 100
    ty.index = ty.index + pd.offsets.MonthBegin(1) + pd.Timedelta(days=3)
    fz = pd.Series({pd.Timestamp(d): v for d, v in FAIZ}).sort_index()
    fzg = fz.reindex(fz.index.union(idx)).ffill().reindex(idx)
    tyg = ty.reindex(ty.index.union(idx)).ffill().reindex(idx)
    siki = ((fzg - tyg) > 0).fillna(False).values
    # borcluluk: o gun bilinen son bilanco (yayin gunu, 200 gun icinde)
    G = _T.gecmis_birlesik()
    O = B.olaylar(G, D.m3())
    O = O[O.tip == "sanayi"].copy()
    nb = pd.to_numeric(O.netborc, errors="coerce"); fv = pd.to_numeric(O.favok_ttm, errors="coerce")
    O["borclu"] = np.where(nb.isna(), np.nan, np.where(nb <= 0, 0.0, np.where((fv > 0) & (nb / fv <= 3), 0.0, 1.0)))
    BR = pd.DataFrame(np.nan, index=idx, columns=C.columns)
    for t, g in O.dropna(subset=["borclu"]).groupby("t"):
        if t not in BR.columns:
            continue
        s_ = pd.Series(g.borclu.values, index=pd.DatetimeIndex(g.yayin)).sort_index()
        s_ = s_[~s_.index.duplicated(keep="last")]
        BR[t] = s_.reindex(s_.index.union(idx)).ffill(limit=None).reindex(idx).values
    Sv = S.astype(str)
    alim = Sv.apply(lambda c: c.str.startswith("AL") & ~c.str.contains("likit"))
    engel = alim & (BR == 1.0) & pd.DataFrame(np.repeat(siki[:, None], C.shape[1], 1), index=idx, columns=C.columns)
    S2 = S.where(~engel, "BEKLE borclu")
    L = ["BORCLULUK x SIKI PARA (16 Ara 2026). Canli kural (rejimli), 5 hisse, faizsiz, spread dahil, 30 kosu ortancasi (en kotu).",
         f"siki gun orani %{100 * siki.mean():.0f}; siki gunlerde AL'lerin borclu payi %{100 * engel.values.sum() / max(1, (alim.values & siki[:, None]).sum()):.0f}", ""]
    # siki bolumler
    sb = pd.Series(siki, index=idx); kos_ = (sb != sb.shift()).cumsum()
    bol = [(g.index[0], g.index[-1]) for _, g in sb[sb].groupby(kos_[sb]) if len(g) >= 60]
    L.append("siki bolumler (>= 60 gun): " + ", ".join(f"{a:%Y-%m}..{b:%Y-%m}" for a, b in bol))
    donemler = list(_DONEMLER) + [("2024-01 -> bugun", "2024-01-01", "2026-12-31")] + [(f"siki {a:%Y-%m}..{b:%Y-%m}", a, b) for a, b in bol if a >= pd.Timestamp("2015-01-01")]
    sonuc = {}
    for ad_d, b0, b1 in donemler:
        L.append(f"== {ad_d}")
        m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
        if m.sum() < 40:
            L.append("  kisa"); continue
        for ad, SS in (("CANLI", S), ("SIKIDA BORCLU ALMA", S2)):
            rng = np.random.default_rng(31)
            vv = [sim(idx[m], C[m], SS[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), spread=SP[m], **_CANLI2)[0]["deger"].pipe(lambda d: d.iloc[-1] / d.iloc[0]) for _ in range(30)]
            sonuc[(ad_d, ad)] = float(np.median(vv))
            L.append(f"  {ad:20s} x{np.median(vv):7.2f} (en kotu x{np.min(vv):6.2f})")
    ok = all(sonuc[(d, "SIKIDA BORCLU ALMA")] >= sonuc[(d, "CANLI")] for d, *_ in _DONEMLER[:4]) and \
        sonuc[("2015-2026", "SIKIDA BORCLU ALMA")] >= 1.10 * sonuc[("2015-2026", "CANLI")]
    L += ["", f"KARAR: {'KABUL' if ok else 'RET'}"]
    txt = "\n".join(L)
    (R / "borc_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def banka_test():
    """16 Ara (Teoman: test ile uygulama uyumlu olmali). Bankalar uygulamadaki gibi Firsatlar'a girer: banka puani
    (scan._temel_v3 banka kolu, bankalar kendi icinde; ust %20 + P<80 + kacmamis + faz/HA alim). Canli kural (rejimli),
    5 hisse, faizsiz, spread dahil, 30 kosu. VERIYE BAKMADAN sabit karar:
    Bu bir UYUM testi: bankali hal yeni taban cizgisi olur. ANCAK bankali hal 4 donemin (2015-17, 2018-20, 2021-24, 2025-26)
    en az 3'unde CANLI'dan kotu VE 2015-2026'da %10'dan fazla kotuyse -> bankalarin Firsatlar'dan cikarilmasi onerilir."""
    global SPREAD_KAYDET, BANKA
    from . import firsat_bt as _FB
    V = {}
    for ad, bk in (("CANLI (banka yok)", False), ("BANKALI (uygulama gibi)", True)):
        SPREAD_KAYDET = True; BANKA = bk
        try:
            P_ = _canli_rejim()
        finally:
            SPREAD_KAYDET = False; BANKA = False
        V[ad] = (P_, pd.DataFrame(EKSTRA.get("SP", {})).reindex(index=P_[0], columns=P_[1].columns))
    bset = set(json.loads((R / "bankalar.json").read_text(encoding="utf-8"))) - _FB.BANKA_HARIC
    L = ["BANKALAR TESTE (16 Ara 2026). Canli kural (rejimli), 5 hisse, faizsiz, spread dahil, 30 kosu ortancasi (en kotu).",
         f"banka puani: {_FB.BANKA_BILGI}"]
    Sb = V["BANKALI (uygulama gibi)"][0][2].astype(str)
    bc = [c for c in Sb.columns if c in bset]
    alg = Sb[bc].apply(lambda c: c.str.startswith("AL") & ~c.str.contains("likit"))
    L.append(f"banka AL gunu (en az bir banka AL): %{100 * alg.any(axis=1).mean():.0f}; banka basina AL gunu: " +
             ", ".join(f"{c} {int(alg[c].sum())}" for c in bc if alg[c].sum() > 0))
    L.append("")
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for ad, ((idx, C, S, PC, VR, TK, xu, m3), SP) in V.items():
            m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
            rng = np.random.default_rng(31)
            vv, bi = [], []
            for _ in range(30):
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), spread=SP[m], **_CANLI2)
                vv.append(e["deger"].iloc[-1] / e["deger"].iloc[0])
                tb = T[T.t.isin(bset)] if len(T) else T
                bi.append((len(tb), float(tb.getiri.mean()) if len(tb) else np.nan))
            sonuc[(ad_d, ad)] = float(np.median(vv))
            ek = f" | banka islemi {np.median([a for a, _ in bi]):.0f}, ort %{np.nanmedian([b for _, b in bi]):+.1f}" if "BANKALI" in ad else ""
            L.append(f"  {ad:26s} x{np.median(vv):7.2f} (en kotu x{np.min(vv):6.2f}){ek}")
    a_, b_ = "CANLI (banka yok)", "BANKALI (uygulama gibi)"
    kotu_n = sum(sonuc[(d, b_)] < sonuc[(d, a_)] for d, *_ in _DONEMLER[:4])
    cikar = kotu_n >= 3 and sonuc[("2015-2026", b_)] < 0.90 * sonuc[("2015-2026", a_)]
    L += ["", f"bankali hal {kotu_n}/4 donemde kotu; toplam oran {sonuc[('2015-2026', b_)] / sonuc[('2015-2026', a_)]:.2f}",
          f"KARAR: {'bankalari Firsatlardan CIKAR onerisi' if cikar else 'bankalar KALIR; bankali hal yeni taban'}"]
    txt = "\n".join(L)
    (R / "banka_test_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def dagit_test():
    """16 Ara (Teoman: 'Firsatlar 5'ten azsa nakitte beklemesin, eldekilere dagitilsin'). VERIYE BAKMADAN sabit, TEK varyant:
    DAGIT: elde/alinacak hisse sayisi degistigi gun hepsi esit agirliga cekilir; tek hisseye en fazla 1/3 (k < 3 ise 1/3 hedef,
    kalan nakit). Stop sonrasi geri giris yeri (slot_tut) ayni kalir. Kirpma/tamamlama islemleri maliyet + spread oder.
    Taban: canli kural (rejimli) + bankalar (16 Ara uyum), 5 hisse, faizsiz, spread dahil, 30 kosu.
    KABUL: 2015-17, 2018-20, 2021-24, 2025-26 HER BIRINDE tabandan kotu degil (>=) VE 2015-2026'da en az %10 iyi.
    Bilgi: banka islemlerinin yillara dagilimi ve tum islemlerdeki payi (taban)."""
    global SPREAD_KAYDET, BANKA
    from . import firsat_bt as _FB
    SPREAD_KAYDET = True; BANKA = True
    try:
        idx, C, S, PC, VR, TK, xu, m3 = _canli_rejim()
    finally:
        SPREAD_KAYDET = False; BANKA = False
    SP = pd.DataFrame(EKSTRA.get("SP", {})).reindex(index=idx, columns=C.columns)
    bset = set(json.loads((R / "bankalar.json").read_text(encoding="utf-8"))) - _FB.BANKA_HARIC
    L = ["DAGITMA TESTI (16 Ara 2026). Taban: canli kural (rejimli) + bankalar. 5 hisse, faizsiz, spread dahil, 30 kosu ortancasi (en kotu).", ""]
    sonuc = {}; TT = []
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
        for ad, kw in (("TABAN (bos yer nakitte)", {}), ("DAGIT (en fazla 1/3)", {"dagit": 3})):
            rng = np.random.default_rng(31)
            vv, nk, dd = [], [], []
            for _ in range(30):
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), spread=SP[m], **_CANLI2, **kw)
                d_ = e["deger"]; vv.append(d_.iloc[-1] / d_.iloc[0]); nk.append(float((e["nakit"] / d_).mean())); dd.append(float((d_ / d_.cummax() - 1).min()))
                if ad_d == "2015-2026" and not kw:
                    TT.append(T)
            sonuc[(ad_d, ad)] = float(np.median(vv))
            L.append(f"  {ad:24s} x{np.median(vv):7.2f} (en kotu x{np.min(vv):6.2f}) | ort nakit %{100 * np.median(nk):.0f} | en buyuk dusus %{100 * np.median(dd):.0f}")
    a_, b_ = "TABAN (bos yer nakitte)", "DAGIT (en fazla 1/3)"
    ok = all(sonuc[(d, b_)] >= sonuc[(d, a_)] for d, *_ in _DONEMLER[:4]) and sonuc[("2015-2026", b_)] >= 1.10 * sonuc[("2015-2026", a_)]
    L += ["", f"KARAR: {'KABUL' if ok else 'RET'}", "", "BANKA ISLEMLERI (taban, 2015-2026, 30 kosu ortancasi):"]
    yil = {}
    for T in TT:
        T = T.copy(); T["y"] = pd.to_datetime(T.giris).dt.year; T["b"] = T.t.isin(bset)
        for y, g in T.groupby("y"):
            yil.setdefault(y, []).append((len(g), int(g.b.sum())))
    L.append("  yil: tum islem / banka islemi -> " + " | ".join(f"{y} {np.median([a for a, _ in v]):.0f}/{np.median([b for _, b in v]):.0f}" for y, v in sorted(yil.items())))
    tum = [len(T) for T in TT]; bk = [int(T.t.isin(bset).sum()) for T in TT]
    L.append(f"  toplam: {np.median(tum):.0f} islem, banka {np.median(bk):.0f} (%{100 * np.median(bk) / max(1, np.median(tum)):.0f}); evrende banka payi ~%{100 * len(bset & set(C.columns)) / C.shape[1]:.0f}")
    Sb = S.astype(str); bc = [c for c in Sb.columns if c in bset]
    alg = Sb[bc].apply(lambda c: c.str.startswith("AL") & ~c.str.contains("likit"))
    tum_al = Sb.apply(lambda c: c.str.startswith("AL") & ~c.str.contains("likit")).sum(axis=1)
    L.append("  banka AL gunu orani yil yil: " + " | ".join(f"{y} %{100 * g.mean():.0f}" for y, g in alg.any(axis=1).groupby(idx.year)))
    L.append(f"  bir bankanin AL oldugu gunlerde ortalama toplam AL sayisi {tum_al[alg.any(axis=1)].mean():.1f}")
    txt = "\n".join(L)
    (R / "dagit_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def banka_teshis():
    """16 Ara (Teoman: '2022'den beri 4 yil banka almamasi normal degil; sart mi yanlis olcum mu, tara'). Bilgi; kural degismez.
    1) Banka-gunlerinin durum dagilimi yil yil (canli kural, rejimli). 2) Donem basina puanlanan banka, eksik olculer.
    3) Buyuk bankalarin ham olculeri 2021-2026. 4) v3r >= 0.8 olan banka-gunlerinde Percentile / 20g endekse gore."""
    global BANKA
    from . import firsat_bt as _FB
    BANKA = True
    try:
        idx, C, S, PC, VR, TK, xu, m3 = _canli_rejim()
    finally:
        BANKA = False
    A = _FB.BANKA_HAM.get("A")
    bset = sorted(set(json.loads((R / "bankalar.json").read_text(encoding="utf-8"))) - _FB.BANKA_HARIC)
    bc = [c for c in S.columns if c in bset]
    L = ["BANKA TESHIS (16 Ara 2026)", f"panelde banka: {bc}", f"puanda olmayan: {sorted(set(bset) - set(bc))}", ""]
    Sb = S[bc].astype(str)
    def kat(x):
        x = str(x)
        for k in ("AL likit", "AL", "VERI YOK", "ZAYIF", "SERT", "ORTA", "PAHALI", "BEKLE KACTI", "BEKLE UCUZ", "BEKLE TEKNIK"):
            if x.startswith(k):
                return k
        return "diger" if x != "nan" else "fiyat yok"
    K = Sb.apply(lambda c: c.map(kat))
    L.append("1) banka-gunu durum dagilimi (%):")
    for y in range(2015, 2027):
        v = K[K.index.year == y].values.ravel()
        if not len(v):
            continue
        vc = pd.Series(v).value_counts(normalize=True)
        L.append(f"  {y}: " + ", ".join(f"{k} {100 * n:.0f}" for k, n in vc.items()))
    L.append("  2022-2026 banka basina AL gunu: " + ", ".join(f"{c} {int((K.loc[K.index.year >= 2022, c] == 'AL').sum())}" for c in bc))
    if A is not None:
        L.append("\n2) donem basina: olay / v3 olan; eksik olcu sayisi (nim_deg, maliyet_gelir, risk_maliyeti, komisyon_reel, roe_ivme, sue_nk, satis_reel, F, pddd)")
        cs = ["nim_deg", "maliyet_gelir", "risk_maliyeti", "komisyon_reel", "roe_ivme", "sue_nk", "satis_reel", "F", "pddd"]
        for d, g in A.groupby("donem"):
            if d < "2020/01":
                continue
            L.append(f"  {d}: {len(g)}/{int(g.v3r.notna().sum())} | eksik " + " ".join(f"{c}:{int(g[c].isna().sum())}" for c in cs)
                     + " | ust: " + ", ".join(f"{r.t} {r.v3r:.2f}" for r in g.sort_values("v3r", ascending=False).head(3).itertuples() if r.v3r == r.v3r))
        L.append("\n3) ham olculer (giris gunu): donem pddd kaz_get roe F sue_nk satis_reel roe_ivme nim_deg mal/gel risk kom | h k d b | v3r")
        for t in ("AKBNK", "GARAN", "YKBNK", "ISCTR", "VAKBN", "HALKB"):
            for r in A[(A.t == t) & (A.donem >= "2021/12")].sort_values("donem").itertuples():
                f = lambda v, n=2: "  nan" if v != v or v is None else f"{v:.{n}f}"
                L.append(f"  {t} {r.donem} {f(r.pddd)} {f(r.kaz_get, 3)} {f(r.roe)} {f(r.F, 0)} {f(r.sue_nk)} {f(r.satis_reel)} {f(r.roe_ivme)} "
                         f"{f(r.nim_deg, 4)} {f(r.maliyet_gelir)} {f(r.risk_maliyeti, 3)} {f(r.komisyon_reel)} | {f(r.hareket)} {f(r.kalite)} {f(r.deger)} {f(r.banka)} | {f(r.v3r)}")
    # 4
    ust = pd.DataFrame(False, index=idx, columns=bc)
    for t in bc:
        ust[t] = ~K[t].isin(["VERI YOK", "ZAYIF", "ORTA", "fiyat yok"])
    L.append("\n4) temel ust %20 banka-gunlerinde (yil): gun, Percentile ortanca, P>=80 %, 20g endekse gore ortanca, kacti %")
    O20 = C[bc].pct_change(20).sub(xu.reindex(idx).ffill().pct_change(20), axis=0) * 100
    for y in range(2015, 2027):
        m = (idx.year == y)
        u = ust[m].values; p = PC[bc][m].values; o = O20[m].values; k = K[m].values
        if u.sum() == 0:
            L.append(f"  {y}: 0"); continue
        L.append(f"  {y}: {int(u.sum())} | P {np.nanmedian(p[u]):.0f} | P>=80 %{100 * np.nanmean(p[u] >= 80):.0f} | o20x {np.nanmedian(o[u]):+.1f} | kacti %{100 * np.mean(k[u] == 'BEKLE KACTI'):.0f} | teknik %{100 * np.mean(k[u] == 'BEKLE TEKNIK'):.0f}")
    txt = "\n".join(L)
    (R / "banka_teshis_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


def grup_test():
    """16 Ara (Teoman: 'sektorde hisse az ise top 20 sarti gevsetilmeli ya da kaldirilmali; yanlis olculer duzeltilsin; her banka turu
    kendi sistemiyle kiyaslansin; az sirketli diger sektorlerde de ayni'). VERIYE BAKMADAN sabit.
    B0  : bugunku bankali taban (bankalar tek havuz, ust %20, donemde >= 8 banka).
    F1  : olcum duzeltme + turler: bankada satis = toplam faaliyet geliri reel buyume (3CE; net faiz geliri yerine), kotu surpriz de bununla;
          eksik sermaye (ALBRK) bugunku piyasa degeri / fiyat; mevduat bankalari (ALBRK dahil) ve kalkinma/yatirim (TSKB, KLNMA) ayri siralanir.
    V1  : F1 + 20'den az sirketli grupta esikler 20 puan gevser (ust %40 al, alt %40'a dusunce 'bilanco bozuldu').
    V2  : F1 + 20'den az sirketli grupta siralama sarti yok (yalniz kotu surpriz / eski bilanco engeller).
    S-x : x + sigorta (AGESA, AKGRT, ANHYT, ANSGR, RAYSG, TURSG) kendi grubu olarak (banka bileseni yok).
    Canli kural (rejimli), 5 hisse, faizsiz, spread dahil, 30 kosu.
    KARAR: F1 olcum duzeltmesidir: B0'a gore 4 donemin >= 3'unde kotu VE toplamda %10'dan fazla kotu degilse alinir.
    V1/V2: F1'e gore standart (4 donemin HER BIRINDE >= VE 2015-2026'da >= %10 iyi); ikisi de gecerse toplamda iyi olan.
    Sigorta: S-x, secilen x'e gore standart kuralla."""
    global SPREAD_KAYDET, BANKA, MOTOR_ONBELLEK
    from . import firsat_bt as _FB
    V = {}
    ayar = [("B0", False, None, False), ("F1", True, None, False), ("V1", True, "gevsek", False), ("V2", True, "kaldir", False),
            ("S-F1", True, None, True), ("S-V1", True, "gevsek", True), ("S-V2", True, "kaldir", True)]
    MOTOR_ONBELLEK = {}
    bilgi = {}
    try:
        for ad, bg, km, sg in ayar:
            _FB.BANKA_GRUP, _FB.KUCUK_MOD, _FB.SIGORTA_DAHIL = bg, km, sg
            SPREAD_KAYDET = True; BANKA = True
            try:
                P_ = _canli_rejim()
            finally:
                SPREAD_KAYDET = False; BANKA = False
                _FB.BANKA_GRUP, _FB.KUCUK_MOD, _FB.SIGORTA_DAHIL = False, None, False
            V[ad] = (P_, pd.DataFrame(EKSTRA.get("SP", {})).reindex(index=P_[0], columns=P_[1].columns))
            bilgi[ad] = dict(_FB.BANKA_BILGI)
            print("panel", ad, flush=True)
    finally:
        MOTOR_ONBELLEK = None
    bset = (set(json.loads((R / "bankalar.json").read_text(encoding="utf-8"))) - _FB.BANKA_HARIC)
    fset = bset | _FB.SIGORTA
    L = ["KUCUK GRUP / BANKA TURU / OLCUM DUZELTME (16 Ara 2026). Canli kural (rejimli), 5 hisse, faizsiz, spread dahil, 30 kosu ortancasi (en kotu).",
         "B0 bugunku | F1 olcum+turler | V1 kucuk grupta ust %40 | V2 kucuk grupta sira sarti yok | S- sigorta da", ""]
    for ad in V:
        Sx = V[ad][0][2].astype(str)
        al = Sx.apply(lambda c: c.str.startswith("AL") & ~c.str.contains("likit"))
        fc = [c for c in Sx.columns if c in fset]
        L.append(f"  {ad}: puanli olay {bilgi[ad].get('olay')}, sirket {bilgi[ad].get('banka')} | finans AL gunu 2015-26 / 2022-26: " +
                 ", ".join(f"{c} {int(al[c].sum())}/{int(al.loc[al.index.year >= 2022, c].sum())}" for c in fc if al[c].sum() > 0))
    L.append("")
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for ad, ((idx, C, S, PC, VR, TK, xu, m3), SP) in V.items():
            m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
            rng = np.random.default_rng(31)
            vv, bi = [], []
            for _ in range(30):
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), spread=SP[m], **_CANLI2)
                vv.append(e["deger"].iloc[-1] / e["deger"].iloc[0])
                tb = T[T.t.isin(fset)] if len(T) else T
                bi.append((len(tb), float(tb.getiri.mean()) if len(tb) else np.nan))
            sonuc[(ad_d, ad)] = float(np.median(vv))
            L.append(f"  {ad:5s} x{np.median(vv):7.2f} (en kotu x{np.min(vv):6.2f}) | finans islemi {np.median([a for a, _ in bi]):.0f}, ort %{np.nanmedian([b for _, b in bi]):+.1f}")
    D4 = [d for d, *_ in _DONEMLER[:4]]
    ust = lambda a, b: all(sonuc[(d, a)] >= sonuc[(d, b)] for d in D4) and sonuc[("2015-2026", a)] >= 1.10 * sonuc[("2015-2026", b)]
    f1_ok = not (sum(sonuc[(d, "F1")] < sonuc[(d, "B0")] for d in D4) >= 3 and sonuc[("2015-2026", "F1")] < 0.90 * sonuc[("2015-2026", "B0")])
    taban = "F1" if f1_ok else "B0"
    L.append("")
    L.append(f"F1 (olcum + turler): {'ALINIR' if f1_ok else 'ALINMAZ'} (toplam oran {sonuc[('2015-2026', 'F1')] / sonuc[('2015-2026', 'B0')]:.2f})")
    sec = taban
    if f1_ok:
        gec = [v for v in ("V1", "V2") if ust(v, "F1")]
        for v in ("V1", "V2"):
            L.append(f"{v} vs F1: {'KABUL' if v in gec else 'RET'} (toplam oran {sonuc[('2015-2026', v)] / sonuc[('2015-2026', 'F1')]:.2f})")
        if gec:
            sec = max(gec, key=lambda v: sonuc[("2015-2026", v)])
        s_ = "S-" + sec
        sk = ust(s_, sec)
        L.append(f"{s_} vs {sec}: {'KABUL' if sk else 'RET'} (toplam oran {sonuc[('2015-2026', s_)] / sonuc[('2015-2026', sec)]:.2f})")
        if sk:
            sec = s_
    L.append(f"KARAR: yeni taban {sec}")
    txt = "\n".join(L)
    (R / "grup_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)


# ---------------------------------------------------------------------------------------------------------------
# 20 Ara: ESKI (hatali veriyle) REDDEDILEN fikirlerin + 3 yeni fikrin duzeltilmis tabanla yeniden testi.
# Taban (YENI CANLI): rejimli faz (c1 35/50), piyasa olcekli likidite, bankalar (tur ayrimli, F1), spread dahil, bos nakit faizsiz.
# KABUL (her varyant icin, veriye bakmadan): 2015-17, 2018-20, 2021-24, 2025-26 HER BIRINDE tabandan kotu degil (>=)
# VE 2015-2026'da en az %10 iyi. Kabul eden canliya alinmadan once 200 kosu + komsu ayar saglamlik kontrolu yapilir.

GERCEK_PAY = True   # 24 Ara (temel/sizinti2_sonuc.txt): piyasa degeri o gunku odenmis sermayeyle (bedelli dahil) = test tabani
SIZINTISIZ = True   # 24 Ara (temel/sizinti_sonuc.txt): piyasa degeri temettu dusulmemis fiyatla + TMS 29 gec bilanco tarihleri = test tabani
_HAMC = {}
TMS29_GEC = {(2023, 12): 150, (2024, 3): 95, (2024, 6): 105}


def _yt_panel(**ayar):
    global SPREAD_KAYDET, BANKA
    from . import firsat_bt as _FB
    SPREAD_KAYDET = True; BANKA = True; _FB.BANKA_GRUP = True
    eski_ = (_FB.HAM_FIYAT, B.EK_GECIKME)
    if SIZINTISIZ:
        if "px" not in _HAMC:
            from . import temel as _T
            tk_ = sorted(_T.gecmis_birlesik()); h_ = D.ham_kapanis(tk_, start="2013-01-01")
            if len(h_) < 0.8 * len(tk_):   # sessizce eski (hatali) hesaba donmesin
                raise RuntimeError(f"Temettu dusulmemis fiyat eksik: {len(h_)}/{len(tk_)}")
            _HAMC["px"] = h_
        _FB.HAM_FIYAT, B.EK_GECIKME = _HAMC["px"], TMS29_GEC
    bol_ = _FB.HAM_BOL
    if GERCEK_PAY and bol_ is None:
        if "bol" not in _HAMC:
            from . import temel as _T
            tk_ = sorted(_T.gecmis_birlesik()); h_ = D.ham_bolunme(tk_, start="2012-12-01")
            if len(h_) < 0.8 * len(tk_):
                raise RuntimeError(f"Bolunme verisi eksik: {len(h_)}/{len(tk_)}")
            _HAMC["bol"] = h_
        _FB.HAM_BOL = _HAMC["bol"]
    try:
        P_ = _canli_rejim(**ayar)
    finally:
        SPREAD_KAYDET = False; BANKA = False; _FB.BANKA_GRUP = False
        _FB.HAM_FIYAT, B.EK_GECIKME = eski_
        _FB.HAM_BOL = bol_
    SP = pd.DataFrame(EKSTRA.get("SP", {})).reindex(index=P_[0], columns=P_[1].columns)
    DG = EKSTRA.get("DG_REJIM")
    return P_, SP, DG


def _yt_kos(V, baslik, dosya, kosu=30):
    """V: {ad: (panel, SP, sim_kw)}; ilk anahtar taban."""
    L = [baslik, "Taban: rejimli canli kural + likidite + bankalar (tur ayrimli) + spread, 5 hisse, faizsiz, %d kosu ortancasi (en kotu)." % kosu, ""]
    sonuc = {}
    for ad_d, b0, b1 in _DONEMLER:
        L.append(f"== {ad_d}")
        for ad, ((idx, C, S, PC, VR, TK, xu, m3), SP, kw) in V.items():
            m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
            mi = np.where(m)[0]
            rng = np.random.default_rng(31)
            vv, nk, dd, ni, ek = [], [], [], [], []
            for _ in range(kosu):
                kw2 = {k: (v(mi) if callable(v) and k == "cikis_ek" else v) for k, v in kw.items()}
                e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=rng.random(C[m].shape), spread=SP[m], **_CANLI2, **kw2)
                d_ = e["deger"]; vv.append(d_.iloc[-1] / d_.iloc[0]); nk.append(float((e["nakit"] / d_).mean()))
                dd.append(float((d_ / d_.cummax() - 1).min())); ni.append(len(T))
                ek.append(int((T.neden == "ek cikis").sum()) if len(T) else 0)
            sonuc[(ad_d, ad)] = float(np.median(vv))
            L.append(f"  {ad:34s} x{np.median(vv):7.2f} (en kotu x{np.min(vv):6.2f}) | nakit %{100 * np.median(nk):.0f} | dusus %{100 * np.median(dd):.0f} | islem {np.median(ni):.0f}"
                     + (f" | ek cikis {np.median(ek):.0f}" if "cikis_ek" in kw or "max_gun" in kw else ""))
    taban = next(iter(V))
    D4 = [d for d, *_ in _DONEMLER[:4]]
    L += ["", "KARARLAR (her donemde >= taban VE toplamda >= %10 iyi):"]
    for ad in list(V)[1:]:
        ok = all(sonuc[(d, ad)] >= sonuc[(d, taban)] for d in D4) and sonuc[("2015-2026", ad)] >= 1.10 * sonuc[("2015-2026", taban)]
        kotu = [d for d in D4 if sonuc[(d, ad)] < sonuc[(d, taban)]]
        L.append(f"  {ad:34s} {'KABUL' if ok else 'RET'} | toplam oran {sonuc[('2015-2026', ad)] / sonuc[('2015-2026', taban)]:.2f}"
                 + (f" | geride: {', '.join(kotu)}" if kotu else ""))
    txt = "\n".join(L)
    (R / dosya).write_text(txt, encoding="utf-8")
    print(txt, flush=True)
    return sonuc


def yeniden2_ab():
    """20 Ara (Teoman: 'eski testler hataliydi'). A) CIKIS ve B) AGIRLIK / SECIM, duzeltilmis taban. VERIYE BAKMADAN sabit:
    A1 faz (normal mum) 10 gun ust uste DAGITIM -> sat (15 Kas T3)      A2 ayni, 20 gun (15 Kas T5)
    A3 en fazla 90 takvim gunu tut (5 Ara)                             A4 en fazla 60 takvim gunu tut (5 Ara)
    A5 YENI 'yatay kalma': alistan >= 175 takvim gunu (~120 islem gunu), fiyat alis fiyatinin +-%10 icinde ve faz (normal ve HA) alimda degil -> sat
    B1 temel puan hareket agirlikli (2:1:1)   B2 kalite agirlikli (1:2:1)   B3 deger %40 (1,5:1,5:2)   B4 deger 2 kat (1:1:2, 22 Kas)
    B5 YENI: ayni gun birden cok AL varsa once iki tik (normal + HA faz alimda) alinir, sonra rastgele.
    KABUL: her donemde tabandan kotu degil ve 2015-2026'da en az %10 iyi (her varyant tek tek tabana karsi)."""
    global MOTOR_ONBELLEK
    from . import firsat_bt as _FB
    MOTOR_ONBELLEK = {}
    try:
        P0, SP0, DG = _yt_panel()
        idx, C, S, PC, VR, TK = P0[:6]
        dgv = DG.reindex(index=idx, columns=C.columns).fillna(0).values > 0
        run = np.zeros(dgv.shape, dtype=np.int32)
        for i_ in range(1, len(idx)):
            run[i_] = np.where(dgv[i_], run[i_ - 1] + 1, 0)
        run[0] = dgv[0]
        TKv = TK.values
        def dag(n):
            return lambda mi: (lambda i, j, p, gf, gt, gun: run[mi[i], j] >= n)
        def yatay(mi):
            return lambda i, j, p, gf, gt, gun: (gun - gt).days >= 175 and abs(p / gf - 1) <= 0.10 and TKv[mi[i], j] < 1
        V = {"TABAN (yeni canli)": (P0, SP0, {}),
             "A1 DAGITIM 10 gun sat": (P0, SP0, {"cikis_ek": dag(10)}),
             "A2 DAGITIM 20 gun sat": (P0, SP0, {"cikis_ek": dag(20)}),
             "A3 en fazla 90 gun tut": (P0, SP0, {"max_gun": 90}),
             "A4 en fazla 60 gun tut": (P0, SP0, {"max_gun": 60}),
             "A5 yatay kalma cikisi": (P0, SP0, {"cikis_ek": yatay}),
             "B5 iki tik oncelikli": (P0, SP0, {"cift_oncelik": True})}
        for ad, (wh, wk, wd) in (("B1 hareket agirlikli 2:1:1", (2, 1, 1)), ("B2 kalite agirlikli 1:2:1", (1, 2, 1)),
                                 ("B3 deger %40 1,5:1,5:2", (1.5, 1.5, 2)), ("B4 deger 2 kat 1:1:2", (1, 1, 2))):
            _FB.HAREKET_AGIRLIK, _FB.KALITE_AGIRLIK, _FB.DEGER_AGIRLIK = wh, wk, wd
            try:
                Pw, SPw, _ = _yt_panel()
            finally:
                _FB.HAREKET_AGIRLIK, _FB.KALITE_AGIRLIK, _FB.DEGER_AGIRLIK = 1.0, 1.0, 1.0
            V[ad] = (Pw, SPw, {})
            print("panel", ad, flush=True)
    finally:
        MOTOR_ONBELLEK = None
    _yt_kos(V, "YENIDEN TEST A (cikis) + B (agirlik/secim) — 20 Ara 2026", "yeniden2_ab_sonuc.txt")


def yeniden2_c():
    """20 Ara. C) FAZ MOTORU, duzeltilmis taban (12 Ara faz_ic ve 17 Kas faz_grup likidite/banka/rejim hatasi oncesiydi). VERIYE BAKMADAN sabit:
    C2..C6: faz ic sartlarindan biri devre disi (c2 toparlanma, c3 IKARUS toplam, c4 haftalik, c5 hacim, c6 makro); rejimli c1 korunur.
    C7: 3 bar kalicilik kurali etiket yerine GRUBA (alim: ALINABILIR/TOPLANIYOR/YAKIN) uygulanir (17 Kas faz_grup).
    KABUL: her donemde tabandan kotu degil ve 2015-2026'da en az %10 iyi (her varyant tek tek tabana karsi)."""
    V = {}
    P0, SP0, _ = _yt_panel(); V["TABAN (yeni canli)"] = (P0, SP0, {})
    for k, ad in (("c2", "toparlanma"), ("c3", "IKARUS toplam"), ("c4", "haftalik"), ("c5", "hacim"), ("c6", "makro")):
        P_, SP_, _ = _yt_panel(faz_yok=(k,)); V[f"C{k[1]} {ad} sarti yok"] = (P_, SP_, {})
        print("panel", k, flush=True)
    P_, SP_, _ = _yt_panel(faz_grup=True); V["C7 grup kaliciligi"] = (P_, SP_, {})
    _yt_kos(V, "YENIDEN TEST C (faz motoru) — 20 Ara 2026", "yeniden2_c_sonuc.txt")


# ---------------------------------------------------------------------------------------------------------------
# 22 Ara (Teoman: 'endeks duserken iceride kaliyoruz; endeks ve hisse ortalamanin altindayken girmeyelim')
_OF = {}   # fork ile alt sureclere gecen veri

def _ort(x, tur, n):
    if tur == "SMA":
        return x.rolling(n, min_periods=n).mean()
    if tur == "EMA":
        return x.ewm(span=n, adjust=False, min_periods=n).mean()
    w = np.arange(1, n + 1, dtype=float)   # WMA; agirlikli toplam iki kumulatif toplamla (NaN'siz seri varsayimi)
    if isinstance(x, pd.DataFrame):
        return x.apply(lambda c: _ort(c.dropna(), tur, n).reindex(x.index) if c.notna().sum() >= n else c * np.nan)
    v = x.values.astype(float)
    if len(v) < n:
        return x * np.nan
    return pd.Series(np.r_[np.full(n - 1, np.nan), np.convolve(v, w[::-1], "valid") / w.sum()], index=x.index)


def _altta(x, tf, tur, n, idx):
    """True = kapanis ortalamanin ALTINDA (o gun kapanista bilinen bilgi). Haftalik: son TAMAMLANMIS cuma haftasi. Ortalama yoksa False."""
    if tf == "H":
        y = x.resample("W-FRI").last()
        y = y.dropna(how="all") if isinstance(y, pd.DataFrame) else y.dropna()
        y = y[y.index <= x.index[-1]]
    else:
        y = x
    o = _ort(y, tur, n)
    alt = (y < o).astype(float)
    return alt.reindex(idx.union(alt.index)).ffill().reindex(idx).fillna(0.0) > 0


def _of_is(a):
    """(varyant adi, donem no, kosu no) -> carpan, dusus, nakit payi, islem sayisi."""
    ad, dn, k = a
    idx, C, S, PC, VR, TK, xu, m3 = _OF["P"]; SP = _OF["SP"]
    hedef, eylem, blok = _OF["V"][ad]
    _, b0, b1 = _DONEMLER[dn]
    m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
    rng = np.random.default_rng(31)
    for _ in range(k + 1):
        sr = rng.random(C[m].shape)
    kw = dict(_CANLI2)
    S_ = S[m]
    if blok is not None:
        b = blok[m]                       # gun x hisse
        S_ = S_.where(~b, "BEKLE ortalama alti")
        gg = kw["geri_gir"]
        kw["geri_gir"] = lambda i, j, p, cp, cg, gun: (not b[i, j]) and gg(i, j, p, cp, cg, gun)
        if eylem == "CIK":
            kw["cikis_ek"] = lambda i, j, p, gf, gt, gun: bool(b[i, j])
    e, T, _x = sim(idx[m], C[m], S_, PC[m], VR[m], TK[m], N=5, sira=sr, spread=SP[m], **kw)
    d = e["deger"]
    return ad, dn, float(d.iloc[-1] / d.iloc[0]), float((d / d.cummax() - 1).min()), float((e["nakit"] / d).mean()), len(T), (T if ad == "TABAN" and dn == 4 else None)


def ortalama_filtre(kosu=30):
    """22 Ara. BIST100 ya da hisse kendi hareketli ortalamasinin altindayken disarida kalma. VERIYE BAKMADAN sabit.
    Dort aile x 18 ortalama = 72 varyant:
      E-GIRME: BIST100 ortalamanin altindaysa yeni alim ve geri giris yok (eldekiler normal kuralla durur)
      E-CIK  : E-GIRME + altindayken eldekilerin hepsi satilir
      H-GIRME: hissenin kendisi ortalamanin altindaysa o hisseye girilmez
      H-CIK  : H-GIRME + eldeki hisse ortalamanin altina inince satilir
    Ortalamalar: SMA / EMA / WMA x gunluk 50, 100, 200 x haftalik 50, 100, 200 (haftalik: son tamamlanmis hafta).
    Taban: yeniden2 tabani. 5 hisse, bos nakit faizsiz, spread dahil, 30 kosu.
    KABUL yollari (ikisinde de AILE SARTI: ailedeki 18 varyantin en az 9'u toplamda tabandan iyi (GETIRI) / koruma sartini saglar (KORUMA)):
      GETIRI: 4 donemin her birinde >= taban VE 2015-2026'da >= %10 iyi.
      KORUMA: 2015-2026'da en buyuk dusus tabanin en fazla 3/4'u VE toplam getiri >= tabanin %95'i VE hicbir donem tabanin %90'inin altinda degil.
    Tek basina iyi cikip ailesi kotu olan varyant tesaduf sayilir, RET."""
    import multiprocessing as mp, os
    global MOTOR_ONBELLEK
    P0, SP0, _ = _yt_panel()
    idx, C = P0[0], P0[1]
    xu = _xu_duzelt(D.xu100(start="2008-01-01"))
    px = D.prices([], refresh=False)
    HC = pd.DataFrame({t: px[t]["close"] for t in C.columns if t in px}).sort_index().ffill(limit=10)
    HC = HC.reindex(columns=C.columns)
    V = {"TABAN": (None, None, None)}
    durum = {}
    for tf in ("G", "H"):
        for n in (50, 100, 200):
            for tur in ("SMA", "EMA", "WMA"):
                k = f"{tf}{n} {tur}"
                e_ = _altta(xu, tf, tur, n, idx).values
                h_ = _altta(HC, tf, tur, n, idx).values
                eb = np.repeat(e_[:, None], C.shape[1], axis=1)
                durum[k] = (e_, h_)
                for ey in ("GIRME", "CIK"):
                    V[f"E-{ey} {k}"] = ("E", ey, eb)
                    V[f"H-{ey} {k}"] = ("H", ey, h_)
    _OF.update({"P": P0, "SP": SP0, "V": V})
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    res = {}; TT = []
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for s_, (ad, dn, x, dd, nk, ni, T) in enumerate(pool.imap_unordered(_of_is, isler, chunksize=8)):
            res.setdefault((ad, dn), []).append((x, dd, nk, ni))
            if T is not None:
                TT.append(T)
            if s_ % 1000 == 0:
                print(s_, "/", len(isler), flush=True)
    M = {k: np.median(np.array(v), axis=0) for k, v in res.items()}
    enk = {k: min(a[0] for a in v) for k, v in res.items()}
    tb = [M[("TABAN", d)] for d in range(5)]
    def getiri_ok(ad):
        return all(M[(ad, d)][0] >= tb[d][0] for d in range(4)) and M[(ad, 4)][0] >= 1.10 * tb[4][0]
    def koruma_ok(ad):
        return (M[(ad, 4)][1] >= 0.75 * tb[4][1] and M[(ad, 4)][0] >= 0.95 * tb[4][0] and all(M[(ad, d)][0] >= 0.90 * tb[d][0] for d in range(4)))
    L = ["ORTALAMA FILTRESI (22 Ara 2026). E = BIST100, H = hissenin kendisi; G gunluk, H haftalik. 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu,
         "sutunlar: 2015-17 | 2018-20 | 2021-24 | 2025-26 | 2015-2026 (en kotu kosu) | en buyuk dusus toplam / 2025-26 | nakit | islem", ""]
    def sat(ad):
        r = [M[(ad, d)] for d in range(5)]
        return (f"  {ad:20s} {r[0][0]:5.2f} | {r[1][0]:5.2f} | {r[2][0]:6.2f} | {r[3][0]:5.2f} | x{r[4][0]:6.1f} ({enk[(ad, 4)]:5.1f}) | %{100 * r[4][1]:.0f} / %{100 * r[3][1]:.0f} | nakit %{100 * r[4][2]:.0f} | {r[4][3]:.0f}")
    L.append(sat("TABAN"))
    kar = []
    for h in ("E", "H"):
        for ey in ("GIRME", "CIK"):
            aile = [a for a in V if a.startswith(f"{h}-{ey} ")]
            L += ["", f"== {h}-{ey}"] + [sat(a) for a in aile]
            iyi = sum(M[(a, 4)][0] > tb[4][0] for a in aile); kor = sum(koruma_ok(a) for a in aile)
            g = [a for a in aile if getiri_ok(a)]; q = [a for a in aile if koruma_ok(a)]
            kar.append(f"  {h}-{ey}: toplamda tabandan iyi {iyi}/18 | GETIRI sartini gecen {g or '-'} -> {'KABUL' if g and iyi >= 9 else 'RET'}"
                       f" | KORUMA sartini gecen {q or '-'} -> {'KABUL' if q and kor >= 9 else 'RET'}")
    L += ["", "KARARLAR:"] + kar
    # bilgi: taban islemleri, alim karari gunu ortalamanin altinda/ustunde miydi
    T = pd.concat(TT); pos = idx.searchsorted(T.giris) - 1; jj = [C.columns.get_loc(t) for t in T.t]
    L += ["", "BILGI: tabanin islemleri, alim karari gunundeki duruma gore (adet payi, ortalama / ortanca getiri):"]
    for k in ("G50 SMA", "G100 SMA", "G200 SMA", "H50 SMA", "H100 SMA", "H200 SMA"):
        for ad, a in (("BIST100", durum[k][0][pos]), ("hisse", durum[k][1][pos, jj])):
            gt = T.getiri.values
            L.append(f"  {k:9s} {ad:8s} altinda: %{100 * a.mean():.0f}, ort {gt[a].mean() if a.any() else np.nan:+.1f} / {np.median(gt[a]) if a.any() else np.nan:+.1f}"
                     f" | ustunde: ort {gt[~a].mean() if (~a).any() else np.nan:+.1f} / {np.median(gt[~a]) if (~a).any() else np.nan:+.1f}")
    L.append("  bugun BIST100: " + ", ".join(f"{k} {'ALTINDA' if v[0][-1] else 'ustunde'}" for k, v in durum.items() if "SMA" in k))
    txt = "\n".join(L)
    (R / "ortalama_filtre_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


# ---------------------------------------------------------------------------------------------------------------
# 23 Ara (Teoman: 'sistem beni piyasa kotuyken zarar yazacak pozisyonlara sokuyor'; 'elimizdeki teknik sartlar ne kadar dogru?')
_TS = {}


def _teyit(C, S, VR, PC, oran=1.05, sure=20):
    """D2: AL yalniz izlemeye alir. Referans = izlemeyi baslatan sinyal gununun kapanisi. sure islem gunu icinde kapanis >= oran x referans
    olan gunler AL sayilir (bilanco bozuk ya da P >= 80 ise izleme biter); sure dolunca izleme biter, yeni AL yeni izleme baslatir."""
    Cv, Sv, Vv, Pv = C.values, S.values.astype(str), VR.values, PC.values
    al = (Sv == "AL cift tik") | (Sv == "AL tek tik")
    Y = np.where(al, "BEKLE teyit", Sv).astype(object)
    for j in range(Cv.shape[1]):
        ref, bas = np.nan, -1
        for i in range(Cv.shape[0]):
            p = Cv[i, j]
            if bas >= 0 and (i - bas > sure or Vv[i, j] < 0 or Pv[i, j] >= 80):
                bas = -1
            if np.isnan(p):
                continue
            if bas < 0:
                if al[i, j]:
                    ref, bas = p, i
                continue
            if p >= oran * ref:
                Y[i, j] = "AL tek tik"
    return pd.DataFrame(Y, index=S.index, columns=S.columns)


def _nal_ciz(S, aday, say, tohum):
    rng = np.random.default_rng(tohum); Y = np.full(S.shape, "X", dtype=object)
    for i in range(S.shape[0]):
        w = np.flatnonzero(aday[i]); n = min(int(say[i]), len(w))
        if n:
            Y[i, rng.choice(w, n, replace=False)] = "AL tek tik"
    return pd.DataFrame(Y, index=S.index, columns=S.columns)


def _ts_is(a):
    ad, dn, k = a
    (idx, C, S, PC, VR, TK, xu, m3), SP, kw = _TS["V"][ad]
    _, b0, b1 = _DONEMLER[dn]
    m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
    if _TS.get("TOHUM"):   # 25 Ara: kosuya ozel tohum; veriye gun eklenince onceki gunlerin secimleri degismez
        sr = np.random.default_rng([31, k]).random(C[m].shape)
    else:
        rng = np.random.default_rng(31)
        for _ in range(k + 1):
            sr = rng.random(C[m].shape)
    oz_ = _TS.get("SIRA", {}).get(ad)   # 24 Ara: varyanta ozel secim sirasi (yuksek once)
    if oz_ is not None:
        sr = np.nan_to_num(oz_[m], nan=-1e9)
    S_ = S[m]
    if ad in _TS.get("NAL", {}):   # 24 Ara: her gun gercek AL sayisi kadar, uygun hisselerden RASTGELE secim
        S_ = _nal_ciz(S_, _TS["NAL"][ad][0][m], _TS["NAL"][ad][1][m], 1000 + k)
    if "kendi_bilanco" in kw:
        kw = {**kw, "kendi_bilanco": tuple(x_[m] for x_ in kw["kendi_bilanco"])}
    if "batma" in kw:   # (yillik oran, kayip) -> kosuya ozel tohum
        kw = {**kw, "batma": (*kw["batma"][:2], np.random.default_rng(5000 + k))}
    e, T, _x = sim(idx[m], C[m], S_, PC[m], VR[m], TK[m], N=5, sira=sr, spread=SP[m], **{**_CANLI2, **kw})
    d = e["deger"]
    ilk = []
    if len(T):
        pos = idx.searchsorted(pd.DatetimeIndex(T.giris)); Cf = _TS["Cf"]
        for t, i0, g in zip(T.t, pos, T.gf):
            if i0 + 20 < len(idx):
                ilk.append(100 * (Cf[i0 + 20, C.columns.get_loc(t)] / g - 1))
    stop = float(T.neden.str.startswith("STOP").mean()) if len(T) else np.nan
    return (ad, dn, float(d.iloc[-1] / d.iloc[0]), float((d / d.cummax() - 1).min()), float((e["nakit"] / d).mean()), len(T), stop,
            float(np.mean(ilk)) if ilk else np.nan, float(np.mean(np.array(ilk) < 0)) if ilk else np.nan,
            float((T.getiri > 0).mean()) if len(T) else np.nan,
            float((pd.DatetimeIndex(T.cikis) - pd.DatetimeIndex(T.giris)).days.values.mean()) if len(T) else np.nan,
            float(T.getiri.mean()) if len(T) else np.nan)


def _nw_t(x, lag=3):
    x = np.asarray(x, float); x = x[~np.isnan(x)]; n = len(x)
    if n < 8:
        return np.nan
    u = x - x.mean(); v = (u @ u) / n
    for l in range(1, lag + 1):
        v += 2 * (1 - l / (lag + 1)) * (u[l:] @ u[:-l]) / n
    return float(x.mean() / np.sqrt(v / n)) if v > 0 else np.nan


def _sart_olcum(P0, K, LK):
    """BILGI (karar degil). Evren: bilancosu iyi, likit, kacmamis, pahali olmayan hisse gunleri (kutu AL ya da BEKLE TEKNIK).
    21 islem gununde bir gozlem. Getiri: ertesi gun kapanistan 63 islem gunu, o gun evrendeki hisselerin ortalamasina gore.
    Sart saglayan - saglamayan farki gun gun alinir, ortalamasi ve Newey-West t (gecikme 3)."""
    idx, C, S, PC, VR, TK, xu, m3 = P0
    Sv = S.values.astype(str)
    al = (Sv == "AL cift tik") | (Sv == "AL tek tik")
    ev = (al | (Sv == "BEKLE TEKNIK")) & LK
    Cf = _TS["Cf"]; n = len(idx)
    def ileri(h):
        r = np.full(Cf.shape, np.nan)
        r[:n - 1 - h] = 100 * (Cf[1 + h:] / Cf[1:n - h] - 1)
        return np.where(np.isfinite(r), r, np.nan)
    F = {h: ileri(h) for h in (20, 63, 126)}
    en63 = np.full(Cf.shape, np.nan)
    for i in range(n - 64):
        en63[i] = np.nanmin(Cf[i + 1:i + 65], axis=0) / Cf[i + 1] - 1
    c2 = K["c2"]; ek = {"faz ALIM (tamami)": al, "ALIM + toparlanma var": al & c2, "ALIM + toparlanma yok": al & ~c2}
    test = {"c1 ucuzluk (P <= 35)": K["c1"], "c2 toparlanma >= 6": K["c2"], "c3 IKARUS toplam >= 36": K["c3"],
            "c4 haftalik <= 50": K["c4"], "c5 hacim >= 1,2": K["c5"], **ek}
    L = ["", "== TEKNIK SART OLCUMU (bilgi; karar kurali degil)", (_sart_olcum.__doc__ or "").strip().replace("\n    ", " "),
         "sutunlar: saglayan orani | fark 2015-17 | 2018-20 | 2021-24 | 2025-26 | tum donem (t)"]
    g63 = F[63]
    gunler = np.arange(int(idx.searchsorted(pd.Timestamp("2015-01-01"))), n - 64, 21)
    with np.errstate(all="ignore"):
        for ad, M in test.items():
            fr, gn, pay = [], [], []
            for i in gunler:
                e_ = ev[i] & np.isfinite(g63[i])
                a, b = e_ & M[i], e_ & ~M[i]
                if a.sum() >= 1 and b.sum() >= 3:
                    fr.append(g63[i, a].mean() - g63[i, b].mean()); gn.append(idx[i])
                if e_.sum():
                    pay.append(a.sum() / e_.sum())
            s = pd.Series(fr, index=pd.DatetimeIndex(gn))
            par = []
            for _, b0, b1 in _DONEMLER[:4]:
                x = s[(s.index >= b0) & (s.index <= b1)]
                par.append(f"{x.mean():+6.1f} (n{len(x):3d})" if len(x) else "     - (n  0)")
            L.append(f"  {ad:26s} %{100 * np.mean(pay):3.0f} | " + " | ".join(par) + f" | {s.mean():+6.1f} (t {_nw_t(s.values):+.1f})")
        L += ["", "c6 makro o gun butun hisselerde ayni; hisse farki olculemez. Piyasa zamanlamasi: evren ortalama 63 gun ham getirisi:"]
        for v, nm in ((True, "makro uygun"), (False, "makro uygun degil")):
            x = [np.nanmean(g63[i, ev[i]]) for i in gunler if ev[i].any() and (np.nanmean(K["c6"][i, ev[i]]) > 0.5) == v]
            L.append(f"  {nm:18s} n {len(x):3d}, ort {np.nanmean(x) if x else np.nan:+.1f}, ortanca {np.nanmedian(x) if x else np.nan:+.1f}")
        L += ["", "SINYALIN ILK GUNU (oncesindeki gun AL degil): ham getiri 20 / 63 / 126 gun ortalama, 20 gun sonra zararda olan, 63 gun icinde -%20 goren:"]
        ilk = al.copy(); ilk[1:] &= ~al[:-1]; ilk[0] = False
        yil = idx.year.values
        for ad, M in (("hepsi", ilk), ("toparlanma var", ilk & c2), ("toparlanma yok", ilk & ~c2)):
            for dn, (dad, b0, b1) in enumerate(_DONEMLER):
                m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
                X = M & m[:, None]
                z = np.isfinite(F[20]) & X; q = np.isfinite(en63) & X
                L.append(f"  {ad:15s} {dad:10s} n {int(X.sum()):6d} | " + " / ".join(f"{np.nanmean(F[h][X]):+.1f}" if np.isfinite(F[h][X]).any() else "-" for h in (20, 63, 126))
                         + (f" | %{100 * (F[20][z] < 0).mean():.0f}" if z.any() else " | -") + (f" | %{100 * (en63[q] <= -0.20).mean():.0f}" if q.any() else " | -"))
        bg = ev[-1]
        L += ["", f"BUGUN ({idx[-1]:%d.%m.%Y}): evren {int(bg.sum())} hisse, faz alim {int((al[-1] & bg).sum())}, toparlanma sarti tutan {int((c2[-1] & bg).sum())}"]
    return L


def donus_test(kosu=30):
    """23 Ara. VERIYE BAKMADAN sabit uc varyant, taban = yeniden2 tabani (rejimli, likidite, bankalar, spread, 5 hisse, faizsiz, 30 kosu):
    D1: faz alimi icin toparlanma (c2: Recovery >= 6) ZORUNLU (normal ve HA). Bugun 6 sarttan 2'si eksik olabildigi icin toparlanma olmadan AL cikabiliyor.
    D2: AL yalniz izlemeye alir; 20 islem gunu icinde kapanis sinyal gunu kapanisinin %5 ustune cikarsa alinir, cikmazsa iptal.
    D3: haftada en fazla 1 yeni alim (geri girisler haric).
    KABUL (biri yeter): GETIRI: 4 donemin her birinde >= taban VE 2015-2026'da >= %10 iyi.
      KORUMA: 2015-2026 en buyuk dusus tabanin en fazla 3/4'u VE toplam >= tabanin %95'i VE hicbir donem tabanin %90'inin altinda degil.
    Kabul eden canliya alinmadan once 200 kosu + komsu ayar kontrolu ve Teoman onayi."""
    global KOSUL_KAYDET
    import multiprocessing as mp, os
    KOSUL_KAYDET = True
    try:
        P0, SP0, _ = _yt_panel()
    finally:
        KOSUL_KAYDET = False
    idx, C, S, PC, VR = P0[:5]
    al_ = lambda k: pd.DataFrame(EKSTRA[k]).reindex(index=idx, columns=C.columns).fillna(0).values > 0
    K = {k: al_("K_" + k) for k in ("c2", "c3", "c4", "c5", "c6")}
    K["c1"] = PC.values <= 35
    LK = al_("LK")
    P1, SP1, _ = _yt_panel(faz_zorunlu=("c2",))
    P2 = (idx, C, _teyit(C, S, VR, PC), PC, VR, P0[5], P0[6], P0[7])
    assert P1[1].shape == C.shape and (P1[1].columns == C.columns).all()
    V = {"TABAN": (P0, SP0, {}), "D1 toparlanma zorunlu": (P1, SP1, {}), "D2 +%5 fiyat teyidi": (P2, SP0, {}), "D3 haftada 1 yeni alim": (P0, SP0, {"hafta_max": 1})}
    _TS.update({"V": V, "Cf": C.ffill(limit=10).values})
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    res = {}
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append(r[2:])
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    L = ["DONUS TEYIDI TESTI (23 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu,
         "getiri (en kotu kosu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. getiri | 20 gun sonra zararda | kazanan", ""]
    for dn, (dad, *_x) in enumerate(_DONEMLER):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:24s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f} | %{100 * q[7]:.0f}")
    L += ["", "KARARLAR:"]
    tb = [M[("TABAN", d)] for d in range(5)]
    for ad in list(V)[1:]:
        x = [M[(ad, d)] for d in range(5)]
        g = all(x[d][0] >= tb[d][0] for d in range(4)) and x[4][0] >= 1.10 * tb[4][0]
        q = x[4][1] >= 0.75 * tb[4][1] and x[4][0] >= 0.95 * tb[4][0] and all(x[d][0] >= 0.90 * tb[d][0] for d in range(4))
        L.append(f"  {ad:24s} {'KABUL' if g or q else 'RET'} (getiri yolu {'gecti' if g else 'gecmedi'}, koruma yolu {'gecti' if q else 'gecmedi'}) | toplam oran {x[4][0] / tb[4][0]:.2f}")
    # portfoy sonucu olcum hatasindan etkilenmesin diye once yazilir
    (R / "donus_test_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    try:
        L += _sart_olcum(P0, K, LK)
    except Exception as h:
        import traceback; L += ["OLCUM HATASI: " + traceback.format_exc()]
    txt = "\n".join(L)
    (R / "donus_test_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def ayristir(kosu=30):
    """23 Ara (Teoman: 'dogru hisseyi seciyor, ne zaman aldigi sattigi yanlis; sirket iyi olunca yine kar ediyor. Katiliyor musun?').
    Kazancin kaynagi 2 x 2 ayristirma, VERIYE BAKMADAN sabit. Taban = yeniden2 tabani.
      TABAN : giris faz AL | cikis canli (zarar stopu + geri giris, takip stop, kar al P >= 90, bilanco)
      G0    : giris FAZSIZ (kutu AL ya da BEKLE TEKNIK, likit) | cikis canli
      C0    : giris faz AL | cikis YALNIZ bilanco bozulunca
      GC0   : giris fazsiz | cikis yalniz bilanco bozulunca (saf temel, hissede dur)
    KABUL (donus_test ile ayni): GETIRI: 4 donemin her birinde >= taban ve toplamda >= %10 iyi; KORUMA: dusus <= 3/4, toplam >= %95, hicbir donem < %90.
    Bilgi: portfoy kurali olmadan, 21 islem gununde bir esit agirlikli sepet (maliyetsiz): iyi bilanco (sira >= 0,8), zayif (< 0,6), butun likit hisseler."""
    import multiprocessing as mp, os
    P0, SP0, _ = _yt_panel()
    idx, C, S, PC, VR, TK, xu, m3 = P0
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0).values > 0
    Sv = S.values.astype(object).copy()
    Sv[(Sv.astype(str) == "BEKLE TEKNIK") & LK] = "AL tek tik"
    PF = (idx, C, pd.DataFrame(Sv, index=S.index, columns=S.columns), PC, VR, TK, xu, m3)
    dur = {"ek_stop": None, "geri_gir": None, "slot_tut": False, "iz": None, "karal": 1000}
    V = {"TABAN faz + canli cikis": (P0, SP0, {}), "G0 fazsiz + canli cikis": (PF, SP0, {}),
         "C0 faz + yalniz bilanco": (P0, SP0, dur), "GC0 saf temel, dur": (PF, SP0, dur)}
    Cf = C.ffill(limit=10).values
    _TS.clear(); _TS.update({"V": V, "Cf": Cf})
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    res = {}
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append(r[2:])
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    x_ = xu.values.astype(float)
    # sepetler
    n = len(idx); v3 = VR.values; gun_ = list(range(0, n - 1, 21))
    sep = {"iyi bilanco": (v3 >= 0.8) & LK, "zayif bilanco": (v3 < 0.6) & LK, "butun likit": LK}
    sr = {k: {} for k in sep}
    for a in gun_:
        b = min(a + 22, n - 1); a1 = a + 1   # karar a kapanisi, islem a+1 kapanisi
        if b <= a1:
            continue
        g = Cf[b] / Cf[a1]
        for k, m_ in sep.items():
            z = m_[a] & np.isfinite(g)
            sr[k][idx[a1]] = float(g[z].mean()) if z.sum() >= 5 else 1.0
    L = ["KAZANCIN KAYNAGI (23 Ara 2026): giris x cikis ayristirma. 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu,
         "getiri (en kotu kosu) | en buyuk dusus | nakit | islem | kazanan | ort. islem | ort. tutma gun", ""]
    for dn, (dad, b0, b1) in enumerate(_DONEMLER):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:26s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[7]:.0f} | {q[9]:+.1f} | {q[8]:.0f}")
        m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)); xx = x_[m]
        sp_ = []
        for k in sep:
            z = pd.Series(sr[k]); z = z[(z.index >= pd.Timestamp(b0)) & (z.index <= pd.Timestamp(b1))]
            sp_.append(f"{k} x{z.prod():.2f}")
        L.append("  sepet (maliyetsiz, esit agirlik): " + " | ".join(sp_) + f" | BIST100 x{xx[-1] / xx[0]:.2f}")
    L += ["", "KARARLAR:"]
    ta = next(iter(V)); tb = [M[(ta, d)] for d in range(5)]
    for ad in list(V)[1:]:
        x = [M[(ad, d)] for d in range(5)]
        g = all(x[d][0] >= tb[d][0] for d in range(4)) and x[4][0] >= 1.10 * tb[4][0]
        q = x[4][1] >= 0.75 * tb[4][1] and x[4][0] >= 0.95 * tb[4][0] and all(x[d][0] >= 0.90 * tb[d][0] for d in range(4))
        L.append(f"  {ad:26s} {'KABUL' if g or q else 'RET'} | toplam oran {x[4][0] / tb[4][0]:.2f}")
    txt = "\n".join(L)
    (R / "ayristir_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def _gecerli(M, n=5):
    """Sinyal n islem gunu gecerli."""
    Y = M.copy()
    for k in range(1, n):
        Y[k:] |= M[:-k]
    return Y


def _yapi_kirilim(Cf, w=5):
    """Y1. Kapanisla dip/tepe: iki yaninda w bar, w bar sonra kesinlesir. Son kesin dip oncekinden yuksek VE kapanis son kesin tepeyi ilk kez asiyor."""
    n, k = Cf.shape; Y = np.zeros((n, k), bool)
    for j in range(k):
        x = Cf[:, j]; d1 = d2 = t1 = np.nan; asildi = True
        for i in range(2 * w, n):
            p = x[i - 2 * w:i + 1]
            if np.isnan(p).any():
                continue
            o = p[w]
            if o == p.min() and p.max() > o:
                d2, d1 = d1, o
            if o == p.max() and p.min() < o:
                t1, asildi = o, bool(x[i] > o)
            if not asildi and x[i] > t1:
                asildi = True
                Y[i, j] = d1 > d2   # nan ise False
    return Y


def _sepet_sim(P0, LK, SP, SIG, N, ters_vol, b0, b1, ofs):
    """Aylik (21 islem gunu) sepet. Cikis: temel sirasi < 0,6 / bilanco bozuk. Bos yer: evrendeki (AL ya da BEKLE TEKNIK, likit) en yuksek temel sira.
    Agirlik esit ya da 1 / 60 gunluk oynaklik. Karar kapanista, islem ertesi gun kapanista; komisyon + yarim spread her alim satimda."""
    idx, C, S, PC, VR, TK, xu, m3 = P0
    Cf = C.ffill().values; v = VR.values; sv = S.values.astype(str)   # islem durduran hisse son fiyatla degerlenir
    ev = ((sv == "AL cift tik") | (sv == "AL tek tik") | (sv == "BEKLE TEKNIK")) & LK
    g = np.where((idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)))[0]
    cash, ad, deg, isl, nk = 1.0, {}, [], 0, []
    hedef = None; elde = []
    for s_, i in enumerate(g):
        px = Cf[i]
        if hedef is not None:
            eq = cash + sum(a * px[j] for j, a in ad.items() if px[j] == px[j])
            yeni = {j: w * eq * 0.99 / px[j] for j, w in hedef.items() if px[j] == px[j] and px[j] > 0}
            for j in set(ad) | set(yeni):
                if px[j] != px[j]:
                    continue
                f = yeni.get(j, 0.0) - ad.get(j, 0.0); tut = abs(f) * px[j]
                if tut <= 0:
                    continue
                isl += (j not in ad) + (j not in yeni)
                cash -= f * px[j] + tut * (MAL + 0.5 * SP[i, j])
            ad = {**{j: a for j, a in ad.items() if px[j] != px[j]}, **yeni}
            hedef = None
        son = {j: a for j, a in ad.items()}
        eq = cash + sum(a * (px[j] if px[j] == px[j] else 0.0) for j, a in son.items())
        deg.append(eq); nk.append(cash / eq)
        if s_ % 21 == ofs or s_ == 0:
            elde = [j for j in ad if v[i, j] >= 0.6]
            if len(elde) < N:
                a_ = [j for j in np.where(ev[i])[0] if j not in elde]
                a_.sort(key=lambda j: (-v[i, j], j)); elde += a_[:N - len(elde)]
            w = {j: (1.0 / max(SIG[i, j], 0.005) if ters_vol and SIG[i, j] == SIG[i, j] else 1.0) for j in elde}
            if ters_vol and any(SIG[i, j] != SIG[i, j] for j in elde):
                w = {j: 1.0 for j in elde}
            tp = sum(w.values()); hedef = {j: x / tp * len(elde) / N for j, x in w.items()} if elde else {}
    d = np.array(deg)
    return float(d[-1] / d[0]), float((d / np.maximum.accumulate(d) - 1).min()), float(np.mean(nk)), isl / 2


def zamanlama_test(kosu=30):
    """23 Ara gece (Teoman: 'bizim sartlarin olmamasindan iyi olmasi iyi oldugu anlamina gelmiyor, daha iyisi olabilir; istedigin testi yap').
    VERIYE BAKMADAN sabit 7 varyant. Z grubu: faz motorunun YERINE baska giris; evren (iyi bilanco, likit, kacmamis, P < 80), cikislar ve 5 hisse ayni.
      Y1 price action: yukselen dip + son tepenin kirilmasi (kapanis, 5'er bar), 5 gun gecerli
      Z1 asiri satim: 20 gunluk BIST100'e gore getiri, kendi son 250 gununun ortalamasinin 1,5 standart sapma altinda (kisa vadeli geri donus)
      Z2 egim donusu: M3'e bolunmus log fiyatin 60 gunluk dogrusal egiminin t degeri eksiden artiya geciyor, 5 gun gecerli
      Z3 sakin hisse: evren icinde 60 gunluk oynakligi en dusuk ucte bir
    S grubu: teknik yok; ayda bir en yuksek temel sirali N hisse, sira < 0,6 olunca cikar (21 baslangic gunu, ortanca):
      S5 5 hisse 1/oynaklik | S10 10 hisse 1/oynaklik | S10E 10 hisse esit
    Kiyas (varyant degil): RASTGELE GIRIS = ayni evren, teknik sart yok.
    KABUL: GETIRI: 4 donemin her birinde >= taban VE toplamda >= %10 iyi; KORUMA: dusus <= 3/4, toplam >= %95, hicbir donem < %90.
    7 varyant oldugu icin kabul eden once 200 kosu + komsu ayar kontrolunden gecer; canli icin Teoman onayi."""
    import multiprocessing as mp, os
    P0, SP0, _ = _yt_panel()
    idx, C, S, PC, VR, TK, xu, m3 = P0
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0).values > 0
    Cf = C.ffill(limit=10).values; CF = pd.DataFrame(Cf, index=idx, columns=C.columns)
    sv = S.values.astype(str); al = (sv == "AL cift tik") | (sv == "AL tek tik")
    ev = (al | (sv == "BEKLE TEKNIK")) & LK
    lg = np.log(CF); xl = np.log(xu.reindex(idx).ffill())
    SIG = CF.pct_change(fill_method=None).rolling(60, min_periods=40).std().values
    r20 = (lg - lg.shift(20)).sub(xl - xl.shift(20), axis=0)
    z = ((r20 - r20.rolling(250, min_periods=120).mean()) / r20.rolling(250, min_periods=120).std()).values
    y = lg.sub(np.log(E.align_m3(idx, E.m3_effective(m3, E.DEFAULTS["m3_gecikme_gun"]))), axis=0)
    n60 = 60; tt = pd.Series(np.arange(len(idx), dtype=float), index=idx)
    # egim isareti = zamanla kovaryans isareti; t'nin isareti egimin isaretidir
    ty = y.mul(tt, axis=0).rolling(n60).mean() - y.rolling(n60).mean().mul(tt.rolling(n60).mean(), axis=0)
    ty = ty.values; don = np.zeros(ty.shape, bool); don[1:] = (ty[1:] > 0) & (ty[:-1] <= 0)
    vq = pd.DataFrame(np.where(ev, SIG, np.nan)).rank(axis=1, pct=True).values
    giris = {"Y1 price action": _gecerli(_yapi_kirilim(Cf)), "Z1 asiri satim": z <= -1.5, "Z2 egim donusu": _gecerli(don),
             "Z3 sakin hisse": vq <= 1 / 3, "RASTGELE GIRIS": np.ones(ev.shape, bool)}
    V = {"TABAN faz": (P0, SP0, {})}; sik = {"TABAN faz": (al & ev).sum(axis=1)}
    for ad, g in giris.items():
        Y = np.where(al | (sv == "BEKLE TEKNIK"), "BEKLE TEKNIK", sv).astype(object); Y[ev & g] = "AL tek tik"
        V[ad] = ((idx, C, pd.DataFrame(Y, index=idx, columns=C.columns), PC, VR, TK, xu, m3), SP0, {}); sik[ad] = (ev & g).sum(axis=1)
    _TS.clear(); _TS.update({"V": V, "Cf": Cf})
    res = {}
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9]))
    spv = np.nan_to_num(SP0.values.astype(float), nan=0.0)
    for ad, N, tv in (("S5 sepet 1/oynaklik", 5, True), ("S10 sepet 1/oynaklik", 10, True), ("S10E sepet esit", 10, False)):
        for dn, (_, b0, b1) in enumerate(_DONEMLER):
            res[(ad, dn)] = [_sepet_sim(P0, LK, spv, SIG, N, tv, b0, b1, o) + (np.nan, np.nan, np.nan) for o in range(21)]
    adlar = list(V) + ["S5 sepet 1/oynaklik", "S10 sepet 1/oynaklik", "S10E sepet esit"]
    with np.errstate(all="ignore"):
        import warnings; warnings.simplefilter("ignore")
        M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    L = ["ZAMANLAMA ALTERNATIFLERI (23 Ara 2026). faizsiz, spread dahil; Z/Y %d kosu, S 21 baslangic gunu ortancasi." % kosu,
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | kazanan | gunluk aday", ""]
    for dn, (dad, b0, b1) in enumerate(_DONEMLER):
        L.append(f"== {dad}"); m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
        for ad in adlar:
            q = M[(ad, dn)]
            L.append(f"  {ad:22s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f}"
                     + (f" | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f} | {sik[ad][m].mean():.1f}" if ad in sik else ""))
    L += ["", "KARARLAR (tabana gore):"]
    tb = [M[("TABAN faz", d)] for d in range(5)]
    for ad in adlar[1:]:
        x = [M[(ad, d)] for d in range(5)]
        g = all(x[d][0] >= tb[d][0] for d in range(4)) and x[4][0] >= 1.10 * tb[4][0]
        q = x[4][1] >= 0.75 * tb[4][1] and x[4][0] >= 0.95 * tb[4][0] and all(x[d][0] >= 0.90 * tb[d][0] for d in range(4))
        ger = [_DONEMLER[d][0] for d in range(4) if x[d][0] < tb[d][0]]
        L.append(f"  {ad:22s} {'KABUL' if g or q else 'RET'} (getiri {'gecti' if g else '-'}, koruma {'gecti' if q else '-'}) | toplam oran {x[4][0] / tb[4][0]:.2f} | geride: {', '.join(ger) or '-'}")
    txt = "\n".join(L)
    (R / "zamanlama_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def egim_test(kosu=40):
    """24 Ara. zamanlama_test sonrasi TAKIP: Z2 egim donusu tek basina RET, ama 2015-17 ve 2025-26'da iyiydi. SONUC GORULDUKTEN SONRA secildigi icin
    iyimser okunmali; bu yuzden komsu ayar sarti eklendi. Sabit tek fikir: iki sinyal BIRLIKTE (faz AL ya da egim donusu -> AL). 5 hisse, cikislar canli.
      B60: birlesik, 60 gun egim (asil varyant). Komsular: B40, B50, B70, B80. Bilgi: yalniz egim E40, E50, E70, E80.
    KABUL: B60 GETIRI ya da KORUMA sartini gecer VE 4 komsunun en az 3'u hem 2015-2026 toplaminda hem 2025-26'da tabandan kotu degil.
    Kabul edilirse 200 kosu, sonra kagit portfoyde izleme; canli icin Teoman onayi."""
    import multiprocessing as mp, os
    P0, SP0, _ = _yt_panel()
    idx, C, S, PC, VR, TK, xu, m3 = P0
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0).values > 0
    Cf = C.ffill(limit=10).values; CF = pd.DataFrame(Cf, index=idx, columns=C.columns)
    sv = S.values.astype(str); al = (sv == "AL cift tik") | (sv == "AL tek tik"); ev = (al | (sv == "BEKLE TEKNIK")) & LK
    y = np.log(CF).sub(np.log(E.align_m3(idx, E.m3_effective(m3, E.DEFAULTS["m3_gecikme_gun"]))), axis=0)
    tt = pd.Series(np.arange(len(idx), dtype=float), index=idx)
    V = {"TABAN faz": (P0, SP0, {})}; sig = {}
    for n in (60, 40, 50, 70, 80):
        ty = (y.mul(tt, axis=0).rolling(n).mean() - y.rolling(n).mean().mul(tt.rolling(n).mean(), axis=0)).values
        don = np.zeros(ty.shape, bool); don[1:] = (ty[1:] > 0) & (ty[:-1] <= 0)
        g = _gecerli(don) & ev; sig[n] = g
        for ad, M_ in ((f"B{n} faz + egim", g | al), (f"E{n} yalniz egim", g)):
            if ad.startswith("E60"):
                continue
            Y = np.where(al, "BEKLE TEKNIK", sv).astype(object); Y[M_] = "AL tek tik"
            V[ad] = ((idx, C, pd.DataFrame(Y, index=idx, columns=C.columns), PC, VR, TK, xu, m3), SP0, {})
    _TS.clear(); _TS.update({"V": V, "Cf": Cf}); res = {}
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9]))
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    ta = "TABAN faz"; tb = [M[(ta, d)] for d in range(5)]
    L = ["EGIM DONUSU + FAZ (24 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu,
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | kazanan", ""]
    for dn, (dad, *_x) in enumerate(_DONEMLER):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:18s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f}")
    x = [M[("B60 faz + egim", d)] for d in range(5)]
    g_ = all(x[d][0] >= tb[d][0] for d in range(4)) and x[4][0] >= 1.10 * tb[4][0]
    q_ = x[4][1] >= 0.75 * tb[4][1] and x[4][0] >= 0.95 * tb[4][0] and all(x[d][0] >= 0.90 * tb[d][0] for d in range(4))
    ko = [n for n in (40, 50, 70, 80) if M[(f"B{n} faz + egim", 4)][0] >= tb[4][0] and M[(f"B{n} faz + egim", 3)][0] >= tb[3][0]]
    ort = (sig[60] & al).sum() / max(1, sig[60].sum())
    L += ["", f"Egim sinyali gunlerinin %{100 * ort:.0f}'inde faz da AL.",
          f"B60: getiri {'gecti' if g_ else 'gecmedi'}, koruma {'gecti' if q_ else 'gecmedi'}, toplam oran {x[4][0] / tb[4][0]:.2f} | iyi komsu {ko} ({len(ko)}/4)",
          f"KARAR: {'KABUL (200 kosuya gecer)' if (g_ or q_) and len(ko) >= 3 else 'RET'}"]
    txt = "\n".join(L)
    (R / "egim_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def duzeltme_test(kosu=30):
    """24 Ara. Iki motor sorununun duzeltilmesi ve kabul edilmis kurallarin duzeltilmis motorla yeniden kontrolu. VERIYE BAKMADAN sabit.
    ESKI: bugune kadarki test motoru. Sikisma (Compression) 2024 oncesi sabit 5; c6 = M3 son 15 barda artti (fiilen takvim: ayin ~15 gunu acik).
    T1: sikisma butun yillarda son 200 bardan. OLCUM DUZELTMESI: canli bugun zaten boyle hesapliyor -> sonuc ne olursa olsun yeni test tabani.
    M0: T1 + makro etkisiz (hep acik, 7 puan). Takvim gurultusunu kaldirir. KABUL (gercek veriden once sikilastirildi): toplam >= T1'in %90'i
        VE en cok 2 donemde geride.
    M1: T1 + makro = M3 3 aylik yillik buyume > 12 aylik buyume. KABUL: 4 donemin her birinde >= T1 ve toplamda >= %10 iyi. M0 ve M1 ikisi de gecerse toplamda iyi olan.
    R35: T1 ama yukseliste c1 50 kurali yok (hep 35). Rejim kurali eski motorla kabul edilmisti. KALIR: T1 toplamda >= R35 ve 4 donemin en az 3'unde >= R35.
    Cikislar (T1 uzerinde): Kx kar al yok, IZ15 takip stop %15, SX zarar stopu yok. Canli cikis KALIR: varyant GETIRI sartini (her donem >= ve toplam >= %10) gecmezse."""
    import multiprocessing as mp, os
    YC = {"comp_from": "1990-01-01"}
    V, sk = {}, {}
    def ekle(ad, P_, SP, kw=None):
        V[ad] = (P_, SP, kw or {})
        s_ = P_[2].values.astype(str); sk[ad] = ((s_ == "AL cift tik") | (s_ == "AL tek tik")).sum(axis=1)
    P_, SP, _ = _yt_panel(comp_from="2024-01-01"); ekle("ESKI motor", P_, SP); print("panel eski", flush=True)
    P1, SP1, _ = _yt_panel(**YC); ekle("T1 sikisma duzeltildi", P1, SP1)
    s35, t35 = HAM35["P"]; ekle("R35 rejimsiz", (P1[0], P1[1], s35, P1[3], P1[4], t35, P1[6], P1[7]), SP1); print("panel T1", flush=True)
    for ad, mm in (("M0 makro etkisiz", "sabit"), ("M1 makro ivme", "ivme")):
        P_, SP, _ = _yt_panel(macro_mod=mm, **YC); ekle(ad, P_, SP); print("panel", ad, flush=True)
    ekle("KX kar al yok", P1, SP1, {"karal": 1000}); ekle("IZ15 takip stop %15", P1, SP1, {"iz": (0.20, 0.15)})
    ekle("SX zarar stopu yok", P1, SP1, {"ek_stop": None, "geri_gir": None, "slot_tut": False})
    idx, C = P1[0], P1[1]
    _TS.clear(); _TS.update({"V": V, "Cf": C.ffill(limit=10).values}); res = {}
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9]))
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    L = ["MOTOR DUZELTMESI (24 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu,
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | kazanan | gunluk AL", ""]
    for dn, (dad, b0, b1) in enumerate(_DONEMLER):
        L.append(f"== {dad}"); m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1))
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:22s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f} | {sk[ad][m].mean():.1f}")
    g = lambda ad: [M[(ad, d)][0] for d in range(5)]
    t = g("T1 sikisma duzeltildi"); std = lambda x: all(x[d] >= t[d] for d in range(4)) and x[4] >= 1.10 * t[4]
    m0, m1, r35 = g("M0 makro etkisiz"), g("M1 makro ivme"), g("R35 rejimsiz")
    L += ["", "KARARLAR:", f"  T1: yeni test tabani (olcum duzeltmesi). Eskiye oran {t[4] / g('ESKI motor')[4]:.2f}",
          f"  M0: {'RET' if sum(m0[d] < t[d] for d in range(4)) >= 3 or m0[4] < 0.90 * t[4] else 'KABUL'} (oran {m0[4] / t[4]:.2f}, geride {sum(m0[d] < t[d] for d in range(4))}/4)",
          f"  M1: {'KABUL' if std(m1) else 'RET'} (oran {m1[4] / t[4]:.2f}, geride {sum(m1[d] < t[d] for d in range(4))}/4)",
          f"  Rejim kurali: {'KALIR' if t[4] >= r35[4] and sum(t[d] >= r35[d] for d in range(4)) >= 3 else 'DAYANAGI KALMADI'} (T1/R35 {t[4] / r35[4]:.2f}, onde {sum(t[d] >= r35[d] for d in range(4))}/4)"]
    for ad in ("KX kar al yok", "IZ15 takip stop %15", "SX zarar stopu yok"):
        L.append(f"  Canli cikis vs {ad}: {'DEGISMELI' if std(g(ad)) else 'KALIR'} (varyant orani {g(ad)[4] / t[4]:.2f})")
    # takvim etkisi: yeni M3 degerinden bu yana gecen islem gunune gore gunluk AL
    mm = E.align_m3(idx, E.m3_effective(P1[7], E.DEFAULTS["m3_gecikme_gun"])); yas = np.zeros(len(idx), int)
    for i in range(1, len(idx)):
        yas[i] = 0 if mm[i] != mm[i - 1] else yas[i - 1] + 1
    m = idx >= pd.Timestamp("2015-01-01"); L += ["", "TAKVIM ETKISI: yeni M3 verisinden sonraki islem gununde ortalama gunluk AL sayisi (2015-2026):"]
    for ad in ("ESKI motor", "T1 sikisma duzeltildi", "M0 makro etkisiz"):
        L.append(f"  {ad:22s} " + " | ".join(f"{a}-{b}. gun {sk[ad][m & (yas >= a) & (yas <= b)].mean():.1f}" for a, b in ((0, 4), (5, 9), (10, 14), (15, 19), (20, 30))))
    txt = "\n".join(L)
    (R / "duzeltme_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def sizinti_test(kosu=30):
    """24 Ara (dis gorus 1). Gelecegi gorme hatalarinin duzeltilmesi. VERIYE BAKMADAN sabit; ikisi de OLCUM DUZELTMESI -> sonuc ne olursa olsun HY yeni taban.
      T1: bugunku taban.
      H : piyasa degeri temettu dusulmemis fiyatla (T1'de gelecekteki temettuler gecmis fiyattan dusuluyor -> temettu verecek sirket ucuz gorunuyor).
      Y : TMS 29 gecisi: SPK karari 28.12.2023 (yillik +10 hafta, ilk iki ara donem +6 hafta) -> son tarih + ~10 gun pay:
          2023/12 150 gun, 2024/03 95, 2024/06 105 (normal 100 / 75).
      HY: ikisi birden.   HY-FAZSIZ: HY'de teknik sart yok (kiyas: teknik giris hala katki yapiyor mu).
    Ayrica iyi / zayif bilanco sepetleri (21 gunde bir, esit agirlik, maliyetsiz) T1 ve HY icin."""
    import multiprocessing as mp, os
    from . import firsat_bt as _FB
    global MOTOR_ONBELLEK, SIZINTISIZ, GERCEK_PAY
    GERCEK_PAY = False   # bu test duzeltmeyi kendisi acip kapatir
    SIZINTISIZ = False   # bu test duzeltmeleri kendisi acip kapatir
    V, PN, blg = {}, {}, []
    MOTOR_ONBELLEK = {}
    try:
        px_t = None
        for ad, h, y in (("T1", 0, 0), ("H ham fiyat", 1, 0), ("Y gec bilanco", 0, 1), ("HY ikisi", 1, 1)):
            if h and px_t is None:
                px_t = D.ham_kapanis(sorted(V["T1"][0][1].columns), start="2013-01-01")
                blg.append(f"Temettu dusulmemis fiyat bulunan hisse: {len(px_t)} / {V['T1'][0][1].shape[1]}")
            _FB.HAM_FIYAT = px_t if h else None
            _FB.HAM_BILGI.update({"var": 0, "yok": 0, "oran": []})
            B.EK_GECIKME = {(2023, 12): 150, (2024, 3): 95, (2024, 6): 105} if y else {}
            P_, SP, _ = _yt_panel()
            V[ad] = (P_, SP, {})
            PN[ad] = pd.DataFrame(EKSTRA["LK"]).reindex(index=P_[0], columns=P_[1].columns).fillna(0).values > 0
            if h and not y:
                o = pd.DataFrame(_FB.HAM_BILGI["oran"], columns=["yil", "o"]).groupby("yil").o
                blg.append(f"Olay: ham fiyatli {_FB.HAM_BILGI['var']}, bulunamayan {_FB.HAM_BILGI['yok']}")
                blg.append("Eski piyasa degeri / dogrusu, yila gore ortanca (en dusuk %10): " + ", ".join(f"{k} {a:.2f} ({b:.2f})" for k, a, b in zip(o.median().index, o.median(), o.quantile(0.1))))
            print("panel", ad, flush=True)
    finally:
        MOTOR_ONBELLEK = None; _FB.HAM_FIYAT = None; B.EK_GECIKME = {}
    (idx, C, S, PC, VR, TK, xu, m3), SP, _k = V["HY ikisi"]
    Y = S.values.astype(object).copy(); Y[(Y.astype(str) == "BEKLE TEKNIK") & PN["HY ikisi"]] = "AL tek tik"
    V["HY-FAZSIZ"] = ((idx, C, pd.DataFrame(Y, index=S.index, columns=S.columns), PC, VR, TK, xu, m3), SP, {})
    _TS.clear(); _TS.update({"V": V, "Cf": V["T1"][0][1].ffill(limit=10).values}); res = {}
    assert all((V[a][0][1].columns == V["T1"][0][1].columns).all() for a in V)
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9]))
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    L = ["GELECEGI GORME DUZELTMESI (24 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu] + blg + [
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | kazanan", ""]
    sep = {}
    for ad in ("T1", "HY ikisi"):
        v3 = V[ad][0][4].values; Cf = C.ffill(limit=10).values; n = len(idx); LK = PN[ad]
        for nm, m_ in (("iyi", (v3 >= 0.8) & LK), ("zayif", (v3 < 0.6) & LK)):
            sr = {}
            for a in range(0, n - 1, 21):
                b = min(a + 22, n - 1)
                if b > a + 1:
                    g = Cf[b] / Cf[a + 1]; z = m_[a] & np.isfinite(g); sr[idx[a + 1]] = float(g[z].mean()) if z.sum() >= 5 else 1.0
            sep[(ad, nm)] = pd.Series(sr)
    for dn, (dad, b0, b1) in enumerate(_DONEMLER):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:16s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f}")
        L.append("  sepet: " + " | ".join(f"{a} {k} x{z[(z.index >= pd.Timestamp(b0)) & (z.index <= pd.Timestamp(b1))].prod():.2f}" for (a, k), z in sep.items()))
    t = [M[("T1", d)][0] for d in range(5)]
    L += ["", "T1'e oran: " + ", ".join(f"{ad} {M[(ad, 4)][0] / t[4]:.2f}" for ad in list(V)[1:])]
    txt = "\n".join(L)
    (R / "sizinti_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def gorus1_test(kosu=30):
    """24 Ara (dis gorus 1). Uc fikir + makro etkisiz, DUZELTILMIS TABANDA (eski testler hatali veriden; Teoman: gecersiz say). VERIYE BAKMADAN sabit.
      M0   : makro sarti etkisiz (hep acik, 7 puan). KABUL: toplam >= tabanin %90'i ve en cok 2 donemde geride (duzeltme_test olcutu).
      F1a  : teknik AL, P < 80, 20 gun +10 / 5 gun +15 sinirlari YOK. Giris: v3 >= 0,8, kotu surpriz yok, bilanco guncel, likit; 6-1 ay BIST100'e gore
             momentum M > 0 (126 gunden 21 gun oncesine) ve son 21 gun getirisi <= +%15. Rastgele secim, canli cikislar.
      F1b  : F1a ama kar al (P >= 90) yok; yoksa guclu hisse alinir alinmaz satilabilir.
      F1c  : F1b, rastgele yerine en yuksek M once.
      F2   : tahakkuk kapisi: (faaliyet nakdi - net kar) / varlik donemin en kotu %20'sinde YA DA faaliyet nakdi < 0 iken net kar > 0 ise yeni giris yok. Banka haric.
      F3   : zarar stopu nominal -%20 yerine BIST100'e gore -%20 (120 gun bekleme ve +%10 geri alis ayni).
    F1-F3 KABUL: GETIRI (4 donemin her birinde >= taban ve toplam >= %10 iyi) ya da KORUMA (dusus <= 3/4, toplam >= %95, hicbir donem < %90)."""
    import multiprocessing as mp, os
    from . import firsat_bt as _FB
    P0, SP0, _ = _yt_panel()
    idx, C, S, PC, VR, TK, xu, m3 = P0
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0).values > 0
    A = _FB.TAHAKKUK["A"].copy()
    veto = np.zeros(C.shape, bool); gi = idx.values.astype("datetime64[ns]")
    for j, t in enumerate(C.columns):
        e = A[A["t"] == t].sort_values("giris")
        if len(e):
            k = np.searchsorted(e["giris"].values.astype("datetime64[ns]"), gi, side="right") - 1
            veto[:, j] = np.where(k >= 0, e["veto"].values.astype(bool)[np.clip(k, 0, None)], False)
    PM, SPM, _ = _yt_panel(macro_mod="sabit")
    CF = C.ffill(limit=10); x = xu.reindex(idx).ffill()
    Mo = (CF.shift(21) / CF.shift(126)).div(x.shift(21) / x.shift(126), axis=0) - 1
    r21 = CF / CF.shift(21) - 1
    sv = S.values.astype(str); al = (sv == "AL cift tik") | (sv == "AL tek tik")
    mom = (VR.values >= 0.8) & LK & (Mo.values > 0) & (r21.values <= 0.15)
    def yap(g):
        Y = np.where(al, "BEKLE", sv).astype(object); Y[g] = "AL tek tik"
        return (idx, C, pd.DataFrame(Y, index=idx, columns=C.columns), PC, VR, TK, xu, m3)
    X = x.to_dict()
    gor = lambda i, j, p, gf, gt, gun: "STOP endekse gore 20" if (p / gf) / (X[gun] / X[gt]) - 1 <= -0.20 else None
    PF = yap(mom)
    V = {"TABAN": (P0, SP0, {}), "M0 makro etkisiz": (PM, SPM, {}), "F1a momentum": (PF, SP0, {}),
         "F1b momentum, kar al yok": (PF, SP0, {"karal": 1000}), "F1c en yuksek momentum": (PF, SP0, {"karal": 1000}),
         "F2 tahakkuk kapisi": (yap(al & ~veto), SP0, {}), "F3 endekse gore stop": (P0, SP0, {"ek_stop": gor})}
    _TS.clear(); _TS.update({"V": V, "Cf": CF.values, "SIRA": {"F1c en yuksek momentum": Mo.values}}); res = {}
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(1 if ad.startswith("F1c") else kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9], r[8]))
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    L = ["DIS GORUS 1: UC FIKIR + MAKRO, DUZELTILMIS TABAN (24 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi (F1c tek kosu)." % kosu,
         f"Tahakkuk kapisi AL gunlerinin %{100 * (al & veto).sum() / max(1, al.sum()):.0f}'ini eliyor. Gunluk aday: faz {al.sum(axis=1).mean():.1f}, momentum {mom.sum(axis=1).mean():.1f}",
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | kazanan | 20 gun sonra zararda", ""]
    for dn, (dad, *_x) in enumerate(_DONEMLER):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:26s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f} | %{100 * q[7]:.0f}")
    t = [M[("TABAN", d)] for d in range(5)]; L += ["", "KARARLAR:"]
    for ad in list(V)[1:]:
        z = [M[(ad, d)] for d in range(5)]; ger = [_DONEMLER[d][0] for d in range(4) if z[d][0] < t[d][0]]
        if ad.startswith("M0"):
            ok = len(ger) <= 2 and z[4][0] >= 0.90 * t[4][0]
        else:
            ok = (not ger and z[4][0] >= 1.10 * t[4][0]) or (z[4][1] >= 0.75 * t[4][1] and z[4][0] >= 0.95 * t[4][0] and all(z[d][0] >= 0.90 * t[d][0] for d in range(4)))
        L.append(f"  {ad:26s} {'KABUL' if ok else 'RET'} | toplam oran {z[4][0] / t[4][0]:.2f} | geride: {', '.join(ger) or '-'}")
    txt = "\n".join(L)
    (R / "gorus1_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def sizinti2_test(kosu=30):
    """24 Ara (dis gorus 1, ikinci cevap). VERIYE BAKMADAN sabit. Taban T = _yt_panel (sikisma + temettu + gec bilanco duzeltilmis).
      Z : TMS 29 uygulamayan 26 doviz sirketi TUFE'ye bolunmez.   B : o gunku gercek pay sayisiyla piyasa degeri (bedelli dahil).
      ZB: ikisi; OLCUM DUZELTMESI -> sonuc ne olursa olsun yeni taban (B ancak son piyasa degeri TradingView ile ortanca %5 icinde tutarsa).
      D : ZB'de 2022/12, 2023/03, 06, 09 bilancolari hic kullanilmaz, 2022/09 siralamasi tasinir (yeniden duzenlenmis rakam sizintisi yok).
      K : kontrol; 2021/12 ... 2022/09 yerine 2021/09 siralamasi (yalniz eskimenin bedeli).
      Okuma: D/ZB (Nis 2023 - May 2024) ile K/ZB (Nis 2022 - Nis 2023) kiyaslanir. D orani K oranindan 0,15'ten fazla dusukse sizinti suphesi GUCLU.
      ZB-FAZSIZ kiyas. Ayrica AL ile BEKLE TEKNIK'in ayni gun kiyasi 63 / 126 / 252 gunde (dis gorusun ufuk uyumsuzlugu aciklamasi)."""
    import multiprocessing as mp, os
    from . import firsat_bt as _FB, temel as _T
    global MOTOR_ONBELLEK, GERCEK_PAY
    GERCEK_PAY = False   # bu test duzeltmeyi kendisi acip kapatir
    V, LKs, blg = {}, {}, []; MOTOR_ONBELLEK = {}
    hb = D.ham_bolunme(sorted(_T.gecmis_birlesik()), start="2012-12-01")
    if len(hb) < 0.8 * 600 and kosu >= 10:
        raise RuntimeError(f"bolunme verisi eksik {len(hb)}")
    sz = {"2022/12", "2023/03", "2023/06", "2023/09"}; kt = {"2021/12", "2022/03", "2022/06", "2022/09"}
    try:
        for ad, z, b, dn_ in (("T bugunku taban", 0, 0, None), ("Z doviz sirketleri", 1, 0, None), ("B bedelli", 0, 1, None), ("ZB ikisi", 1, 1, None),
                              ("D 2023 sizintisiz", 1, 1, (sz, "2022/09")), ("K kontrol", 1, 1, (kt, "2021/09"))):
            _T.MUAF_KULLAN = bool(z); _FB.HAM_BOL = hb if b else None; _FB.DONUK = dn_
            _FB.BOL_BILGI.update({"var": 0, "yok": 0, "elle": 0, "oran": [], "son": {}})
            P_, SP, _ = _yt_panel(); V[ad] = (P_, SP, {})
            LKs[ad] = pd.DataFrame(EKSTRA["LK"]).reindex(index=P_[0], columns=P_[1].columns).fillna(0).values > 0
            if ad.startswith("B "):
                o = pd.DataFrame(_FB.BOL_BILGI["oran"], columns=["yil", "o"]).groupby("yil").o
                blg.append(f"Gercek pay sayisiyla {_FB.BOL_BILGI['var']} olay, yapilamayan {_FB.BOL_BILGI['yok']}, elle bulunan bolunme {_FB.BOL_BILGI['elle']}")
                blg.append("Onceki PD / dogrusu, ortanca [%10 - %90]: " + ", ".join(f"{y} {a:.2f} [{c_:.2f}-{d_:.2f}]" for y, a, c_, d_ in zip(o.median().index, o.median(), o.quantile(.1), o.quantile(.9))))
                bl = D.bist_list().set_index("ticker"); rr = []
                for t, (g_, pd_) in _FB.BOL_BILGI["son"].items():
                    if t in bl.index and bl.at[t, "mcap"] == bl.at[t, "mcap"]:
                        c_ = hb[t][0]; rr.append(pd_ * float(c_.iloc[-1]) / float(c_.asof(g_)) / float(bl.at[t, "mcap"]))
                rr = np.array(rr); blg.append(f"Saglama (son PD / TradingView): n {len(rr)}, ortanca {np.median(rr):.3f}, %90-110 arasinda olan %{100 * ((rr > .9) & (rr < 1.1)).mean():.0f}" if len(rr) else "Saglama yapilamadi")
            print("panel", ad, flush=True)
    finally:
        MOTOR_ONBELLEK = None; _T.MUAF_KULLAN = True; _FB.HAM_BOL = None; _FB.DONUK = None
    (idx, C, S, PC, VR, TK, xu, m3), SP, _k = V["ZB ikisi"]; LK = LKs["ZB ikisi"]
    sv = S.values.astype(str); al = ((sv == "AL cift tik") | (sv == "AL tek tik")); bk = (sv == "BEKLE TEKNIK") & LK
    Y = S.values.astype(object).copy(); Y[bk] = "AL tek tik"
    V["ZB-FAZSIZ"] = ((idx, C, pd.DataFrame(Y, index=idx, columns=C.columns), PC, VR, TK, xu, m3), SP, {})
    Cf = C.ffill(limit=10).values
    assert all(list(V[a][0][1].columns) == list(C.columns) for a in V)
    _TS.clear(); _TS.update({"V": V, "Cf": Cf}); res = {}
    n0 = len(_DONEMLER); _DONEMLER.extend([("Nis 2023 - May 2024 (sizinti penceresi)", "2023-04-10", "2024-05-29"), ("Nis 2022 - Nis 2023 (kontrol penceresi)", "2022-04-10", "2023-04-09")])
    try:
        isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
        with mp.get_context("fork").Pool(os.cpu_count()) as pool:
            for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
                res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9]))
        donem = list(_DONEMLER)
    finally:
        del _DONEMLER[n0:]
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    L = ["SIZINTI 2: DOVIZ SIRKETLERI, BEDELLI, 2023 BILANCOLARI (24 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu] + blg + [
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | kazanan", ""]
    xv = xu.values.astype(float)
    for dn, (dad, b0, b1) in enumerate(donem):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:20s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f}")
        m = np.where((idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)))[0]; L.append(f"  BIST100 x{xv[m[-1]] / xv[m[0]]:.2f}")
    d_, k_ = M[("D 2023 sizintisiz", 5)][0] / M[("ZB ikisi", 5)][0], M[("K kontrol", 6)][0] / M[("ZB ikisi", 6)][0]
    L += ["", f"T'ye oran: " + ", ".join(f"{a} {M[(a, 4)][0] / M[('T bugunku taban', 4)][0]:.2f}" for a in list(V)[1:]),
          f"SIZINTI OKUMASI: D/ZB {d_:.2f}, K/ZB {k_:.2f} -> {'SUPHE GUCLU' if d_ < k_ - 0.15 else 'guclu isaret yok'}", "",
          "UFUK: ayni gun AL eksi BEKLE TEKNIK, ortalama fark (puan) ve Newey-West t; 21 gunde bir gozlem:"]
    n = len(idx)
    for h in (63, 126, 252):
        fr = []
        for i in range(int(idx.searchsorted(pd.Timestamp("2015-01-01"))), n - 1 - h, 21):
            g = 100 * (Cf[i + 1 + h] / Cf[i + 1] - 1); a, b = al[i] & np.isfinite(g), bk[i] & np.isfinite(g)
            if a.sum() and b.sum() >= 3:
                fr.append(g[a].mean() - g[b].mean())
        L.append(f"  {h:3d} gun: {np.mean(fr) if fr else np.nan:+.1f}, ortanca {np.median(fr) if fr else np.nan:+.1f} (t {_nw_t(fr, lag=max(3, h // 21)):+.1f}, n {len(fr)})")
    txt = "\n".join(L)
    (R / "sizinti2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def ilk_rakam_test(kosu=30):
    """24 Ara. 2022/12 - 2023/09 bilancolari KAP'ta ilk aciklanan rakamlarla. OLCUM DUZELTMESI: sonuc ne olursa olsun O yeni taban
    (sart: kap_ilk_saglama'da bilanco ve gelir kalemlerinin cogu Is Yatirim'in bozulmamis donemleriyle tutmali).
      T : onceki taban (rakamlar TUFE'ye bolunmus).  O : ilk aciklanan rakamlar.  O-FAZSIZ: teknik sart yok.
      D : O'da bu dort donem hic kullanilmaz, 2022/09 siralamasi tasinir (sizinti2'deki alt sinir).  OM: O + makro etkisiz (M0; olcut ayni)."""
    import multiprocessing as mp, os
    from . import firsat_bt as _FB
    V, LKs, blg, sep = {}, {}, [], {}
    try:
        for ad, o, dn_, ay in (("T onceki taban", False, None, {}), ("O ilk aciklanan", True, None, {}),
                               ("D donemler kapali", True, ({"2022/12", "2023/03", "2023/06", "2023/09"}, "2022/09"), {}), ("OM makro etkisiz", True, None, {"macro_mod": "sabit"})):
            B.KAP_ILK = o; _FB.DONUK = dn_
            P_, SP, _ = _yt_panel(**ay); V[ad] = (P_, SP, {})
            LKs[ad] = pd.DataFrame(EKSTRA["LK"]).reindex(index=P_[0], columns=P_[1].columns).fillna(0).values > 0
            if ad.startswith("O "):
                blg.append(f"KAP'tan ilk rakami olan sirket-donem {B.KAP_BILGI.get('var')}, bulunamayan (bos birakilan) {B.KAP_BILGI.get('yok')}")
            print("panel", ad, flush=True)
    finally:
        B.KAP_ILK = True; _FB.DONUK = None
    (idx, C, S, PC, VR, TK, xu, m3), SP, _k = V["O ilk aciklanan"]; LK = LKs["O ilk aciklanan"]
    Y = S.values.astype(object).copy(); Y[(Y.astype(str) == "BEKLE TEKNIK") & LK] = "AL tek tik"
    V["O-FAZSIZ"] = ((idx, C, pd.DataFrame(Y, index=idx, columns=C.columns), PC, VR, TK, xu, m3), SP, {})
    Cf = C.ffill(limit=10).values; n = len(idx)
    assert all(list(V[a][0][1].columns) == list(C.columns) for a in V)
    for ad in ("T onceki taban", "O ilk aciklanan"):
        v3 = V[ad][0][4].values
        for nm, m_ in (("iyi", (v3 >= 0.8) & LKs[ad]), ("zayif", (v3 < 0.6) & LKs[ad])):
            sr = {}
            for a in range(0, n - 1, 21):
                b = min(a + 22, n - 1)
                if b > a + 1:
                    g = Cf[b] / Cf[a + 1]; z = m_[a] & np.isfinite(g); sr[idx[a + 1]] = float(g[z].mean()) if z.sum() >= 5 else 1.0
            sep[(ad[:1], nm)] = pd.Series(sr)
    m = (idx >= pd.Timestamp("2023-04-10")) & (idx <= pd.Timestamp("2024-05-29"))
    a_, b_ = V["T onceki taban"][0][4].values[m] >= 0.8, V["O ilk aciklanan"][0][4].values[m] >= 0.8
    blg.append(f"Sizinti penceresinde ust %20 gunlerinin ortusmesi: T'nin %{100 * (a_ & b_).sum() / max(1, a_.sum()):.0f}'i O'da da var; T {a_.sum(axis=1).mean():.0f}, O {b_.sum(axis=1).mean():.0f} hisse/gun")
    _TS.clear(); _TS.update({"V": V, "Cf": Cf}); res = {}; n0 = len(_DONEMLER)
    _DONEMLER.append(("Nis 2023 - May 2024", "2023-04-10", "2024-05-29"))
    try:
        isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
        with mp.get_context("fork").Pool(os.cpu_count()) as pool:
            for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
                res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9]))
        donem = list(_DONEMLER)
    finally:
        del _DONEMLER[n0:]
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}; xv = xu.values.astype(float)
    L = ["ILK ACIKLANAN RAKAMLARLA (24 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu] + blg + [
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | kazanan", ""]
    for dn, (dad, b0, b1) in enumerate(donem):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:18s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[6]:.0f}")
        mm = np.where((idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)))[0]
        L.append(f"  BIST100 x{xv[mm[-1]] / xv[mm[0]]:.2f} | sepet: " + " | ".join(f"{a} {k} x{z[(z.index >= pd.Timestamp(b0)) & (z.index <= pd.Timestamp(b1))].prod():.2f}" for (a, k), z in sep.items()))
    t = [M[("O ilk aciklanan", d)][0] for d in range(5)]; z = [M[("OM makro etkisiz", d)][0] for d in range(5)]; ger = sum(z[d] < t[d] for d in range(4))
    L += ["", f"O / T {t[4] / M[('T onceki taban', 4)][0]:.2f}", f"M0 makro etkisiz (O tabaninda): {'KABUL' if z[4] >= 0.9 * t[4] and ger <= 2 else 'RET'} | oran {z[4] / t[4]:.2f}, geride {ger}/4"]
    txt = "\n".join(L)
    (R / "ilk_rakam_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def _sharpe(d):
    r = d.pct_change().dropna().values
    return r.mean() / r.std(), r


def _gd_is(a):
    """Sharpe isleri: ('sis', k) sistemin k. kosusu; ('pla', p) sinyal takvimi hisse hisse 60-600 gun kaydirilmis plasebo."""
    tur, k = a
    (idx, C, S, PC, VR, TK, xu, m3), SP, _kw = _TS["V"]["T taban"]
    m = idx >= pd.Timestamp("2015-01-01"); S2, T2 = S, TK
    if tur == "pla":
        rng = np.random.default_rng(42 + k); a_, b_ = S.values.copy(), TK.values.copy()
        for j in range(a_.shape[1]):
            q = int(rng.integers(60, 600)); a_[:, j] = np.roll(a_[:, j], q); b_[:, j] = np.roll(b_[:, j], q)
        S2, T2 = pd.DataFrame(a_, index=idx, columns=S.columns), pd.DataFrame(b_, index=idx, columns=S.columns)
    e, T, _ = sim(idx[m], C[m], S2[m], PC[m], VR[m], T2[m], N=5, sira=np.random.default_rng(700 + k).random(C[m].shape), spread=SP[m], **_CANLI2)
    return tur, k, e["deger"], T


def dis_gorus2_test(kosu=30):
    """24 Ara aksam. Ikinci dis gorusun elestirileri. Taban = ilk_rakam (x57,7). Hepsi SONUCA BAKMADAN sabit; esik taramasi yok.
    OLCUM (kural degisikligi degil, sonucu ne kadar sisirdigimizi olcer):
      L5 / L15 / L25 : likidite esigi bugunku 5 / 15 / 25 mn TL'nin YALNIZ TUFE ile geriye cekilmis hali (piyasa hacmi orani yerine).
      NT  : temettulerden %15 stopaj dusulur.  TS : temettu hic yok (BIST100 fiyat endeksiyle ayni zemin).
      B1 / B2 : elde tutulan hisse yilda %1 / %2 olasilikla bir gunde -%80 (batan sirketler). 2000-2015'te her sebeple ayrilan 112 sirket ~ yilda %2.
      R35 : c1 hep 35 (getiri testiyle eklenen 50 kaldirilir).
      KK  : kotumser birlesim = L5 + NT + B1. Yeni 'alt sinir' olarak yazilir.
      N1  : her gun gercek AL sayisi kadar hisse, uygun ve likit (AL ya da BEKLE TEKNIK) hisselerden rastgele. N2: ayni, yalniz c1'i tutanlardan (P <= 35/50).
            Okuma: N1 >= 0,8 x T ise katki 'hangi gun alindiginda'; N1 dusuk, N2 >= 0,8 x T ise katki ucuzluk sartinda; ikisi de dusukse diger sartlarda.
    KURAL ADAYI (tek): G borc kapisi: banka disi, FAVOK TTM <= 0 ya da net borc / FAVOK > 3 ise yeni alim yok; satis kurali degismez.
      KABUL: getiri (4 donemin her birinde >= taban ve toplam >= x1,10) ya da koruma (dusus <= 3/4, toplam >= %95, hicbir donem < %90)."""
    import multiprocessing as mp, os
    from scipy.stats import norm, skew, kurtosis
    from . import banka_zaman as BZ, temel as _T
    P0, SP, _ = _yt_panel(); (idx, C, S, PC, VR, TK, xu, m3) = P0
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0).values > 0
    VOL = pd.DataFrame(EKSTRA["VOL"]).reindex(index=idx, columns=C.columns)
    s35, t35 = HAM35["P"]; print("panel", flush=True)
    Sv = S.values.astype(str); TKv = TK.values; blg = []
    # --- TUFE'ye gore sabit reel esik
    tf = BZ.tufe_uzun(blg)
    if tf.index[0] > pd.Timestamp("2014-06-01"):
        raise RuntimeError(f"TUFE serisi {tf.index[0]} ile basliyor")
    tg = tf.reindex(tf.index.union(idx)).ffill().reindex(idx).values; tg = tg / tg[-1]
    ham_al = np.where(Sv == "AL likit degil", np.where(TKv >= 2, "AL cift tik", "AL tek tik"), Sv)
    al0 = np.isin(ham_al, ["AL cift tik", "AL tek tik"])
    def likit(mn):
        ok = VOL.values > mn * 1e6 * tg[:, None]
        return pd.DataFrame(np.where(al0 & ~ok, "AL likit degil", ham_al).astype(object), index=idx, columns=C.columns)
    # --- temettu
    ham = D.ham_kapanis(list(C.columns), start="2013-01-01")
    if len(ham) < 0.8 * C.shape[1]:
        raise RuntimeError(f"ham fiyat eksik {len(ham)}")
    H = pd.DataFrame(ham).reindex(index=idx, columns=C.columns)
    ra = C.ffill().pct_change(fill_method=None); rh = H.ffill().pct_change(fill_method=None)
    tem = (ra - rh).where(lambda x: (x > 0.002) & (x < 0.25), 0.0).fillna(0.0)
    def temettu(k):
        return C * ((1 + ra.fillna(0) - k * tem) / (1 + ra.fillna(0))).cumprod()
    C_nt, C_ts = temettu(0.15), temettu(1.0)
    blg.append(f"Temettu: gun-hisse {int((tem > 0).values.sum())}, likit hisselerde yillik ortalama verim %{100 * 252 * tem.values[LK].mean():.1f}")
    # --- borc kapisi: o gun bilinen son bilanco
    G_ = _T.gecmis_birlesik(); eski_g = B.EK_GECIKME; B.EK_GECIKME = TMS29_GEC
    try:
        O = B.olaylar(G_, D.m3())
    finally:
        B.EK_GECIKME = eski_g
    O = O[O.tip == "sanayi"].copy()
    nb, fv = pd.to_numeric(O.netborc, errors="coerce"), pd.to_numeric(O.favok_ttm, errors="coerce")
    O["ka"] = np.where(fv.isna() | nb.isna(), 0.0, ((fv <= 0) | (nb > 3 * fv)).astype(float))
    KA = pd.DataFrame(0.0, index=idx, columns=C.columns)
    for t, g in O.groupby("t"):
        if t in KA.columns:
            z = pd.Series(g.ka.values, index=pd.DatetimeIndex(g.yayin)).sort_index(); z = z[~z.index.duplicated(keep="last")]
            KA[t] = z.reindex(z.index.union(idx)).ffill().reindex(idx).fillna(0).values
    ka = KA.values > 0; al = np.isin(Sv, ["AL cift tik", "AL tek tik"])
    S_g = pd.DataFrame(np.where(al & ka, "BEKLE borclu", Sv).astype(object), index=idx, columns=C.columns)
    blg.append(f"Borc kapisi: AL gunlerinin %{100 * (al & ka).sum() / max(1, al.sum()):.0f}'i elenir")
    def p(**d_):
        z = dict(zip(("idx", "C", "S", "PC", "VR", "TK", "xu", "m3"), P0)); z.update(d_); return tuple(z.values())
    L5 = likit(5)
    V = {"T taban": (P0, SP, {}), "L5 reel 5 mn": (p(S=L5), SP, {}), "L15 reel 15 mn": (p(S=likit(15)), SP, {}), "L25 reel 25 mn": (p(S=likit(25)), SP, {}),
         "NT net temettu": (p(C=C_nt), SP, {}), "TS temettusuz": (p(C=C_ts), SP, {}),
         "B1 batma %1 -80": (P0, SP, {"batma": (0.01, 0.80)}), "B2 batma %2 -80": (P0, SP, {"batma": (0.02, 0.80)}),
         "R35 rejimsiz": (p(S=s35, TK=t35), SP, {}), "KK kotumser": (p(S=L5, C=C_nt), SP, {"batma": (0.01, 0.80)}),
         "N1 rastgele uygun": (P0, SP, {}), "N2 rastgele ucuz": (P0, SP, {}), "G borc kapisi": (p(S=S_g), SP, {})}
    uygun = (al | (Sv == "BEKLE TEKNIK")) & LK
    x_ = xu.reindex(idx).ffill(); yuk = (x_ > x_.rolling(200).mean()).shift(1).fillna(False).values
    ucuz = uygun & (PC.values <= np.where(yuk, 50, 35)[:, None]); say = al.sum(axis=1)
    _TS.clear(); _TS.update({"V": V, "Cf": C.ffill(limit=10).values, "NAL": {"N1 rastgele uygun": (uygun, say), "N2 rastgele ucuz": (ucuz, say)}})
    blg.append(f"Gunluk AL {say.mean():.1f}; uygun havuz {uygun.sum(axis=1).mean():.1f}, ucuz havuz {ucuz.sum(axis=1).mean():.1f} hisse")
    res = {}; sis, pla, TT = [], [], []
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    npl = 40 if kosu > 1 else 3
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, isler, chunksize=4):
            res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9]))
        for tur, k, d, T in pool.imap_unordered(_gd_is, [("sis", k) for k in range(max(2, kosu // 3))] + [("pla", k) for k in range(npl)]):
            if tur == "sis": sis.append(d); TT.append((d, T))
            else: pla.append(_sharpe(d)[0])
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}; xv = xu.values.astype(float)
    L = ["IKINCI DIS GORUS OLCUMLERI (24 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu] + blg + [
         "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | kazanan", ""]
    for dn, (dad, b0, b1) in enumerate(_DONEMLER):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:18s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | %{100 * q[6]:.0f}")
        mm = np.where((idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)))[0]; L.append(f"  BIST100 (temettusuz) x{xv[mm[-1]] / xv[mm[0]]:.2f}")
    # kapasite: alim gununde hissenin 20 gun ort. islemi (bugunku TL) ve pozisyonun payi
    kay = []
    for d, T in TT:
        i_ = idx.searchsorted(pd.DatetimeIndex(T.giris)); j_ = [C.columns.get_loc(t) for t in T.t]
        v_ = VOL.values[i_, j_]; dv = d.reindex(pd.DatetimeIndex(T.giris)).values
        kay.append(pd.DataFrame({"y": pd.DatetimeIndex(T.giris).year, "reel": v_ / tg[i_] / 1e6, "pay": dv / 5 / v_}))
    K_ = pd.concat(kay); L += ["", "ALINAN HISSELERIN GUNLUK ISLEMI (bugunku parayla, mn TL) ve pozisyonun gunluk isleme orani:"]
    for ad, a0, a1 in (("2015-17", 2015, 2017), ("2018-20", 2018, 2020), ("2021-24", 2021, 2024), ("2025-26", 2025, 2026)):
        g = K_[(K_.y >= a0) & (K_.y <= a1)]
        if len(g):
            L.append(f"  {ad}: en dusuk %10 {g.reel.quantile(.1):.1f} | ortanca {g.reel.median():.1f} | 5 mn altinda %{100 * (g.reel < 5).mean():.0f} | "
                     + "gunluk islemin %10'unu asan alim, 2015'te baslangic " + ", ".join(f"{b_ // 1000} bin TL: %{100 * (g.pay * b_ / BAS > 0.10).mean():.0f}" for b_ in (10_000, 50_000, 250_000)))
    # deflated Sharpe
    pla = np.array(pla); r_s = [_sharpe(d) for d in sis]; o_ = int(np.argsort([z[0] for z in r_s])[len(r_s) // 2]); sr, rr = r_s[o_]
    g3, g4 = skew(rr), kurtosis(rr, fisher=False); an = np.sqrt(252); ge = 0.5772156649
    L += ["", f"DEFLATED SHARPE: sistem yillik {an * sr:.2f} (ortanca kosu), plasebo ort {an * pla.mean():.2f}, sd {an * pla.std():.2f}, en iyi {an * pla.max():.2f}"]
    for N in (100, 250, 500):
        s0 = pla.mean() + pla.std() * ((1 - ge) * norm.ppf(1 - 1 / N) + ge * norm.ppf(1 - 1 / (N * np.e)))
        L.append(f"  {N} deneme: esik {an * s0:.2f}, ustunlugun sanstan gelmeme olasiligi %{100 * norm.cdf((sr - s0) * np.sqrt(len(rr) - 1) / np.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2)):.1f}")
    # borc kapisi kesit
    L += ["", "BORC KAPISI, KESIT: iyi bilancolu ve likit (v3 >= 0,80) banka disi hisselerde elenen - elenmeyen, puan (21 gunde bir; t Newey-West)"]
    Cf = _TS["Cf"]; iyi = (VR.values >= 0.8) & LK; sny = np.isin(np.array(C.columns), O.t.unique())[None, :]
    for uf in (63, 126):
        for ad, a0 in (("2015-2026", "2015-01-01"), ("2025-26", "2025-01-01")):
            z = []
            for i in range(idx.searchsorted(pd.Timestamp(a0)), len(idx) - uf - 1, 21):
                g = 100 * (Cf[i + 1 + uf] / Cf[i + 1] - 1); e1 = (iyi & sny & ka)[i] & np.isfinite(g); e0 = (iyi & sny & ~ka)[i] & np.isfinite(g)
                if e1.sum() >= 3 and e0.sum() >= 3: z.append(g[e1].mean() - g[e0].mean())
            L.append(f"  {uf} gun, {ad}: " + (f"{np.mean(z):+.1f} (t {_nw_t(np.array(z), max(3, uf // 21)):.1f}, n {len(z)})" if len(z) > 4 else "az gozlem"))
    t_, g_ = [M[("T taban", d)] for d in range(5)], [M[("G borc kapisi", d)] for d in range(5)]; o = [g_[d][0] / t_[d][0] for d in range(5)]
    get = min(o[:4]) >= 1 and o[4] >= 1.10; kor = abs(g_[4][1]) <= 0.75 * abs(t_[4][1]) and o[4] >= 0.95 and min(o[:4]) >= 0.90
    L += ["", f"KARAR borc kapisi: {'KABUL' if get or kor else 'RET'} | donem oranlari {', '.join(f'{z:.2f}' for z in o)} | dusus {g_[4][1]:.2f} / {t_[4][1]:.2f}"]
    txt = "\n".join(L)
    (R / "dis_gorus2_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt, flush=True)


def _sh2_is(a):
    """('sis'|'r35'|'n1'|'pla', k) -> gunluk Sharpe, kat. pla: gunluk AL sayisi serisi rastgele kaydirilir VE hisse, uygun + likit havuzdan rastgele secilir."""
    tur, k = a
    P_ = _TS["V"]["R35" if tur == "r35" else "T"]; (idx, C, S, PC, VR, TK, xu, m3), SP, _kw = P_
    m = idx >= pd.Timestamp("2015-01-01"); S2 = S[m]
    if tur in ("n1", "pla"):
        say = _TS["say"][m]
        if tur == "pla":
            say = np.roll(say, int(np.random.default_rng(42 + k).integers(120, len(say) - 120)))
        S2 = _nal_ciz(S2, _TS["uygun"][m], say, 9000 + k)
    e, _, _ = sim(idx[m], C[m], S2, PC[m], VR[m], TK[m], N=5, sira=np.random.default_rng(700 + k).random(C[m].shape), spread=SP[m], **_CANLI2)
    return tur, k, e["deger"]


def dis_gorus2b_test(kosu=30, npl=100):
    """24 Ara aksam. DUZELTME: dis_gorus2 ve gercekci_test'teki plasebo, kaydirilmis AL'i bilancosu bozuk gunlere de dusuruyor; hisse ertesi gun satiliyor,
    masraf plaseboyu eziyor (Sharpe 0,04) ve 'sanstan gelmeme olasiligi' fazla iyi cikiyor. Adil bos hipotez: her gun AL sayisi serisi rastgele
    kaydirilir, hisseler iyi bilancolu + likit + kosmamis havuzdan rastgele secilir; cikis kurallari ayni.
    Ek bilgi: K2 = en kotumser birlesim: reel 5 mn likidite + stopaj + yilda %1 batma + rejimsiz (c1 hep 35)."""
    import multiprocessing as mp, os
    from scipy.stats import norm, skew, kurtosis
    from . import banka_zaman as BZ, temel as _T
    P0, SP, _ = _yt_panel(); (idx, C, S, PC, VR, TK, xu, m3) = P0
    LK = pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).fillna(0).values > 0
    VOL = pd.DataFrame(EKSTRA["VOL"]).reindex(index=idx, columns=C.columns)
    s35, t35 = HAM35["P"]; print("panel", flush=True)
    Sv = S.values.astype(str); TKv = TK.values; blg = []
    # --- TUFE'ye gore sabit reel esik
    tf = BZ.tufe_uzun(blg)
    if tf.index[0] > pd.Timestamp("2014-06-01"):
        raise RuntimeError(f"TUFE serisi {tf.index[0]} ile basliyor")
    tg = tf.reindex(tf.index.union(idx)).ffill().reindex(idx).values; tg = tg / tg[-1]
    ham_al = np.where(Sv == "AL likit degil", np.where(TKv >= 2, "AL cift tik", "AL tek tik"), Sv)
    al0 = np.isin(ham_al, ["AL cift tik", "AL tek tik"])
    def likit(mn):
        ok = VOL.values > mn * 1e6 * tg[:, None]
        return pd.DataFrame(np.where(al0 & ~ok, "AL likit degil", ham_al).astype(object), index=idx, columns=C.columns)
    # --- temettu
    ham = D.ham_kapanis(list(C.columns), start="2013-01-01")
    if len(ham) < 0.8 * C.shape[1]:
        raise RuntimeError(f"ham fiyat eksik {len(ham)}")
    H = pd.DataFrame(ham).reindex(index=idx, columns=C.columns)
    ra = C.ffill().pct_change(fill_method=None); rh = H.ffill().pct_change(fill_method=None)
    tem = (ra - rh).where(lambda x: (x > 0.002) & (x < 0.25), 0.0).fillna(0.0)
    def temettu(k):
        return C * ((1 + ra.fillna(0) - k * tem) / (1 + ra.fillna(0))).cumprod()
    C_nt, C_ts = temettu(0.15), temettu(1.0)
    blg.append(f"Temettu: gun-hisse {int((tem > 0).values.sum())}, likit hisselerde yillik ortalama verim %{100 * 252 * tem.values[LK].mean():.1f}")
    def p(**d_):
        z = dict(zip(("idx", "C", "S", "PC", "VR", "TK", "xu", "m3"), P0)); z.update(d_); return tuple(z.values())
    S35v, T35v = s35.values.astype(str), t35.values
    h35 = np.where(S35v == "AL likit degil", np.where(T35v >= 2, "AL cift tik", "AL tek tik"), S35v); a35 = np.isin(h35, ["AL cift tik", "AL tek tik"])
    S35_5 = pd.DataFrame(np.where(a35 & ~(VOL.values > 5e6 * tg[:, None]), "AL likit degil", h35).astype(object), index=idx, columns=C.columns)
    al = np.isin(Sv, ["AL cift tik", "AL tek tik"]); uygun = (al | (Sv == "BEKLE TEKNIK")) & LK
    ku = "K2 en kotumser"
    V = {"T": (P0, SP, {}), "R35": (p(S=s35, TK=t35), SP, {}), ku: (p(S=S35_5, TK=t35, C=C_nt), SP, {"batma": (0.01, 0.80)})}
    _TS.clear(); _TS.update({"V": V, "Cf": C.ffill(limit=10).values, "uygun": uygun, "say": al.sum(axis=1)})
    res, eg = {}, {}
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, [(ku, dn, k) for dn in range(len(_DONEMLER)) for k in range(kosu)], chunksize=2):
            res.setdefault(r[1], []).append((r[2], r[3]))
        for tur, k, d in pool.imap_unordered(_sh2_is, [(t, k) for t in ("sis", "r35", "n1") for k in range(kosu)] + [("pla", k) for k in range(npl)], chunksize=2):
            r_ = d.pct_change().dropna().values; eg.setdefault(tur, []).append((r_.mean() / r_.std(), d.iloc[-1] / d.iloc[0], r_))
    an, ge = np.sqrt(252), 0.5772156649; pl = np.array([z[0] for z in eg["pla"]]); pk = np.array([z[1] for z in eg["pla"]])
    L = ["SANS PAYI, DUZELTILMIS (24 Ara 2026). 5 hisse, spread dahil, 2015-2026.",
         f"plasebo (rastgele gun + rastgele uygun hisse), {len(pl)} adet: Sharpe ort {an * pl.mean():.2f}, sd {an * pl.std():.2f}, en iyi {an * pl.max():.2f} | kat ortanca x{np.median(pk):.1f}, %95 x{np.percentile(pk, 95):.1f}, en iyi x{pk.max():.1f}"]
    for tur, ad in (("sis", "sistem"), ("r35", "rejimsiz (c1 hep 35)"), ("n1", "gercek gun + rastgele uygun hisse")):
        z = sorted(eg[tur], key=lambda q: q[0]); sr, _, rr = z[len(z) // 2]; g3, g4 = skew(rr), kurtosis(rr, fisher=False); y = []
        for N in (100, 250, 500):
            s0 = pl.mean() + pl.std() * ((1 - ge) * norm.ppf(1 - 1 / N) + ge * norm.ppf(1 - 1 / (N * np.e)))
            y.append(f"{N} deneme (esik {an * s0:.2f}) %{100 * norm.cdf((sr - s0) * np.sqrt(len(rr) - 1) / np.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2)):.0f}")
        kt = np.median([q[1] for q in z]); L.append(f"  {ad}: Sharpe {an * sr:.2f}, kat x{kt:.1f} (plaseboların %{100 * (pk < kt).mean():.0f}'inden iyi) | sanstan gelmeme olasiligi: " + ", ".join(y))
    rx = xu.reindex(idx)[idx >= pd.Timestamp("2015-01-01")].pct_change().dropna().values; L.append(f"  BIST100 Sharpe {an * rx.mean() / rx.std():.2f}")
    L += ["", "K2 EN KOTUMSER (reel 5 mn likidite + %15 stopaj + yilda %1 batma + rejimsiz): " + " | ".join(
        f"{_DONEMLER[d][0]} x{np.median([q[0] for q in res[d]]):.2f} (x{min(q[0] for q in res[d]):.2f})" for d in range(len(_DONEMLER)))]
    txt = "\n".join(L); (R / "dis_gorus2b_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def _rc_is(a):
    """(varyant, donem, kosu) -> kat, dusus, nakit, yukselis gunlerinde nakit, islemler (yalniz tek parca)."""
    ad, dn, k = a
    (idx, C, S, PC, VR, TK, xu, m3), SP, kw = _TS["V"][ad]; _, b0, b1 = _DONEMLER[dn]
    m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)); rng = np.random.default_rng(31)
    for _ in range(k + 1):
        sr = rng.random(C[m].shape)
    if "batma" in kw:
        kw = {**kw, "batma": (*kw["batma"][:2], np.random.default_rng(5000 + k))}
    e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=sr, spread=SP[m], **{**_CANLI2, **kw})
    d = e["deger"]; n = (e["nakit"] / d); y = pd.Series(_TS["yuk"], index=idx).reindex(n.index).values.astype(bool)
    return ad, dn, float(d.iloc[-1] / d.iloc[0]), float((d / d.cummax() - 1).min()), float(n.mean()), float(n[y].mean()), (T if dn == 4 else None)


def _dokunulmamis(L):
    """2006-06 .. 2014-09 girisleri. Bu donemde kuralin GETIRISINE daha once bakilmadi (15 Ara'da yalniz sinyal sayisi). Bilanco filtresi yok."""
    from . import temel as _T
    m3 = D.m3(); xu = _xu_duzelt(D.xu100(start="2005-01-01")); xu = xu[xu.index < "2015-02-01"]
    px = D.prices(sorted(_T.gecmis_birlesik()), start="2005-01-01"); px = {t: d[d.index < "2015-02-01"] for t, d in px.items()}
    px = {t: d for t, d in px.items() if len(d) >= 400}
    VV = pd.DataFrame({t: (d["close"] * d["volume"]).rolling(20).mean() for t, d in px.items()}).sort_index()
    yuk = (xu > xu.rolling(200).mean()).shift(1); sat = []
    for t, d in sorted(px.items()):
        try:
            z = {(c, h): E.compute(d, xu, m3, "D", ha=h, sig_mod="faz", c1_esik=c) for c in (35, 50) for h in (False, True)}
        except Exception as e:
            print("atlandi", t, repr(e)[:80]); continue
        ix = z[(35, False)].index; c = d["close"].reindex(ix).values
        al = {q: np.isin(z[(q, False)].sinyal.values, AL) | np.isin(z[(q, True)].sinyal.reindex(ix).values, AL) for q in (35, 50)}
        pc = z[(35, False)].percentile.values; n = len(ix); g = np.full(n, np.nan); mn = np.full(n, np.nan)
        for i in range(n - 64):
            w = c[i + 1:i + 65]; g[i] = 100 * (w[-1] / w[0] - 1); mn[i] = 100 * (np.nanmin(w) / w[0] - 1)
        xx = xu.reindex(ix).ffill().values; gx = np.full(n, np.nan); gx[:n - 64] = 100 * (xx[64:] / xx[1:n - 63] - 1)
        sat.append(pd.DataFrame({"t": t, "gun": ix, "bant": al[50] & ~al[35] & (pc > 35) & (pc <= 50), "ucuz": al[35], "dilim": (pc > 35) & (pc <= 50),
                                 "g": g, "gx": gx, "mn": mn, "v": VV[t].reindex(ix).values}))
    A = pd.concat(sat); A = A[(A.gun >= "2006-06-01") & (A.gun <= "2014-09-30") & A.g.notna() & (A.g.abs() < 1000)]
    A["yuk"] = A.gun.map(yuk).astype(float); A = A[A.yuk.notna()]
    A = A[A.v > A.groupby("gun").v.transform(lambda x: x.quantile(0.25))]   # likit: o gunun alt ceyregi disarida
    L += ["", f"4) DOKUNULMAMIS DONEM 2006-06..2014-09 (yalniz teknik, bilanco yok, bugun listede olan {A.t.nunique()} hisse), 63 islem gunu getirisi, gun ortalamalarinin ortalamasi:"]
    son = {}
    for ad, k in (("faz AL, bant 35-50", "bant"), ("faz AL, P <= 35", "ucuz"), ("bant 35-50, faz sarti yok", "dilim")):
        X = A[A[k]]; r = {}
        for y, yad in ((1.0, "yukselis"), (0.0, "dusus")):
            Q = X[X.yuk == y]; q = Q.groupby("gun")[["g", "gx"]].mean(); r[y] = q
            L.append(f"  {ad:26s} {yad:9s}: {len(Q)} hisse-gun, {len(q)} gun | getiri {q.g.mean():+.1f} | endekse gore {(q.g - q.gx).mean():+.1f} | ortanca {Q.g.median():+.1f} | -%20 goren %{100 * (Q.mn <= -20).mean():.0f}")
        U = pd.concat([r[1.0].assign(y=1.0), r[0.0].assign(y=0.0)]).sort_index()
        for kol, z in (("ham", U.g.values), ("endekse gore", (U.g - U.gx).values)):
            yb = U.y.values.mean(); e_ = (U.y.values - yb); u = e_ * (z - z.mean() - (e_ @ z) / (e_ @ e_) * e_); b = (e_ @ z) / (e_ @ e_); v = u @ u
            for l in range(1, 64):
                v += 2 * (1 - l / 64) * (u[l:] @ u[:-l])
            t_ = b / (np.sqrt(v) / (e_ @ e_)) if v > 0 else np.nan
            L.append(f"      fark yukselis - dusus ({kol}): {b:+.1f} puan (t {t_:.1f})"); son[(k, kol)] = (b, t_)
        son[(k, "yuk")] = float(r[1.0].g.mean())
    return son


def rejim_curut_test(kosu=30):
    """25 Ara. c1 35/50 rejim kurali CURUTME testi (dis gorus 3). YENI ESIK SECILMEZ; komsu daha iyi ciksa da gecilmez. SONUCA BAKMADAN SABIT:
      K1 rejim gereksiz mi : 'hep 50' toplami >= 0,90 x kural ise KALDI (rejim degil, 35 dar). Rejim tersi ('dususte 50') toplami >= 0,90 x kural ise de KALDI.
      K2 fark kumesi       : 'hep 50' kosularinda 35 < P <= 50 bandindan yeni girisler; GECER sarti: yukseliste ortanca islem getirisi dususten >= 5 puan iyi VE stop orani daha dusuk.
      K3 plato / yayilim   : komsular (150g, 250g, c1 45, c1 55) her biri >= 0,75 x kural VE > hep 35; ayrica kural / hep 35 kazancinin (log) en cok %75'i tek donemden.
      K4 dokunulmamis 2006-2014: faz AL bandinda (yukselis - dusus) 63 gun ham getiri farki > 0 VE yukselis getirisi > 0. t < 1,65 ise 'gecti ama kanit zayif'.
    KARAR: 2+ KALDI -> CURUDU, kaldirma onerilir (karar Teoman'in). 1 KALDI -> SUPHELI. 0 -> CURUTULEMEDI (kanitlandi demek degil). Canli kural bu testle degismez."""
    global C1_UST, MOTOR_ONBELLEK
    import multiprocessing as mp, os
    from . import banka_zaman as BZ
    blg, V = [], {}; MOTOR_ONBELLEK = {}
    try:
        P0, SP, _ = _yt_panel(); (idx, C, S, PC, VR, TK, xu, m3) = P0
        s35, t35 = HAM35["P"]; s50, t50 = HAM35["P50"]; VOL = pd.DataFrame(EKSTRA["VOL"]).reindex(index=idx, columns=C.columns)
        ust = {}
        for c in (45, 55):
            C1_UST = c; Pc, _, _ = _yt_panel(); assert list(Pc[1].columns) == list(C.columns); ust[c] = Pc; print("panel", c, flush=True)
    finally:
        C1_UST = 50; MOTOR_ONBELLEK = None
    x = xu.reindex(idx).ffill(); yk = {n: (x > x.rolling(n).mean()).shift(1).fillna(False).values.astype(bool) for n in (150, 200, 250)}
    def p(**d_):
        z = dict(zip(("idx", "C", "S", "PC", "VR", "TK", "xu", "m3"), P0)); z.update(d_); return tuple(z.values())
    def kar(y):
        a, b = s35.copy(), t35.copy(); a.loc[y] = s50.loc[y]; b.loc[y] = t50.loc[y]; return p(S=a, TK=b)
    # --- TUFE'ye gore sabit reel esik
    tf = BZ.tufe_uzun(blg)
    if tf.index[0] > pd.Timestamp("2014-06-01"):
        raise RuntimeError(f"TUFE serisi {tf.index[0]} ile basliyor")
    tg = tf.reindex(tf.index.union(idx)).ffill().reindex(idx).values; tg = tg / tg[-1]
    # --- temettu
    ham = D.ham_kapanis(list(C.columns), start="2013-01-01")
    if len(ham) < 0.8 * C.shape[1]:
        raise RuntimeError(f"ham fiyat eksik {len(ham)}")
    H = pd.DataFrame(ham).reindex(index=idx, columns=C.columns)
    ra = C.ffill().pct_change(fill_method=None); rh = H.ffill().pct_change(fill_method=None)
    tem = (ra - rh).where(lambda x: (x > 0.002) & (x < 0.25), 0.0).fillna(0.0)
    def temettu(k):
        return C * ((1 + ra.fillna(0) - k * tem) / (1 + ra.fillna(0))).cumprod()
    C_nt = temettu(0.15)
    def reel(S_, T_):
        v, t_ = S_.values.astype(str), T_.values; h = np.where(v == "AL likit degil", np.where(t_ >= 2, "AL cift tik", "AL tek tik"), v)
        a = np.isin(h, ["AL cift tik", "AL tek tik"]); return pd.DataFrame(np.where(a & ~(VOL.values > 5e6 * tg[:, None]), "AL likit degil", h).astype(object), index=idx, columns=C.columns)
    bt = {"batma": (0.01, 0.80)}
    V = {"KURAL 35/50": (P0, SP, {}), "hep 35": (p(S=s35, TK=t35), SP, {}), "hep 50": (p(S=s50, TK=t50), SP, {}), "TERS (dususte 50)": (kar(~yk[200]), SP, {}),
         "150g / 50": (kar(yk[150]), SP, {}), "250g / 50": (kar(yk[250]), SP, {}), "200g / 45": (ust[45], SP, {}), "200g / 55": (ust[55], SP, {}),
         "kotumser KURAL": (p(S=reel(S, TK), C=C_nt), SP, bt), "kotumser hep 35": (p(S=reel(s35, t35), TK=t35, C=C_nt), SP, bt), "kotumser hep 50": (p(S=reel(s50, t50), TK=t50, C=C_nt), SP, bt)}
    _TS.clear(); _TS.update({"V": V, "yuk": yk[200]}); res, isl = {}, {}
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for ad, dn, *q, T in pool.imap_unordered(_rc_is, [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)], chunksize=3):
            res.setdefault((ad, dn), []).append(q)
            if T is not None and len(T): isl.setdefault(ad, []).append(T)
    M = {k: np.median(np.array(v, float), axis=0) for k, v in res.items()}; k0 = "KURAL 35/50"
    L = ["C1 35/50 REJIM KURALI, CURUTME TESTI (25 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi. Yukselis gunu %%%.0f." % (kosu, 100 * yk[200][idx >= '2015-01-01'].mean()),
         "1+3) kat: 2015-17 | 2018-20 | 2021-24 | 2025-26 | 2015-2026 (en kotu) | dusus | nakit | yukselis gunlerinde nakit"]
    for ad in V:
        q = [M[(ad, d)] for d in range(5)]
        L.append(f"  {ad:18s} " + " | ".join(f"x{q[d][0]:.2f}" for d in range(5)) + f" (x{min(r[0] for r in res[(ad, 4)]):.1f}) | %{100 * q[4][1]:.0f} | %{100 * q[4][2]:.0f} | %{100 * q[4][3]:.0f}")
    top = lambda ad: M[(ad, 4)][0]
    # fark kumesi
    a35 = np.isin(s35.values.astype(str), ["AL cift tik", "AL tek tik"])
    def bant(ad):
        T = pd.concat(isl[ad]).drop_duplicates(["t", "giris", "cikis"]); i = idx.searchsorted(pd.DatetimeIndex(T.giris)); j = np.array([C.columns.get_loc(t) for t in T.t])
        Sx = V[ad][0][2].values.astype(str); ok = i > 0; T, i, j = T[ok], i[ok] - 1, j[ok]
        yeni = np.isin(Sx[i, j], ["AL cift tik", "AL tek tik"]); T = T.assign(yuk=yk[200][i], bant=yeni & ~a35[i, j] & (PC.values[i, j] > 35), ucuz=yeni & a35[i, j])
        return T
    L += ["", "2) FARK KUMESI, portfoyde gerceklesen farkli islemler (2015-2026):"]; B2 = {}
    for ad in ("hep 50", k0):
        T = bant(ad)
        for k_, kad in (("bant", "bant 35-50"), ("ucuz", "P <= 35")):
            for y in (True, False):
                g = T[T[k_] & (T.yuk == y)]
                if len(g):
                    B2[(ad, k_, y)] = (g.getiri.median(), g.neden.str.startswith("STOP").mean(), len(g))
                    L.append(f"  {ad:12s} {kad:10s} {'yukselis' if y else 'dusus':8s}: {len(g)} islem ({g.t.nunique()} hisse) | ortanca {g.getiri.median():+.1f} | ortalama {g.getiri.mean():+.1f} | kazanan %{100 * (g.getiri > 0).mean():.0f} | stop %{100 * g.neden.str.startswith('STOP').mean():.0f}")
    T = bant("hep 50"); T = T[T.bant].assign(ay=lambda d: pd.DatetimeIndex(d.giris).to_period("M").astype(str)); rng = np.random.default_rng(3); fr = []
    gr = {a: g for a, g in T.groupby("ay")}; ay = list(gr)
    for _ in range(2000 if kosu > 1 else 50):
        Q = pd.concat([gr[ay[z]] for z in rng.integers(0, len(ay), len(ay))]) if ay else T
        if Q.yuk.any() and (~Q.yuk).any(): fr.append(Q[Q.yuk].getiri.median() - Q[~Q.yuk].getiri.median())
    if fr: L.append(f"  bant, yukselis - dusus ortanca farki: %90 aralik {np.percentile(fr, 5):+.1f} .. {np.percentile(fr, 95):+.1f} (ay kumeli bootstrap)")
    blg4 = _dokunulmamis(L)
    # kararlar
    k1 = top("hep 50") < 0.9 * top(k0) and top("TERS (dususte 50)") < 0.9 * top(k0)
    u, d_ = B2.get(("hep 50", "bant", True)), B2.get(("hep 50", "bant", False)); k2 = bool(u and d_ and u[0] - d_[0] >= 5 and u[1] < d_[1])
    kom = {a: top(a) / top(k0) for a in ("150g / 50", "250g / 50", "200g / 45", "200g / 55")}; lg = [np.log(M[(k0, d)][0] / M[("hep 35", d)][0]) for d in range(4)]
    pay = max(lg) / sum(max(z, 0) for z in lg) if max(lg) > 0 else 1.0; k3 = all(v >= 0.75 and v * top(k0) > top("hep 35") for v in kom.values()) and pay <= 0.75
    k4 = blg4[("bant", "ham")][0] > 0 and blg4[("bant", "yuk")] > 0; kal = 4 - sum((k1, k2, k3, k4))
    L += ["", f"K1 rejim gerekli mi: {'GECTI' if k1 else 'KALDI'} (hep 50 / kural {top('hep 50') / top(k0):.2f}, ters / kural {top('TERS (dususte 50)') / top(k0):.2f})",
          f"K2 fark kumesi: {'GECTI' if k2 else 'KALDI'}",
          f"K3 plato: {'GECTI' if k3 else 'KALDI'} (komsular {', '.join(f'{a} {v:.2f}' for a, v in kom.items())}; en buyuk donem payi %{100 * pay:.0f}; kural / hep 35 donem donem {', '.join(f'{np.exp(z):.2f}' for z in lg)})",
          f"K4 dokunulmamis donem: {'KALDI' if not k4 else 'GECTI' if blg4[('bant', 'ham')][1] >= 1.65 else 'GECTI ama kanit zayif'}",
          f"KARAR: {'CURUDU' if kal >= 2 else 'SUPHELI' if kal == 1 else 'CURUTULEMEDI (kanitlandi demek degil)'} ({kal}/4 kaldi)"]
    txt = "\n".join(L); (R / "rejim_curut_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def _bo_is(a):
    ad, k = a
    (idx, C, S, PC, VR, TK, xu, m3), SP, kw = _TS["V"][ad]; m = idx >= pd.Timestamp("2015-01-01"); rng = np.random.default_rng(31)
    for _ in range(k + 1):
        sr = rng.random(C[m].shape)
    if "batma" in kw:
        kw = {**kw, "batma": (*kw["batma"][:2], np.random.default_rng(5000 + k))}
    e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=sr, spread=SP[m], **{**_CANLI2, **kw})
    d = e["deger"]; ay = d.groupby(pd.DatetimeIndex(d.index).to_period("M")).last()
    ar = np.log(ay / ay.shift(1).fillna(d.iloc[0]))
    return ad, k, float(d.iloc[-1] / d.iloc[0]), float((d / d.cummax() - 1).min()), float((e["nakit"] / d).mean()), ar, T


def bant_olcut_test(kosu=30):
    """25 Ara. Dis gorus 4'un protokol olcutleri 2015-2026 islemlerine uygulanir (24 ay beklemek yerine). SONUCA BAKMADAN SABIT:
      O1 bant (35 < P <= 50) islemleri: masraf sonrasi, ayni tutma suresinde BIST100'e gore ORTANCA goreli getiri > +%2 VE stop orani P <= 35 islemlerinden en cok 5 puan fazla.
         BIST100 temettusuz oldugu icin sistem de TEMETTUSUZ fiyatla olculur.
      O2 aylik eslestirilmis log fark (hep 50 - hep 35; kosularin aylik ortancasi) ortalamasi > 0 ve t >= 1,0.
      O3 hep 50'nin en buyuk dususu hep 35'inkinden en cok 5 puan derin.
      O2 ve O3 hem normal hem kotumser (reel 5 mn likidite + stopaj + %1 batma) halde tutmali.
    OKUMA: 50 ayni veriden secildigi icin gecmesi KANIT DEGIL. Biri kalirsa bant elenir, hep 35 onerilir. Ucu de gecerse 'elenmedi': canli kural oldugu gibi kalir.
      Ozel: O1 ortancasi <= 0 ise 50'nin kazanci hisse kalitesinden degil, paranin bosta kalmamasindandir."""
    global MOTOR_ONBELLEK
    import multiprocessing as mp, os
    from . import banka_zaman as BZ
    blg = []
    P0, SP, _ = _yt_panel(); (idx, C, S, PC, VR, TK, xu, m3) = P0
    s35, t35 = HAM35["P"]; s50, t50 = HAM35["P50"]; VOL = pd.DataFrame(EKSTRA["VOL"]).reindex(index=idx, columns=C.columns)
    def p(**d_):
        z = dict(zip(("idx", "C", "S", "PC", "VR", "TK", "xu", "m3"), P0)); z.update(d_); return tuple(z.values())
    # --- TUFE'ye gore sabit reel esik
    tf = BZ.tufe_uzun(blg)
    if tf.index[0] > pd.Timestamp("2014-06-01"):
        raise RuntimeError(f"TUFE serisi {tf.index[0]} ile basliyor")
    tg = tf.reindex(tf.index.union(idx)).ffill().reindex(idx).values; tg = tg / tg[-1]
    # --- temettu
    ham = D.ham_kapanis(list(C.columns), start="2013-01-01")
    if len(ham) < 0.8 * C.shape[1]:
        raise RuntimeError(f"ham fiyat eksik {len(ham)}")
    H = pd.DataFrame(ham).reindex(index=idx, columns=C.columns)
    ra = C.ffill().pct_change(fill_method=None); rh = H.ffill().pct_change(fill_method=None)
    tem = (ra - rh).where(lambda x: (x > 0.002) & (x < 0.25), 0.0).fillna(0.0)
    def temettu(k):
        return C * ((1 + ra.fillna(0) - k * tem) / (1 + ra.fillna(0))).cumprod()
    C_nt, C_ts = temettu(0.15), temettu(1.0)
    def reel(S_, T_):
        v, t_ = S_.values.astype(str), T_.values; h = np.where(v == "AL likit degil", np.where(t_ >= 2, "AL cift tik", "AL tek tik"), v)
        a = np.isin(h, ["AL cift tik", "AL tek tik"]); return pd.DataFrame(np.where(a & ~(VOL.values > 5e6 * tg[:, None]), "AL likit degil", h).astype(object), index=idx, columns=C.columns)
    bt = {"batma": (0.01, 0.80)}
    V = {"hep 35": (p(S=s35, TK=t35), SP, {}), "hep 50": (p(S=s50, TK=t50), SP, {}),
         "kotumser hep 35": (p(S=reel(s35, t35), TK=t35, C=C_nt), SP, bt), "kotumser hep 50": (p(S=reel(s50, t50), TK=t50, C=C_nt), SP, bt),
         "temettusuz hep 50": (p(S=s50, TK=t50, C=C_ts), SP, {})}
    _TS.clear(); _TS.update({"V": V}); res, ayl, isl = {}, {}, {}
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for ad, k, kat, dd, nk, ar, T in pool.imap_unordered(_bo_is, [(ad, k) for ad in V for k in range(kosu)], chunksize=2):
            res.setdefault(ad, []).append((kat, dd, nk)); ayl.setdefault(ad, []).append(ar)
            if len(T): isl.setdefault(ad, []).append(T)
    M = {ad: np.median(np.array(v), axis=0) for ad, v in res.items()}
    L = ["BANT OLCUTLERI, GECMISTE (25 Ara 2026). 5 hisse, 2015-2026, %d kosu ortancasi." % kosu]
    for ad in V:
        L.append(f"  {ad:18s} x{M[ad][0]:.1f} | dusus %{100 * M[ad][1]:.0f} | nakit %{100 * M[ad][2]:.0f}")
    xv = xu.reindex(idx).ffill(); a35 = np.isin(s35.values.astype(str), ["AL cift tik", "AL tek tik"]); a50 = np.isin(s50.values.astype(str), ["AL cift tik", "AL tek tik"])
    T = pd.concat(isl["temettusuz hep 50"]).drop_duplicates(["t", "giris", "cikis"]); i = idx.searchsorted(pd.DatetimeIndex(T.giris)); T, i = T[i > 0], i[i > 0] - 1
    j = np.array([C.columns.get_loc(t) for t in T.t]); xg = xv.reindex(pd.DatetimeIndex(T.giris)).values; xc = xv.reindex(pd.DatetimeIndex(T.cikis)).values
    T = T.assign(gor=100 * ((1 + T.getiri.values / 100) / (xc / xg) - 1), stop=T.neden.str.startswith("STOP"), y=pd.DatetimeIndex(T.giris).year,
                 grup=np.where(a50[i, j] & ~a35[i, j] & (PC.values[i, j] > 35), "bant", np.where(a35[i, j], "ucuz", "geri giris")))
    T = T[np.isfinite(T.gor)]
    L += ["", "O1) temettusuz, masraf sonrasi, BIST100'e gore (farkli islemler):"]; Q = {}
    for ad, a0, a1 in (("2015-2026", 2015, 2026), ("2015-17", 2015, 2017), ("2018-20", 2018, 2020), ("2021-24", 2021, 2024), ("2025-26", 2025, 2026)):
        for g_, gad in (("bant", "35-50"), ("ucuz", "P <= 35")):
            g = T[(T.grup == g_) & (T.y >= a0) & (T.y <= a1)]
            if len(g):
                Q[(ad, g_)] = (g.gor.median(), g.stop.mean()); L.append(f"  {ad:9s} {gad:8s}: {len(g)} islem | goreli ortanca {g.gor.median():+.1f}, ortalama {g.gor.mean():+.1f} | endeksi gecen %{100 * (g.gor > 0).mean():.0f} | stop %{100 * g.stop.mean():.0f}")
    B_ = T[T.grup == "bant"].assign(ay=lambda d: pd.DatetimeIndex(d.giris).to_period("M").astype(str)); gr = [g.gor.values for _, g in B_.groupby("ay")]; rng = np.random.default_rng(3)
    if gr:
        z = [np.median(np.concatenate([gr[q] for q in rng.integers(0, len(gr), len(gr))])) for _ in range(2000)]
        L.append(f"  bant goreli ortanca, %90 aralik {np.percentile(z, 5):+.1f} .. {np.percentile(z, 95):+.1f} ({len(gr)} farkli giris ayi)")
    b_, u_ = Q.get(("2015-2026", "bant"), (np.nan, 1)), Q.get(("2015-2026", "ucuz"), (np.nan, 0)); o1 = b_[0] > 2 and b_[1] <= u_[1] + 0.05
    L += ["", "O2) aylik fark, hep 50 - hep 35:"]; o2, o3 = [], []
    for on in ("", "kotumser "):
        f = pd.concat(ayl[on + "hep 50"], axis=1).median(axis=1) - pd.concat(ayl[on + "hep 35"], axis=1).median(axis=1)
        t_ = float(f.mean() / (f.std(ddof=1) / np.sqrt(len(f)))) if f.std() > 0 else 0.0; o2.append(f.mean() > 0 and t_ >= 1.0)
        fk = M[on + "hep 50"][1] - M[on + "hep 35"][1]; o3.append(fk >= -0.05); en = f.sort_values(ascending=False)
        L.append(f"  {on or 'normal'}: ayda ortalama {100 * f.mean():+.2f} puan, t {t_:.1f} (Newey-West {_nw_t(f.values, 3):.1f}), {len(f)} ay | onde %{100 * (f > 0).mean():.0f} | en iyi 5 ay cikinca {100 * en.iloc[5:].mean():+.2f} | dusus farki {100 * fk:+.0f} puan")
    ok = o1 and all(o2) and all(o3)
    L += ["", f"O1 bant kalitesi: {'GECTI' if o1 else 'KALDI'}", f"O2 aylik fark: {'GECTI' if all(o2) else 'KALDI'}", f"O3 dusus: {'GECTI' if all(o3) else 'KALDI'}",
          f"KARAR: {'ELENMEDI (kanit degil), canli kural kalir' if ok else 'BANT ELENDI, hep 35 onerilir'}"]
    txt = "\n".join(L); (R / "bant_olcut_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def bant_veto_test(kosu=30):
    """25 Ara. Dis gorus 5'in uc veto kontrolu, GERCEKCI tabanda: reel 15 mn TL likidite + %15 temettu stopaji. SONUCA BAKMADAN SABIT:
      W1 bant ikiye bolunur (35-45, 45-50): IKISINDE de BIST100'e gore ortanca goreli getiri > 0 olmali. Fark yalniz birindeyse KALDI. (Goreli olcum temettusuz fiyatla.)
      W2 bos nakit mevduat faizi (%15 stopajli) kazanirsa hep 50 / hep 35 toplami >= 1,10 olmali; altiysa 'fark nakit sifir faiz varsayiminin yan etkisi' -> KALDI. Bilgi: nakit BIST100'de.
      W3 2025-26'da bandin stop orani P <= 35'ten en cok 5 puan fazla VE hep 50'nin dususu (faizsiz, tek parca) hep 35'ten en cok 5 puan derin.
    KARAR: biri kalirsa 50 elenir, hep 35 onerilir. Hepsi gecerse yine kanit degil. Canli kural bu testle degismez, karar Teoman'in."""
    global faiz_serisi
    import multiprocessing as mp, os
    _fz = faiz_serisi
    from . import banka_zaman as BZ
    blg = []
    P0, SP, _ = _yt_panel(); (idx, C, S, PC, VR, TK, xu, m3) = P0
    s35, t35 = HAM35["P"]; s50, t50 = HAM35["P50"]; VOL = pd.DataFrame(EKSTRA["VOL"]).reindex(index=idx, columns=C.columns)
    def p(**d_):
        z = dict(zip(("idx", "C", "S", "PC", "VR", "TK", "xu", "m3"), P0)); z.update(d_); return tuple(z.values())
    # --- TUFE'ye gore sabit reel esik
    tf = BZ.tufe_uzun(blg)
    if tf.index[0] > pd.Timestamp("2014-06-01"):
        raise RuntimeError(f"TUFE serisi {tf.index[0]} ile basliyor")
    tg = tf.reindex(tf.index.union(idx)).ffill().reindex(idx).values; tg = tg / tg[-1]
    # --- temettu
    ham = D.ham_kapanis(list(C.columns), start="2013-01-01")
    if len(ham) < 0.8 * C.shape[1]:
        raise RuntimeError(f"ham fiyat eksik {len(ham)}")
    H = pd.DataFrame(ham).reindex(index=idx, columns=C.columns)
    ra = C.ffill().pct_change(fill_method=None); rh = H.ffill().pct_change(fill_method=None)
    tem = (ra - rh).where(lambda x: (x > 0.002) & (x < 0.25), 0.0).fillna(0.0)
    def temettu(k):
        return C * ((1 + ra.fillna(0) - k * tem) / (1 + ra.fillna(0))).cumprod()
    C_nt, C_ts = temettu(0.15), temettu(1.0)
    def reel(S_, T_):
        v, t_ = S_.values.astype(str), T_.values; h = np.where(v == "AL likit degil", np.where(t_ >= 2, "AL cift tik", "AL tek tik"), v)
        a = np.isin(h, ["AL cift tik", "AL tek tik"]); return pd.DataFrame(np.where(a & ~(VOL.values > 15e6 * tg[:, None]), "AL likit degil", h).astype(object), index=idx, columns=C.columns)
    S3, S5 = reel(s35, t35), reel(s50, t50); xr = xu.reindex(idx).ffill()
    SK = S3.copy(); TKk = t35.copy(); yk = (xr > xr.rolling(200).mean()).shift(1).fillna(False).values.astype(bool); SK.loc[yk] = S5.loc[yk]; TKk.loc[yk] = t50.loc[yk]
    P3, P5, PK = p(S=S3, TK=t35, C=C_nt), p(S=S5, TK=t50, C=C_nt), p(S=SK, TK=TKk, C=C_nt)
    xm = xr.values[idx >= pd.Timestamp("2015-01-01")]; V = {}
    for ek, kw in (("faizsiz", {}), ("mevduat", {"faizli": True}), ("BIST100", {"faizli": True, "nakit_endeks": (1.0, xm)})):
        V[f"hep 35 {ek}"], V[f"hep 50 {ek}"], V[f"kural {ek}"] = (P3, SP, kw), (P5, SP, kw), (PK, SP, kw)
    V["olcum"] = (p(S=S5, TK=t50, C=C_ts), SP, {})
    _TS.clear(); _TS.update({"V": V}); res, isl = {}, []
    faiz_serisi = lambda ix: 0.85 * _fz(ix)   # stopaj; isciler fork ile bu hali gorur
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        for ad, k, kat, dd, nk, ar, T in pool.imap_unordered(_bo_is, [(ad, k) for ad in V for k in range(kosu)], chunksize=2):
            res.setdefault(ad, []).append((kat, dd, nk))
            if ad == "olcum" and len(T): isl.append(T)
    faiz_serisi = _fz
    M = {ad: np.median(np.array(v), axis=0) for ad, v in res.items()}
    L = ["35-50 BANDI, UC VETO KONTROLU (25 Ara 2026). Gercekci taban: reel 15 mn TL likidite + stopaj. 5 hisse, 2015-2026, %d kosu ortancasi." % kosu, f"BIST100 x{xm[-1] / xm[0]:.1f}"]
    for ad in list(V)[:-1]:
        L.append(f"  {ad:16s} x{M[ad][0]:.1f} (en kotu x{min(r[0] for r in res[ad]):.1f}) | dusus %{100 * M[ad][1]:.0f} | hissede olmayan para %{100 * M[ad][2]:.0f}")
    a35 = np.isin(S3.values.astype(str), ["AL cift tik", "AL tek tik"]); a50 = np.isin(S5.values.astype(str), ["AL cift tik", "AL tek tik"])
    T = pd.concat(isl).drop_duplicates(["t", "giris", "cikis"]); i = idx.searchsorted(pd.DatetimeIndex(T.giris)); T, i = T[i > 0], i[i > 0] - 1
    j = np.array([C.columns.get_loc(t) for t in T.t]); xg = xr.reindex(pd.DatetimeIndex(T.giris)).values; xc = xr.reindex(pd.DatetimeIndex(T.cikis)).values; pj = PC.values[i, j]; b_ = a50[i, j] & ~a35[i, j] & (pj > 35)
    T = T.assign(gor=100 * ((1 + T.getiri.values / 100) / (xc / xg) - 1), stop=T.neden.str.startswith("STOP"), y=pd.DatetimeIndex(T.giris).year,
                 g=np.where(b_ & (pj <= 45), "35-45", np.where(b_, "45-50", np.where(a35[i, j], "<=35", "geri")))); T = T[np.isfinite(T.gor)]
    L += ["", "Islemler (temettusuz, masraf sonrasi, BIST100'e gore):"]; Q = {}
    for ad, a0, a1 in (("2015-2026", 2015, 2026), ("2015-20", 2015, 2020), ("2021-24", 2021, 2024), ("2025-26", 2025, 2026)):
        for g_ in ("<=35", "35-45", "45-50", "35-50"):
            g = T[(T.g.isin(["35-45", "45-50"]) if g_ == "35-50" else T.g == g_) & (T.y >= a0) & (T.y <= a1)]
            if len(g):
                Q[(ad, g_)] = (g.gor.median(), g.stop.mean()); L.append(f"  {ad:9s} {g_:6s}: {len(g)} islem | goreli ortanca {g.gor.median():+.1f}, ortalama {g.gor.mean():+.1f} | endeksi gecen %{100 * (g.gor > 0).mean():.0f} | stop %{100 * g.stop.mean():.0f}")
    q = lambda a, g_: Q.get((a, g_), (np.nan, np.nan)); of = lambda e_: M[f"hep 50 {e_}"][0] / M[f"hep 35 {e_}"][0]
    w1 = q("2015-2026", "35-45")[0] > 0 and q("2015-2026", "45-50")[0] > 0; w2 = of("mevduat") >= 1.10
    w3 = q("2025-26", "35-50")[1] <= q("2025-26", "<=35")[1] + 0.05 and M["hep 50 faizsiz"][1] >= M["hep 35 faizsiz"][1] - 0.05
    L += ["", f"W1 iki dilim: {'GECTI' if w1 else 'KALDI'}", f"W2 nakit etkisi: {'GECTI' if w2 else 'KALDI'} (hep 50 / hep 35: faizsiz {of('faizsiz'):.2f}, mevduat {of('mevduat'):.2f}, BIST100 {of('BIST100'):.2f})",
          f"W3 risk: {'GECTI' if w3 else 'KALDI'}", f"KARAR: {'50 ELENMEDI (kanit degil)' if w1 and w2 and w3 else '50 ELENDI, hep 35 onerilir'}"]
    txt = "\n".join(L); (R / "bant_veto_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


# ---------------------------------------------------------------- 25 Ara: gercek yayin tarihli referans
YAYIN_BILGI = {}


def _yayin_tablo():
    """{(hisse, yil, ay): ilk yayin ani}. data/kap_fr_takvim.csv; yil + per doluysa dogrudan, degilse yayin gununden donem cikarilir."""
    V = pd.read_csv(D.DATA / "kap_fr_takvim.csv", dtype=str); V = V[V["t"].fillna("") != ""].copy()
    V["z"] = pd.to_datetime(V["tarih"], dayfirst=True, errors="coerce"); V = V[V["z"].notna()]
    V["y"] = pd.to_numeric(V["yil"], errors="coerce"); V["p"] = pd.to_numeric(V["per"], errors="coerce")
    V = V.assign(k=V["t"].str.split(",")).explode("k"); V["k"] = V["k"].str.strip()
    tam = V[(V["y"].between(2010, 2030)) & V["p"].isin([1, 2, 3, 4])]
    T_ = {}
    for r in tam.sort_values("z").itertuples():
        a = (r.k, int(r.y), int(r.p) * 3)
        T_.setdefault(a, r.z)
    H = {k: np.sort(g["z"].values) for k, g in V.groupby("k")}   # donemi bos kayitlar icin yedek yol
    bos = {k: np.sort(g["z"].values) for k, g in V[~V.index.isin(tam.index)].groupby("k")}
    return T_, H, bos


def yayin_gercek(O, G, mod="cumartesi"):
    """Olaylarin 'yayin' gununu gercek KAP yayin gunuyle degistirir.
      mod 'cumartesi': yayindan en az 2 gun sonraki ilk cumartesi (canli temel verisi haftada bir, cumartesi yenilenir; cuma yayimlanan sonraki haftaya kalir)
        -> pazartesi kapanisinda karar.
      mod 'ertesi': yayin gunu -> bir sonraki islem gunu kapanisinda karar (bilgi).
    Bulunamayan sirket-donem eski kuralda (75 / 100 gun) kalir."""
    T_, H, bos = _yayin_tablo(); O = O.copy(); yeni, var, ger = [], [], []
    for t, d, y0 in zip(O["t"], O["donem"], O["yayin"]):
        y, m = map(int, d.split("/")); son = pd.Timestamp(y, m, 1) + pd.offsets.MonthEnd(0)
        z = T_.get((t, y, m))
        if z is not None and not (son < z <= son + pd.Timedelta(days=330)):
            z = None
        if z is None and t in bos:   # donem alani bos kayit: donem sonundan sonra, sonraki ceyregin erken yayinindan once
            a = bos[t]; i = np.searchsorted(a, np.datetime64(son + pd.Timedelta(days=10)))
            ust = {3: 60, 6: 85, 9: 60, 12: 100}[m]
            if i < len(a) and pd.Timestamp(a[i]) <= son + pd.Timedelta(days=ust):
                z = pd.Timestamp(a[i])
        if z is None:
            yeni.append(y0); var.append(False); ger.append(pd.NaT); continue
        g = pd.Timestamp(z).normalize()
        g2 = g + pd.Timedelta(days=2)   # canlida olculdu (7 Kas 2026): cuma yayimlananlarin %3'u, persembe yayimlananlarin %100'u o cumartesiki veride
        yeni.append(g2 + pd.Timedelta(days=(5 - g2.weekday()) % 7) if mod == "cumartesi" else g); var.append(True); ger.append(z)
    O["yayin_eski"], O["yayin"], O["gercek"], O["yayin_an"] = O["yayin"].values, pd.DatetimeIndex(yeni), var, ger
    YAYIN_BILGI[mod] = O[["t", "donem", "tip", "yayin_eski", "yayin", "gercek", "yayin_an"]].copy()
    return O


def referans_test(kosu=30):
    """25 Ara. GERCEK TARIHLI REFERANS. Kural ve sartlar sonuctan ONCE yazildi (proje: guclendirme_degerlendirme_1225). OLCUM DUZELTMESIDIR: sartlar tutarsa sonuc
    ne olursa olsun R yeni referanstir; getiriye bakilarak secilmez.
      E : bugunku referans (75/100 gun, donem ici siralama).            H : E + haftalik HA mumu duzeltmesi.
      S : H + her hafta o gun bilinen bilancolarla siralama (bilgi).    R : S + gercek KAP yayin tarihi, sonraki cumartesiden sonra (YENI REFERANS).
      R1: R'nin yayindan sonraki ilk islem gunu kullanan hali (bilgi).
    GECERLILIK: G1 yayimlanmadan kullanilan bilanco 0; G2 sirket-donemlerin >= %90'inda gercek tarih; G3 2023 tarihleri onceki dizinle ayni (>= %99);
      G4 haftalik duzeltme tek basina AL gunlerinin en cok %1'ini ve her donemin sonucunu en cok %5 degistirir.
    Bir donem %25'ten fazla degisirse farki yaratan islemler listelenir. R'nin butun islemleri temel/referans_islem.csv."""
    global OLAY_EK
    import multiprocessing as mp, os
    from . import firsat_bt as _FB
    V, LKs, blg = {}, {}, []
    AL_ = ["AL cift tik", "AL tek tik"]
    try:
        for ad, duz, pit, mod in (("E eski referans", False, False, None), ("H haftalik mum", True, False, None), ("S guncel siralama", True, True, None),
                                  ("R gercek tarih", True, True, "cumartesi"), ("R1 ertesi gun", True, True, "ertesi")):
            _FB.PIT = pit; OLAY_EK = (lambda O, G, m_=mod: yayin_gercek(O, G, m_)) if mod else None
            P_, SP, _ = _yt_panel(ha_hafta_duz=duz); V[ad] = (P_, SP, {})
            LKs[ad] = pd.DataFrame(EKSTRA["LK"]).reindex(index=P_[0], columns=P_[1].columns).fillna(0).values > 0
            if ad.startswith("R "):
                ilk_kul = _FB.PIT_BILGI["ilk"].copy()
            print("panel", ad, {k: v for k, v in _FB.PIT_BILGI.items() if k != "ilk"} if pit else "", flush=True)
    finally:
        _FB.PIT = False; OLAY_EK = None
    (idx, C, *_x) = V["E eski referans"][0]; xu = V["E eski referans"][0][6]
    Cf = C.ffill(limit=10).values
    for ad in V:
        if list(V[ad][0][1].columns) != list(C.columns):
            (i_, C_, S_, PC_, VR_, TK_, x_, m_), SP_, k_ = V[ad]; z = C.columns
            V[ad] = ((i_, C.copy(), S_.reindex(columns=z).fillna("VERI YOK"), PC_.reindex(columns=z), VR_.reindex(columns=z).fillna(-1.0), TK_.reindex(columns=z).fillna(0), x_, m_), SP_.reindex(columns=z), k_)
            blg.append(f"not: {ad} sutunlari esitlendi")
    A = {ad: np.isin(V[ad][0][2].values.astype(str), AL_) for ad in V}
    _TS.clear(); _TS.update({"V": V, "Cf": Cf}); res, isl = {}, []
    ctx = mp.get_context("fork")
    with ctx.Pool(os.cpu_count()) as pool:
        for r in pool.imap_unordered(_ts_is, [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)], chunksize=4):
            res.setdefault((r[0], r[1]), []).append((r[2], r[3], r[4], r[5], r[6], r[7], r[9], r[8], r[10]))
        for ad, k, _kat, _dd, _nk, _ar, T in pool.imap_unordered(_bo_is, [(ad, k) for ad in ("E eski referans", "R gercek tarih") for k in range(kosu)], chunksize=2):
            if len(T):
                isl.append(T.assign(varyant=ad[:1], kosu=k))
    M = {k: np.nanmedian(np.array(v, float), axis=0) for k, v in res.items()}
    T = pd.concat(isl, ignore_index=True)
    # --- gecerlilik
    Y = YAYIN_BILGI["cumartesi"]; Y = Y[Y["yayin_an"].notna() | ~Y["gercek"]]; b0 = pd.Timestamp("2015-01-01") - pd.Timedelta(days=200)
    Yk = Y[(Y["yayin"] >= b0) & Y["t"].isin(C.columns)]; gk = Y[Y["gercek"]].set_index(["t", "donem"])["yayin_an"]; gk = gk[~gk.index.duplicated()]
    ku = ilk_kul.reindex(gk.index).dropna(); g1 = int((ku.values <= pd.DatetimeIndex(gk.reindex(ku.index)).normalize().values).sum())   # siralamada ilk kullanildigi gun, yayin gununden SONRA olmali
    pay = float(Yk["gercek"].mean()); yy = Yk.assign(y=Yk["donem"].str[:4]).groupby("y")["gercek"].mean()
    e_ = Yk[Yk["gercek"]]; erken = (pd.DatetimeIndex(e_["yayin_eski"]) - pd.DatetimeIndex(e_["yayin"])).days.values
    F0 = pd.read_csv(D.DATA / "kap_fr_idx.csv", dtype=str); F0 = F0[F0["t"].fillna("") != ""]; F1 = pd.read_csv(D.DATA / "kap_fr_takvim.csv", dtype=str)
    o_ = F0.merge(F1[["idx", "tarih", "per", "yil"]].drop_duplicates("idx"), on="idx", how="left", suffixes=("", "_n")); g3 = float((o_["tarih"] == o_["tarih_n"]).mean())
    aE, aH, aR = A["E eski referans"], A["H haftalik mum"], A["R gercek tarih"]
    g4a = float((aE != aH).sum() / max(1, aE.sum())); g4b = [M[("H haftalik mum", d)][0] / M[("E eski referans", d)][0] - 1 for d in range(4)]
    G_ = {"G1 yayimlanmadan kullanilan": (g1 == 0 and len(ku) > 1000, f"{g1} / {len(ku)} sirket-donem"), "G2 gercek tarih payi": (pay >= 0.90, f"%{100 * pay:.1f}"),
          "G3 2023 dizini ayni": (g3 >= 0.99, f"%{100 * g3:.1f}"),
          "G4 haftalik mum etkisi": (g4a <= 0.01 and max(abs(x) for x in g4b) <= 0.05, f"AL gunu %{100 * g4a:.2f}; donemler " + " / ".join(f"{100 * x:+.1f}%" for x in g4b))}
    xv = xu.values.astype(float)
    L = ["GERCEK TARIHLI REFERANS (25 Ara 2026). 5 hisse, faizsiz, spread dahil, %d kosu ortancasi." % kosu] + blg + [
        "gercek tarih payi, yil yil: " + ", ".join(f"{a} %{100 * b:.0f}" for a, b in yy.items()),
        f"bilanco eski kurala gore kac gun ERKEN ogreniliyor: ortanca {np.median(erken):.0f}, %10-%90 {np.percentile(erken, 10):.0f}..{np.percentile(erken, 90):.0f}; eski kuraldan gec olan %{100 * (erken < 0).mean():.1f}",
        f"AL gunleri: E {aE.sum()}, R {aR.sum()}, ortak {(aE & aR).sum()}",
        "getiri (en kotu) | en buyuk dusus | nakit | islem | stopla biten | ilk 20 gun ort. | 20 gun sonra zararda | kazanan | tutma gunu", ""]
    for dn, (dad, d0, d1) in enumerate(_DONEMLER):
        L.append(f"== {dad}")
        for ad in V:
            q = M[(ad, dn)]
            L.append(f"  {ad:18s} x{q[0]:6.2f} (x{min(a[0] for a in res[(ad, dn)]):5.2f}) | %{100 * q[1]:.0f} | %{100 * q[2]:.0f} | {q[3]:.0f} | %{100 * q[4]:.0f} | {q[5]:+.1f} | %{100 * q[7]:.0f} | %{100 * q[6]:.0f} | {q[8]:.0f}")
        mm = np.where((idx >= pd.Timestamp(d0)) & (idx <= pd.Timestamp(d1)))[0]
        L.append(f"  BIST100 x{xv[mm[-1]] / xv[mm[0]]:.2f}")
    # --- cikis nedenleri
    L += ["", "Cikis nedenleri (kesintisiz 2015-2026, butun kosular, islem payi):"]
    T["nd"] = T["neden"].astype(str).str.replace(r"\s*\[.*", "", regex=True).str[:28]
    for v_ in ("E", "R"):
        z = T[T["varyant"] == v_]; L.append(f"  {v_}: " + ", ".join(f"{a} %{100 * b:.0f}" for a, b in z["nd"].value_counts(normalize=True).head(8).items()))
    # --- %25'ten fazla degisen donem
    for dn, (dad, d0, d1) in enumerate(_DONEMLER[:4]):
        f = M[("R gercek tarih", dn)][0] / M[("E eski referans", dn)][0] - 1
        if abs(f) > 0.25:
            L += ["", f"{dad}: R / E {100 * f:+.0f}% (> %25). En cok fark yaratan hisseler (kosu basina ortalama toplam islem getirisi, puan; R - E):"]
            z = T[(T["giris"] >= pd.Timestamp(d0)) & (T["giris"] <= pd.Timestamp(d1))]
            p_ = z.pivot_table(index="t", columns="varyant", values="getiri", aggfunc="sum").fillna(0) / kosu
            p_ = p_.reindex(columns=["E", "R"]).fillna(0); p_["f"] = p_["R"] - p_["E"]; s_ = p_["f"].sort_values()
            L.append("  R lehine: " + ", ".join(f"{t} {x:+.0f}" for t, x in s_.iloc[::-1].head(8).items())); L.append("  E lehine: " + ", ".join(f"{t} {x:+.0f}" for t, x in s_.head(8).items()))
    gz = Y[Y["gercek"]]; gz = gz[pd.DatetimeIndex(gz["yayin_an"]).normalize() > pd.DatetimeIndex(gz["yayin_eski"])]
    oz = gz.groupby("t").size(); oz = set(oz[oz >= 8].index); zE = T[(T["varyant"] == "E")]; zo = zE[zE["t"].isin(oz)]
    L += ["", f"Eski testte yayimlanmadan bilinen bilanco: {len(gz)} sirket-donem, {gz['t'].nunique()} sirket. Surekli olanlar (ozel hesap donemi): {', '.join(sorted(oz))}.",
          f"  E'de bu sirketlerin islemleri: kosu basina {len(zo) / kosu:.1f} islem (toplam islemin %{100 * len(zo) / max(1, len(zE)):.1f}'i), ortalama getiri %{zo['getiri'].mean() if len(zo) else float('nan'):.1f}; digerleri %{zE[~zE['t'].isin(oz)]['getiri'].mean():.1f}"]
    L += ["", "GECERLILIK (getiriye bakilmaz):"] + [f"  {a}: {'TUTTU' if b else 'TUTMADI'} ({c})" for a, (b, c) in G_.items()]
    L.append("KARAR: " + ("R YENI REFERANS" if all(b for b, _ in G_.values()) else "REFERANS HENUZ GECERLI DEGIL (tutmayan sart duzeltilmeden devam yok)"))
    T.drop(columns=["nd"]).round(4).to_csv(R / "referans_islem.csv", index=False)
    txt = "\n".join(L); (R / "referans_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def referans_pay_test(kosu=200):
    """25 Ara. Referansin SANS PAYI (yalniz olcum; 'R yeni referans' kararini degistirmez, kabul/ret yok). E ve R, 200 kosu, sabit tohum.
    Neden: 30 kosuluk ortanca, veriye bir gun eklenince x57,7 -> x50,0 oynadi (kural ayni). Cikti: ortanca, %10-%90, 30 ve 200 kosuluk ortancanin
    ornekleme payi (bootstrap), ayni tohumda R'nin E'yi gectigi kosu orani."""
    global OLAY_EK
    import multiprocessing as mp, os
    from . import firsat_bt as _FB
    V = {}
    try:
        for ad, pit, mod in (("E eski referans", False, None), ("R gercek tarih", True, "cumartesi")):
            _FB.PIT = pit; OLAY_EK = (lambda O, G, m_=mod: yayin_gercek(O, G, m_)) if mod else None
            P_, SP, _ = _yt_panel(ha_hafta_duz=pit); V[ad] = (P_, SP, {}); print("panel", ad, flush=True)
    finally:
        _FB.PIT = False; OLAY_EK = None
    C = V["E eski referans"][0][1]; z = C.columns
    (i_, C_, S_, PC_, VR_, TK_, x_, m_), SP_, k_ = V["R gercek tarih"]
    V["R gercek tarih"] = ((i_, C.copy(), S_.reindex(columns=z).fillna("VERI YOK"), PC_.reindex(columns=z), VR_.reindex(columns=z).fillna(-1.0), TK_.reindex(columns=z).fillna(0), x_, m_), SP_.reindex(columns=z), k_)
    _TS.clear(); _TS.update({"V": V, "Cf": C.ffill(limit=10).values, "TOHUM": True})
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:   # map sirayi korur -> ayni k, ayni tohum
        son = dict(zip(isler, pool.map(_ts_is, isler, chunksize=8)))
    rg = np.random.default_rng(7); idx = V["R gercek tarih"][0][0]; xv = V["R gercek tarih"][0][6].values.astype(float)
    pay = lambda x, n: np.std([np.median(rg.choice(x, n)) for _ in range(2000)]) / np.median(x)
    L = [f"REFERANSIN SANS PAYI (25 Ara 2026). {kosu} kosu, sabit tohum. Yalniz olcum.",
         "ortanca (%10 - %90; en kotu) | ortanca en buyuk dusus | islem | stop | ilk 20 gun ort. | 20 gun sonra zararda | ortancanin sans payi 30 kosu / 200 kosu", ""]
    for dn, (dad, d0, d1) in enumerate(_DONEMLER):
        L.append(f"== {dad}"); K = {}
        for ad in V:
            q = np.array([son[(ad, dn, k)][2:] for k in range(kosu)], float); K[ad] = x = q[:, 0]; o = np.nanmedian(q, axis=0)
            L.append(f"  {ad:16s} x{np.median(x):6.2f} (x{np.percentile(x, 10):.2f} - x{np.percentile(x, 90):.2f}; x{x.min():.2f}) | %{100 * o[1]:.0f} | {o[3]:.0f} | %{100 * o[4]:.0f} | {o[5]:+.1f} | %{100 * o[6]:.0f} | +-%{100 * pay(x, 30):.0f} / +-%{100 * pay(x, 200):.0f}")
        e, r = K["E eski referans"], K["R gercek tarih"]; lf = np.log(r / e); mm = np.where((idx >= pd.Timestamp(d0)) & (idx <= pd.Timestamp(d1)))[0]; b = xv[mm[-1]] / xv[mm[0]]
        L.append(f"  ayni tohumda R > E: kosularin %{100 * (r > e).mean():.0f}'i; ortanca R/E {np.exp(np.median(lf)):.2f} | BIST100 x{b:.2f}; endeksi gecen kosu E %{100 * (e > b).mean():.0f}, R %{100 * (r > b).mean():.0f}")
    txt = "\n".join(L); (R / "referans_pay_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def _on_is(a):
    ad, k = a
    (idx, C, S, PC, VR, TK, xu, m3), SP, kw = _TS["V"][ad]; m = idx >= pd.Timestamp("2015-01-01")
    if "kendi_bilanco" in kw:
        kw = {**kw, "kendi_bilanco": tuple(x_[m] for x_ in kw["kendi_bilanco"])}
    sr = np.random.default_rng([31, k]).random(C[m].shape)
    _e, T, _x = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=sr, spread=SP[m], **{**_CANLI2, **kw})
    return T.assign(kosu=k, varyant=ad)


def onarim_test(kosu=200):
    """25 Ara ogle. Gercek tarihli referans (R), 200 kosu, sabit tohum. Hepsi kosmadan ONCE yazildi.
    OLCUM 1, ilk 20 islem gunu: alinan = borsa + (uygun - borsa) + (AL - uygun) + (alinan - AL). Uygun: karar gunu BEKLE TEKNIK + likit. Geri alimlar haric.
      2025-26 ile 2015-24 ortalamasi farkinin yarisindan fazlasini tasiyan parca kaynaktir; hicbiri tasimiyorsa ya da ay bootstrap %90 araligi sifiri iceriyorsa BELIRSIZ.
      Saglama: alinan - AL +-1 puan icinde.
    OLCUM 2, satistan sonraki 60 islem gunu, BIST100'e gore, cikis nedenine gore; 'bilanco bozuldu' ikiye ayrilir: sirketin yeni bilancosu var / yok.
    TEST K (tek degisiklik): 'bilanco bozuldu' satisi yalniz sirket alistan sonra KENDI yeni bilancosunu acikladiysa (kotu surpriz dahil); bilanco >200 gun eskiyse yine satilir.
      Gerekce: sira, sirketin bilancosu degismeden de (baskalari aciklayinca, fiyat yukselince) 0,60 altina iner; bu bozulma degildir. Karsi gorus: goreli ucuzluk/kalite
      kaybi da bilgidir. KABUL (GETIRI yolu): dort donemin her birinde ortanca >= R ve 2015-2026 >= x1,10 R. KORUMA yolu: dusus <= 0,75, toplam >= 0,95, her donem >= 0,90.
      Aksi RET. Esik aranmaz, ikinci surum denenmez."""
    global OLAY_EK
    import multiprocessing as mp, os
    from . import firsat_bt as _FB
    try:
        _FB.PIT = True; OLAY_EK = lambda O, G: yayin_gercek(O, G, "cumartesi")
        P_, SP, _ = _yt_panel(ha_hafta_duz=True)
    finally:
        _FB.PIT = False; OLAY_EK = None
    idx, C, S, PC, VR, TK, xu, m3 = P_; al_ = lambda a: pd.DataFrame(EKSTRA[a]).reindex(index=idx, columns=C.columns).values.astype(float)
    BD, ES, LK = al_("BD"), np.nan_to_num(al_("ES"), nan=1.0), np.nan_to_num(al_("LK")) > 0
    V = {"R": (P_, SP, {}), "K": (P_, SP, {"kendi_bilanco": (BD, ES)})}; Cf = C.ffill(limit=10).values
    _TS.clear(); _TS.update({"V": V, "Cf": Cf, "TOHUM": True})
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        son = dict(zip(isler, pool.map(_ts_is, isler, chunksize=8)))
        T = pd.concat(pool.map(_on_is, [(ad, k) for ad in V for k in range(kosu)], chunksize=4), ignore_index=True)
    xv = xu.values.astype(float); Sv = S.values.astype(str); L = [f"KAYIP NEREDE + KENDI BILANCOSU TESTI (25 Ara 2026). Gercek tarihli referans, {kosu} kosu.", ""]
    # ---- test K
    M = {}
    L.append("TEST K | ortanca (%10-%90) | dusus | nakit | islem | stop | ilk20 | zararda | kazanan | tutma")
    for dn, (dad, d0, d1) in enumerate(_DONEMLER):
        L.append(f"== {dad}"); X = {}
        for ad in V:
            q = np.array([son[(ad, dn, k)][2:] for k in range(kosu)], float); M[(ad, dn)] = o = np.nanmedian(q, axis=0); X[ad] = q[:, 0]
            L.append(f"  {ad} x{o[0]:.2f} (x{np.percentile(q[:, 0], 10):.2f}-x{np.percentile(q[:, 0], 90):.2f}; en kotu x{q[:, 0].min():.2f}) | %{100 * o[1]:.0f} | %{100 * o[2]:.0f} | {o[3]:.0f} | %{100 * o[4]:.0f} | {o[5]:+.1f} | %{100 * o[6]:.0f} | %{100 * o[7]:.0f} | {o[8]:.0f}")
        mm = np.where((idx >= pd.Timestamp(d0)) & (idx <= pd.Timestamp(d1)))[0]
        L.append(f"  K/R {M[('K', dn)][0] / M[('R', dn)][0]:.2f}; ayni tohumda K > R kosularin %{100 * (X['K'] > X['R']).mean():.0f}'i | BIST100 x{xv[mm[-1]] / xv[mm[0]]:.2f}")
    o = [M[("K", d)][0] / M[("R", d)][0] for d in range(5)]; dd = M[("K", 4)][1] / M[("R", 4)][1]
    g = all(x >= 1 for x in o[:4]) and o[4] >= 1.10; kr = dd <= 0.75 and o[4] >= 0.95 and all(x >= 0.90 for x in o[:4])
    L += [f"KARAR K: {'KABUL (GETIRI)' if g else 'KABUL (KORUMA)' if kr else 'RET'} (dusus orani {dd:.2f})", ""]
    # ---- olcum 2
    T["ig"] = idx.searchsorted(pd.DatetimeIndex(T.giris)); T["ic"] = idx.searchsorted(pd.DatetimeIndex(T.cikis)); T["j"] = C.columns.get_indexer(T.t)
    T["nd"] = T.neden.astype(str)
    bb = T.nd == "bilanco bozuldu"; kr_ = (T.ic.values - 1).clip(0)
    yeni = BD[kr_, T.j] > BD[T.ig, T.j]; eski = ES[kr_, T.j] > 0
    T.loc[bb, "nd"] = np.where(eski[bb], "bozuldu: eski/puansiz", np.where(yeni[bb], "bozuldu: yeni bilanco VAR", "bozuldu: yeni bilanco YOK"))
    def ileri(i, j, n):
        ok = i + n < len(idx); i2 = np.where(ok, i + n, 0); return np.where(ok, 100 * (Cf[i2, j] / Cf[i, j] - 1), np.nan), np.where(ok, 100 * (xv[i2] / xv[i] - 1), np.nan)
    h, x = ileri(T.ic.values, T.j.values, 60); T["s60"] = h - x
    T["dn"] = np.select([T.cikis < "2018", T.cikis < "2021", T.cikis < "2025"], [0, 1, 2], 3)
    L.append("OLCUM 2 (R): cikis nedeni | islem/kosu | islem getirisi ort | satistan sonra 60 gun, BIST100'e gore ort / ortanca | donem donem ort (2015-17, 18-20, 21-24, 25-26)")
    for nd, z in T[T.varyant == "R"].groupby("nd"):
        L.append(f"  {nd:28s} {len(z) / kosu:5.1f} | {z.getiri.mean():+6.1f} | {z.s60.mean():+5.1f} / {z.s60.median():+5.1f} | " + ", ".join(f"{z.s60[z.dn == q].mean():+.1f}" for q in range(4)) + f" | farkli hisse-gun {z.drop_duplicates(['t', 'cikis']).shape[0]}")
    # ---- olcum 1
    z = T[(T.varyant == "R") & (T.ig > 0)].copy(); kg = z.ig.values - 1
    z = z[np.isin(Sv[kg, z.j.values], ["AL cift tik", "AL tek tik"])]
    u20 = np.full(C.shape, np.nan); u20[:-20] = 100 * (Cf[20:] / Cf[:-20] - 1); x20 = np.full(len(idx), np.nan); x20[:-20] = 100 * (xv[20:] / xv[:-20] - 1)
    A_ = np.isin(Sv, ["AL cift tik", "AL tek tik"]); U_ = (Sv == "BEKLE TEKNIK") & LK
    ort = {}
    for i in np.unique(z.ig):
        ort[i] = (x20[i], np.nanmean(u20[i][U_[i - 1]]) if np.isfinite(u20[i][U_[i - 1]]).sum() >= 3 else np.nan, np.nanmean(u20[i][A_[i - 1]]) if np.isfinite(u20[i][A_[i - 1]]).any() else np.nan)
    q = np.array([ort[i] for i in z.ig]); z["B"], z["U"], z["A"] = q[:, 0], q[:, 1] - q[:, 0], q[:, 2] - q[:, 1]; z["Se"] = u20[z.ig.values, z.j.values] - q[:, 2]; z["top"] = u20[z.ig.values, z.j.values]
    n0 = len(z); z = z.dropna(subset=["B", "U", "A", "Se"]); z["dn"] = np.select([z.giris < "2018", z.giris < "2021", z.giris < "2025"], [0, 1, 2], 3); z["ay"] = pd.DatetimeIndex(z.giris).to_period("M").astype(str)
    KL = ["top", "B", "U", "A", "Se"]; L += ["", f"OLCUM 1: ilk 20 gun (olculen alis %{100 * len(z) / n0:.0f}). toplam = borsa + (uygun-borsa) + (AL-uygun) + (alinan-AL)"]
    for dn in range(4):
        L.append(f"  {_DONEMLER[dn][0]}: " + " | ".join(f"{a} {z.loc[z.dn == dn, c].mean():+.1f}" for a, c in zip(["toplam", "borsa", "uygun", "teknik AL", "secilen"], KL)) + f" | {z[z.dn == dn].ay.nunique()} ay")
    ag = z.groupby(["ay", z.dn == 3])[KL].agg("sum"); ag["n"] = z.groupby(["ay", z.dn == 3]).size(); ag = ag.reset_index(level=1); ag.columns = ["yeni"] + KL + ["n"]; rg = np.random.default_rng(5)
    a0, a1 = ag[~ag.yeni][KL + ["n"]].values, ag[ag.yeni][KL + ["n"]].values; f_ = lambda w: w[:, :5].sum(0) / w[:, 5].sum(); fark = f_(a1) - f_(a0)
    bs = np.array([f_(a1[rg.integers(0, len(a1), len(a1))]) - f_(a0[rg.integers(0, len(a0), len(a0))]) for _ in range(3000)]); lo, hi = np.percentile(bs, [5, 95], axis=0)
    L.append("  2025-26 eksi 2015-24: " + " | ".join(f"{a} {fark[i]:+.1f} [{lo[i]:+.1f}..{hi[i]:+.1f}]" for i, a in enumerate(["toplam", "borsa", "uygun", "teknik AL", "secilen"])))
    kay = [a for i, a in enumerate(["borsa", "uygun", "teknik AL", "secilen"], 1) if fark[0] < 0 and fark[i] / fark[0] > 0.5 and hi[i] < 0]
    L.append("  KAYNAK: " + (", ".join(kay) if kay else "BELIRSIZ") + f" | saglama (alinan - AL) {z.Se.mean():+.2f}")
    T.drop(columns=["ig", "ic", "j", "dn"]).round(3).query("kosu < 30").to_csv(R / "onarim_islem.csv", index=False)
    txt = "\n".join(L); (R / "onarim_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def parca_test(kosu=200):
    """25 Ara. PARCA DENETIMI, gercek tarihli referansta. Bugunku kurallar hatali eski tabanda kabul edilmisti; her parca TEK TEK cikarilir. Esik aranmaz, birlesim denenmez.
      P1 zarar stopu yok | P2 takip eden stop yok | P3 kar al yok | P4 bilanco cikisi yok | P5 teknik (faz) yok | P6 stop sonrasi yer tutma yok | P7 rejim yok (c1 hep 35)
    CIKARMA KABUL: dort donemin her birinde ortanca >= R ve toplam >= x1,10 R ve ayni tohumda kosularin >= %75'inde R'den iyi (7 deneme oldugu icin ek sart).
      KORUMA: dusus <= 0,75, toplam >= 0,95, her donem >= 0,90. PARCA GEREKLI: cikarinca toplam <= 0,90 ve en az 3 donemde kotu. Digerleri: KATKISI KANITSIZ (degisiklik yok)."""
    global OLAY_EK
    import multiprocessing as mp, os
    from . import firsat_bt as _FB
    try:
        _FB.PIT = True; OLAY_EK = lambda O, G: yayin_gercek(O, G, "cumartesi")
        P_, SP, _ = _yt_panel(ha_hafta_duz=True)
    finally:
        _FB.PIT = False; OLAY_EK = None
    idx, C, S, PC, VR, TK, xu, m3 = P_
    LK = np.nan_to_num(pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=C.columns).values.astype(float)) > 0
    Sf = S.mask((S == "BEKLE TEKNIK") & LK, "AL tek tik"); S35 = HAM35["P"][0].reindex(index=idx, columns=C.columns)
    s_ = lambda X: (idx, C, X, PC, VR, TK, xu, m3); VR0 = VR.clip(lower=0.0)
    V = {"R bugunku kural": (P_, SP, {}), "P1 zarar stopu yok": (P_, SP, {"ek_stop": None, "geri_gir": None, "slot_tut": False}), "P2 takip stop yok": (P_, SP, {"iz": None}),
         "P3 kar al yok": (P_, SP, {"karal": 1000}), "P4 bilanco cikisi yok": ((idx, C, S, PC, VR0, TK, xu, m3), SP, {}), "P5 teknik yok": (s_(Sf), SP, {}),
         "P6 yer tutma yok": (P_, SP, {"slot_tut": False}), "P7 rejim yok (35)": (s_(S35), SP, {})}
    _TS.clear(); _TS.update({"V": V, "Cf": C.ffill(limit=10).values, "TOHUM": True})
    isler = [(ad, dn, k) for ad in V for dn in range(len(_DONEMLER)) for k in range(kosu)]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        son = dict(zip(isler, pool.map(_ts_is, isler, chunksize=8)))
    Q = {(ad, dn): np.array([son[(ad, dn, k)][2:] for k in range(kosu)], float) for ad in V for dn in range(5)}; M = {a: np.nanmedian(q, axis=0) for a, q in Q.items()}
    xv = xu.values.astype(float); L = [f"PARCA DENETIMI (25 Ara 2026). Gercek tarihli referans, {kosu} kosu.", "ortanca (%10-%90; en kotu) | dusus | nakit | islem | stop | ilk20 | zararda | kazanan | tutma | ayni tohumda R'den iyi", ""]
    for dn, (dad, d0, d1) in enumerate(_DONEMLER):
        mm = np.where((idx >= pd.Timestamp(d0)) & (idx <= pd.Timestamp(d1)))[0]; L.append(f"== {dad} (BIST100 x{xv[mm[-1]] / xv[mm[0]]:.2f})")
        for ad in V:
            q, o = Q[(ad, dn)][:, 0], M[(ad, dn)]
            L.append(f"  {ad:22s} x{o[0]:6.2f} (x{np.percentile(q, 10):.2f}-x{np.percentile(q, 90):.2f}; x{q.min():.2f}) | %{100 * o[1]:.0f} | %{100 * o[2]:.0f} | {o[3]:.0f} | %{100 * o[4]:.0f} | {o[5]:+.1f} | %{100 * o[6]:.0f} | %{100 * o[7]:.0f} | {o[8]:.0f} | %{100 * (q > Q[('R bugunku kural', dn)][:, 0]).mean():.0f}")
    L += ["", "KARAR (oran: parca cikinca / bugunku kural; dort donem, toplam, dusus):"]
    for ad in list(V)[1:]:
        o = [M[(ad, d)][0] / M[("R bugunku kural", d)][0] for d in range(5)]; dd = M[(ad, 4)][1] / M[("R bugunku kural", 4)][1]; w = (Q[(ad, 4)][:, 0] > Q[("R bugunku kural", 4)][:, 0]).mean()
        k = "CIKARMA KABUL" if min(o[:4]) >= 1 and o[4] >= 1.10 and w >= 0.75 else "CIKARMA KABUL (KORUMA)" if dd <= 0.75 and o[4] >= 0.95 and min(o[:4]) >= 0.90 else \
            "PARCA GEREKLI" if o[4] <= 0.90 and sum(x < 1 for x in o[:4]) >= 3 else "KATKISI KANITSIZ"
        L.append(f"  {ad:22s} " + " / ".join(f"{x:.2f}" for x in o[:4]) + f" | {o[4]:.2f} | {dd:.2f} | {k}")
    txt = "\n".join(L); (R / "parca_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def _kk_is(a):
    ad, dn, k = a
    (idx, C, S, PC, VR, TK, xu, m3), SP, kw = _TS["V"][ad.rstrip("*")]; _, b0, b1 = _DONEMLER[dn]
    m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)); o = int(np.argmax(m)); sr = np.random.default_rng([31, k]).random(C[m].shape); kay = []
    e, T, poz = sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=sr, spread=SP[m], ka_kayit=kay, **{**_CANLI2, **kw})
    v = e["deger"].values.astype(float); dd = v / np.maximum.accumulate(v) - 1; i1 = int(dd.argmin()); i0 = int(v[:i1 + 1].argmax()); g = np.where(v[i1:] >= v[i0])[0]
    K_ = pd.DataFrame(kay, columns=["i", "j", "ia", "v3", "bs", "p", "gf", "tut"]); K_ = K_.astype({"i": int, "j": int, "ia": int, "v3": float, "bs": bool, "p": float, "gf": float, "tut": bool}); K_[["i", "ia"]] += o; ix = e.index
    acik = pd.DataFrame([(t, gt, pd.NaT, gf, np.nan, np.nan, "acik") for t, (_a, gf, gt) in poz.items()], columns=T.columns)
    return {"ad": ad, "dn": dn, "k": k, "W": v[-1] / v[0], "dd": -dd.min(), "ddt": (ix[i0], ix[i1], ix[i1 + int(g[0])] if len(g) else pd.NaT), "yat": 1 - float((e["nakit"].values / v).mean()),
            "az": float((e["hisse"].values < 2).mean()), "T": pd.concat([T, acik], ignore_index=True).astype({"gf": float, "cf": float, "getiri": float}).assign(k=k, dn=dn), "K": K_.assign(k=k, dn=dn), "v": v if dn == 4 else None,
            "yil": pd.Series(v, ix).groupby(ix.year).last() if dn == 4 else None}


def kosullu_kar_test(kosu=200):
    """25 Ara. KOSULLU KAR ALMA (iki yapay zekanin ortak karari; kural ve sartlar IKARUS_ikinci_gorus_ve_siradaki_test'te sonuctan ONCE sabitlendi).
      R0: sabahki referans (gercek KAP tarihi). R: R0 + TMS 29 ceyrek/yil birim duzeltmesi + bankalarin TUFE'ye bolunmemesi (YENI REFERANS). D: R + tek degisiklik:
      tek aktif satis nedeni P >= 90 ise ve v3 sirasi >= 0,80 ise o kapanista satma; her kapanis yeniden bakilir. Baska neden varsa referans aynen.
    KABUL (ucu de, yuvarlamadan): dort donemin her birinde medyan(W_D)/medyan(W_R) >= 1,00; kesintisiz >= 1,10; 200 ciftin >= 150'sinde W_D > W_R (esitlik sayilmaz).
    Baska varyant, komsu esik ve koruma yolu YOK."""
    global OLAY_EK
    import multiprocessing as mp, os
    from . import firsat_bt as _FB, temel as _T
    PN, EK = {}, {}
    try:
        for ad, duz in (("R0", False), ("R", True)):
            _T.BANKA_HAM_KULLAN = duz; B.BIRIM_DUZ = duz; _FB.PIT = True; OLAY_EK = lambda O, G: yayin_gercek(O, G, "cumartesi")
            P_, SP, _ = _yt_panel(ha_hafta_duz=True); PN[ad] = (P_, SP); EK[ad] = {a: pd.DataFrame(EKSTRA[a]) for a in ("BD", "LK")}; print("panel", ad, flush=True)
    finally:
        _T.BANKA_HAM_KULLAN = False; B.BIRIM_DUZ = False; _FB.PIT = False; OLAY_EK = None
    (idx, C, S, PC, VR, TK, xu, m3), SP = PN["R"]; z = C.columns; (i0_, C0, S0, PC0, VR0, TK0, x0, m0), SP0 = PN["R0"]
    P0 = (idx, C, S0.reindex(columns=z).fillna("VERI YOK"), PC0.reindex(columns=z), VR0.reindex(columns=z).fillna(-1.0), TK0.reindex(columns=z).fillna(0), x0, m0)
    V = {"R0": (P0, SP, {}), "R": ((idx, C, S, PC, VR, TK, xu, m3), SP, {}), "D": ((idx, C, S, PC, VR, TK, xu, m3), SP, {"kosullu_ka": 0.80})}
    _TS.clear(); _TS.update({"V": V}); isler = [(ad, dn, k) for ad in V for dn in range(5) for k in range(kosu)] + [("R*", 4, k) for k in range(min(kosu, 40))]
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        Q = {(q["ad"], q["dn"], q["k"]): q for q in pool.imap_unordered(_kk_is, isler, chunksize=4)}
    al = lambda ad, dn, a: np.array([Q[(ad, dn, k)][a] for k in range(kosu)], float); xv = xu.values.astype(float); Cf = C.ffill(limit=10).values; Sv = S.values.astype(str); VRv = VR.values.astype(float)
    BD = EK["R"]["BD"].reindex(index=idx, columns=z).values.astype(float); LK = EK["R"]["LK"].reindex(index=idx, columns=z).fillna(0).values > 0
    L = [f"KOSULLU KAR ALMA (25 Ara 2026). {kosu} eslenmis kosu, 5 hisse, faizsiz nakit. Veri sonu {idx[-1]:%Y-%m-%d}, {len(z)} hisse.", ""]
    don = lambda i: np.select([idx[i] < pd.Timestamp("2018"), idx[i] < pd.Timestamp("2021"), idx[i] < pd.Timestamp("2025")], [0, 1, 2], 3); DN = [d_[0] for d_ in _DONEMLER]; med = np.median
    # 1 sonuc
    L.append("1) SONUC  donem | R0 ortanca | R ortanca (%10-%90; en kotu) | D ortanca (%10-%90; en kotu) | D/R | D kazandi/esit/kaybetti | eslenmis oran ortanca (%10-%90) | BIST100"); O = []
    for dn, (dad, b0, b1) in enumerate(_DONEMLER):
        r, d_, r0 = al("R", dn, "W"), al("D", dn, "W"), al("R0", dn, "W"); O.append(med(d_) / med(r)); e = d_ / r; mm = np.where((idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)))[0]; f = lambda x: f"x{med(x):.3f} (x{np.percentile(x, 10):.2f}-x{np.percentile(x, 90):.2f}; x{x.min():.2f})"
        L.append(f"  {dad:10s} | x{med(r0):.2f} | {f(r)} | {f(d_)} | {O[-1]:.4f} | {(d_ > r).sum()}/{(d_ == r).sum()}/{(d_ < r).sum()} | {med(e):.3f} ({np.percentile(e, 10):.2f}-{np.percentile(e, 90):.2f}) | x{xv[mm[-1]] / xv[mm[0]]:.2f}; endeksi gecen R %{100 * (r > xv[mm[-1]] / xv[mm[0]]).mean():.0f}, D %{100 * (d_ > xv[mm[-1]] / xv[mm[0]]).mean():.0f}")
    r, d_ = al("R", 4, "W"), al("D", 4, "W"); rg = np.random.default_rng(11); bi = rg.integers(0, kosu, (5000, kosu)); bo = np.median(d_[bi], 1) / np.median(r[bi], 1); bw = (d_ > r)[bi].mean(1)
    L.append(f"  kura belirsizligi (200 cift yeniden orneklendi, %90): toplam oran {np.percentile(bo, 5):.3f}-{np.percentile(bo, 95):.3f}; ustunluk payi %{100 * np.percentile(bw, 5):.0f}-%{100 * np.percentile(bw, 95):.0f}")
    g = [min(O[:4]) >= 1.0, O[4] >= 1.10, (d_ > r).sum() >= 0.75 * kosu]
    L += [f"  SART 1 dort donem >= 1,00: {'GECTI' if g[0] else 'KALDI'} | SART 2 toplam >= 1,10: {'GECTI' if g[1] else 'KALDI'} | SART 3 >= 150/200: {'GECTI' if g[2] else 'KALDI'} | KARAR: {'KABUL' if all(g) else 'RET'}", ""]
    (R / "kosullu_sonuc.txt").write_text("\n".join(L), encoding="utf-8")   # rapor kismi hata verirse ana sonuc kaybolmasin
    # 2 dogrulama
    n_ = min(kosu, 40); oz = sum(np.array_equal(Q[("R", 4, k)]["v"], Q[("R*", 4, k)]["v"]) and Q[("R", 4, k)]["T"].equals(Q[("R*", 4, k)]["T"]) for k in range(n_)); uy, fk = 0, 0
    for k in range(kosu):
        a, b = Q[("R", 4, k)]["v"], Q[("D", 4, k)]["v"]; w = np.where(a != b)[0]
        if len(w) == 0:
            continue
        fk += 1; o = int(np.argmax(idx >= pd.Timestamp("2015-01-01"))); h = Q[("D", 4, k)]["K"]; h = h[h.tut]; uy += len(h) > 0 and h.i.min() < o + w[0]
    Y = YAYIN_BILGI["cumartesi"]; ger = {(t, int(q[:4]) * 12 + int(q[5:])): bool(x) for t, q, x in zip(Y.t, Y.donem, Y.gercek)}
    TR = pd.concat([Q[("R", 4, k)]["T"] for k in range(kosu)], ignore_index=True); TD = pd.concat([Q[("D", 4, k)]["T"] for k in range(kosu)], ignore_index=True)
    for X in (TR, TD):
        X["ig"] = idx.searchsorted(pd.DatetimeIndex(X.giris)); X["j"] = z.get_indexer(X.t); X["ic"] = [idx.searchsorted(c) if c == c else -1 for c in X.cikis]
    gx = np.array([ger.get((t, int(BD[i - 1, j])) if BD[i - 1, j] == BD[i - 1, j] else None, None) for t, i, j in zip(TR.t, TR.ig, TR.j)], dtype=object)
    L += ["2) DOGRULAMA", f"  ozdes referans: {oz}/{n_} kosuda gunluk deger ve islemler birebir ayni | ilk ayrisma: ayrisan {fk} kosunun {uy}'inde neden korunmus P satisi",
          f"  gercek yayin gunu bilinmeyen bilancoyla yapilan alis (R): %{100 * np.mean([x is False for x in gx]):.1f} (eski 75/100 gun kurali)", f"  P satislarinda 0,80 tarafi: asagida (R0 ile R karsilastirmasi)"]
    KR = pd.concat([Q[("R", 4, k)]["K"] for k in range(kosu)], ignore_index=True); KD = pd.concat([Q[("D", 4, k)]["K"] for k in range(kosu)], ignore_index=True); v0 = P0[4].values.astype(float)
    KR["v0"] = v0[KR.i, KR.j]; tek = KR[~KR.bs].copy(); ta = (tek.v0 >= .8) != (tek.v3 >= .8); L.append(f"  tek nedenli P satislarinin %{100 * ta.mean():.1f}'inde duzeltme 0,80 tarafini degistirdi ({tek[ta].drop_duplicates(['i', 'j']).shape[0]} / {tek.drop_duplicates(['i', 'j']).shape[0]} ayri hisse-gun); AL gunleri R0 {np.isin(P0[2].values.astype(str), ['AL cift tik', 'AL tek tik']).sum()}, R {np.isin(Sv, ['AL cift tik', 'AL tek tik']).sum()}, ortak {(np.isin(P0[2].values.astype(str), ['AL cift tik', 'AL tek tik']) & np.isin(Sv, ['AL cift tik', 'AL tek tik'])).sum()}")
    (R / "kosullu_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    # 3 etki alani
    def geri(X):
        st = {}; out = []
        for q in X.sort_values(["k", "ig"]).itertuples():
            c = st.get((q.k, q.t)); out.append((q.Index, not (Sv[q.ig - 1, q.j] in ("AL cift tik", "AL tek tik")) or (c is not None and (idx[q.ig - 1] - idx[c]).days <= 120)))
            if str(q.neden).startswith("STOP"):
                st[(q.k, q.t)] = q.ic
        return pd.Series(dict(out))
    TR["geri"] = geri(TR); TD["geri"] = geri(TD); KR["dn"] = don(KR.i.values); KD["dn"] = don(KD.i.values); gm = {(q.k, q.ig, q.j): q.geri for q in TR.itertuples()}
    KR["geri"] = [gm.get((q.k, q.ia, q.j), False) for q in KR.itertuples()]; KR["yeni"] = BD[KR.i, KR.j] > BD[(KR.ia - 1).clip(lower=0), KR.j]; KR["ay"] = idx[KR.i].to_period("M").astype(str)
    L += ["", "3) ETKI ALANI: R'de P >= 90 kararlari (kesintisiz, kosu basina; parantez = ayri sirket / karar gunu / ay)"]
    for dn in range(5):
        x = KR if dn == 4 else KR[KR.dn == dn]; t_ = x[~x.bs]; h = t_[t_.v3 >= .8]; u = lambda w: f"({w.j.nunique()}/{w.i.nunique()}/{w.ay.nunique()})"; pc = lambda w: f"%{100 * w.mean():.0f}" if len(w) else "-"
        L.append(f"  {DN[dn]:10s} P karari {len(x) / kosu:.1f}; baska neden de var {x.bs.sum() / kosu:.2f}; tek neden {len(t_) / kosu:.1f} {u(t_)}; korunacak (v3>=0,80) {len(h) / kosu:.1f} {u(h)} = {pc(t_.v3 >= .8)}; korunanlarda alistan sonra yeni rapor VAR {pc(h.yeni)}, YOK {pc(~h.yeni.astype(bool))}; stop sonrasi geri alim {pc(h.geri)}; zararda olan P satisi {pc(t_.p < t_.gf)}; sirasi gecersiz {int((t_.v3 < 0).sum())}")
    (R / "kosullu_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    # 4 ayrim
    x60 = np.full(len(idx), np.nan); x60[:-60] = 100 * (xv[60:] / xv[:-60] - 1); L += ["", "4) PUAN AYIRDI MI: R'de tek nedenli P satisindan (fiili satis kapanisi) sonraki 60 seans, BIST100'e gore puan. once hisse-gun, sonra gun, sonra ay esit agirlik", "   F60: AYRISTIRILAMADI (nakit ortak havuzda; hayali sonraki hisse atanmadi)"]
    e = tek.drop_duplicates(["i", "j"]).copy(); e["s"] = e.i + 1; e["ay"] = idx[e.i].to_period("M"); e["dn"] = don(e.i.values); ok = e.s + 60 < len(idx); eksik = int((~ok).sum()); e = e[ok]; e["f"] = 100 * (Cf[e.s + 60, e.j] / Cf[e.s, e.j] - 1) - x60[e.s]; kap = int(e.f.isna().sum()); e = e.dropna(subset=["f"]); e["ust"] = e.v3 >= .8
    ayo = lambda w: w.groupby(["ay", "i"]).f.mean().groupby("ay").mean(); L.append(f"   60 seansi dolmamis {eksik}, fiyati kesilen/askida {kap} hisse-gun disarida")
    for ad, w in (("v3>=0,80", e[e.ust]), ("0,60-0,80", e[~e.ust])):
        a = ayo(w); s_ = w.groupby("j").f.mean(); en = z[s_.idxmax()]; w2 = w[w.j != s_.idxmax()]; L.append(f"   {ad:9s} n {len(w)} hisse-gun, {w.j.nunique()} sirket, {len(a)} ay | aylik ort {a.mean():+.1f}, ham ort {w.f.mean():+.1f}, ortanca {w.f.median():+.1f}, %10/%90 {w.f.quantile(.1):+.0f}/{w.f.quantile(.9):+.0f} | donemler (aylik) " + " / ".join(f"{ayo(w[w.dn == q]).mean():+.1f}" for q in range(4)) + f" | en iyi sirket ({en}) haric {ayo(w2).mean():+.1f}, en iyi ay haric {a.drop(a.idxmax()).mean():+.1f}")
    a, b = ayo(e[e.ust]), ayo(e[~e.ust]); f_ = (a - b).dropna(); L.append(f"   ust - alt: aylik ortalamalarin farki {a.mean() - b.mean():+.1f}; ikisinin birlikte oldugu {len(f_)} ayda {f_.mean():+.1f} (Newey-West 3 ay t {_nw_t(f_.values, 3):.1f})")
    (R / "kosullu_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    # 5 korunan pozisyonlar
    h = KD[KD.tut].groupby(["k", "j", "ia"]).agg(ilk=("i", "min"), gun=("i", "size")).reset_index(); TD["key"] = list(zip(TD.k, TD.j, TD.ig)); tm = TD.set_index("key"); h["cik"] = [tm.at[(q.k, q.j, q.ia), "ic"] if (q.k, q.j, q.ia) in tm.index else -1 for q in h.itertuples()]; h["nd"] = [tm.at[(q.k, q.j, q.ia), "neden"] if (q.k, q.j, q.ia) in tm.index else "?" for q in h.itertuples()]
    h["dn"] = don(h.ilk.values); c = h[h.cik > 0].copy(); c["ek"] = c.cik - c.ilk - 1; c["get"] = 100 * (Cf[c.cik, c.j] / Cf[c.ilk + 1, c.j] - 1); c["gx"] = c["get"] - 100 * (xv[c.cik] / xv[c.ilk + 1] - 1)
    L += ["", "5) KORUNAN POZISYONLAR (D, kesintisiz; ilk korunma ertesi kapanistan gercek cikisa)"]
    for dn in range(5):
        w = c if dn == 4 else c[c.dn == dn]
        L.append(f"  {DN[dn]:10s} kosu basina {len(w) / kosu:.1f} ({w.j.nunique()} sirket) | ek sure ort {w.ek.mean():.0f} / ortanca {w.ek.median():.0f} seans | ek getiri ort {w['get'].mean():+.1f}, ortanca {w['get'].median():+.1f}; BIST100'e gore ort {w.gx.mean():+.1f}, ortanca {w.gx.median():+.1f} | sonraki cikis: " + ", ".join(f"{n} %{100 * p:.0f}" for n, p in w.nd.value_counts(normalize=True).head(5).items()))
    (R / "kosullu_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    # 6 risk
    L += ["", "6) RISK VE KULLANIM (kesintisiz)"]; spv = SP.values
    for ad, X in (("R", TR), ("D", TD)):
        dd = al(ad, 4, "dd"); w = X[X.ic > 0]; ml = 0.4 + 50 * (np.nan_to_num(spv[w.ig, w.j]) + np.nan_to_num(spv[w.ic, w.j])); q = Q[(ad, 4, int(np.argsort(dd)[kosu // 2]))]["ddt"]; TT = [Q[(ad, 4, k)]["ddt"] for k in range(kosu)]
        L.append(f"  {ad}: en buyuk dusus ortanca %{100 * med(dd):.1f}, kotu %10 sinir %{100 * np.percentile(dd, 90):.1f}, en kotu %{100 * dd.max():.1f} | tipik: tepe {q[0]:%Y-%m}, dip {q[1]:%Y-%m}, toparlanma {'-' if q[2] != q[2] else f'{q[2]:%Y-%m}'}; dip yili dagilimi " + ", ".join(f"{a} %{100 * b:.0f}" for a, b in pd.Series([t[1].year for t in TT]).value_counts(normalize=True).head(4).items())
                 + f" | en kotu kosu x{al(ad, 4, 'W').min():.1f} | islem {len(w) / kosu:.0f} | gidis-donus maliyet ort %{ml.mean():.2f} | hissede %{100 * al(ad, 4, 'yat').mean():.0f} | 2'den az hisseli gun %{100 * al(ad, 4, 'az').mean():.1f} | cikis: " + ", ".join(f"{n} {p / kosu:.1f}" for n, p in w.neden.value_counts().items()))
    yl = pd.DataFrame({k: np.log(Q[("D", 4, k)]["yil"] / Q[("R", 4, k)]["yil"]) for k in range(kosu)}); yk = yl.diff().fillna(yl.iloc[:1]); yo = yk.mean(axis=1); L.append("  yil katkisi (ort. log D/R): " + ", ".join(f"{a} {b:+.3f}" for a, b in yo.items()) + f" | toplam {yo.sum():+.3f}; en iyi yil ({yo.idxmax()}) haric {yo.sum() - yo.max():+.3f}")
    sk = lambda X: X[X.ic > 0].assign(l=lambda q: 100 * np.log1p(q.getiri / 100) / 5).groupby("t").l.sum() / kosu; fs = sk(TD).sub(sk(TR), fill_value=0).sort_values(); L.append("  sirket katkisi (yaklasik, log puan, D-R): lehte " + ", ".join(f"{a} {b:+.1f}" for a, b in fs[::-1].head(8).items()) + " | aleyhte " + ", ".join(f"{a} {b:+.1f}" for a, b in fs.head(8).items()) + f" | net {fs.sum():+.1f}, en iyi sirket haric {fs.sum() - fs.max():+.1f}")
    (R / "kosullu_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    # 7 ilk 20 gun uzlasma
    u20 = np.full(Cf.shape, np.nan); u20[:-20] = 100 * (Cf[20:] / Cf[:-20] - 1); x20 = np.full(len(idx), np.nan); x20[:-20] = 100 * (xv[20:] / xv[:-20] - 1); A_ = np.isin(Sv, ["AL cift tik", "AL tek tik"]); U_ = (Sv == "BEKLE TEKNIK") & LK
    L += ["", "7) ILK 20 GUN, R: iki eski tablonun uzlastirilmasi (ort. brut getiri; n = kosu basina alis)"]
    TP = pd.concat([Q[("R", dn, k)]["T"] for dn in range(4) for k in range(kosu)], ignore_index=True); TP["ig"] = idx.searchsorted(pd.DatetimeIndex(TP.giris)); TP["j"] = z.get_indexer(TP.t); TP["u"] = u20[TP.ig, TP.j]; TR["u"] = u20[TR.ig, TR.j]; TR["dn"] = don(TR.ig.values)
    uy_ = np.array([np.isfinite(u20[i][U_[i - 1]]).sum() >= 3 and np.isfinite(u20[i][A_[i - 1]]).any() for i in range(len(idx))]); L20 = np.full(len(TR), np.nan); G20 = L20.copy()
    for n, (i, j) in enumerate(zip(TR.ig, TR.j)):
        if i + 20 < len(idx):
            y = Cf[i + 1:i + 21, j] / Cf[i, j] - 1; w = xv[i + 1:i + 21] / xv[i] - 1; L20[n] = max(0, -100 * np.nanmin(y)); G20[n] = max(0, -100 * np.nanmin(y - w))
    TR["L"], TR["G"], TR["x"] = L20, G20, x20[TR.ig]; ma = np.array([np.nanmean(u20[i][A_[i - 1]]) if uy_[i] else np.nan for i in range(len(idx))]); za = np.array([np.nanmean(u20[i][A_[i - 1] & np.isfinite(u20[i])] < 0) if uy_[i] else np.nan for i in range(len(idx))]); TR["A"], TR["Az"] = ma[TR.ig], za[TR.ig]
    for dn in range(4):
        a = TP[(TP.dn == dn) & TP.u.notna()]; b = TR[(TR.dn == dn) & TR.u.notna()]; ka = a[a.neden != "acik"]; c_ = b[~b.geri.astype(bool)]; e_ = c_[uy_[c_.ig]]
        L.append(f"  {DN[dn]:8s} (a) donem nakitle baslar, kapanan alislar, kosu ortalamalarinin ortancasi {ka.groupby('k').u.mean().median():+.1f} -> (b) islem agirlikli {ka.u.mean():+.1f} (n {len(ka) / kosu:.0f}) -> (c) acik kalanlar eklenince {a.u.mean():+.1f} ({len(a) / kosu:.0f}) -> (d) kesintisiz kosu {b.u.mean():+.1f} ({len(b) / kosu:.0f}) -> (e) geri alimlar haric {c_.u.mean():+.1f} ({len(c_) / kosu:.0f}) -> (f) kiyas adayi olan gunler {e_.u.mean():+.1f} ({len(e_) / kosu:.0f})")
        ek = c_[c_.x < 0]; ar = c_[c_.x >= 0]
        L.append(f"           20. gun zararda: alinan %{100 * (e_.u < 0).mean():.0f}, ayni gunlerin AL adaylari %{100 * e_.Az.mean():.0f}, endeks ekside %{100 * (c_.x < 0).mean():.0f}; endeks arti iken alinan zararda %{100 * (ar.u < 0).mean():.0f}, eksi iken %{100 * (ek.u < 0).mean():.0f} | en kotu kapanis kaybi L20 ort {c_.L.mean():.1f}, endekse gore {c_.G.mean():.1f}")
    TR.drop(columns=["key"], errors="ignore").query("k < 20").round(3).to_csv(R / "kosullu_islem_R.csv", index=False); txt = "\n".join(L); (R / "kosullu_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def havuz_test(kosu=200):
    """26 Ara. AL HAVUZU HANGI ASAMADA ZAYIFLADI? Yalniz TESHIS; yeni kural yok, canli degismez. Tanim ve olcut kosmadan ONCE yazildi.
    R (TMS 29 + banka duzeltmeli, gercek KAP tarihli), kesintisiz 200 kosu. Endeksin alistan sonraki 20 seansi ARTI olan normal alislar (geri alimlar ayri).
    Karar gunu kumeleri (o kosuda elde olan ve stop sonrasi bekletilen hisseler hepsinden cikarilir):
      L likit | B: L + v3 >= 0,80, kotu surpriz yok, bilanco eski degil | U: B + P < 80, kacmamis, cokus yok | A: U + teknik AL | S: alinan.
    Iki olcu: zararda kalma payi (ana) ve endeksin gerisinde kalma payi (dogrulama). Agirlik: kosu-gun -> gun -> ay -> donem, esit.
    KAYNAK olcutu: 2025-26 eksi 2021-24 farkinda bir asama (L, B-L, U-B, A-U, S-A) ancak su ucu birden saglarsa kaynak sayilir: (1) toplam farkin yarisindan fazlasi;
      (2) 3 aylik blok bootstrap %90 araligi sifiri icermez; (3) hangi ay cikarilirsa cikarilsin isaret ayni. Dogrulama olcusunde de ayni yonde olmali. Yoksa BELIRSIZ."""
    global OLAY_EK
    import multiprocessing as mp, os
    from . import firsat_bt as _FB, temel as _T
    try:
        _T.BANKA_HAM_KULLAN = True; B.BIRIM_DUZ = True; _FB.PIT = True; OLAY_EK = lambda O, G: yayin_gercek(O, G, "cumartesi")
        P_, SP, _ = _yt_panel(ha_hafta_duz=True)
    finally:
        _T.BANKA_HAM_KULLAN = False; B.BIRIM_DUZ = False; _FB.PIT = False; OLAY_EK = None
    idx, C, S, PC, VR, TK, xu, m3 = P_; z = C.columns; Sv = S.values.astype(str); V_ = VR.values.astype(float); xv = xu.values.astype(float); Cf = C.ffill(limit=10).values; n_ = len(idx)
    _TS.clear(); _TS.update({"V": {"R": (P_, SP, {})}, "Cf": Cf, "TOHUM": True})
    with mp.get_context("fork").Pool(os.cpu_count()) as pool:
        Q = pool.map(_kk_is, [("R", 4, k) for k in range(kosu)], chunksize=4)
    LK = np.nan_to_num(pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=z).values.astype(float)) > 0; AL_ = ["AL cift tik", "AL tek tik"]
    kL = LK & np.isfinite(C.values); kB = kL & (V_ >= 0.80); kA = np.isin(Sv, AL_); kU = kB & (kA | (Sv == "BEKLE TEKNIK")); disi = int((kA & ~kU).sum()); kA = kA & kU
    u = np.full(Cf.shape, np.nan); u[:-20] = Cf[20:] / Cf[:-20] - 1; x = np.full(n_, np.nan); x[:-20] = xv[20:] / xv[:-20] - 1; f = np.isfinite(u)
    dn_ = lambda i: 0 if idx[i] < pd.Timestamp("2018") else 1 if idx[i] < pd.Timestamp("2021") else 2 if idx[i] < pd.Timestamp("2025") else 3
    DN = [q[0] for q in _DONEMLER]; AS = ["L", "B", "U", "A", "S"]; r, tk, dis = [], [], {"geri": 0, "ufuk": 0, "x0": 0, "fiyat": 0, "gec": 0}
    for q in Q:
        T = q["T"]; ig = idx.searchsorted(pd.DatetimeIndex(T.giris)); j = z.get_indexer(T.t); ic = np.array([idx.searchsorted(c) if c == c else n_ for c in T.cikis]); st = T.neden.astype(str).str.startswith("STOP").values
        geri = np.zeros(len(T), bool); bek = []
        for a in np.argsort(ig, kind="stable"):
            geri[a] = any(j[b] == j[a] and ic[b] < ig[a] and (idx[ig[a] - 1] - idx[ic[b]]).days <= 120 for b in np.where(st)[0])
        for b in np.where(st)[0]:   # bekletilen aralik: stop satisi .. 120 gun ya da geri alis
            s_ = [ig[a] for a in np.where(geri)[0] if j[a] == j[b] and ig[a] > ic[b]]; bek.append((j[b], ic[b], min([idx.searchsorted(idx[ic[b]] + pd.Timedelta(days=120))] + s_)))
        dis["geri"] += int(geri.sum())
        for i in np.unique(ig[~geri]):
            al = j[(ig == i) & ~geri]; d = i - 1
            if not np.isfinite(x[i]):
                dis["ufuk"] += len(al); continue
            gc = [a for a in al if not kA[d, a]]; dis["gec"] += len(gc); al = np.array([a for a in al if kA[d, a] and f[i, a]], int); dis["fiyat"] += int(((ig == i) & ~geri).sum()) - len(gc) - len(al)
            for a in al:
                tk.append((q["k"], i, a, u[i, a], x[i]))
            if not len(al):
                continue
            yok = np.zeros(len(z), bool); yok[j[(ig <= d) & (ic > d)]] = True
            for a, b0, b1 in bek:
                if b0 <= d < b1:
                    yok[a] = True
            yok[al] = False; o = [i, len(al), int((kA[d] & ~yok).sum())]
            for K in (kL, kB, kU, kA):
                m = K[d] & ~yok & f[i]; w = u[i, m]; o += [(w < 0).mean(), (w < x[i]).mean(), w.mean()]
            w = u[i, al]; r.append(o + [(w < 0).mean(), (w < x[i]).mean(), w.mean()])
    kol = ["i", "k_", "n"] + [f"{a}{m}" for a in AS for m in "zgr"]; G = pd.DataFrame(r, columns=kol); tk = pd.DataFrame(tk, columns=["k", "i", "j", "u", "x"]); dis["x0"] = int((tk.x == 0).sum())
    G["sec"] = G.n > G.k_; GN = G.groupby("i").mean(); GN["x"] = x[GN.index]; GN["dn"] = [dn_(i) for i in GN.index]; GN["ay"] = idx[GN.index].to_period("M")
    for m in "zgr":
        for a, b in (("B", "L"), ("U", "B"), ("A", "U"), ("S", "A")):
            GN[f"{a}-{b}{m}"] = GN[a + m] - GN[b + m]
    tk["dn"] = [dn_(i) for i in tk.i]; P1 = GN[GN.x > 0]; ayl = lambda W, c: W.groupby("ay")[c].mean(); AD = ["L", "B-L", "U-B", "A-U", "S-A"]
    # endeks arti butun pencereler, esit agirlikli piyasa
    gg = [i for i in range(1, n_ - 20) if idx[i] >= pd.Timestamp("2015-01-01") and x[i] > 0]; H = pd.DataFrame([(i, (u[i, kL[i - 1] & f[i]] < 0).mean(), (u[i, kL[i - 1] & f[i]] < x[i]).mean(), u[i, kL[i - 1] & f[i]].mean(), x[i]) for i in gg], columns=["i", "z", "g", "r", "x"]); H["dn"] = [dn_(i) for i in H.i]; H["ay"] = idx[H.i].to_period("M")
    p = lambda v: f"{100 * v:+.1f}"; L = [f"AL HAVUZU TESHISI (26 Ara 2026). R, kesintisiz, {kosu} kosu. Veri sonu {idx[-1]:%Y-%m-%d}. Yalniz olcum.",
         f"disarida (kosu basina): geri alim {dis['geri'] / kosu:.1f}, 20 seansi dolmayan {dis['ufuk'] / kosu:.2f}, karar gunu AL olmayan (gecikmis emir) {dis['gec'] / kosu:.2f}, fiyati eksik {dis['fiyat'] / kosu:.2f}; endeks tam sifir {dis['x0']}; AL olup U disinda kalan hisse-gun {disi}", "",
         "1) ENDEKSIN 20 SEANSI ARTI IKEN  (sutunlar: " + " | ".join(DN[:4]) + " | 2025-26 eksi 2021-24)"]
    def sat(ad, v, bic=lambda q: f"%{100 * q:.1f}"):
        L.append(f"  {ad:46s} " + " | ".join(bic(q) for q in v) + (f" | {100 * (v[3] - v[2]):+.1f}" if bic(0.5).startswith("%") or bic(0.5).startswith("+") else ""))
    ar = tk[tk.x > 0]; sat("ozgun tanim (islem agirlikli) zararda", [(ar[ar.dn == q].u < 0).mean() for q in range(4)]); sat("  ayni, endeksin gerisinde", [(ar[ar.dn == q].u < ar[ar.dn == q].x).mean() for q in range(4)])
    L.append("  ayri karar gunu / ay / sirket                  " + " | ".join(f"{ar[ar.dn == q].i.nunique()}/{P1[P1.dn == q].ay.nunique()}/{ar[ar.dn == q].j.nunique()}" for q in range(4)))
    for m, ad in (("z", "ZARARDA KALMA PAYI"), ("g", "ENDEKSIN GERISINDE KALMA PAYI"), ("r", "ORTALAMA 20 GUN GETIRISI (puan)")):
        L.append(f"  -- {ad}"); mm = {"z": "z", "g": "g", "r": "r"}[m]
        sat("butun arti pencerelerde L", [ayl(H[H.dn == q], mm).mean() for q in range(4)], p if m == "r" else lambda q: f"%{100 * q:.1f}")
        for a in AD:
            sat(("alis tarihlerinde " if a == "L" else "") + a, [ayl(P1[P1.dn == q], a + m).mean() for q in range(4)], p if a != "L" or m == "r" else lambda q: f"%{100 * q:.1f}")
        sat("alinan S (ortak agirlik)", [ayl(P1[P1.dn == q], "S" + m).mean() for q in range(4)], p if m == "r" else lambda q: f"%{100 * q:.1f}")
    sat("secim yapilabilen (aday > alinan) kosu-gun payi", [P1[P1.dn == q].sec.mean() for q in range(4)]); L.append("  secim yapilabilen ayri gun                     " + " | ".join(str(int((P1[P1.dn == q].sec > 0).sum())) for q in range(4)))
    L.append("  endeks artisi, alis gunleri ortanca (puan)      " + " | ".join(p(P1[P1.dn == q].x.median()) for q in range(4)) + " ; butun arti pencereler " + " | ".join(p(H[H.dn == q].x.median()) for q in range(4)))
    for ad, fn in (("zararda olanlarin ort. kaybi", lambda w: w[w < 0].mean()), ("kazananlarin ort. kazanci", lambda w: w[w >= 0].mean()), ("20. gun ortanca getiri", lambda w: w.median())):
        L.append(f"  {ad:46s} " + " | ".join(p(fn(ar[ar.dn == q].u)) for q in range(4)))
    # endeks artisi buyuklugune gore esleme
    L.append("  endeks artisi dilimine gore S zararda (0-2 / 2-5 / 5-10 / 10+), gun sayisi:"); kes = [0, .02, .05, .10, 9]
    for q in range(4):
        w = P1[P1.dn == q]; c = pd.cut(w.x, kes); L.append(f"    {DN[q]:8s} " + " | ".join(f"%{100 * w[c == k].Sz.mean():.0f} (L %{100 * w[c == k].Lz.mean():.0f}; {int((c == k).sum())} gun)" if (c == k).any() else "-" for k in c.cat.categories))
    w3, w2 = P1[P1.dn == 3], P1[P1.dn == 2]; a3 = pd.cut(w3.x, kes).value_counts(normalize=True); m2 = w2.groupby(pd.cut(w2.x, kes), observed=True)[["Sz", "Lz"]].mean(); es = (m2.mul(a3, axis=0)).dropna().sum() / a3.reindex(m2.index).sum(); L.append(f"    2021-24, 2025-26'nin dilim agirligiyla: S %{100 * es.Sz:.0f}, L %{100 * es.Lz:.0f}; 2025-26 gercek (gun agirlikli): S %{100 * w3.Sz.mean():.0f}, L %{100 * w3.Lz.mean():.0f}")
    # kaynak karari
    rg = np.random.default_rng(26)
    def blok(y):
        n = len(y); s0 = rg.integers(0, n, (4000, int(np.ceil(n / 3)))); ii = (s0[:, :, None] + np.arange(3)).reshape(4000, -1)[:, :n] % n; return y[ii].mean(1)
    def tablo_(W, ad):
        L.extend(["", f"{ad}: 2025-26 eksi 2021-24 farki (puan) [3 aylik blok %90] | toplam icindeki pay | tek ay cikinca en az / en cok"]); out = {}
        for m, md in (("z", "zararda"), ("g", "endeksin gerisinde")):
            st = {a: ayl(W[W.dn == 3], a + m).mean() - ayl(W[W.dn == 2], a + m).mean() for a in AD + ["S"]}
            for a in AD + ["S"]:
                y1, y0 = ayl(W[W.dn == 3], a + m).values, ayl(W[W.dn == 2], a + m).values; bb = blok(y1) - blok(y0); lo, hi = np.percentile(bb, [5, 95]); lv = [np.delete(y1, i).mean() - y0.mean() for i in range(len(y1))] + [y1.mean() - np.delete(y0, i).mean() for i in range(len(y0))]
                out[(a, m)] = (st[a], lo, hi, min(lv), max(lv)); L.append(f"  {md:19s} {'TOPLAM' if a == 'S' else a:7s} {100 * st[a]:+.1f} [{100 * lo:+.1f}..{100 * hi:+.1f}] | %{100 * st[a] / st['S']:.0f} | {100 * min(lv):+.1f} / {100 * max(lv):+.1f}")
        return out
    o = tablo_(P1, "2) KAYNAK, endeks arti"); t_ = o[("S", "z")][0]
    kay = [a for a in AD if t_ > 0 and o[(a, "z")][0] / t_ > 0.5 and o[(a, "z")][1] > 0 and o[(a, "z")][3] > 0 and o[(a, "g")][0] > 0]; L.append("  KARAR: KAYNAK " + (", ".join(kay) if kay else "BELIRSIZ"))
    tablo_(GN, "3) EK BILGI, butun alislar (endeks arti + eksi)")
    L.extend(["", "4) 2025-26 ay ay (endeks arti; gun sayisi | S zararda | L, B-L, U-B, A-U, S-A puan | endeks artisi)"])
    for a, w in P1[P1.dn == 3].groupby("ay"):
        L.append(f"  {a} {len(w):2d} | %{100 * w.Sz.mean():.0f} | " + ", ".join(p(w[c + 'z'].mean()) for c in AD) + f" | {p(w.x.mean())}")
    txt = "\n".join(L); (R / "havuz_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


KARNE_OLCU = [("Net kar surprizi", "sue_nk", 1), ("Faaliyet kari surprizi", "sue_faal", 1), ("Reel satis buyumesi", "satis_reel", 1), ("ROE degisimi", "roe_ivme", 1),
              ("F-skoru", "F", 1), ("ROE", "roe", 1), ("FAVOK / firma degeri", "fav_get", 1), ("PD/DD (dusuk iyi)", "pddd", -1), ("Nakit kalitesi", "k_nakit", 1),
              ("Faaliyet kari / varlik", "k_efk", 1), ("Marj yonu", "k_marj", 1), ("Net borc / FAVOK (dusuk iyi)", "k_borc", -1)]


def karne_yuzdelik(v):
    """u = (daha kotu + 0,5 x esit) / gecerli; eksik -> nan. Esit degerliler bolunmez."""
    v = np.asarray(v, float); o = np.full(len(v), np.nan); g = np.isfinite(v); w = v[g]
    if len(w):
        s = np.sort(w); o[g] = (np.searchsorted(s, w, "left") + 0.5 * (np.searchsorted(s, w, "right") - np.searchsorted(s, w, "left"))) / len(w)
    return o


def karne_nw(d):
    """d: takvim ceyregi (tam sayi) -> fark. Protokol 3.5: Bartlett 2 gecikme, bosluklar bitisik sayilmaz."""
    from scipy.stats import t as tt
    n = len(d)
    if n < 3:
        return np.nan, np.nan, np.nan
    o = d.mean(); u = (d - o).to_dict(); C = lambda k: sum(u[q] * u[q - k] for q in u if q - k in u)
    s2 = (C(0) + 2 * (2 / 3) * C(1) + 2 * (1 / 3) * C(2)) / (n * (n - 1))
    if not s2 > 0:
        return o, np.nan, np.nan
    t = o / s2 ** 0.5
    return o, t, float(tt.sf(t, n - 1))


def karne_test(asama="kapsam"):
    """27 Ara. BILANCO KARNESI. Yalniz OLCUM: portfoy, stop, satis, teknik sart yok; canli degismez. Tanim ve sinirlar sonuctan ONCE sabit
    (proje: bilanco_karnesi_protokol_chatgpt_1227 + bilanco_karnesi_plani_1227). asama 'kapsam': yalniz sayim, getiriye bakilmaz. 'sonuc': karar tablosu.
    Olay: sirket-donemin v3 siralamasinda ILK kullanildigi gun t (gercek KAP tarihi sart). e: t'den sonraki ilk seansin kapanisi. X(h) = getiri - o gunku likit akranlarin ortancasi.
    A: t'de likit, puanli, bilancosu <= 200 gunluk banka disi sirketler. B: A icinde v3 sirasi >= 0,80. Olcu her evrende t'deki akranlarla siralanir: u > 2/3 ust, u < 1/3 alt.
    Olgunlasma: ceyregin son gununden veri sonuna >= 120 seans. Ceyrek gecerli: ust ve altta >= 5 farkli sirket VE olcu o ceyregin olaylarinin >= %50'sinde var
      (yoksa TMS 29 gecisinde yalniz muaf sirketlerle ceyrek kurulurdu). Kapsam: >= 24 ceyrek, her donemde >= 4.
    GECER: 60 ve 120 fark > 0; ayni en az uc donemde ikisi de > 0; 2025-26'da ikisi de >= 0; 24 sinamada Holm p <= 0,05 (60 gun, tek yon);
      B'de ayrica ust grup - butun B > 0 (60 ve 120). v3'un kendisi kiyas satiri; karar ve Holm disi."""
    global OLAY_EK
    from . import firsat_bt as _FB, temel as _T
    KY = {}
    try:
        _T.BANKA_HAM_KULLAN = True; B.BIRIM_DUZ = True; B.KARNE = True; _FB.PIT = True; _FB.KAYIT = KY; OLAY_EK = lambda O, G: yayin_gercek(O, G, "cumartesi")
        P_, SP, _ = _yt_panel(ha_hafta_duz=True)
    finally:
        _T.BANKA_HAM_KULLAN = False; B.BIRIM_DUZ = False; B.KARNE = False; _FB.PIT = False; _FB.KAYIT = None; OLAY_EK = None
    idx, C = P_[0], P_[1]; z = C.columns; n_ = len(idx); Cv = C.values.astype(float); Cf = C.ffill(limit=10).values.astype(float)
    LK = (np.nan_to_num(pd.DataFrame(EKSTRA["LK"]).reindex(index=idx, columns=z).values.astype(float)) > 0) & np.isfinite(Cv)
    sek = dict(zip(D.bist_list()["ticker"], D.bist_list()["sektor"]))
    A = KY["A"]; A = A[A.t.isin(z)].copy(); A["i"] = idx.get_indexer(A.giris); A["j"] = z.get_indexer(A.t); A = A[(A.i >= 0) & A.v3r.notna()]
    kot = ~(pd.to_numeric(A.oz, errors="coerce") > 0); A.loc[kot, ["roe", "roe_ivme"]] = np.nan
    ilk = A.groupby(["t", "bdonem"]).giris.transform("min") == A.giris
    A["lk"] = LK[A.i.values, A.j.values] & ((A.giris - A.bilgi).dt.days <= 200)
    MM = KARNE_OLCU + [("[kiyas] v3 puani", "v3r", 1)]; kd = [k for _, k, _ in MM]
    for _, k, s in MM:
        A["_" + k] = s * pd.to_numeric(A[k], errors="coerce")
    ev = A[ilk & (A.giris >= "2014-12-29")]; say = {"ilk olay (likit olmayan dahil)": len(ev)}
    say["gercek KAP tarihi yok"] = int((ev.gercek != True).sum()); ev = ev[ev.gercek == True]
    say["likit degil"] = int((~ev.lk).sum()); ev = ev[ev.lk]
    gec = (ev.giris - ev.bilgi).dt.days > 10; say["siralamaya 10 gunden gec giren"] = int(gec.sum()); ev = ev[~gec]
    ev = ev[ev.i + 1 < n_].copy(); ev["e"] = ev.i + 1; ev["cq"] = [idx[e].year * 4 + (idx[e].month - 1) // 3 for e in ev.e]; ev = ev[ev.cq >= 2015 * 4]
    son = pd.Series(np.arange(n_), index=[x.year * 4 + (x.month - 1) // 3 for x in idx]).groupby(level=0).max()
    olg = {q for q, i in son.items() if n_ - 1 - i >= 120}; say["olgunlasmamis ceyrek"] = int((~ev.cq.isin(olg)).sum()); ev = ev[ev.cq.isin(olg)]
    gir = np.isfinite(Cv[ev.e.values, ev.j.values]); say["ertesi gun kapanisi yok"] = int((~gir).sum()); ev = ev[gir].copy(); say["KARNEYE GIREN OLAY"] = len(ev)
    gr = {i: a for i, a in A[A.lk & A.i.isin(set(ev.i))].groupby("i")}
    dn = lambda q: 0 if q < 2018 * 4 else 1 if q < 2021 * 4 else 2 if q < 2025 * 4 else 3
    ad_q = lambda q: f"{q // 4}/{q % 4 + 1}"
    U = {}
    for i, a in gr.items():
        for E_, w in (("A", a), ("B", a[a.v3r >= 0.80])):
            for k in kd:
                for t, x in zip(w.t.values, karne_yuzdelik(w["_" + k].values)):
                    U[(E_, k, i, t)] = x
    ev["B"] = ev.v3r >= 0.80
    for E_ in "AB":
        for k in kd:
            x = np.array([U.get((E_, k, i, t), np.nan) for i, t in zip(ev.i, ev.t)]); ev[f"{E_}_{k}"] = np.where(x > 2 / 3, 1, np.where(x < 1 / 3, -1, np.where(np.isfinite(x), 0, np.nan)))
    L = [f"BILANCO KARNESI ({asama}) 27 Ara 2026. Veri sonu {idx[-1]:%Y-%m-%d}. Yalniz olcum; canli degismedi.", " | ".join(f"{a}: {b}" for a, b in say.items()),
         f"B'deki olay {int(ev.B.sum())}, sirket A {ev.t.nunique()} / B {ev[ev.B].t.nunique()}; karar gunundeki ortanca akran sayisi A {np.median([len(a) for a in gr.values()]):.0f} / B {np.median([(a.v3r >= 0.8).sum() for a in gr.values()]):.0f}"]
    sg = A[A.i == A.i.max()]; L.append("son siralama gunu %s, v3 sirasi >= 0,80 ve likit: %s" % (str(idx[A.i.max()])[:10], ",".join(sorted(sg[(sg.v3r >= .8) & sg.lk].t))))
    def evren(E_):
        return ev if E_ == "A" else ev[ev.B]
    def gecerli(E_, k, W):
        w = W[W[f"{E_}_{k}"].notna()]; g = w.groupby("cq"); ku = w[w[f"{E_}_{k}"] == 1].groupby("cq").t.nunique(); ka = w[w[f"{E_}_{k}"] == -1].groupby("cq").t.nunique(); pay = g.size() / W.groupby("cq").size()
        return [q for q in sorted(W.cq.unique()) if ku.get(q, 0) >= 5 and ka.get(q, 0) >= 5 and pay.get(q, 0) >= 0.5]
    if asama != "kapsam":
        for h in (60, 120):
            md = {}
            for i in ev.i.unique():
                m = LK[i]; r = Cf[i + 1 + h] / Cv[i + 1] - 1; md[i] = np.nanmedian(r[m])
            r = Cf[ev.e.values + h, ev.j.values] / Cv[ev.e.values, ev.j.values] - 1
            ev[f"R{h}"] = r; ev[f"X{h}"] = r - np.array([md[i] for i in ev.i])
            bo = {i: np.nanmean((Cf[i + 1 + h] / Cv[i + 1] - 1)[a[a.v3r >= 0.8].j.values]) if (a.v3r >= 0.8).any() else np.nan for i, a in gr.items()}
            ev[f"Y{h}"] = r - np.array([bo[i] for i in ev.i])
        eks = ev.X60.isna() | ev.X120.isna(); kay = ev[eks]; L.append(f"ufukta fiyati kaybolan olay: {len(kay)} (B'de {int(kay.B.sum())}): {', '.join(sorted(kay.t.unique()))}")
        ham_ev = ev; ev = ev[~eks].copy()
    kap = {}
    L += ["", "KAPSAM (gecerli takvim ceyregi: toplam | 2015-17, 2018-20, 2021-24, 2025-26 | ceyrek basina ortanca ust/alt sirket | olcusu olan olay)"]
    for E_ in "AB":
        W = evren(E_)
        for ad, k, _ in MM:
            q = gecerli(E_, k, W); c = [sum(dn(x) == p for x in q) for p in range(4)]; w = W[W.cq.isin(q)]; s = w.groupby(["cq", f"{E_}_{k}"]).t.nunique().unstack()
            kap[(E_, k)] = (q, len(q) >= 24 and min(c) >= 4)
            L.append(f"  {E_} {ad:30s} {len(q):3d} | {c} | {s[1.0].median() if len(q) else 0:.0f}/{s[-1.0].median() if len(q) else 0:.0f} | %{100 * W[f'{E_}_{k}'].notna().mean():.0f} | {'yeterli' if kap[(E_, k)][1] else 'VERI YETERSIZ'} | olmayan: {','.join(ad_q(x) for x in sorted(W.cq.unique()) if x not in q)}")
    if asama == "kapsam":
        txt = "\n".join(L); (R / "karne_kapsam.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True); return
    ort = lambda w, c: w.groupby(["cq", "t"])[c].mean().groupby(level=0).mean()
    S_ = {}
    for E_ in "AB":
        for ad, k, _ in MM:
            q, yet = kap[(E_, k)]; W = evren(E_); W = W[W.cq.isin(q)]; us, al = W[W[f"{E_}_{k}"] == 1], W[W[f"{E_}_{k}"] == -1]
            o = {"ad": ad, "yet": yet, "n": len(q), "us": us, "al": al}
            for h in (60, 120):
                f = ort(us, f"X{h}") - ort(al, f"X{h}"); o[f"f{h}"] = f; o[f"o{h}"], o[f"t{h}"], o[f"p{h}"] = karne_nw(f)
                o[f"d{h}"] = [f[[x for x in f.index if dn(x) == p]].mean() if len(f) else np.nan for p in range(4)]
                y = us.dropna(subset=[f"Y{h}"]); yy = ort(y, f"Y{h}"); o[f"y{h}"] = yy.mean() if len(yy) else np.nan; o[f"yd{h}"] = [yy[[x for x in yy.index if dn(x) == p]].mean() if len(yy) else np.nan for p in range(4)]
            S_[(E_, k)] = o
    an = [(E_, k) for E_ in "AB" for _, k, _ in KARNE_OLCU]; ph = {a: (S_[a]["p60"] if S_[a]["yet"] and S_[a]["p60"] == S_[a]["p60"] else 1.0) for a in an}; ust = 0.0; HP = {}
    for r_, a in enumerate(sorted(an, key=lambda a: ph[a])):
        ust = max(ust, min(1.0, ph[a] * (len(an) - r_))); HP[a] = ust
    p = lambda v: "   - " if v != v else f"{100 * v:+5.1f}"
    L += ["", "SONUC (puan). fark = ust ucte bir - alt ucte bir, likit ortancaya gore; ustB = ust grup - butun B", "  olcu | ceyrek | ust/alt sirket | 60g | 120g | t60 | Holm p | ustB 60/120 | karar"]
    for E_ in "AB":
        for ad, k, _ in MM:
            o = S_[(E_, k)]; ref = k == "v3r"; ned = []
            if not o["yet"]:
                ned = ["veri yetersiz"]
            else:
                if not (o["o60"] > 0 and o["o120"] > 0): ned.append("fark")
                if sum(a > 0 and b > 0 for a, b in zip(o["d60"], o["d120"])) < 3: ned.append("donem")
                if not (o["d60"][3] >= 0 and o["d120"][3] >= 0): ned.append("2025-26")
                if not ref and not HP[(E_, k)] <= 0.05: ned.append("Holm")
                if E_ == "B" and not (o["y60"] > 0 and o["y120"] > 0): ned.append("butun B")
            L.append(f"  {E_} {ad:30s} | {o['n']:2d} | {o['us'].t.nunique()}/{o['al'].t.nunique()} | {p(o['o60'])} | {p(o['o120'])} | {o['t60']:+.2f} | {'-' if ref else format(HP[(E_, k)], '.3f')} | {(p(o['y60']) + ' / ' + p(o['y120'])) if E_ == 'B' else '-'} | {'kiyas' if ref else 'GECTI' if not ned else 'GECMEDI: ' + ', '.join(ned)}")
    L += ["", "DONEMLER (60g ; 120g: 2015-17 / 2018-20 / 2021-24 / 2025-26 ; olay ust-alt)"]
    for E_ in "AB":
        for ad, k, _ in MM:
            o = S_[(E_, k)]; c = lambda w: "/".join(str(int((w.cq.map(dn) == q).sum())) for q in range(4))
            L.append(f"  {E_} {ad:30s} {' '.join(p(v) for v in o['d60'])} ; {' '.join(p(v) for v in o['d120'])} ; {c(o['us'])} - {c(o['al'])}" + (f" ; ustB60 {' '.join(p(v) for v in o['yd60'])}" if E_ == "B" else ""))
    L += ["", "ACIKLAMA (karar disi): ham p | en iyi ceyrek cikinca 60g | en katkili sirket cikinca 60g | ortak gun sayisi ve o gunlerdeki 60g farki | ustte en buyuk sektor payi"]
    for E_ in "AB":
        for ad, k, _ in MM:
            o = S_[(E_, k)]; f = o["f60"]
            if len(f) < 3:
                continue
            us, al = o["us"], o["al"]; ks = us.groupby(["cq", "t"]).X60.mean().groupby(level=1).sum(); en = ks.idxmax(); g_ = (ort(us[us.t != en], "X60") - ort(al[al.t != en], "X60")).mean()
            og = sorted(set(us.i) & set(al.i)); of = np.mean([us[us.i == i].X60.mean() - al[al.i == i].X60.mean() for i in og]) if og else np.nan; sp = us.t.map(sek).value_counts(normalize=True)
            L.append(f"  {E_} {ad:30s} p {o['p60']:.4f} | {p(f.drop(f.idxmax()).mean())} ({ad_q(f.idxmax())}) | {p(g_)} ({en}) | {len(og)}, {p(of)} | %{100 * sp.iloc[0]:.0f} {sp.index[0]}")
    if len(kay):   # iki uc: kaybolanlar -%100 / +%100
        ters = []
        for (E_, k), o in S_.items():
            if not o["yet"] or k == "v3r": continue
            v = []
            for a_, b_ in ((-1.0, 1.0), (1.0, -1.0)):
                w = ham_ev[(ham_ev.cq.isin(kap[(E_, k)][0])) & (ham_ev.B | (E_ == "A"))].copy(); m_ = w.X60.isna(); w["X60"] = np.where(m_, np.where(w[f"{E_}_{k}"] == 1, a_, b_), w.X60); v.append((ort(w[w[f"{E_}_{k}"] == 1], "X60") - ort(w[w[f"{E_}_{k}"] == -1], "X60")).mean())
            if min(v) * max(v) <= 0: ters.append(f"{E_} {o['ad']} ({p(min(v))} .. {p(max(v))})")
        L += ["", "Kaybolan sirketler iki uca konunca 60g isareti degisen: " + ("; ".join(ters) or "yok")]
    bn = KY.get("banka")
    if bn is not None and len(bn):   # yalniz bilgi
        b = bn[bn.t.isin(z) & bn.v3r.notna()].copy(); b["i"] = idx.get_indexer(b.giris); b["j"] = z.get_indexer(b.t); b = b[(b.i >= 0)]; b = b[LK[b.i.values, b.j.values]]
        b = b[(b.groupby(["t", "bdonem"]).giris.transform("min") == b.giris) & (b.giris >= "2015-01-01") & (b.i + 121 < n_)]
        L += ["", "BANKALAR (yalniz bilgi): ust ucte bir - alt ucte bir v3, olay ortalamasi"]
        for h in (60, 120):
            x = Cf[b.i.values + 1 + h, b.j.values] / Cv[b.i.values + 1, b.j.values] - 1 - np.array([np.nanmedian((Cf[i + 1 + h] / Cv[i + 1] - 1)[LK[i]]) for i in b.i]); q_ = [dn(idx[i].year * 4) for i in b.i]
            b["x"], b["dn"] = x, q_; L.append(f"  {h}g: " + " | ".join(p(b[(b.dn == d_) & (b.v3r > 2 / 3)].x.mean() - b[(b.dn == d_) & (b.v3r < 1 / 3)].x.mean()) for d_ in range(4)) + f" ; olay {len(b)}")
    ev.drop(columns=[c for c in ev.columns if c.startswith("_")]).to_csv(R / "karne_olay.csv.gz", index=False, compression="gzip")
    txt = "\n".join(L); (R / "karne_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)


def n1_test(asama="kapsam"):
    """27 Ara. N1: AYNI GUN YENI AL VEREN ADAYLAR ICINDE net kar surprizi en yuksek olani secmek kuradan iyi mi? Protokol sonuctan ONCE sabit
    (proje: al_secim_protokol_chatgpt_N1_1227). Yalniz olcum; satis / stop yok, canli degismez. asama 'kapsam': yalniz sayim, getiri hesaplanmaz.
    Olay = sirket + mali rapor donemi: o raporla butun AL sartlarinin ILK birlikte tuttugu kapanis t. Giris e = t+1 kapanisi. Aday kumesi = o gunun yeni olaylari (>= 2, banka disi).
    d(t,h) = (m/n) x [lider ort - puanlilarin ort]; m <= 1 ise 0. r = (1 + brut) / (1 + 0,002 + makas/2) - 1; e'de islem yoksa r = 0.
    Ceyrek (e'nin takvim ceyregi, 120 seansi dolmus) >= 3 ayirt edici gun ise gecerli; >= 24 ceyrek, her donemde >= 4.
    KABUL: 60g > 0 ve t60 >= 3; 120g > 0; >= 3 donemde ikisi de > 0; 2025-26'da ikisi de >= 0; her lider sirket tek tek cikinca en dusuk 60g > 0."""
    global OLAY_EK
    from . import firsat_bt as _FB, temel as _T
    KY = {}
    try:
        _T.BANKA_HAM_KULLAN = True; B.BIRIM_DUZ = True; B.KARNE = True; _FB.PIT = True; _FB.KAYIT = KY; OLAY_EK = lambda O, G: yayin_gercek(O, G, "cumartesi")
        P_, SP, _ = _yt_panel(ha_hafta_duz=True)
    finally:
        _T.BANKA_HAM_KULLAN = False; B.BIRIM_DUZ = False; B.KARNE = False; _FB.PIT = False; _FB.KAYIT = None; OLAY_EK = None
    idx, C, S, VR = P_[0], P_[1], P_[2], P_[4]; z = C.columns; n_ = len(idx); Cv = C.values.astype(float); Sv = S.values.astype(str); Vv = VR.values.astype(float); SPv = np.nan_to_num(SP.values.astype(float))
    BD = pd.DataFrame(EKSTRA["BD"]).reindex(index=idx, columns=z).values.astype(float)
    A = KY["A"]; A = A[A.t.isin(z)].copy(); A["bd"] = A.bdonem.str[:4].astype(int) * 12 + A.bdonem.str[5:].astype(int); san = np.isin(z, A.t.unique())
    R_ = A.sort_values("giris").groupby(["t", "bd"]).agg(ilk=("giris", "first"), sue=("sue_nk", "first"), ger=("gercek", "first"), bilgi=("bilgi", "first"), yay=("yayin_an" if "yayin_an" in A else "bilgi", "first")).to_dict("index")
    al = np.isin(Sv, ["AL cift tik", "AL tek tik"]) & san[None, :] & np.isfinite(BD); say = {"AL hisse-gun": int(al.sum())}; ol, bas = [], 0
    for j in np.where(al.any(0))[0]:
        i = np.where(al[:, j])[0]
        for b in np.unique(BD[i, j]):
            k = (z[j], int(b)); i0 = i[BD[i, j] == b][0]
            if k not in R_ or R_[k]["ilk"] <= idx[0] + pd.Timedelta(days=7):   # gecmis basindan once gelen rapor: onceki AL'i bilinmiyor
                bas += 1; continue
            q = R_[k]; ol.append((z[j], int(b), i0, j, float(q["sue"]) if q["sue"] == q["sue"] and q["sue"] is not None else np.nan, bool(q["ger"]), i0 - idx.searchsorted(q["ilk"]), q["ilk"]))
    E_ = pd.DataFrame(ol, columns=["t", "bd", "i", "j", "sue", "ger", "yas", "ilk"]); say["gecmis basi belirsiz (disarida)"] = bas
    assert not E_.duplicated(["t", "bd"]).any() and (E_.yas >= 0).all()
    E_ = E_[E_.i + 1 < n_].copy(); E_["cq"] = [idx[i + 1].year * 4 + (idx[i + 1].month - 1) // 3 for i in E_.i]; E_ = E_[E_.cq >= 2015 * 4]
    son = pd.Series(np.arange(n_), index=[x.year * 4 + (x.month - 1) // 3 for x in idx]).groupby(level=0).max(); olg = {q for q, i in son.items() if n_ - 1 - i >= 120}
    say["ilk AL ureten sirket-rapor (2015+)"] = len(E_); say["olgunlasmamis"] = int((~E_.cq.isin(olg)).sum()); E_ = E_[E_.cq.isin(olg)].copy()
    say["tahmini yayin tarihli"] = int((~E_.ger).sum()); E_["n"] = E_.groupby("i").t.transform("size"); say["rakipsiz (tek yeni aday)"] = int((E_.n == 1).sum()); E2 = E_[E_.n >= 2].copy()
    dn = lambda q: 0 if q < 2018 * 4 else 1 if q < 2021 * 4 else 2 if q < 2025 * 4 else 3; DN = ["2015-17", "2018-20", "2021-24", "2025-26"]; ad_q = lambda q: f"{q // 4}/{q % 4 + 1}"
    g = E2.groupby("i"); GN = pd.DataFrame({"cq": g.cq.first(), "n": g.size(), "m": g.sue.count(), "fark": g.sue.nunique() >= 2}); GN["dn"] = GN.cq.map(dn); GN["tam"] = [int(al[i].sum()) for i in GN.index]
    say["secimli sirket-rapor"] = len(E2); say["puani eksik aday %"] = round(100 * E2.sue.isna().mean(), 1) if len(E2) else 0
    ay = GN[GN.fark].groupby("cq").size(); gq = sorted(q for q in olg if q >= 8060 and ay.get(q, 0) >= 3); nq = [sum(dn(q) == p for q in gq) for p in range(4)]; yet = len(gq) >= 24 and min(nq) >= 4
    L = [f"N1: YENI AL ADAYLARI ICINDE NET KAR SURPRIZIYLE SECIM ({asama}) 27 Ara 2026. Veri sonu {idx[-1]:%Y-%m-%d}. Yalniz olcum; canli degismedi.", " | ".join(f"{a}: {b}" for a, b in say.items()), "",
         "KAPSAM  donem | ilk AL sirket-rapor | rakipsiz | karsilastirma gunu | ayirt edici gun | gecerli ceyrek / olgun ceyrek | gun basina ortanca yeni aday / tam AL listesi"]
    for p in range(4):
        w, a = GN[GN.dn == p], E_[E_.cq.map(dn) == p]
        L.append(f"  {DN[p]} | {len(a)} | {int((a.n == 1).sum())} | {len(w)} | {int(w.fark.sum())} | {nq[p]} / {len({q for q in olg if q >= 8060 and dn(q) == p})} | {w.n.median():.0f} / {w.tam.median():.0f}")
    L += [f"  toplam gecerli ceyrek {len(gq)} (sart 24, her donemde 4) -> {'YETERLI' if yet else 'VERI YETERSIZ'}", "  ceyrek: ayirt edici gun  " + ", ".join(f"{ad_q(q)}:{ay.get(q, 0)}" for q in sorted(q for q in olg if q >= 8060))]
    # tam listeyle (devam eden AL'ler dahil) kac gunde secim var: yalniz sayim
    kay = [(i, int(al[i].sum())) for i in range(n_) if idx[i].year >= 2015]; tq = pd.DataFrame(kay, columns=["i", "n"]); tq["cq"] = [idx[i].year * 4 + (idx[i].month - 1) // 3 for i in tq.i]; tq["dn"] = tq.cq.map(dn)
    yg = set(E_.i); tq["yeni"] = tq.i.isin(yg)
    L += ["  tam AL listesinde >= 2 hisse olan gun: " + " | ".join(str(int(((tq.dn == p) & (tq.n >= 2)).sum())) for p in range(4)) + " ; bunlardan en az bir YENI aday olan: " + " | ".join(str(int(((tq.dn == p) & (tq.n >= 2) & tq.yeni).sum())) for p in range(4))]
    yq = tq[(tq.n >= 2) & tq.yeni & tq.cq.isin(olg)].groupby("cq").size(); y3 = [q for q in yq.index if yq[q] >= 3]; L.append(f"  (ayni bilgi: en az 1 yeni aday + liste >= 2 olan gunle >= 3 gunluk ceyrek: {len(y3)}, donem {[sum(dn(q) == p for q in y3) for p in range(4)]})")
    # B'den AL'e gecis: iyi bilancolu raporlardan kaci AL uretti, surprizin uctebirine gore
    ilkA = A[A.groupby(["t", "bd"]).giris.transform("min") == A.giris]; bb = ilkA[(ilkA.v3r >= 0.80) & (ilkA.giris >= "2015-01-01")].copy(); bb["al"] = [(t, b) in set(zip(E_.t, E_.bd)) for t, b in zip(bb.t, bb.bd)] if len(bb) < 1 else pd.Series(list(zip(bb.t, bb.bd)), index=bb.index).isin(set(zip(E_.t, E_.bd)))
    bb["u"] = bb.groupby("giris").sue_nk.rank(pct=True); L.append("  iyi bilancoyla gelen raporlarin AL uretme payi, surprizin alt / orta / ust uctebiri: " + " / ".join(f"%{100 * bb[(bb.u > a) & (bb.u <= b)].al.mean():.0f}" for a, b in ((0, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 1.01))))
    dg = {}
    for i in range(n_):
        if idx[i].year >= 2015:
            m = (Vv[i] >= 0.80) & san
            for s, c in zip(*np.unique(Sv[i][m], return_counts=True)):
                dg[s] = dg.get(s, 0) + int(c)
    top = sum(dg.values()); L.append("  v3 >= 0,80 hisse-gunlerinin durumu: " + ", ".join(f"{s} %{100 * c / top:.1f}" for s, c in sorted(dg.items(), key=lambda a: -a[1])))
    if asama == "kapsam" or not yet:
        txt = "\n".join(L); (R / ("n1_kapsam.txt" if asama == "kapsam" else "n1_sonuc.txt")).write_text(txt, encoding="utf-8"); print(txt, flush=True); return
    Cf = C.ffill(limit=10).values.astype(float); e = E2.i.values + 1; j = E2.j.values; E2["c"] = 0.002 + 0.5 * SPv[e, j]; p0 = Cv[e, j]; yok = ~np.isfinite(p0); E2["yok"] = yok; ileri = 0
    for h in (60, 120):
        br = Cf[e + h, j] / p0 - 1; ileri += int((~np.isfinite(br) & ~yok).sum()); E2[f"b{h}"] = np.where(yok, 0.0, br); E2[f"r{h}"] = np.where(yok, 0.0, (1 + br) / (1 + E2.c.values) - 1)
    L += ["", f"GECERLILIK: tekrar {int(E2.duplicated(['t', 'bd']).sum())}; e'de fiyat yok {int(yok.sum())} ({','.join(E2[E2.yok].t)}); ileri fiyati kayip {ileri}"]
    rows = []
    for i, w in E2.groupby("i"):
        v = w[w.sue.notna()]; o = {"i": i, "cq": w.cq.iloc[0], "n": len(w), "m": len(v), "ayirt": v.sue.nunique() >= 2}
        ld = v[v.sue == v.sue.max()] if len(v) else v; o["lider"] = tuple(ld.t); o["yas"] = ld.yas.mean() if len(ld) else np.nan
        for c in ("r60", "r120", "b60", "b120"):
            o[c] = len(v) / len(w) * (ld[c].mean() - v[c].mean()) if len(v) >= 2 else 0.0
        rows.append(o)
    G = pd.DataFrame(rows); G = G[G.cq.isin(gq)].copy(); G["dn"] = G.cq.map(dn); q_ = lambda W, c: W.groupby("cq")[c].mean(); p = lambda v: "-" if v != v else f"{100 * v:+.2f}"
    f60, f120 = q_(G, "r60"), q_(G, "r120"); m60, t60, _p = karne_nw(f60); m120, t120, _ = karne_nw(f120); D60 = [f60[[x for x in f60.index if dn(x) == k]].mean() for k in range(4)]; D120 = [f120[[x for x in f120.index if dn(x) == k]].mean() for k in range(4)]
    L += ["", "SONUC (puan, giris maliyeti sonrasi). donem | gecerli ceyrek | karsilastirma / ayirt edici gun | lider sirket | 60 | 120 | ikisi de arti"]
    for k in range(4):
        w = G[G.dn == k]; L.append(f"  {DN[k]} | {nq[k]} | {len(w)} / {int(w.ayirt.sum())} | {len(set(x for a in w[w.ayirt].lider for x in a))} | {p(D60[k])} | {p(D120[k])} | {'evet' if D60[k] > 0 and D120[k] > 0 else 'hayir'}")
    ay_ = G[G.ayirt]; L.append(f"  TOPLAM | {len(gq)} | {len(G)} / {len(ay_)} | {len(set(x for a in ay_.lider for x in a))} | {p(m60)} | {p(m120)} | t60 {t60:+.2f} (t120 {t120:+.2f}) | brut {p(q_(G, 'b60').mean())} / {p(q_(G, 'b120').mean())}")
    lo = {}
    for s in sorted(set(x for a in ay_.lider for x in a)):
        w = G[[not (y and s in a) for y, a in zip(G.ayirt, G.lider)]]; lo[s] = q_(w, "r60").mean() if len(w) else np.nan
    mn = min(lo, key=lo.get); sart = [("1 60g > 0 ve t60 >= 3", m60 > 0 and t60 >= 3), ("2 120g > 0", m120 > 0), ("3 en az 3 donemde ikisi de > 0", sum(a > 0 and b > 0 for a, b in zip(D60, D120)) >= 3),
                                           ("4 2025-26 ikisi de >= 0", D60[3] >= 0 and D120[3] >= 0), ("5 tek sirkete bagli degil", lo[mn] > 0)]
    L += [f"  lider sirketler tek tek cikinca en dusuk 60g: {p(lo[mn])} ({mn})", "", "SARTLAR: " + " | ".join(f"{a}: {'TAMAM' if b else 'KALDI'}" for a, b in sart), "KARAR: " + ("GECERSIZ (ileri fiyat kaybi)" if ileri else "KABUL (canliya kendiliginden girmez)" if all(b for _, b in sart) else "RET")]
    en = f60.idxmax(); L += ["", "ACIKLAMA (karar disi)", f"  liderin kurayi gecme payi (ayirt edici gun) %{100 * (ay_.r60 > 0).mean():.0f} / 120g %{100 * (ay_.r120 > 0).mean():.0f}; gunluk fark ortancasi {p(ay_.r60.median())} / {p(ay_.r120.median())}; en iyi ceyrek {ad_q(en)} cikinca 60g {p(f60.drop(en).mean())}; arti ceyrek %{100 * (f60 > 0).mean():.0f}",
          "  liderin rapor yasi (seans): " + " | ".join(f"{ad}: {len(w)} gun, {p(w.r60.mean())} / {p(w.r120.mean())}" for ad, w in (("0-30", ay_[ay_.yas <= 30]), ("31-60", ay_[(ay_.yas > 30) & (ay_.yas <= 60)]), ("61+", ay_[ay_.yas > 60]))),
          f"  ortalama alis maliyeti %{100 * E2.c.mean():.2f}; ortanca tam liste {G.i.map(lambda i: al[i].sum()).median():.0f}, yeni aday {G.n.median():.0f}"]
    E2["gun"] = idx[E2.i.values]; E2.to_csv(R / "n1_aday.csv.gz", index=False, compression="gzip")
    txt = "\n".join(L); (R / "n1_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)

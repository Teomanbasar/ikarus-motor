"""Temel analiz: Is Yatirim mali tablo servisinden ceyreklik veriler, Turkiye'ye uyarlanmis F-skoru.
Bulutta (GitHub Actions) calisir; haftada bir yeterli (bilancolar ceyreklik).

Kullanim:
  python -m ikarus.temel ornek THYAO BIMAS        -> temel/ornek_<HISSE>.json (ham veri)
  python -m ikarus.temel hesapla [HISSE ...]      -> temel/temel.json (tum BIST ya da verilenler)

F-skoru (sanayi/hizmet sirketleri, 9 madde, her "evet" 1 puan; akim kalemleri son 4 ceyrek toplami):
  Karlilik : 1 net kar > 0 | 2 faaliyetlerden nakit > 0 | 3 ozsermaye karliligi (ROE) gecen yildan yuksek
             4 faaliyet nakdi > net kar (kar gercek mi)
  Borc     : 5 net borc / FAVOK gecen yildan dusuk (ya da net nakit) | 6 cari oran gecen yildan yuksek
             7 bedelli sermaye artirimi yok (son 4 ceyrek)
  Buyume   : 8 ozkaynak M3'ten hizli buyudu (reel buyume) | 9 brut kar marji gecen yildan yuksek
Bankalar (5 madde): net kar > 0 | ROE gecen yildan yuksek | ozkaynak M3'ten hizli | net faiz geliri M3'ten hizli |
  ROE >= %30 (yuksek faiz ortaminda kabaca alt sinir)
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date

import pandas as pd
import requests

from . import data as D

URL = "https://www.isyatirim.com.tr/_layouts/15/IsYatirim.Website/Common/Data.aspx/MaliTablo"
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
R = D.ROOT / "temel"


def donemler(son_yil: int, son_ay: int, adet: int):
    y, m = son_yil, son_ay
    out = []
    for _ in range(adet):
        out.append((y, m))
        m -= 3
        if m <= 0:
            m += 12; y -= 1
    return out


def _cek4(hisse, grup, dl):
    p = {"companyCode": hisse, "exchange": "TRY", "financialGroup": grup}
    for i, (y, m) in enumerate(dl, 1):
        p[f"year{i}"] = y; p[f"period{i}"] = m
    for deneme in range(3):
        try:
            r = requests.get(URL, params=p, headers=HDR, timeout=30)
            r.raise_for_status()
            js = r.json()
            return js.get("value") or []
        except Exception:
            time.sleep(2 + 3 * deneme)
    return []


# F-skoru kural surumu. 1 = yayindaki; 2 = aday (7 Kas 2026): ROE ve nakit>kar maddeleri negatifte gecmez,
# bedelli maddesi ana ortakligin odenmis sermayesine bakar (konsolide "sermaye artirimi" bagli ortakliktan gelebilir).
SURUM = 2  # 8 Kas 2026: Teoman onayi ile 2'ye gecildi (bt: temel/bt_sonuc_v1/v2.txt)

KODLAR = {"1A", "1AA", "1AB", "1BL", "1Z", "2A", "2AA", "2BA", "2N", "2O", "2OA", "3C", "3D", "3DF", "3Z", "4B", "4C", "4CB", "4CBC"}


PK_KOD = {"1AA", "1AB", "1AC", "1AD", "1AE", "1B", "1BA", "1BB", "1BC", "2A", "2B", "2AA", "2BA", "2AAGAC", "2BBBA", "2BG",
          "2AAGCA", "2BDA", "1BL", "3Z"}


def gecmis_pk(ceyrek: int = 16, butce_dk: float = 100, isci: int = 4):
    """22 Kas: net parasal pozisyon tahmini icin bilanco kalemleri (parasal varlik/yukumluluk) -> temel/gecmis_pk.json.gz."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor, as_completed
    f = R / "gecmis_pk.json.gz"
    G = json.loads(gzip.decompress(f.read_bytes())) if f.exists() else {}
    hisseler = [h for h in D.bist_list()["ticker"].tolist() if h not in G]
    t0 = time.time()

    def is_(h):
        if time.time() - t0 > butce_dk * 60:
            return h, None, None
        grup, tab = cek(h, ceyrek)
        return h, grup, tab
    n = 0
    with ThreadPoolExecutor(isci) as ex:
        for fut in as_completed([ex.submit(is_, h) for h in hisseler]):
            try:
                h, grup, tab = fut.result()
            except Exception as e:
                print("hata", e); continue
            if grup is None:
                continue
            G[h] = {"grup": grup, "tab": {f"{y}/{m}": {k: v for k, v in val.items() if k in PK_KOD} for (y, m), val in tab.items()}}
            n += 1
            if n % 100 == 0:
                print(f"pk {n}/{len(hisseler)} {time.time() - t0:.0f} sn")
                f.write_bytes(gzip.compress(json.dumps(G, separators=(",", ":")).encode()))
    f.write_bytes(gzip.compress(json.dumps(G, separators=(",", ":")).encode()))
    print(f"gecmis_pk: {n} yeni, dosyada {len(G)} hisse ({time.time() - t0:.0f} sn)")


def gecmis_eski(butce_dk: float = 110, isci: int = 4):
    """23 Kas (Teoman: 'veriler normal bir piyasada ne kadar calisir?'). 2013/3-2019/9 ceyrekleri -> temel/gecmis_uzun.json.gz
    (gecmis.json.gz + eski ceyrekler; artimli)."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor, as_completed
    fu = R / "gecmis_uzun.json.gz"
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    U = json.loads(gzip.decompress(fu.read_bytes())) if fu.exists() else {}
    donemler = [(y, m) for y in range(2013, 2020) for m in (3, 6, 9, 12)]
    yap = [h for h in G if not U.get(h, {}).get("eski_tamam")]
    t0 = time.time()
    def is_(h):
        if time.time() - t0 > butce_dk * 60:
            return h, None
        grup = G[h]["grup"]
        tab = {}
        for i in range(0, len(donemler), 4):
            dl = donemler[i:i + 4]
            for it in _cek4(h, grup, dl):
                kod = it.get("itemCode")
                if kod not in KODLAR:
                    continue
                for j, (y, m) in enumerate(dl, 1):
                    v = it.get(f"value{j}")
                    if v not in (None, ""):
                        try:
                            tab.setdefault(f"{y}/{m}", {})[kod] = float(v)
                        except (TypeError, ValueError):
                            pass
        return h, tab
    n = 0
    with ThreadPoolExecutor(isci) as ex:
        for fut in as_completed([ex.submit(is_, h) for h in yap]):
            h, tab = fut.result()
            if tab is None:
                continue
            U[h] = {"grup": G[h]["grup"], "eski": tab, "eski_tamam": True}
            n += 1
            if n % 100 == 0:
                print(f"eski {n}/{len(yap)} {time.time() - t0:.0f} sn")
                fu.write_bytes(gzip.compress(json.dumps(U, separators=(",", ":")).encode()))
    fu.write_bytes(gzip.compress(json.dumps(U, separators=(",", ":")).encode()))
    kalan = sum(1 for h in G if not U.get(h, {}).get("eski_tamam"))
    dolu = sum(1 for h in U if U[h].get("eski"))
    print(f"gecmis_eski: {n} yeni, eski verisi olan {dolu}/{len(G)}, kalan {kalan}")
    return kalan


DIG_KOD = {"3DD", "3DE"}


def gecmis_dig(butce_dk: float = 150, isci: int = 4):
    """5 Ara: standart FAVOK icin 'diger faaliyet gelir/giderleri' (3DD, 3DE), 2013/3-2026/9 -> temel/gecmis_dig.json.gz (artimli)."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor, as_completed
    fd = R / "gecmis_dig.json.gz"
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    U = json.loads(gzip.decompress(fd.read_bytes())) if fd.exists() else {}
    donemler = [(y, m) for y in range(2013, 2027) for m in (3, 6, 9, 12) if (y, m) <= (2026, 9)]
    yap = [h for h in G if G[h].get("grup") == "XI_29" and not U.get(h, {}).get("tamam")]
    t0 = time.time()
    def is_(h):
        if time.time() - t0 > butce_dk * 60:
            return h, None
        tab = {}
        for i in range(0, len(donemler), 4):
            dl = donemler[i:i + 4]
            for it in _cek4(h, "XI_29", dl):
                kod = it.get("itemCode")
                if kod not in DIG_KOD:
                    continue
                for j, (y, m) in enumerate(dl, 1):
                    v = it.get(f"value{j}")
                    if v not in (None, ""):
                        try:
                            tab.setdefault(f"{y}/{m}", {})[kod] = float(v)
                        except (TypeError, ValueError):
                            pass
        return h, tab
    n = 0
    with ThreadPoolExecutor(isci) as ex:
        for fut in as_completed([ex.submit(is_, h) for h in yap]):
            h, tab = fut.result()
            if tab is None:
                continue
            U[h] = {"tab": tab, "tamam": True}
            n += 1
            if n % 100 == 0:
                print(f"dig {n}/{len(yap)} {time.time() - t0:.0f} sn")
                fd.write_bytes(gzip.compress(json.dumps(U, separators=(",", ":")).encode()))
    fd.write_bytes(gzip.compress(json.dumps(U, separators=(",", ":")).encode()))
    kalan = sum(1 for h in G if G[h].get("grup") == "XI_29" and not U.get(h, {}).get("tamam"))
    print(f"gecmis_dig: {n} yeni, dosyada {len(U)}, kalan {kalan}")
    return kalan


YENI_KOD = {"1AA", "1AB", "1AC", "1AF", "1BG", "1BH", "1BL", "2AA", "2BA", "2AAGAA", "2N", "2O", "3C", "3D", "3DA", "3DB", "3DC", "3DD", "3DE", "3DF", "3HA", "3HAA", "3HB", "3HC", "3Z",
            "4B", "4BC", "4BD", "4C", "4CAI", "4CB"}   # 29 Ara: Teoman'in temel analiz onerileri testi; oranlar tek kaynaktan kurulsun diye mevcut kalemler de yeniden alinir


def gecmis_yeni(butce_dk: float = 150, isci: int = 4):
    """29 Ara: YENI_KOD, 2013/3-2026/9 -> temel/gecmis_yeni.json.gz (artimli; gecmis_dig ile ayni yol). Yalniz test verisi."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor
    fd = R / "gecmis_yeni.json.gz"
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    U = json.loads(gzip.decompress(fd.read_bytes())) if fd.exists() else {}
    donemler = [(y, m) for y in range(2013, 2027) for m in (3, 6, 9, 12) if (y, m) <= (2026, 9)]
    donemler = [donemler[i:i + 4] for i in range(0, 52, 4)] + [donemler[-4:]]   # servis dortten az donemde bos donuyor: son grup 2025/12-2026/9
    yap = [h for h in G if G[h].get("grup") == "XI_29" and not U.get(h, {}).get("tamam3")]; t0 = time.time(); n = 0
    yaz = lambda: fd.write_bytes(gzip.compress(json.dumps(U, separators=(",", ":")).encode()))

    def is_(h):
        if time.time() - t0 > butce_dk * 60:
            return h, None
        tab = dict(U.get(h, {}).get("tab") or {})
        for dl in (donemler[-1:] if tab else donemler):
            for it in _cek4(h, "XI_29", dl):
                if it.get("itemCode") not in YENI_KOD:
                    continue
                for j, (y, m) in enumerate(dl, 1):
                    v = it.get(f"value{j}")
                    if v not in (None, ""):
                        try:
                            tab.setdefault(f"{y}/{m}", {})[it["itemCode"]] = float(v)
                        except (TypeError, ValueError):
                            pass
        return h, tab
    with ThreadPoolExecutor(isci) as ex:
        for h, tab in ex.map(is_, yap):
            if tab is None:
                continue
            U[h] = {"tab": tab, "tamam": bool(tab), "tamam3": True}; n += 1
            if n % 100 == 0:
                print(f"yeni {n}/{len(yap)} {time.time() - t0:.0f} sn"); yaz()
    yaz(); kalan = sum(1 for h in G if G[h].get("grup") == "XI_29" and not U.get(h, {}).get("tamam3"))
    print(f"gecmis_yeni: {n} yeni, dosyada {len(U)}, kalan {kalan}"); return kalan if n > 5 else 0


EK_KOD = {"4BE", "4BEB"}  # 13 Ara: net yabanci para pozisyonu (ve hedge dahil); bilanco kalemi, ham (birim cevrilmez)


def gecmis_ek(butce_dk: float = 150, isci: int = 4):
    """13 Ara: doviz pozisyonu testi icin 4BE/4BEB, 2013/3-2026/9 -> temel/gecmis_ek.json.gz (artimli; gecmis_dig ile ayni yol)."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor
    fd = R / "gecmis_ek.json.gz"
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    U = json.loads(gzip.decompress(fd.read_bytes())) if fd.exists() else {}
    donemler = [(y, m) for y in range(2013, 2027) for m in (3, 6, 9, 12) if (y, m) <= (2026, 9)]
    yap = [h for h in G if G[h].get("grup") == "XI_29" and not U.get(h, {}).get("tamam")]
    t0 = time.time()

    def is_(h):
        if time.time() - t0 > butce_dk * 60:
            return h, None
        tab = {}
        for i in range(0, len(donemler), 4):
            dl = donemler[i:i + 4]
            for it in _cek4(h, "XI_29", dl):
                kod = it.get("itemCode")
                if kod not in EK_KOD:
                    continue
                for j, (y, m) in enumerate(dl, 1):
                    v = it.get(f"value{j}")
                    if v not in (None, ""):
                        try:
                            tab.setdefault(f"{y}/{m}", {})[kod] = float(v)
                        except (TypeError, ValueError):
                            pass
        return h, tab
    n = 0
    with ThreadPoolExecutor(isci) as ex:
        for h, tab in ex.map(is_, yap):
            if tab is None:
                continue
            U[h] = {"tab": tab, "tamam": True}
            n += 1
            if n % 100 == 0:
                print(f"ek {n}/{len(yap)} {time.time() - t0:.0f} sn")
                fd.write_bytes(gzip.compress(json.dumps(U, separators=(",", ":")).encode()))
    fd.write_bytes(gzip.compress(json.dumps(U, separators=(",", ":")).encode()))
    kalan = sum(1 for h in G if G[h].get("grup") == "XI_29" and not U.get(h, {}).get("tamam"))
    print(f"gecmis_ek: {n} yeni, dosyada {len(U)}, kalan {kalan}")
    return kalan


def gecmis_birlesik():
    """gecmis.json.gz + eski ceyrekler (uzun test icin)."""
    import gzip
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    fu = R / "gecmis_uzun.json.gz"
    if fu.exists():
        U = json.loads(gzip.decompress(fu.read_bytes()))
        for h, u in U.items():
            if h in G:
                for k, v in (u.get("eski") or {}).items():
                    G[h]["tab"].setdefault(k, v)
    fd = R / "gecmis_dig.json.gz"
    if fd.exists():   # 5 Ara: diger faaliyet gelir/giderleri (standart FAVOK icin)
        Dg = json.loads(gzip.decompress(fd.read_bytes()))
        for h, u in Dg.items():
            if h in G:
                for k, v in (u.get("tab") or {}).items():
                    if k in G[h]["tab"]:
                        G[h]["tab"][k].update(v)
    fe = R / "gecmis_ek.json.gz"
    if fe.exists():   # 13 Ara: doviz pozisyonu (4BE, 4BEB)
        Eg = json.loads(gzip.decompress(fe.read_bytes()))
        for h, u in Eg.items():
            if h in G:
                for k, v in (u.get("tab") or {}).items():
                    if k in G[h]["tab"]:
                        G[h]["tab"][k].update(v)
    return G


def gecmis(ceyrek: int = 28, butce_dk: float = 120, isci: int = 4):
    """Geriye donuk test icin tum BIST'in uzun ceyrek gecmisi -> temel/gecmis.json.gz (yalniz gereken kalemler)."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor, as_completed
    R.mkdir(exist_ok=True)
    f = R / "gecmis.json.gz"
    G = json.loads(gzip.decompress(f.read_bytes())) if f.exists() else {}
    hisseler = [h for h in D.bist_list()["ticker"].tolist() if h not in G]
    t0 = time.time()

    def yaz():
        f.write_bytes(gzip.compress(json.dumps(G, separators=(",", ":")).encode()))

    def is_(h):
        if time.time() - t0 > butce_dk * 60:
            return h, None, None
        grup, tab = cek(h, ceyrek)
        return h, grup, tab
    n = 0
    with ThreadPoolExecutor(isci) as ex:
        for fut in as_completed([ex.submit(is_, h) for h in hisseler]):
            try:
                h, grup, tab = fut.result()
            except Exception as e:
                print("hata", e); continue
            if grup is None:
                continue
            G[h] = {"grup": grup, "tab": {f"{y}/{m}": {k: v for k, v in val.items() if k in KODLAR} for (y, m), val in tab.items()}}
            n += 1
            if n % 50 == 0:
                print(f"{n}/{len(hisseler)} {time.time() - t0:.0f} sn"); yaz()
    yaz()
    print(f"gecmis: {n} yeni, dosyada {len(G)} hisse ({time.time() - t0:.0f} sn)")


def cek(hisse: str, ceyrek: int = 12):
    """{(yil, ay): {kod: deger}}, grup ("XI_29" sanayi / "UFRS" banka)."""
    bugun = date.today()
    son_ay = ((bugun.month - 1) // 3) * 3  # icinde bulunulan ceyrekten onceki ceyrek sonu
    son_yil = bugun.year
    if son_ay == 0:
        son_ay, son_yil = 12, son_yil - 1
    dl = donemler(son_yil, son_ay, ceyrek)
    for grup in ("XI_29", "UFRS"):
        tab = {}
        for i in range(0, len(dl), 4):
            parca = dl[i:i + 4]
            for it in _cek4(hisse, grup, parca):
                for j, d in enumerate(parca, 1):
                    v = it.get(f"value{j}")
                    if v not in (None, ""):
                        tab.setdefault(d, {})[it["itemCode"]] = float(v)
            time.sleep(0.3)
        # dolu donemler: toplam varlik/aktif > 0
        tab = {d: v for d, v in tab.items() if (v.get("1BL") or v.get("1Z") or 0) > 0 or (v.get("3C") or v.get("3A") or 0) != 0}
        if tab and ceyrek <= 12 and yarim_yillik(tab):
            # 24 Kas: yari yillik sirketlerde 12 ceyrek = 6 bilanco; surpriz icin en az 4 gecmis fark lazim -> 8 ceyrek daha
            ek = donemler(*min(dl), 9)[1:]
            for i in range(0, len(ek), 4):
                parca = ek[i:i + 4]
                if len(parca) < 4:
                    break
                for it in _cek4(hisse, grup, parca):
                    for j, d in enumerate(parca, 1):
                        v = it.get(f"value{j}")
                        if v not in (None, ""):
                            tab.setdefault(d, {})[it["itemCode"]] = float(v)
                time.sleep(0.3)
            tab = {d: v for d, v in tab.items() if (v.get("1BL") or v.get("1Z") or 0) > 0 or (v.get("3C") or v.get("3A") or 0) != 0}
        if tab:
            return grup, tab
    return None, {}


# --- Ilk gorulen degerler arsivi (15 Kas 2026) ---
# Is Yatirim bir donemin degerini o donemi iceren EN SON rapordan verir. Yeni ceyrek yayinlaninca gecen yilin
# ayni donemi enflasyona gore duzeltilmis (bugunku TL) gelir; bazi hisselerde de gelmez (birim_test: 120 hissenin
# ~%60'inda 2025/9 gelir kalemleri x1.30 degisti, digerlerinde ayni kaldi). Biz zaten M3'e boldugumuz icin
# duzeltilmis deger iki kez enflasyondan arindirilir. Cozum: her donemin ILK gorulen degerini sakla (temel/ilk.json.gz,
# tum BIST tek dosya), canli deger ile ilk deger arasindaki orani (yeniden_oran) M3 carpanindan dus.
ILK = None


def ilk_yukle():
    global ILK
    import gzip
    if ILK is None:
        f = R / "ilk.json.gz"
        if f.exists():
            ILK = json.loads(gzip.decompress(f.read_bytes()))
        else:  # ilk kurulum: 6 Kas 2026 gecmis cekimi
            g = R / "gecmis.json.gz"
            ILK = {h: v["tab"] for h, v in json.loads(gzip.decompress(g.read_bytes())).items()} if g.exists() else {}
    return ILK


def ilk_kaydet():
    import gzip
    if ILK is not None:
        (R / "ilk.json.gz").write_bytes(gzip.compress(json.dumps(ILK, separators=(",", ":")).encode()))


def yeniden_oran(h, tab, guncelle=True):
    """{(donem, 'g'|'b'): canli/ilk orani} (yalniz farkli olanlar). 'g' gelir/nakit, 'b' bilanco kalemleri.
    guncelle: arsivde olmayan donem/kalemleri ilk gorulen deger olarak ekler."""
    import numpy as np
    A = ilk_yukle().setdefault(h, {})
    out = {}
    for (y, m), val in tab.items():
        k = f"{y}/{m}"
        e = A.get(k)
        if e is not None:
            for tur in ("g", "b"):
                r = [v / e[kod] for kod, v in val.items()
                     if kod in KODLAR and (kod[0] in "34") == (tur == "g") and e.get(kod) and v and v * e[kod] > 0 and abs(e[kod]) > 1e3]
                if len(r) >= 3:
                    md = float(np.median(r))
                    if abs(md - 1) > 0.003 and np.mean([abs(x / md - 1) < 0.01 for x in r]) >= 0.6:  # kalemlerin cogu ayni oranla degismis
                        out[((y, m), tur)] = md
        if guncelle:
            hedef = A.setdefault(k, {})
            for kod, v in val.items():
                if kod in KODLAR and kod not in hedef:
                    hedef[kod] = v
    return out



# --- 5 Ara 2026: TMS 29 birim duzeltmesi (yalniz geriye donuk testler icin) ---
# Is Yatirim bir donemin rakamini o donemi iceren EN SON rapordan verir. TMS 29 raporlari karsilastirma rakamlarini
# kendi donem sonu TL'sine ceker. Bu yuzden tek seferde cekilen gecmis veride donemler farkli TL birimlerinde:
#   - ara donem gelir/nakit (3x, 4x): sonraki yilin ayni ceyregi verideyse o raporun birimine cekilmis.
#   - yil sonu (gelir ve bilanco): sonraki yilin verideki EN SON raporunun birimine cekilmis (birim_test: 2025/12 x1,056).
#   - ara donem bilancosu: yalniz kendi raporunda -> degismez.
#   - 2022 yil sonu: ilk TMS 29 raporunda (2023/12) duzeltildi; 2022 rakamlari nominaldi -> gelir/nakit ay ortalamasi TUFE
#     ile geri cevrilir, bilanco parasal olmayan kalemler yuzunden cevrilemez -> silinir (Eylul 2022 bilancosu kullanilir).
#   - 2023 ara donemleri: ilk rapor nominaldi (TMS 29 oncesi) -> ay ortalamasi TUFE ile.
# Kontrol (gecmis.json.gz, satis): 4. ceyregin yildaki payi 2022'de 0,63 -> 0,29; 3. ceyregin 9 aydaki payi 2025'te 0,25 -> 0,39.
# Kalan, muhasebe gecisinin kendisinden gelen ve gercek zamanda da gorulen tek pürüz: 2023 4. ceyrek (yil TMS 29, 9 ay nominal).
# 3DD/3DE (gecmis_dig, 5 Ara'da ayri cekildi) ve 2OA (odenmis sermaye, nominal) dokunulmaz.
# 24 Ara: fonksiyonel para birimi doviz oldugu icin TMS 29 UYGULAMAYAN sirketler (Midas, 9 Sub 2024 listesi, 25 sirket; + MEGMT: ikinci
# Midas listesi ve 2022/12 rakami yeniden duzenlenmemis). Rakamlari zaten ilk aciklanan haliyle durur; TUFE'ye bolmek kari yariya indiriyordu
# (EREGL 2022: aciklanan 18,0 mr, testte 9,4 mr).
TMS29_MUAF = {"ALCTL", "ARENA", "BRSAN", "BRYAT", "CLEBI", "DOCO", "DOKTA", "ENKAI", "EREGL", "HTTBT", "HUNER", "INGRM", "ISDMR", "KARYE",
              "KLMSN", "KOPOL", "KORDS", "NETAS", "PARSN", "PENTA", "PGSUS", "SEKUR", "TATEN", "TAVHL", "THYAO", "MEGMT"}
MUAF_KULLAN = True
BANKA_HAM_KULLAN = False   # 25 Ara (test): bankalar TMS 29 uygulamaz (BDDK); TUFE'ye bolmek AKBNK 2022 karini 60 -> 31 mr yapiyordu


def ilk_birim(G, haric=("3DD", "3DE", "2OA", "4BE", "4BEB")):
    tf = D.tufe(update=False)

    def cpi(y, m):
        v = tf.get(pd.Timestamp(y, m, 1))
        return float(v) if v is not None and v == v else None

    def ort(y, m):
        ay = [cpi(y, i) for i in range(1, m + 1)]
        return sum(ay) / len(ay) if all(ay) else None

    out = {}
    for h, g in G.items():
        if (MUAF_KULLAN and h in TMS29_MUAF) or (BANKA_HAM_KULLAN and g["grup"] == "UFRS"):
            out[h] = g
            continue
        tab = g["tab"]
        keys = {tuple(map(int, k.split("/"))) for k in tab}
        yeni = {}
        for k, v in tab.items():
            y, m = map(int, k.split("/"))
            fg = fb = 1.0
            if m == 12:
                son = max([mm for (yy, mm) in keys if yy == y + 1], default=None)
                if y == 2022:
                    if (2023, 12) in keys:
                        a_, b_ = cpi(2023, 12), ort(2022, 12)
                        fg = a_ / b_ if a_ and b_ else 1.0
                        fb = None
                elif y >= 2023 and son is not None:
                    a_, b_ = cpi(y + 1, son), cpi(y, 12)
                    if a_ and b_:
                        fg = fb = a_ / b_
            elif (y + 1, m) in keys and y + 1 >= 2024:
                a_ = cpi(y + 1, m)
                b_ = cpi(y, m) if y >= 2024 else ort(y, m)
                if a_ and b_:
                    fg = a_ / b_
            nv = {}
            for kod, val in v.items():
                if val is None or kod in haric:
                    nv[kod] = val
                    continue
                f = fg if kod[0] in "34" else fb
                if f is None:
                    continue
                nv[kod] = val / f if f != 1.0 else val
            yeni[k] = nv
        out[h] = dict(g, tab=yeni)
    return out

def _ttm(tab, d, kod):
    """Son 4 ceyrek toplami (gelir/nakit kalemleri yil ici kumulatif gelir)."""
    y, m = d
    if m == 12:
        return tab.get(d, {}).get(kod)
    a = tab.get(d, {}).get(kod); fy = tab.get((y - 1, 12), {}).get(kod); ay = tab.get((y - 1, m), {}).get(kod)
    if None in (a, fy, ay):
        return None
    return a + fy - ay


def _m3_oran(m3, d1, d0):
    """d0'dan d1'e M3 buyume carpani (ay damgali seri)."""
    def deger(d):
        t = pd.Timestamp(d[0], d[1], 1)
        s = m3[m3.index <= t]
        return float(s.iloc[-1]) if len(s) else None
    a, b = deger(d1), deger(d0)
    return a / b if a and b else None


def _bilanco_donemi(tab, d):
    """Bilancosu dolu en yakin donem (d ya da oncesi, en fazla 2 ceyrek geri). Is Yatirim'da bazi
    ceyreklerin bilancosu bos gelebiliyor (ornek AKBNK 2025/9)."""
    y, m = d
    for _ in range(3):
        v = tab.get((y, m), {})
        if (v.get("1BL") or v.get("1Z") or 0) > 0:
            return (y, m)
        m -= 3
        if m <= 0:
            m += 12; y -= 1
    return d


def _bol(a, b):
    try:
        return a / b if a is not None and b not in (None, 0) else None
    except Exception:
        return None


def yarim_yillik(tab):
    """24 Kas: yalniz 6 ve 12. ay bilancosu aciklayan sirket (AYES, BALAT, ORMA, YONGA ... 12 sirket)."""
    ks = [k for k in tab if isinstance(k, tuple)]
    return bool(ks) and all(k[1] in (6, 12) for k in ks) and len(ks) >= 3


def ceyreklik(tab, d, kod):
    """Yalniz o ceyregin akim degeri (tablolar yil ici kumulatif).
    24 Kas: yari yillik aciklayan sirketlerde 'ceyrek' yerine yarim yil (H1 = 6. ay, H2 = 12. ay - 6. ay); gecen yilin
    ayni yarisiyla karsilastirilir, boylece suprizler ve satis buyumesi bu sirketlerde de hesaplanir."""
    y, m = d
    a = tab.get(d, {}).get(kod)
    if a is None:
        return None
    if m == 3:
        return a
    p = tab.get((y, m - 3), {}).get(kod)
    if p is None and m in (6, 12) and yarim_yillik(tab):
        if m == 6:
            return a
        p6 = tab.get((y, 6), {}).get(kod)
        return None if p6 is None else a - p6
    return None if p is None else a - p


def isaretler(tab, m3, d, yo=None, esas=None):
    """esas (25 Ara, yalniz test): dd -> (tablo, yo) | None; ceyrek/yil hesaplari o donemin tutarli olcu birimindeki tablosundan alinir (temel_bt2.birim_tablo)."""
    if esas is not None:
        return _isaretler_esas(tab, m3, d, yo or {}, esas)
    return _isaretler(tab, m3, d, yo)


def _isaretler_esas(tab, m3, d, yo, esas):
    """isaretler ile ayni tanimlar; fark: her donem tek olcu biriminde. Gecmis farklar kendi donemlerinin TL'sinde tutulur (eski tanim)."""
    import numpy as np
    out = {}; fark = {"3Z": [], "3DF": []}
    N = esas((2023, 9))[0]
    for dd in sorted(set(k for k in tab if isinstance(k, tuple) and k <= d) | set(k for k in N if k <= d)):
        e = esas(dd)
        if e is None:
            continue
        tx, yx = e; d1 = (dd[0] - 1, dd[1]); m = _m3_oran(m3, dd, d1)
        if not m:
            continue
        m *= yx.get((dd, "g"), 1.0) / yx.get((d1, "g"), 1.0)
        for kod, ad in (("3Z", "sue_nk"), ("3DF", "sue_faal")):
            q, q1 = ceyreklik(tx, dd, kod), ceyreklik(tx, d1, kod)
            if q is None or q1 is None:
                continue
            f = (q - q1 * m) / yx.get((dd, "g"), 1.0)
            if dd == d:
                g = fark[kod][-8:]
                if len(g) >= 4:
                    oz = tx.get(dd, {}).get("2O") or 0; p = float(np.std(g)) + (0.005 * abs(oz) if oz else 0)
                    if p > 0:
                        out[ad] = f / p
            fark[kod].append(f)
    y, m_ = d; d1 = (y - 1, m_); dq = (y, m_ - 3) if m_ > 3 else (y - 1, 12)
    if dq not in tab and dq not in N and m_ in (6, 12) and yarim_yillik(tab):
        dq = (y, 6) if m_ == 12 else (y - 1, 12)

    def roe(dd):
        tx = tab if dd >= (2023, 12) else N
        nk = _ttm(tx, dd, "3Z"); oz = tx.get(_bilanco_donemi(tx, dd), {}).get("2O")
        return None if nk is None or not oz or oz <= 0 else nk / oz, nk
    (r0, nk0), (rq, _) = roe(d), roe(dq)
    if r0 is not None and rq is not None:
        out["roe_ivme"] = r0 - rq
    m = _m3_oran(m3, d, d1); e = esas(d)
    if e is not None and m:
        m *= yo.get((d, "g"), 1.0) / yo.get((d1, "g"), 1.0); s, s1 = ceyreklik(tab, d, "3C"), ceyreklik(tab, d1, "3C")
    else:   # 2023/12: yil TMS 29, 9 ay nominal; yalniz satis yaklasik cevrilebilir (kar cevrilemez -> surpriz olculmez)
        a, b = tab.get(d, {}).get("3C"), N.get((2023, 9), {}).get("3C")
        s = None if a is None or b is None else a - b * tab["_c912"]; s1 = ceyreklik(N, d1, "3C")
    if s and s1 and s1 > 0 and m:
        out["satis_reel"] = s / s1 / m - 1
    out["nk_ttm"] = nk0
    if d >= (2025, 3):   # canli kartta kullanilan ek isaretler (puana girmez)
        r1 = roe(d1)[0]
        if r0 is not None and r1 is not None:
            out["roe_deg"] = r0 - r1
        def _fq(dd):
            a_, b_ = ceyreklik(tab, dd, "3DF"), ceyreklik(tab, dd, "4B")
            return None if a_ is None or b_ is None else a_ + b_
        f0, f1 = _fq(d), _fq(d1)
        if s and s > 0 and m and f0 is not None and f1 is not None:
            out["favok_q"] = (f0 - f1 * m) / s
        nkq = _ttm(tab, dq, "3Z"); c0, cq = _ttm(tab, d, "4C"), _ttm(tab, dq, "4C")
        if nk0 is not None and nkq is not None:
            out["kara_donus"] = int(nk0 > 0 and nkq <= 0)
        if c0 is not None and cq is not None:
            out["nakit_donus"] = int(c0 > 0 and cq <= 0)
    return out


def skor_canli(h, grup, tab, m3, yo):
    """25 Ara (Teoman onayi): TMS 29 uygulayan sirketlerde ceyrek ve son 12 ay hesaplari tek TL biriminde (son bilanco donemi).
    Onceden ceyrek = 9 ay (Eylul TL) - 6 ay (Haziran TL) idi; KAP'in '3 Aylik' sutunundan ortanca %10 sapiyordu (temel/ceyrek_saglama.txt).
    Bankalar, dovizle raporlayan muaf sirketler ve TUFE'si eksik donemler eski yolda. Doner: (yeni, eski)."""
    s0 = skor(grup, tab, m3, yo=yo)
    if not s0 or "maddeler" not in s0 or grup == "UFRS" or h in TMS29_MUAF or max(tab) < (2025, 3):
        return s0, s0
    from . import temel_bt2 as B_
    d = max(tab); tf = _TUFE if _TUFE is not None else D.tufe(update=False)
    try:
        t2, y2 = B_.birim_tablo(tab, {}, d, lambda y, m: float(tf[pd.Timestamp(y, m, 1)]))
    except KeyError as e:
        print(f"[uyari] {h} {d}: TUFE yok ({e}), eski hesap"); return s0, s0
    s1 = skor(grup, t2, m3, yo=y2, esas=lambda dd: ({}, {}) if dd < (2023, 12) else None if dd == (2023, 12) else (t2, y2))
    s1["ham"]["parasal_kazanc"] = s0["ham"].get("parasal_kazanc")
    s1.pop("yeniden_duzeltme", None)
    if "yeniden_duzeltme" in s0:
        s1["yeniden_duzeltme"] = s0["yeniden_duzeltme"]
    return s1, s0


def _isaretler(tab, m3, d, yo=None):
    """Hareket isaretleri (10 Kas 2026 testinde ise yarayanlar). temel_bt2 de bunu kullanir.
    sue_nk / sue_faal: bu ceyregin net kari / esas faaliyet kari - gecen yilin ayni ceyregi x M3 buyumesi,
      hissenin onceki 8 ceyrekteki ayni farklarin oynakligina bolunmus (en az 4 gecmis fark).
    satis_reel: ceyreklik satislarin M3'e gore yillik buyumesi. roe_ivme: son 4 ceyrek ROE'sinin bir ceyrekte degisimi."""
    out = {}
    yo = yo or {}
    fark = {"3Z": [], "3DF": []}
    for dd in sorted(k for k in tab if k <= d):
        d1 = (dd[0] - 1, dd[1])
        m3y = _m3_oran(m3, dd, d1)
        if m3y:
            m3y *= yo.get((dd, "g"), 1.0) / yo.get((d1, "g"), 1.0)
        for kod, ad in (("3Z", "sue_nk"), ("3DF", "sue_faal")):
            q, q1 = ceyreklik(tab, dd, kod), ceyreklik(tab, d1, kod)
            if q is None or q1 is None or not m3y:
                continue
            f = q - q1 * m3y
            if dd == d:
                ger = fark[kod][-8:]
                if len(ger) >= 4:
                    import numpy as np
                    sd = float(np.std(ger))
                    oz = tab.get(dd, {}).get("2O") or 0
                    taban = 0.005 * abs(oz) if oz else 0
                    if sd + taban > 0:
                        out[ad] = f / (sd + taban)
            fark[kod].append(f)
    y, m = d
    d1 = (y - 1, m)
    dq = (y, m - 3) if m > 3 else (y - 1, 12)
    if dq not in tab and m in (6, 12) and yarim_yillik(tab):   # 24 Kas: yari yillik -> onceki yarim yil
        dq = (y, 6) if m == 12 else (y - 1, 12)
    m3y = _m3_oran(m3, d, d1)
    if m3y:
        m3y *= yo.get((d, "g"), 1.0) / yo.get((d1, "g"), 1.0)

    def roe(dd):
        nk = _ttm(tab, dd, "3Z")
        oz = tab.get(_bilanco_donemi(tab, dd), {}).get("2O")
        return None if nk is None or not oz or oz <= 0 else nk / oz
    r0, rq, ry = roe(d), roe(dq), roe(d1)
    if r0 is not None and rq is not None:
        out["roe_ivme"] = r0 - rq
    if r0 is not None and ry is not None:
        out["roe_deg"] = r0 - ry
    sq, sq1 = ceyreklik(tab, d, "3C"), ceyreklik(tab, d1, "3C")
    if sq and sq1 and sq1 > 0 and m3y:
        out["satis_reel"] = sq / sq1 / m3y - 1
    # 17 Kas: ceyreklik FAVOK (esas faaliyet kari + amortisman) yillik degisimi / ceyrek satisi (temel_bt3 favok_q)
    if sq and sq > 0 and m3y:
        def _fq(dd):
            a_, b_ = ceyreklik(tab, dd, "3DF"), ceyreklik(tab, dd, "4B")
            return None if a_ is None or b_ is None else a_ + b_
        f0, f1 = _fq(d), _fq(d1)
        if f0 is not None and f1 is not None:
            out["favok_q"] = (f0 - f1 * m3y) / sq
    nk0, nkq = _ttm(tab, d, "3Z"), _ttm(tab, dq, "3Z")
    if nk0 is not None and nkq is not None:
        out["kara_donus"] = int(nk0 > 0 and nkq <= 0)
    c0, cq = _ttm(tab, d, "4C"), _ttm(tab, dq, "4C")
    if c0 is not None and cq is not None:
        out["nakit_donus"] = int(c0 > 0 and cq <= 0)
    out["nk_ttm"] = nk0
    return out


_TUFE = None


def banka_olculer(tab, d):
    """24 Kas (temel/bankalar_sonuc.txt, 12 banka 2014-2026): bankaya ozgu olculer. GENIS banka puani bunlarin
    nim_deg, maliyet_gelir, risk_maliyeti, komisyon_reel kismini kullanir; digerleri bilgi icin."""
    global _TUFE
    if _TUFE is None:
        _TUFE = D.tufe(update=False)
    y, m = d
    g = lambda k, dd=d: (tab.get(dd) or {}).get(k)
    tt = lambda k, dd=d: _ttm(tab, dd, k)
    # bir yil onceki karsilastirma donemi; kaynakta bos ceyrek varsa (or. AKBNK 2025/9) bir ceyrek once/sonra
    def _kay(dd, ay):
        yy, mm = dd[0], dd[1] + ay
        while mm <= 0:
            mm += 12; yy -= 1
        while mm > 12:
            mm -= 12; yy += 1
        return (yy, mm)
    o = (y - 1, m)
    for aday in ((y - 1, m), _kay((y - 1, m), -3), _kay((y - 1, m), 3)):
        if tt("3C", aday) is not None and g("1Z", aday):
            o = aday
            break
    a1 = _TUFE[_TUFE.index <= pd.Timestamp(y, m, 1)]; a0 = _TUFE[_TUFE.index <= pd.Timestamp(o[0], o[1], 1)]
    enf = float(a1.iloc[-1] / a0.iloc[-1]) if len(a1) and len(a0) else None
    akt, akt1, akt2 = g("1Z"), g("1Z", o), g("1Z", (o[0] - 1, o[1]))
    nfg, nfg1 = tt("3C"), tt("3C", o)
    nim = nfg / ((akt + akt1) / 2 if akt and akt1 else akt) if nfg is not None and akt else None
    nim1 = nfg1 / ((akt1 + akt2) / 2 if akt1 and akt2 else akt1) if nfg1 is not None and akt1 else None
    fg, gid, kar = tt("3CE"), tt("3CG"), tt("3CF")
    kom, kom1 = tt("3CA"), tt("3CA", o)
    kr, mv, oz = g("1AF"), g("2A"), g("2O")
    return {"nim": nim, "nim_deg": nim - nim1 if nim is not None and nim1 is not None else None,
            "maliyet_gelir": abs(gid) / fg if gid is not None and fg and fg > 0 else None,
            "risk_maliyeti": abs(kar) / kr if kar is not None and kr and kr > 0 else None,
            "komisyon_reel": (kom / kom1) / enf - 1 if kom and kom1 and kom1 > 0 and enf else None,
            "kredi_mevduat": kr / mv if kr and mv else None,
            "ozk_aktif": oz / akt if oz and akt else None,
            # 16 Ara: bankada 'satis' = toplam faaliyet geliri (net faiz geliri onceki yil kucukken buyume sisiyordu)
            "gelir_reel": (fg / tt("3CE", o)) / enf - 1 if fg and fg > 0 and (tt("3CE", o) or 0) > 0 and enf else None}


def parasal_kazanc_ttm(tab, d):
    """22 Kas: son 4 ceyrek tahmini net parasal pozisyon kazanci (tab birimi). Kazanc ~ ortalama net parasal yukumluluk x ceyrek TUFE.
    Kontrol (temel/parasal_sonuc.txt): TTKOM 2025 9 ay aciklanan 16.9 / tahmin 18.2; BIM 2024 28.3 / 26.4. 2023/12 oncesi 0."""
    global _TUFE
    if _TUFE is None:
        _TUFE = D.tufe(update=False)
    def oran(dd):
        v = tab.get(dd) or {}
        va = v.get("1BL")
        if not va or va <= 0 or v.get("2A") is None:
            return None
        z = lambda c: v.get(c) or 0.0
        pv = sum(z(c) for c in ("1AA", "1AB", "1AC", "1AD", "1AE", "1B", "1BA", "1BB", "1BC"))
        py = z("2A") + z("2B") - z("2AAGAC") - z("2BBBA") - z("2BG") - z("2AAGCA") - z("2BDA")
        return (py - pv) / va, va
    def pi(y, m):
        a = _TUFE.get(pd.Timestamp(y, m, 1)); y0, m0 = (y, m - 3) if m > 3 else (y - 1, m + 9)
        b = _TUFE.get(pd.Timestamp(y0, m0, 1))
        return a / b - 1 if a and b else None
    y, m = d
    if (y, m) < (2023, 12):
        return 0.0
    top = 0.0
    for i in range(4):
        yy, mm = (y, m - 3 * i) if m - 3 * i > 0 else (y - 1, m - 3 * i + 12)
        o = oran((yy, mm)); oo = oran((yy, mm - 3) if mm > 3 else (yy - 1, 12)); p = pi(yy, mm)
        if o is None or p is None:
            return None
        r = (o[0] + oo[0]) / 2 if oo else o[0]
        top += r * p * o[1]
    return top


def skor(grup, tab, m3, d=None, yo=None, esas=None):
    if not tab:
        return None
    if d is None:
        d = max(tab)  # son donem
    elif d not in tab:
        return None
    y, m = d
    d1 = (y - 1, m)
    if d1 not in tab:
        return {"donem": f"{y}/{m:02d}", "not": "gecen yilin ayni donemi yok"}
    T = lambda kod, dd=d: _ttm(tab, dd, kod)
    bd, bd1 = _bilanco_donemi(tab, d), _bilanco_donemi(tab, d1)
    B = lambda kod, dd=d: tab.get(bd if dd == d else bd1 if dd == d1 else dd, {}).get(kod)
    yo = yo or {}
    m3c = _m3_oran(m3, bd, bd1)  # bilanco kalemleri (ozkaynak) icin
    m3c_akim = _m3_oran(m3, d, d1)  # gelir kalemleri (son 4 ceyrek) icin
    if m3c:
        m3c *= yo.get((bd, "b"), 1.0) / yo.get((bd1, "b"), 1.0)
    if m3c_akim:
        m3c_akim *= yo.get((d, "g"), 1.0) / yo.get((d1, "g"), 1.0)
    out = {"donem": f"{y}/{m:02d}", "bilanco_karsilastirma": f"{bd1[0]}/{bd1[1]:02d}", "tip": "banka" if grup == "UFRS" else "sanayi", "maddeler": []}

    def madde(ad, deger, gecti, aciklama, bicim="tl"):
        out["maddeler"].append({"ad": ad, "deger": deger, "gecti": None if gecti is None else bool(gecti), "aciklama": aciklama, "bicim": bicim})

    if grup == "UFRS":
        nk, nk1 = T("3Z"), T("3Z", d1)
        oz, oz1 = B("2O"), B("2O", d1)
        roe = _bol(nk, oz); roe1 = _bol(nk1, oz1)
        nfg, nfg1 = T("3C"), T("3C", d1)
        madde("Net kâr pozitif", nk, None if nk is None else nk > 0, "Son 4 çeyrekte banka para kazandı mı?")
        madde("Özsermaye kârlılığı (ROE) arttı", roe, None if roe is None or roe1 is None else roe > roe1, "Net kâr / özkaynak geçen yılın aynı dönemine göre yükseldi mi? Zarardaysa geçmez.", "yuzde")
        g = _bol(oz, oz1)
        madde("Özkaynak M3'ten hızlı büyüdü", None if g is None or not m3c else g / m3c - 1, None if g is None or not m3c else g > m3c,
              "Özkaynak bir yılda para arzından (M3) hızlı büyüdü mü? Değer, M3'e göre reel büyüme.", "yuzde")
        g2 = _bol(nfg, nfg1)
        madde("Net faiz geliri M3'ten hızlı büyüdü", None if g2 is None or not m3c_akim else g2 / m3c_akim - 1, None if g2 is None or not m3c_akim or (nfg1 or 0) <= 0 else g2 > m3c_akim,
              "Bankanın ana işi olan faiz geliri M3'ten hızlı büyüdü mü? Değer reel büyüme.", "yuzde")
        madde("ROE en az %30", roe, None if roe is None else roe >= 0.30, "Yüksek faiz ortamında özkaynak kârlılığı mevduat getirisine yakın mı?", "yuzde")
        out["oranlar"] = {"roe": roe, "ozkaynak_reel_buyume": None if g is None or not m3c else g / m3c - 1,
                          "net_kar_reel_buyume": None if nk is None or nk1 in (None, 0) or not m3c_akim or nk1 <= 0 else (nk / nk1) / m3c_akim - 1}
    else:
        nk, nk1 = T("3Z"), T("3Z", d1)
        nak, nak1 = T("4C"), T("4C", d1)
        oz, oz1 = B("2O"), B("2O", d1)
        roe = _bol(nk, oz); roe1 = _bol(nk1, oz1)
        favok = None if T("3DF") is None or T("4B") is None else T("3DF") + T("4B")
        favok1 = None if T("3DF", d1) is None or T("4B", d1) is None else T("3DF", d1) + T("4B", d1)

        def netborc(dd):
            fb = (B("2AA", dd) or 0) + (B("2BA", dd) or 0)
            return fb - (B("1AA", dd) or 0) - (B("1AB", dd) or 0)
        nb, nb1 = netborc(d), netborc(d1)
        nbf = _bol(nb, favok) if (favok or 0) > 0 else None   # FAVOK negatifse oran anlamsiz
        nbf1 = _bol(nb1, favok1) if (favok1 or 0) > 0 else None
        cari, cari1 = _bol(B("1A"), B("2A")), _bol(B("1A", d1), B("2A", d1))
        bedelli = T("4CBC")
        g = _bol(oz, oz1)
        marj, marj1 = _bol(T("3D"), T("3C")), _bol(T("3D", d1), T("3C", d1))

        madde("Net kâr pozitif", nk, None if nk is None else nk > 0, "Son 4 çeyrekte şirket (ana ortaklık payı) para kazandı mı?")
        madde("Faaliyetlerden nakit pozitif", nak, None if nak is None else nak > 0, "Esas faaliyetlerden kasaya gerçekten nakit giriyor mu? (son 4 çeyrek)")
        roe_ok = None if roe is None or roe1 is None else (roe > roe1 and (SURUM < 2 or roe > 0))
        madde("Özsermaye kârlılığı (ROE) arttı", roe, roe_ok, "Net kâr / özkaynak geçen yılın aynı dönemine göre yükseldi mi? Zarardaysa geçmez.", "yuzde")
        nak_ok = None if nak is None or nk is None else (nak > nk and (SURUM < 2 or nak > 0))
        madde("Nakit kârdan büyük (kâr kalitesi)", None if nak is None or nk is None else nak - nk, nak_ok,
              "Faaliyet nakdi net kârdan büyük mü? Değilse kâr kâğıt üstünde kalıyor olabilir. Faaliyet nakdi negatifse geçmez. Değer: nakit − kâr.")
        if (favok or 0) <= 0:
            madde("Net borç / FAVÖK azaldı", None, False, "FAVÖK (faaliyet kârı + amortisman) negatif: şirket esas faaliyetinden zarar ediyor, borcu kârla ödeyemez.", "kat")
        elif nb is not None and nb1 is not None and nb <= 0 and nb1 <= 0:
            madde("Net borç / FAVÖK azaldı", nbf, True, "Şirket net nakitte: kasasındaki para finansal borcundan fazla.", "kat")
        else:
            madde("Net borç / FAVÖK azaldı", nbf, None if nbf is None or nbf1 is None or (favok or 0) <= 0 else nbf < nbf1,
                  "Net borcun yıllık FAVÖK'e oranı geçen yıldan düşük mü? 2'nin altı rahat, 3–4 üstü riskli.", "kat")
        madde("Cari oran iyileşti", cari, None if cari is None or cari1 is None else cari > cari1, "Dönen varlıklar / kısa vadeli borçlar geçen yıldan yüksek mi? 1'in altı sıkışık.", "kat")
        if SURUM < 2:
            bed_ok = None if bedelli is None else bedelli <= 0
        else:
            s0, s1 = B("2OA"), B("2OA", d1)
            artti = None if s0 is None or s1 is None else s0 > s1 * 1.001
            onemli = (bedelli or 0) > 0.02 * (oz or 0) if oz else (bedelli or 0) > 0
            bed_ok = None if artti is None else not (artti and onemli)
        madde("Bedelli sermaye artırımı yok", bedelli, bed_ok, "Son 4 çeyrekte ortaklardan para toplanıp hisse sulandırıldı mı? Ana şirketin ödenmiş sermayesine bakılır; bedelsiz ve bağlı ortaklığın sermaye artırımı sayılmaz. Değer: konsolide nakit akışındaki sermaye artırımı.")
        madde("Özkaynak M3'ten hızlı büyüdü", None if g is None or not m3c else g / m3c - 1, None if g is None or not m3c else g > m3c,
              "Özkaynak bir yılda para arzından (M3) hızlı büyüdü mü? Değer, M3'e göre reel büyüme.", "yuzde")
        madde("Brüt kâr marjı arttı", marj, None if marj is None or marj1 is None else marj > marj1, "Brüt kâr / satışlar geçen yıldan yüksek mi? Fiyatlama gücünün işareti.", "yuzde")
        out["oranlar"] = {"roe": roe, "net_borc_favok": nbf, "favok_negatif": (favok or 0) <= 0, "net_nakit": nb is not None and nb <= 0, "cari_oran": cari, "brut_marj": marj,
                          "ozkaynak_reel_buyume": None if g is None or not m3c else g / m3c - 1,
                          "net_kar_reel_buyume": None if nk is None or nk1 in (None, 0) or not m3c_akim or nk1 <= 0 else (nk / nk1) / m3c_akim - 1,
                          "serbest_nakit": T("4CB")}
    # 22 Kas: "asil F/K" (FD/FAVOK) icin; bankalarda yok
    out["ham"] = {"net_kar": nk, "ozkaynak": oz, "sermaye": B("2OA"), "favok": locals().get("favok"), "net_borc": locals().get("nb"),
                  "faaliyet_kari": None if grup == "UFRS" else T("3DF"),
                  "brut_kar": None if grup == "UFRS" else T("3D"),
                  "parasal_kazanc": None if grup == "UFRS" else parasal_kazanc_ttm(tab, d)}
    if grup == "UFRS":
        try:
            out["banka"] = banka_olculer(tab, d)
        except Exception as e:
            out["banka"] = {"hata": str(e)}
    try:
        out["isaretler"] = {k: v for k, v in isaretler(tab, m3, d, yo, esas).items() if k != "nk_ttm"}
        if yo:
            out["yeniden_duzeltme"] = {f"{p[0]}/{p[1]}{t}": round(r, 4) for (p, t), r in yo.items()}
    except Exception:
        out["isaretler"] = {}
    gec = [x["gecti"] for x in out["maddeler"]]
    out["puan"] = sum(1 for x in gec if x)
    out["olculen"] = sum(1 for x in gec if x is not None)
    out["en_fazla"] = len(gec)
    return out


def _yayin_gunleri():
    """{(hisse, 'yil/ay'): KAP'ta ilk yayin gunu} (data/kap_fr_takvim.csv, bir kez toplandi)."""
    f = D.DATA / "kap_fr_takvim.csv"
    if not f.exists():
        return {}
    V = pd.read_csv(f, dtype=str); V = V[V["yil"].fillna("").isin(["2025", "2026"]) & V["per"].fillna("").isin(list("1234"))]
    V["z"] = pd.to_datetime(V["tarih"], dayfirst=True, errors="coerce"); out = {}
    for t, y, p, z in V.sort_values("z")[["t", "yil", "per", "z"]].itertuples(index=False):
        for k in t.split(","):
            out.setdefault((k.strip(), f"{y}/{3 * int(p):02d}"), z.strftime("%Y-%m-%d"))
    return out


FARK = {}   # 25 Ara: ayni cekimde eski ve yeni hesap (temel/birim_fark.json)


def hesapla(hisseler=None, butce_dk: float = 95, isci: int = 4):
    """Paralel ceker; sure butcesi dolunca o ana kadarkini yazar. Sonraki calisma en eski guncellenenlerden devam eder."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    R.mkdir(exist_ok=True)
    f = R / "temel.json"
    eski = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    sonuc = dict(eski.get("hisseler", {}))
    if not hisseler:
        hisseler = D.bist_list()["ticker"].tolist()
        hisseler.sort(key=lambda h: sonuc.get(h, {}).get("guncelleme", ""))  # once hic/eski cekilenler
    m3 = D.m3()
    global _TUFE
    _TUFE = D.tufe()  # 22 Kas: parasal kazanc tahmini icin (TCMB'den yeni ay eklenir)
    yayin = _yayin_gunleri()
    t0 = time.time()
    bitti = 0
    import threading
    kilit = threading.Lock()
    ilk_yukle()

    def yaz():
        out = {"olusturma": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "hisseler": sonuc}
        f.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":"), default=float), encoding="utf-8")

    def is_(h):
        if time.time() - t0 > butce_dk * 60:
            return h, "atla"
        grup, tab = cek(h)
        with kilit:
            yo = yeniden_oran(h, tab) if tab else {}
        yeni, onceki = skor_canli(h, grup, tab, m3, yo)
        if yeni and onceki and yeni is not onceki:
            FARK[h] = {a: {"puan": x.get("puan"), "oranlar": x.get("oranlar"), "ham": x.get("ham"), "isaretler": x.get("isaretler")} for a, x in (("eski", onceki), ("yeni", yeni))}
        return h, yeni

    with ThreadPoolExecutor(isci) as ex:
        for fut in as_completed([ex.submit(is_, h) for h in hisseler]):
            try:
                h, s = fut.result()
            except Exception as e:
                print("hata", e); continue
            if s == "atla":
                continue
            bitti += 1
            if s:
                s["guncelleme"] = pd.Timestamp.now().strftime("%Y-%m-%d")
                onc = sonuc.get(h) or {}   # 25 Ara: bilancoyu ogrendigimiz gun (200 gun kurali). Ayni donemse tasinir; ilk kurulumda KAP yayin gunu
                s["donem_gun"] = (onc.get("donem_gun") or yayin.get((h, s.get("donem"))) or onc.get("guncelleme") or s["guncelleme"]) if onc.get("donem") == s.get("donem") else s["guncelleme"]
                sonuc[h] = s
            if bitti % 50 == 0:
                print(f"{bitti}/{len(hisseler)} {time.time() - t0:.0f} sn"); yaz()
                with kilit:
                    ilk_kaydet()
    yaz()
    ilk_kaydet()
    if FARK and len(hisseler) > 50:
        (R / "birim_fark.json").write_text(json.dumps(FARK, ensure_ascii=False, separators=(",", ":"), default=float), encoding="utf-8")
    print(f"{bitti}/{len(hisseler)} hisse islendi, dosyada {len(sonuc)} hisse ({time.time() - t0:.0f} sn)")


def ornek(hisseler):
    R.mkdir(exist_ok=True)
    for h in hisseler:
        grup, tab = cek(h)
        print(h, grup, sorted(tab)[-1] if tab else None, len(tab))
        (R / f"ham_{h}.json").write_text(json.dumps({"grup": grup, "tab": {f"{y}/{m}": v for (y, m), v in sorted(tab.items())}},
                                                   ensure_ascii=False), encoding="utf-8")


def etiket(hisseler, ceyrek: int = 8):
    """Kalem kodlari + Turkce/Ingilizce adlariyla tum tablo -> temel/etiket_<HISSE>.tsv (son N ceyrek)."""
    R.mkdir(exist_ok=True)
    bugun = date.today()
    son_ay = ((bugun.month - 1) // 3) * 3
    son_yil = bugun.year
    if son_ay == 0:
        son_ay, son_yil = 12, son_yil - 1
    dl = donemler(son_yil, son_ay, ceyrek)
    for h in hisseler:
        for grup in ("XI_29", "UFRS"):
            satir = {}
            for i in range(0, len(dl), 4):
                parca = dl[i:i + 4]
                for it in _cek4(h, grup, parca):
                    r = satir.setdefault(it["itemCode"], {"tr": it.get("itemDescTr", ""), "en": it.get("itemDescEng", "")})
                    for j, d in enumerate(parca, 1):
                        r[f"{d[0]}/{d[1]}"] = it.get(f"value{j}")
                time.sleep(0.3)
            if any(v.get(f"{d[0]}/{d[1]}") not in (None, "") for v in satir.values() for d in dl):
                kol = [f"{y}/{m}" for y, m in dl]
                out = ["kod\tad\tad_en\t" + "\t".join(kol)]
                for k, v in satir.items():
                    out.append("\t".join([k, str(v["tr"]).strip(), str(v["en"]).strip()] + [str(v.get(c) or "") for c in kol]))
                (R / f"etiket_{h}.tsv").write_text("\n".join(out), encoding="utf-8")
                print(h, grup, len(satir), "kalem")
                break


def birim_test(adet: int = 120):
    """Is Yatirim bir donemin degerini sonraki raporlardaki duzeltilmis (enflasyon) haliyle mi veriyor?
    6 Kas gecmis.json.gz ile bugunku canli cekimi kalem kalem karsilastirir -> temel/birim_test.txt."""
    import gzip, random
    import numpy as np
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    T = json.loads((R / "temel.json").read_text(encoding="utf-8"))["hisseler"]
    aday = sorted(h for h, v in T.items() if v.get("donem") == "2026/09" and h in G and G[h]["grup"] == "XI_29")
    random.seed(1); orn = random.sample(aday, min(adet, len(aday)))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        canli = dict(zip(orn, ex.map(lambda h: cek(h, 12), orn)))
    sat = []
    for h, (grup, tab) in canli.items():
        g = G[h]["tab"]; L = max(g)
        for (y, m), val in tab.items():
            k = f"{y}/{m}"
            if k not in g:
                continue
            for kod, v in val.items():
                e = g[k].get(kod)
                if kod not in KODLAR or e in (None, 0) or not v:
                    continue
                tur = "gelir" if kod[0] in "34" else ("bilanco_yilsonu" if m == 12 else "bilanco_ceyrek")
                sat.append((h, k, kod, tur, v / e, L))
    df = pd.DataFrame(sat, columns=["h", "d", "kod", "tur", "oran", "L"])
    df["ayni"] = (df.oran - 1).abs() < 0.003
    out = [f"{len(canli)} hisse, {len(df)} kalem karsilastirildi (oran = bugun / 6 Kas)"]
    for (d, tur), g_ in df.groupby(["d", "tur"]):
        q = g_.oran[~g_.ayni]
        out.append(f"{d:8s} {tur:16s} n={len(g_):4d} ayni=%{100*g_.ayni.mean():5.1f}  degisenlerin medyan orani={q.median() if len(q) else float('nan'):.3f}")
    hs = df[df.d.isin(["2025/9", "2025/12"])].groupby(["h", "d", "tur"]).ayni.mean().unstack(["d", "tur"])
    out.append("\nHisse bazinda 2025/9 ve 2025/12 ayni kalma payi:")
    out.append(hs.round(2).to_string())
    (R / "birim_test.txt").write_text("\n".join(out), encoding="utf-8")
    df.to_csv(R / "birim_test.csv.gz", index=False)
    print("\n".join(out[:60]))


if __name__ == "__main__":
    # 13 Ara (Teoman onayi): testlerde M3 varsayilan 25 gun gecikmeli (TCMB yayim gecikmesi, o gun bilinen deger).
    # Canli tarama (ikarus.scan) ve hesapla etkilenmez; canli TradingView gibi ay kapaninca kullanir.
    if sys.argv[1] not in ("hesapla",):
        from . import engine as _E
        _E.DEFAULTS["m3_gecikme_gun"] = 25
        # 24 Ara (temel/duzeltme_sonuc.txt): sikisma butun yillarda son 200 bardan. Canli bugun zaten ayni sonucu verir.
        _E.DEFAULTS["comp_from"] = "1990-01-01"
    if sys.argv[1] == "bt_karsilastir":
        from . import temel_bt
        for sv in (1, 2):
            temel_bt.main(sv)
    elif sys.argv[1] == "etiket":
        etiket(sys.argv[2:])
    elif sys.argv[1] == "ornek":
        ornek(sys.argv[2:])
    elif sys.argv[1] == "gecmis":
        gecmis()
        from . import temel_bt
        temel_bt.main()
    elif sys.argv[1] == "fbt":
        from . import firsat_bt
        firsat_bt.main()
    elif sys.argv[1] == "nad":
        from . import nad
        nad.main()
    elif sys.argv[1] == "bt2":
        from . import temel_bt2
        temel_bt2.main()
    elif sys.argv[1] == "bt":
        from . import temel_bt
        temel_bt.main()
    elif sys.argv[1] == "az_hisse":
        from . import portfoy_bt
        portfoy_bt.az_hisse()
    elif sys.argv[1] == "iz2":
        from . import portfoy_bt
        portfoy_bt.iz_test2()
    elif sys.argv[1] == "iz_izgara":
        import os
        os.environ["IZ_IZGARA"] = "1"
        from . import portfoy_bt
        portfoy_bt.iz_test()
    elif sys.argv[1] == "iz":
        from . import portfoy_bt
        portfoy_bt.iz_test()
    elif sys.argv[1] == "finans":
        from . import finans_bt
        finans_bt.main()
    elif sys.argv[1] == "icinden":
        from . import nad_std
        nad_std.icinden_test()
    elif sys.argv[1] == "nad_std":
        from . import nad_std
        nad_std.main()
    elif sys.argv[1] == "gyo_kontrol":
        from . import portfoy_bt as P
        P.gyo_kontrol()
    elif sys.argv[1] == "nad_genel":
        from . import kap as K
        from . import portfoy_bt as P
        b = D.bist_list()
        hs = sorted(P.grup_listesi()["HOLDING"] | {"BLCYT", "OSTIM", "ECZYT", "GSDHO"})
        sonuc, ham = K.genel_sayfa_paylar(hs, b[["ticker", "ad"]])
        (R / "nad_genel.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
        (R / "nad_genel_ham.txt").write_text("\n".join(ham), encoding="utf-8")
        for h, v in sorted(sonuc.items()):
            print(h, v["satir"], {k: (x["oran"], x["efektif"]) for k, x in v["borsada"].items()})
    elif sys.argv[1] == "nad_paylar":
        # 23 Kas: holdinglerin borsadaki istirak paylari (KAP genel bilgi formu)
        from . import kap as K
        from . import portfoy_bt as P
        b = D.bist_list()
        hs = sorted(P.grup_listesi()["HOLDING"] | {"BLCYT", "OSTIM", "ECZYT", "GSDHO"})
        sonuc, ham = K.holding_paylari(hs, b[["ticker", "ad"]])
        (R / "nad_paylar.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
        (R / "nad_paylar_ham.txt").write_text("\n".join(ham), encoding="utf-8")
        for h, v in sorted(sonuc.items()):
            print(h, v["tarih"], v["satir"], v["borsada"])
    elif sys.argv[1] == "gyo_grup":
        from . import portfoy_bt
        portfoy_bt.gyo_grup_test()
    elif sys.argv[1] == "dagilim":
        from . import portfoy_bt as P
        P.dagilim_test()
    elif sys.argv[1] == "zirve52":
        from . import portfoy_bt as P
        P.zirve52_test()
    elif sys.argv[1] == "faz_ic":
        from . import portfoy_bt as P
        P.faz_ic_test()
    elif sys.argv[1] == "rejim":
        from . import portfoy_bt as P
        P.rejim_test()
    elif sys.argv[1] == "nakit_teshis":
        from . import portfoy_bt as P
        P.nakit_teshis()
    elif sys.argv[1] == "faizsiz":
        from . import portfoy_bt as P
        P.faizsiz_test()
    elif sys.argv[1] == "nakit2":
        from . import portfoy_bt as P
        P.nakit_test()
    elif sys.argv[1] == "secim_n":
        from . import portfoy_bt as P
        P.secim_n_test()
    elif sys.argv[1] == "faz_m":
        from . import portfoy_bt as P
        P.faz_m_test()
    elif sys.argv[1] == "bilesen2":
        from . import portfoy_bt as P
        P.bilesen2_test()
    elif sys.argv[1] == "bilesen":
        from . import portfoy_bt as P
        P.bilesen_test()
    elif sys.argv[1] == "potansiyel2":
        from . import portfoy_bt as P
        P.potansiyel2_test()
    elif sys.argv[1] == "doldur_iz":
        from . import portfoy_bt as P
        P.doldur_iz_test()
    elif sys.argv[1] == "teshis_faz":
        from . import portfoy_bt as P
        P.teshis_faz()
    elif sys.argv[1] == "teshis":
        from . import portfoy_bt as P
        P.teshis_test()
    elif sys.argv[1] == "m3_gecikme":
        # 12 Ara. Saglamlik kontrolu (yeni kural degil). Testte ay sonu M3 ertesi ayin 1'inden kullaniliyor; TCMB ~2 hafta sonra
        # aciklar. Ayni gercekcilik testi M3 25 gun gec kullanilarak tekrarlanir.
        # KABUL (veriye bakmadan): her donemde ve tek parcada TABAN sonucu 0 gunluk sonuctan en fazla %10 (goreli) farkliysa
        # M3 zamanlamasi testleri bozmuyor sayilir; daha fazlaysa canli Percentile'in gecikmeli M3 ile hesaplanmasi tartisilir.
        from . import engine as E, portfoy_bt as P
        f = R / "gercekcilik_sonuc.txt"
        eski = f.read_text(encoding="utf-8") if f.exists() else None
        E.DEFAULTS["m3_gecikme_gun"] = 25
        P.gercekcilik_test()
        (R / "m3_gecikme_sonuc.txt").write_text("M3 25 GUN GECIKMELI\n" + f.read_text(encoding="utf-8"), encoding="utf-8")
        if eski is not None:
            f.write_text(eski, encoding="utf-8")
    elif sys.argv[1] == "gercekcilik":
        from . import portfoy_bt as P
        P.gercekcilik_test()
    elif sys.argv[1] == "sektor_favok":
        from . import portfoy_bt as P
        P.sektor_favok_test()
    elif sys.argv[1] == "geri_alim2":
        from . import portfoy_bt as P
        P.geri_alim2_test()
    elif sys.argv[1] == "favok_std":
        if gecmis_dig() > 0:
            print("KALAN diger faaliyet verisi: devam edecek")
        else:
            from . import portfoy_bt
            portfoy_bt.favok_test()
    elif sys.argv[1] == "uzun_veri":
        if gecmis_eski() > 0:
            print("KALAN eski ceyrek verisi: devam edecek")
    elif sys.argv[1] == "uzun":
        if gecmis_eski() > 0:
            print("KALAN eski ceyrek verisi: devam edecek")
        else:
            from . import portfoy_bt
            portfoy_bt.uzun_test()
    elif sys.argv[1] in ("gyo", "gyo+icerden2"):
        from . import portfoy_bt
        portfoy_bt.gyo_test()
        if sys.argv[1] == "gyo+icerden2":
            portfoy_bt.icerden2_test()
    elif sys.argv[1] == "potansiyel":
        from . import portfoy_bt
        portfoy_bt.potansiyel_test()
    elif sys.argv[1] == "pas_deneme":
        from . import kap
        kap.pas_detay_topla(butce_dk=10, isci=2, en_fazla=150)
    elif sys.argv[1] == "icerden2":
        from . import portfoy_bt
        portfoy_bt.icerden2_test()
    elif sys.argv[1] == "pas_yokla2":
        from . import kap
        kap.pas_yokla2()
    elif sys.argv[1] == "pas_yokla":
        from . import kap
        kap.pas_yokla()
    elif sys.argv[1] == "icerden":
        from . import portfoy_bt
        portfoy_bt.icerden_test()
    elif sys.argv[1] == "icerden_yokla":
        from . import kap
        kap.icerden_yokla()
    elif sys.argv[1] == "geri_alim":
        from . import portfoy_bt
        portfoy_bt.geri_alim_test()
    elif sys.argv[1] == "bedelsiz":
        # 13 Ara: KAP bedelsiz duyurulari; tarama bitince onceden sabitlenmis olay testi (bedelsiz.py docstring)
        from . import bedelsiz
        if bedelsiz.topla():
            bedelsiz.test()
    elif sys.argv[1] == "fiyat_kontrol":
        # 20 Ara: tepe/fiyat > 4 olan hisselerde fiyat gecmisi gercek mi, duzeltilmemis bedelsiz mi?
        import yfinance as yf, numpy as np
        from . import data as D_
        L = []
        for t in ["RALYH", "HEDEF", "ODINE", "GUNDG", "OZATD", "UFUK", "LYDHO", "SKBNK", "THYAO"]:
            raw = D_._norm(yf.download(t + ".IS", start="2025-12-01", auto_adjust=True, progress=False))
            fx = D_.fix_splits(raw)
            r = raw["close"].pct_change()
            L.append(f"== {t}: ham max {raw.close.max():.2f} ({raw.close.idxmax():%Y-%m-%d}), son {raw.close.iloc[-1]:.2f} | duzeltilmis max {fx.close.max():.2f}, son {fx.close.iloc[-1]:.2f}")
            L.append("   |gunluk|>%11 olan gunler: " + ", ".join(f"{d:%Y-%m-%d} {100 * v:+.0f}% (acilis/onceki {100 * (raw.open[d] / raw.close.shift(1)[d] - 1):+.0f}%)" for d, v in r[r.abs() > 0.11].items()))
            w = raw["close"].resample("ME").last()
            L.append("   ay sonu ham: " + " ".join(f"{d:%y%m}:{v:.2f}" for d, v in w.items()))
        txt = "\n".join(L); (D_.ROOT / "temel" / "fiyat_kontrol.txt").write_text(txt, encoding="utf-8"); print(txt)
    elif sys.argv[1] == "kap_ilk_yokla":
        from . import kap_ilk
        kap_ilk.yokla()
    elif sys.argv[1] == "dis_gorus2":
        from . import portfoy_bt as P
        P.dis_gorus2_test()
    elif sys.argv[1] == "dis_gorus2b":
        from . import portfoy_bt as P
        P.dis_gorus2b_test()
    elif sys.argv[1] == "rejim_curut":
        from . import portfoy_bt as P
        P.rejim_curut_test()
    elif sys.argv[1] == "bant_olcut":
        from . import portfoy_bt as P
        P.bant_olcut_test()
    elif sys.argv[1] in ("karne_kapsam", "karne"):
        from . import portfoy_bt as P
        P.karne_test("kapsam" if sys.argv[1] == "karne_kapsam" else "sonuc")
    elif sys.argv[1] == "yeni_puan":
        from . import yeni_puan
        yeni_puan.test()
    elif sys.argv[1] in ("is_yokla", "is_topla"):
        from . import kap_is
        kap_is.yokla() if sys.argv[1] == "is_yokla" else kap_is.topla()
    elif sys.argv[1] == "gecmis_yeni":
        if gecmis_yeni():
            print("KALAN gecmis_yeni")
    elif sys.argv[1] == "is_kacan":
        from . import kap_is
        kap_is.kacan()
    elif sys.argv[1] == "kredi_faiz":
        from . import kredi_faiz
        kredi_faiz.topla()
    elif sys.argv[1] == "is1":
        from . import is1_bt
        is1_bt.test()
    elif sys.argv[1] == "zirve_eski":
        from . import zirve_eski
        zirve_eski.calistir()
    elif sys.argv[1] == "kesif_panel":
        from . import kesif_bt
        kesif_bt.calistir()
    elif sys.argv[1] in ("t1_kapsam", "t1"):
        from . import t1_bt
        t1_bt.calistir("kapsam" if sys.argv[1] == "t1_kapsam" else "sonuc")
    elif sys.argv[1] in ("n1_kapsam", "n1"):
        from . import portfoy_bt as P
        P.n1_test("kapsam" if sys.argv[1] == "n1_kapsam" else "sonuc")
    elif sys.argv[1] == "havuz":
        from . import portfoy_bt as P
        P.havuz_test()
    elif sys.argv[1] == "kosullu":
        from . import portfoy_bt as P
        P.kosullu_kar_test()
    elif sys.argv[1] == "parca":
        from . import portfoy_bt as P
        P.parca_test()
    elif sys.argv[1] == "onarim":
        from . import portfoy_bt as P
        P.onarim_test()
    elif sys.argv[1] == "referans_pay":
        from . import portfoy_bt as P
        P.referans_pay_test()
    elif sys.argv[1] == "referans":
        from . import portfoy_bt as P
        P.referans_test()
    elif sys.argv[1] == "bant_veto":
        from . import portfoy_bt as P
        P.bant_veto_test()
    elif sys.argv[1] == "zippo_pro":
        from . import zippo_pro as Z
        Z.veri()
    elif sys.argv[1] == "ceyrek_saglama":
        from . import kap_ilk as K_
        K_.ceyrek_saglama()
    elif sys.argv[1] == "kap_takvim":
        from . import kap_ilk as K_
        K_.takvim()
    elif sys.argv[1] == "kap_kayip":
        from . import kap_ilk as K_
        K_.kayip()
    elif sys.argv[1] == "ilk_rakam":
        from . import portfoy_bt as P
        P.ilk_rakam_test()
    elif sys.argv[1] == "kap_ilk_topla":
        from . import kap_ilk
        kap_ilk.topla()
    elif sys.argv[1] == "kap_ilk_ornek2":
        from . import kap_ilk
        kap_ilk.ornek2(sys.argv[2])
    elif sys.argv[1] == "kap_ilk_ornek":
        from . import kap_ilk
        kap_ilk.ornek()
    elif sys.argv[1] == "sizinti2":
        from . import portfoy_bt as P
        P.sizinti2_test()
    elif sys.argv[1] == "gorus1":
        from . import portfoy_bt as P
        P.gorus1_test()
    elif sys.argv[1] == "sizinti":
        from . import portfoy_bt as P
        P.sizinti_test()
    elif sys.argv[1] == "duzeltme":
        from . import portfoy_bt as P
        P.duzeltme_test()
    elif sys.argv[1] == "egim_test":
        from . import portfoy_bt as P
        P.egim_test()
    elif sys.argv[1] == "zamanlama":
        from . import portfoy_bt as P
        P.zamanlama_test()
    elif sys.argv[1] == "ayristir":
        from . import portfoy_bt as P
        P.ayristir()
    elif sys.argv[1] == "donus_test":
        from . import portfoy_bt as P
        P.donus_test()
    elif sys.argv[1] == "ortalama_filtre":
        from . import portfoy_bt as P
        P.ortalama_filtre()
    elif sys.argv[1] == "yeniden2_ab":
        from . import portfoy_bt as P
        P.yeniden2_ab()
    elif sys.argv[1] == "yeniden2_c":
        from . import portfoy_bt as P
        P.yeniden2_c()
    elif sys.argv[1] == "grup":
        from . import portfoy_bt as P
        P.grup_test()
    elif sys.argv[1] == "banka_teshis":
        from . import portfoy_bt as P
        P.banka_teshis()
    elif sys.argv[1] == "dagit":
        from . import portfoy_bt as P
        P.dagit_test()
    elif sys.argv[1] == "banka_test":
        from . import portfoy_bt as P
        P.banka_test()
    elif sys.argv[1] == "borc":
        from . import portfoy_bt as P
        P.borc_test()
    elif sys.argv[1] == "baslangic":
        from . import portfoy_bt as P
        P.baslangic_yili_test()
    elif sys.argv[1] == "gercekci":
        from . import portfoy_bt as P
        P.gercekci_test()
    elif sys.argv[1] == "dayaniklilik":
        from . import portfoy_bt as P
        P.dayaniklilik_test()
    elif sys.argv[1] == "rejim_saglam":
        from . import portfoy_bt as P
        P.rejim_saglam_test()
    elif sys.argv[1] == "yeniden":
        from . import portfoy_bt as P
        P.yeniden_test()
    elif sys.argv[1] == "likidite":
        from . import portfoy_bt as P
        P.likidite_test()
    elif sys.argv[1] == "al_hunisi":
        from . import portfoy_bt as P
        P.al_hunisi()
    elif sys.argv[1] == "teshis_bolen":
        # 15 Ara: faz motoru fiyat boleni (M3/TUFE/BIST100/sabit) yillara gore sinyal sayisi, getiri yok
        from . import portfoy_bt as P
        P.teshis_bolen()
    elif sys.argv[1] == "oncu":
        # 14 Ara: TIM sektor ihracat ivmesi havuz testi (oncu.py docstring, onceden sabit)
        from . import oncu
        oncu.test()
    elif sys.argv[1] == "oncu_yokla":
        from . import oncu_yokla
        {"2": oncu_yokla.tim_liste, "3": oncu_yokla.tim_ornek, "4": oncu_yokla.tim_sayfalar}.get((sys.argv[2:] or ["1"])[0], oncu_yokla.yokla)()
    elif sys.argv[1] == "banka_zaman":
        # 13 Ara: banka sektoru zamanlama alarmi (faiz, reel faiz, yabanci akisi), onceden sabit
        from . import banka_zaman
        banka_zaman.test()
    elif sys.argv[1] == "dovpoz_portfoy":
        # 13 Ara: doviz pozisyonu portfoy testi (A: v3 bileseni, B: en kotu %20 filtre)
        from . import portfoy_bt as P
        P.dovpoz_portfoy_test()
    elif sys.argv[1] == "yeni_olcu":
        # 13 Ara: kar kalitesi (tahakkuk), reel varlik buyumesi, doviz pozisyonu; once 4BE verisi (KALAN ile devam)
        if gecmis_ek() > 0:
            print("KALAN doviz pozisyonu verisi: devam edecek")
        else:
            from . import portfoy_bt as P
            P.yeni_olcu_test()
    elif sys.argv[1] == "banka_kap":
        # 13 Ara: bankalarin KAP PDF'lerinden SYR; toplama bitince onceden sabitlenmis test (banka_kap docstring)
        from . import banka_kap
        if sys.argv[2:] == ["test"]:
            banka_kap.test()
        elif banka_kap.topla():
            # 13 Ara: banka bitince ayni kuyrukta bedelsiz taramasi (iki KAP isi ayni anda kosmasin diye zincir)
            from . import bedelsiz
            if bedelsiz.topla():
                bedelsiz.test()
    elif sys.argv[1] == "kaynak_yokla":
        # 13 Ara: yeni veri kaynaklari (KAP banka PDF'lerinde SYR / takipteki, TBB, BDDK, OSD, EPIAS, MKK, Borsa Istanbul)
        from . import kaynak
        kaynak.yokla2() if sys.argv[2:] == ["2"] else kaynak.yokla()
    elif sys.argv[1] == "kapdene":
        from . import kap
        kap.geri_alim_topla(bas="2026-11-01", gun=7, butce_dk=5)
    elif sys.argv[1] == "yoklama":
        # 22 Kas: TCMB enflasyon tablosu, EVDS yeni TUFE kodu, KAP pay geri alimi erisimi
        import requests, re as _re
        H = {"User-Agent": "Mozilla/5.0"}
        out = []
        def dene(ad, f):
            try:
                r = f(); out.append(f"== {ad}: {r.status_code} {r.headers.get('content-type')}\n{r.text[:1500]}")
            except Exception as e:
                out.append(f"== {ad}: HATA {e}")
        dene("tcmb", lambda: requests.get("https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/Istatistikler/Enflasyon+Verileri/Tuketici+Fiyatlari", headers=H, timeout=30))
        key = D.ayar("evds_key")
        for u in ("serieList/type=json&code=bie_tukfiy4", "datagroups/mode=2&code=bie_tukfiy4&type=json",
                  "datagroups/mode=1&code=TP.FG&type=json", "series=TP.FE.OKTG01&startDate=01-01-2026&endDate=31-12-2026&type=json&frequency=5",
                  "series=TP.FG.J0&startDate=01-01-2026&endDate=31-12-2026&type=json&frequency=5"):
            dene("evds " + u, lambda u=u: requests.get(D.EVDS_URL + u, headers={"key": key}, timeout=30))
        dene("kap ana", lambda: requests.get("https://www.kap.org.tr/tr/", headers=H, timeout=30))
        dene("kap api disclosure", lambda: requests.post("https://www.kap.org.tr/tr/api/memberDisclosureQuery", json={"fromDate": "2026-11-01", "toDate": "2026-11-20", "subjectList": [], "memberType": "IGS"}, headers=H, timeout=30))
        dene("kap api disc2", lambda: requests.get("https://www.kap.org.tr/tr/api/disclosures?fromDate=2026-11-01&toDate=2026-11-20", headers=H, timeout=30))
        dene("kap bildirim", lambda: requests.get("https://www.kap.org.tr/tr/Bildirim/1602031", headers=H, timeout=30))
        (R / "yoklama.txt").write_text("\n\n".join(out), encoding="utf-8")
        print("\n\n".join(out)[:6000])
    elif sys.argv[1] == "parasal2":
        from . import portfoy_bt
        portfoy_bt.DENEMELER = (("asil F/K FAVOK/FD (CANLI)", "favok", 1.0), ("FAVOK/FD + parasalsiz F/K", "favok+pk", 1.0),
                                ("parasal kazanc cikmis F/K", "kar_pk", 1.0))
        portfoy_bt.parasal_test()
    elif sys.argv[1] == "parasal":
        gecmis_pk()
        from . import portfoy_bt
        portfoy_bt.parasal_test()
    elif sys.argv[1] == "denetim":
        from . import portfoy_bt
        portfoy_bt.denetim()
    elif sys.argv[1] == "nakit":
        from . import portfoy_bt
        portfoy_bt.nakit_test()
    elif sys.argv[1] == "deger":
        from . import portfoy_bt
        portfoy_bt.deger_test()
    elif sys.argv[1] == "saglikli":
        from . import portfoy_bt as P
        P.saglikli_test()
    elif sys.argv[1] == "endeks2":
        from . import portfoy_bt as P
        P.endeks2_test()
    elif sys.argv[1] == "endeks":
        from . import portfoy_bt as P
        P.endeks_test()
    elif sys.argv[1] == "cok_kat":
        from . import portfoy_bt as P
        P.cok_kat_test()
    elif sys.argv[1] == "rejim2":
        from . import portfoy_bt as P
        P.rejim2_test()
    elif sys.argv[1] == "secim3":
        from . import portfoy_bt as P
        P.secim3_test()
    elif sys.argv[1] == "secim2":
        from . import portfoy_bt as P
        P.secim2_test()
    elif sys.argv[1] == "opt":
        from . import portfoy_bt as P
        P.opt_test()
    elif sys.argv[1] == "stop2":
        from . import portfoy_bt as P
        P.stop2_test(uzun=True)
    elif sys.argv[1] == "stop":
        from . import portfoy_bt as P
        P.stop_test(uzun=False)
    elif sys.argv[1] == "stop_uzun":
        from . import portfoy_bt as P
        P.stop_test(uzun=True)
    elif sys.argv[1] == "faiz_rejim":
        from . import portfoy_bt as P
        P.faiz_rejim_test()
    elif sys.argv[1] == "otopsi":
        from . import portfoy_bt as P
        P.otopsi()
    elif sys.argv[1] == "bankalar2":
        from . import bankalar
        bankalar.test2()
    elif sys.argv[1] == "bankalar":
        from . import bankalar
        bankalar.test()
    elif sys.argv[1] == "diger_finans":
        from . import diger_finans
        diger_finans.test()
    elif sys.argv[1] == "grup_yokla":
        # 24 Kas: faktoring/leasing/finansman/varlik yonetim sirketleri hangi Is Yatirim sablonunda?
        out = []
        for h in ("ISFIN", "GARFA", "VAKFN", "BRKVY", "QNBFK", "AYES", "ORMA"):
            for g in ("XI_29", "UFRS", "UFRS_K", "UFRS_A", "UFRS_B", "UFRS_C", "UFRS_D", "UFRS_E", "UFRS_F", "XI_29K", "XI_30", "XI_31", "XI_32"):
                v = _cek4(h, g, [(2025, 12), (2025, 9), (2025, 6), (2025, 3)])
                if v:
                    out.append(f"{h} {g} {len(v)} kalem: " + " | ".join(f"{x.get('itemCode')} {str(x.get('itemDescTr')).strip()[:40]} {x.get('value1')}" for x in v[:6]))
                    break
            else:
                out.append(f"{h}: hicbir grupta veri yok")
        (R / "grup_yokla.txt").write_text("\n".join(out), encoding="utf-8")
        print("\n".join(out))
    elif sys.argv[1] == "sigorta":
        from . import sigorta
        sigorta.test()
    elif sys.argv[1] == "kalemler_sig":
        # 24 Kas: sigorta sirketlerinin Is Yatirim kalemleri (banka sablonunda geliyor; adlari gormek icin)
        out = []
        for h in ("AKGRT", "ANHYT", "TURSG"):
            v = _cek4(h, "UFRS", [(2026, 9), (2026, 6), (2025, 12), (2025, 9)])
            out.append(f"===== {h} UFRS (2026/9, 2026/6, 2025/12, 2025/9)")
            for x in v:
                out.append(f"{x.get('itemCode')}\t{x.get('itemDescTr')}\t{x.get('value1')}\t{x.get('value2')}\t{x.get('value3')}\t{x.get('value4')}")
        (R / "kalemler_sig.txt").write_text("\n".join(out), encoding="utf-8")
        print("\n".join(out[:200]))
    elif sys.argv[1] == "favok_kontrol":
        # 5 Ara: FAVOK tanimi kontrolu. Bizim: faaliyet kari (3DF, diger faaliyet gelir/gideri dahil) + amortisman (4B).
        # Yaygin (sirketlerin ve veri sitelerinin cogu): brut kar - pazarlama - genel yonetim - Ar-Ge + amortisman (diger faaliyet haric).
        # Son 4 ceyrek = 2026/9 (9 ay) + 2025/12 (yil) - 2025/9 (9 ay). Kira: 2AA+2BA (finansal borclar, kira yukumlulugu dahil mi),
        # 1BFAA kullanim hakki varliklari, 4CBD diger finansman nakit (kira odemeleri cogunlukla burada).
        HIS = ["SOKM", "BIMAS", "MGROS", "CRFSA", "MAVI", "TTKOM", "TCELL", "THYAO", "PGSUS", "ARCLK", "VESTL", "FROTO", "TOASO",
               "TUPRS", "EREGL", "AEFES", "CCOLA", "ULKER", "SISE", "ENKAI", "ASELS", "TAVHL", "DOAS", "BRSAN", "OTKAR", "KRDMD", "PETKM", "AKSEN"]
        KOD = ["3C", "3D", "3DA", "3DB", "3DC", "3DD", "3DE", "3DF", "4B", "2AA", "2BA", "1AA", "1AB", "1BFAA", "4CBD", "4CBA", "2AAGAA"]
        sonuc = {}
        for h in HIS:
            v = _cek4(h, "XI_29", [(2026, 9), (2025, 12), (2025, 9), (2024, 12)])
            d = {x.get("itemCode"): [x.get("value1"), x.get("value2"), x.get("value3"), x.get("value4")] for x in v}
            def f(k, i):
                try:
                    return float(d[k][i])
                except Exception:
                    return None
            r = {}
            for k in KOD:
                a, b, c = f(k, 0), f(k, 1), f(k, 2)
                bil = k[0] in "12"
                r[k] = a if bil else (None if None in (a, b, c) else a + b - c)
                r[k + "_9a"] = a
            sonuc[h] = r
            time.sleep(1)
        (R / "favok_kontrol.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(sonuc, ensure_ascii=False)[:3000])
    elif sys.argv[1] == "kalemler_eski":
        # 5 Ara: 2013-2016 ceyreklerinde faaliyet nakit akisi (4C) cogu sirkette bos -> F-skoru olculemiyor, 2014-17'de AL yok.
        # Eski donemlerde nakit akis kalemleri hangi kodla geliyor?
        out = []
        for h in ("ARCLK", "TUPRS", "EREGL", "SISE", "TTKOM"):
            for dl in ([(2014, 12), (2015, 6), (2015, 12), (2016, 6)], [(2013, 6), (2014, 3), (2014, 9), (2015, 9)]):
                v = _cek4(h, "XI_29", dl)
                out.append(f"===== {h} XI_29 {dl}")
                for x in v:
                    kod = str(x.get("itemCode") or "")
                    if kod.startswith("4") or kod in ("3Z", "3C"):
                        out.append(f"{kod}\t{x.get('itemDescTr')}\t{x.get('value1')}\t{x.get('value2')}\t{x.get('value3')}\t{x.get('value4')}")
                time.sleep(1)
        (R / "kalemler_eski.txt").write_text("\n".join(out), encoding="utf-8")
        print("\n".join(out[:300]))
    elif sys.argv[1] == "kalemler":
        # 22 Kas: Is Yatirim kalem kodlari ve adlari (net parasal pozisyon kalemini bulmak icin)
        out = []
        for h, g in (("TTKOM", "XI_29"), ("KCHOL", "XI_29"), ("ARCLK", "XI_29"), ("BIMAS", "XI_29"), ("AKBNK", "UFRS")):
            v = _cek4(h, g, [(2026, 9), (2025, 9), (2025, 12), (2024, 12)])
            out.append(f"===== {h} {g} (2026/9, 2025/9, 2025/12, 2024/12)")
            for x in v:
                out.append(f"{x.get('itemCode')}\t{x.get('itemDescTr')}\t{x.get('value1')}\t{x.get('value2')}\t{x.get('value3')}\t{x.get('value4')}")
        (R / "kalemler.txt").write_text("\n".join(out), encoding="utf-8")
        print("\n".join(out[:400]))
    elif sys.argv[1] == "secim":
        from . import portfoy_bt
        portfoy_bt.secim_test()
    elif sys.argv[1] == "oos2":
        from . import portfoy_bt
        portfoy_bt.oos2()
    elif sys.argv[1] == "oos":
        from . import portfoy_bt
        portfoy_bt.oos()
    elif sys.argv[1] == "zar":
        from . import portfoy_bt
        portfoy_bt.zar()
    elif sys.argv[1] == "faz_test":
        # 17 Kas: faz motoru grup kaliciligi testi. Eski ve yeni ayarla karar_bt + portfoy_bt + istikrar.
        import os, shutil, subprocess
        ozet = []
        for deger, ek in (("0", "eski"), ("1", "grup")):
            env = dict(os.environ, FAZ_GRUP=deger)
            for mod, dosyalar in (("karar_bt", ["karar_sonuc.txt"]), ("portfoy_bt", ["portfoy_sonuc.txt", "portfoy.png", "portfoy_islemler.csv", "portfoy_egri.csv"])):
                subprocess.run([sys.executable, "-m", f"ikarus.{mod}"], env=env, check=True)
                for f in dosyalar:
                    a = R / f
                    if a.exists():
                        shutil.copy(a, R / f.replace(".", f"_{ek}.", 1))
            out = subprocess.run([sys.executable, "-c", "from ikarus import faz_tani as F; F.istikrar()"], env=env, capture_output=True, text=True)
            ozet.append(out.stdout)
        (R / "faz_test_ozet.txt").write_text("\n".join(ozet), encoding="utf-8")
    elif sys.argv[1] == "faz_tani":
        from . import faz_tani
        faz_tani.main()
    elif sys.argv[1] == "m3ivme":
        from . import m3bant_bt
        m3bant_bt.ivme()
    elif sys.argv[1] == "m3bant":
        from . import m3bant_bt
        m3bant_bt.main()
    elif sys.argv[1] == "portfoy":
        from . import portfoy_bt
        portfoy_bt.main()
    elif sys.argv[1] == "karar":
        from . import karar_bt
        karar_bt.main()
    elif sys.argv[1] == "birim_test":
        birim_test()
    elif sys.argv[1] == "hesapla":
        hesapla(sys.argv[2:] or None)

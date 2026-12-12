"""Yeni veri kaynaklari yoklamasi (13 Ara 2026, Teoman: 'Is Yatirim disina cik, farkli yerlerden veri bul').

Ilk hedef bankalar: SYR (sermaye yeterliligi orani) ve takipteki krediler Is Yatirim'da yok.
Bankalarin KAP'taki ceyreklik finansal rapor PDF'lerinde (BDDK formati, Dorduncu Bolum) ikisi de var.
Bu modul once erisimi ve metin bicimini yoklar; test bu yoklamanin sonucuna gore yazilacak.

Komut: python -m ikarus.temel kaynak_yokla  -> temel/kaynak_yokla_sonuc.txt
"""
from __future__ import annotations

import re
import time

import pandas as pd
import requests

from .data import DATA
from . import kap as K

BANKALAR = ["AKBNK", "ALBRK", "GARAN", "HALKB", "ICBCT", "ISCTR", "KLNMA", "QNBTR", "SKBNK", "TSKB", "VAKBN", "YKBNK"]
ANAHTAR = ["sermaye yeterlili", "toplam sermaye oran", "çekirdek sermaye", "takipteki", "donuk alacak", "üçüncü aşama",
           "net yabancı para pozisyon", "yabancı para net genel pozisyon", "tüfe'ye endeksli", "tüfeye endeksli"]


def _kucuk(t: str) -> str:
    return t.replace("İ", "i").replace("I", "ı").lower()


def _baglam(t: str, k: str, n: int = 2, gen: int = 350):
    tl = _kucuk(t)
    out, i = [], 0
    for _ in range(n):
        j = tl.find(k, i)
        if j < 0:
            break
        out.append(re.sub(r"\s+", " ", t[max(0, j - 80): j + gen]))
        i = j + len(k)
    return out


def yokla():
    out = []
    H = {"User-Agent": K.BASLIK["User-Agent"]}

    # 1) Basit erisim kontrolleri (diger kaynaklar)
    for ad, url in [("tbb_verisistemi", "https://verisistemi.tbb.org.tr/"),
                    ("tbb_istatistik", "https://www.tbb.org.tr/banka-ve-sektor-bilgileri/istatistiki-raporlar"),
                    ("bddk_bulten", "https://www.bddk.org.tr/BultenAylik/tr/Home/Gelismis"),
                    ("osd", "https://www.osd.org.tr/osd-yayinlari/aylik-raporlar"),
                    ("epias", "https://seffaflik.epias.com.tr/"),
                    ("mkk_veri", "https://www.mkk.com.tr/tr/istatistikler"),
                    ("borsaist_veri", "https://www.borsaistanbul.com/tr/sayfa/2556/pay-piyasasi-verileri")]:
        try:
            r = requests.get(url, headers=H, timeout=40)
            js = sorted(set(re.findall(r'["\'](/?[\w/.-]*api[\w/.?=&-]*)["\']', r.text)))[:25]
            xls = sorted(set(re.findall(r'href="([^"]+\.(?:xlsx?|csv|zip))"', r.text, flags=re.I)))[:15]
            bas = re.sub(r"\s+", " ", r.text[:600])
            out.append(f"== {ad}: {r.status_code} {r.headers.get('content-type')} uzunluk {len(r.text)}\n   api izleri: {js}\n   dosyalar: {xls}\n   bas: {bas}")
        except Exception as e:
            out.append(f"== {ad}: HATA {e}")

    # 2) KAP: banka ceyreklik finansal rapor bildirimleri ve PDF metni
    s = requests.Session()
    s.get("https://www.kap.org.tr/tr/", headers=H, timeout=60)
    bulunan = []
    for a, b in [("2026-07-25", "2026-08-15"), ("2026-10-20", "2026-11-12"), ("2019-07-20", "2019-08-15"), ("2015-07-20", "2015-08-20")]:
        g = time.time()
        pa = pd.Timestamp(a)
        pb = pd.Timestamp(b)
        satir = []
        while pa <= pb:
            p2 = min(pa + pd.Timedelta(days=2), pb)
            rows = K._cek(s, pa.strftime("%Y-%m-%d"), p2.strftime("%Y-%m-%d")) or []
            for r in rows:
                b_ = r.get("basic", r) if isinstance(r, dict) else {}
                kod = str(b_.get("stockCodes") or b_.get("stockCode") or "")
                konu = str(b_.get("subject") or b_.get("title") or "")
                if any(k in kod.split(",") or k in kod for k in BANKALAR) and "finansal rapor" in _kucuk(konu):
                    satir.append((kod, konu, str(b_.get("publishDate") or ""), str(b_.get("disclosureIndex") or ""),
                                  str({k: b_.get(k) for k in ("year", "period", "term", "ruleType", "disclosureClass") if k in b_})))
            pa = p2 + pd.Timedelta(days=1)
            time.sleep(0.4)
        out.append(f"== KAP {a}..{b}: banka finansal rapor bildirimi {len(satir)} ({time.time() - g:.0f} sn)")
        for x in satir[:20]:
            out.append("   " + " | ".join(x))
        bulunan += satir

    # 3) Ornek PDF metinleri: farkli banka ve yillardan en fazla 4
    secilen, gorulen = [], set()
    for x in bulunan:
        anahtar = (x[0].split(",")[0], x[2][:4])
        if anahtar not in gorulen:
            gorulen.add(anahtar); secilen.append(x)
    for x in secilen[:4]:
        try:
            g = time.time()
            ham, metin = K.ek_metin(s, x[3])
            out.append(f"===== PDF {x[0]} {x[2]} idx {x[3]}: {len(metin)} karakter ({time.time() - g:.0f} sn)\n   ekler: {ham[:300]}")
            for k in ANAHTAR:
                for c in _baglam(metin, k):
                    out.append(f"   [{k}] {c}")
        except Exception as e:
            out.append(f"===== PDF {x[0]} {x[3]}: HATA {e}")

    f = DATA.parent / "temel" / "kaynak_yokla_sonuc.txt"
    f.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out)[:6000])


SYR_KAL = [r"Sermaye\s+Yeterlili[gğ]i\s+Oran[ıi]\s*\(%\)\s*%?\s*([\d]{1,2}[.,]\d{1,2})",
           r"sermaye\s+yeterlili[gğ]i\s+standart\s+oran[ıi][^%]{0,120}?%\s*([\d]{1,2}[.,]\d{1,2})"]


def syr_bul(metin: str):
    for p in SYR_KAL:
        m = re.search(p, metin, flags=re.I)
        if m:
            return float(m.group(1).replace(",", ".")), p[:20]
    return None, None


def yokla2():
    """13 Ara: eski yillarin PDF bicimi + SYR ayristirici denemesi + takipteki kredi satirinin bicimi."""
    H = {"User-Agent": K.BASLIK["User-Agent"]}
    s = requests.Session()
    s.get("https://www.kap.org.tr/tr/", headers=H, timeout=60)
    hedef = {"GARAN", "HALKB", "ALBRK", "SKBNK", "AKBNK"}
    out = []
    for a, b in [("2015-07-25", "2015-08-20"), ("2017-07-20", "2017-08-20"), ("2019-07-20", "2019-08-15"), ("2022-07-20", "2022-08-20")]:
        pa, pb = pd.Timestamp(a), pd.Timestamp(b)
        gor = set()
        while pa <= pb:
            p2 = min(pa + pd.Timedelta(days=2), pb)
            for r in K._cek(s, pa.strftime("%Y-%m-%d"), p2.strftime("%Y-%m-%d")) or []:
                b_ = r.get("basic", r) if isinstance(r, dict) else {}
                kod = [k.strip() for k in str(b_.get("stockCodes") or b_.get("stockCode") or "").split(",")]
                h = next((k for k in kod if k in hedef), None)
                if not h or h in gor or "finansal rapor" not in _kucuk(str(b_.get("subject") or b_.get("title") or "")):
                    continue
                gor.add(h)
                idx = str(b_.get("disclosureIndex"))
                try:
                    _, metin = K.ek_metin(s, idx)
                except Exception as e:
                    out.append(f"===== {h} {a[:4]} idx {idx}: HATA {e}"); continue
                syr, p = syr_bul(metin)
                bas = re.sub(r"\s+", " ", metin[:400])
                out.append(f"===== {h} {a[:4]} idx {idx} uzunluk {len(metin)} SYR={syr} ({p})\n   bas: {bas}")
                for k in ("sermaye yeterlili", "takipteki krediler", "donuk alacaklar", "krediler ve alacaklar", "kredi riskine esas"):
                    for c in _baglam(metin, k, n=3, gen=300):
                        out.append(f"   [{k}] {c}")
            pa = p2 + pd.Timedelta(days=1)
            time.sleep(0.4)
    f = DATA.parent / "temel" / "kaynak_yokla2_sonuc.txt"
    f.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out)[:3000])

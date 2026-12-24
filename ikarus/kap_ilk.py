"""24 Ara 2026: 2022/12, 2023/03, 2023/06, 2023/09 icin ILK ACIKLANAN mali tablolar (KAP finansal rapor bildirimleri).

Neden: Is Yatirim bu donemlerin gelir/nakit kalemlerini 2023/12 ve 2024 raporlarindaki TMS 29'a gore yeniden duzenlenmis karsilastirma
rakamlariyla veriyor. TUFE'ye bolmek ilk rakami geri vermiyor (KCHOL 2022: aciklanan 69,8 mr, cevrilen 37,8). Test o gun bilinmeyen
bilgiyi kullaniyor (temel/sizinti2_sonuc.txt: bu donemler kapatilinca x61 -> x34).
"""
from __future__ import annotations

import re
import time

import pandas as pd
import requests

from . import data as D
from . import kap as K

R = D.ROOT / "temel"
ORNEK = ["KCHOL", "EREGL", "BIMAS", "TUPRS", "KONYA", "EKGYO"]


def _oturum():
    s = requests.Session()
    s.get("https://www.kap.org.tr/tr/", headers={"User-Agent": K.BASLIK["User-Agent"]}, timeout=60)
    return s


def yokla():
    """Bildirim listesi alanlari + bir finansal raporun sayfa / PDF bicimi."""
    s = _oturum(); out = []; bul = {}
    konu = {}
    for a, b in (("2023-02-10", "2023-02-20"), ("2023-02-27", "2023-03-13"), ("2023-05-01", "2023-05-11")):
        for g in pd.date_range(a, b):
            rows = K._cek(s, g.strftime("%Y-%m-%d"), g.strftime("%Y-%m-%d")) or []
            for r in rows:
                b_ = r.get("basic", r)
                k_ = str(b_.get("subject") or b_.get("title") or ""); konu[k_] = konu.get(k_, 0) + 1
                kod = [k.strip() for k in str(b_.get("stockCodes") or b_.get("stockCode") or "").split(",")]
                h = next((k for k in kod if k in ORNEK), None)
                if h and "inansal rapor" in k_.lower():
                    bul.setdefault(h, []).append(b_)
            time.sleep(0.4)
    out.append("konular: " + str(sorted(konu.items(), key=lambda x: -x[1])[:25]))
    H = {k: v for k, v in K.BASLIK.items() if k != "Content-Type"}
    for h, L in bul.items():
        out.append(f"\n##### {h}: {len(L)} bildirim"); out.append("HAM: " + str(L[0])[:900])
        for x in L[:2]:
            i = x.get("disclosureIndex")
            for u in (f"https://www.kap.org.tr/tr/Bildirim/{i}", f"https://www.kap.org.tr/tr/api/BildirimPdf/{i}", f"https://www.kap.org.tr/tr/api/notification/export/excel/{i}"):
                try:
                    t0 = time.time(); y = s.get(u, headers=H, timeout=120); ct = y.headers.get("content-type", "")
                    out.append(f"== {u} {y.status_code} {ct} {len(y.content)} bayt {time.time() - t0:.1f} sn")
                    if "pdf" in ct:
                        import io
                        from pypdf import PdfReader
                        p = PdfReader(io.BytesIO(y.content)); m = "\n".join((q.extract_text() or "") for q in p.pages[:14])
                        out.append(f"   sayfa {len(p.pages)}, metin {len(m)}")
                    else:
                        m = y.text
                    for a_ in ("TOPLAM VARLIKLAR", "Hasılat", "Ana Ortaklık Payları", "İŞLETME FAALİYETLERİNDEN NAKİT", "Amortisman ve İtfa"):
                        j = m.find(a_)
                        out.append(f"   [{a_}] {'yok' if j < 0 else m[max(0, j - 500): j + 700]!r}")
                    out.append("   BAS: " + repr(m[:1200]))
                except Exception as e:
                    out.append(f"== {u} HATA {e}")
    (R / "kap_ilk_yokla.txt").write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out)[:4000])


FIDX = D.DATA / "kap_fr_idx.csv"


def dizin(bas="2023-01-15", son="2023-12-31", butce_dk=100):
    """Butun 'Finansal Rapor' bildirimlerinin listesi (hisse, yil, donem, yayim ani, no). Artimli."""
    s = _oturum(); t0 = time.time()
    eski = pd.read_csv(FIDX, dtype=str) if FIDX.exists() else pd.DataFrame(columns=["gun", "t", "yil", "per", "tarih", "idx", "kural"])
    bitti = set(eski["gun"]); yeni = []; hata = 0
    for g in pd.date_range(bas, min(pd.Timestamp(son), pd.Timestamp.today().normalize())):
        gs = g.strftime("%Y-%m-%d")
        if gs in bitti or time.time() - t0 > butce_dk * 60:
            continue
        rows = K._cek(s, gs, gs)
        if rows is None:
            hata += 1; continue
        n = 0
        for r in rows:
            b_ = r.get("basic", r)
            if str(b_.get("subject") or "").strip() == "Finansal Rapor" and str(b_.get("stockCodes") or "").strip():
                yeni.append({"gun": gs, "t": str(b_["stockCodes"]).strip(), "yil": str(b_.get("year")), "per": str(b_.get("period")),
                             "tarih": str(b_.get("publishDate")), "idx": str(b_.get("disclosureIndex")), "kural": str(b_.get("ruleType"))}); n += 1
        if not n:
            yeni.append({"gun": gs, "t": "", "yil": "", "per": "", "tarih": "", "idx": "", "kural": ""})
        if len(rows) >= 2000:
            print("uyari: gun dolu olabilir", gs, len(rows))
        time.sleep(0.3)
    tum = pd.concat([eski, pd.DataFrame(yeni)], ignore_index=True); tum.to_csv(FIDX, index=False)
    a = tum[tum.t.fillna("") != ""]
    print(f"dizin: {len(a)} rapor, {a.t.nunique()} hisse, hata {hata}, {time.time() - t0:.0f} sn"); print(a.groupby(["yil", "per"]).t.nunique().to_string())
    return tum


def ornek():
    """Ayristirici yazmak icin birkac ham sayfa (gz)."""
    import gzip
    I = dizin(); I = I[I.t.fillna("") != ""]; s = _oturum(); H = {k: v for k, v in K.BASLIK.items() if k != "Content-Type"}
    (R / "kap_ornek").mkdir(exist_ok=True)
    for t, y, p in (("KCHOL", "2022", "4"), ("EREGL", "2023", "2"), ("KONYA", "2023", "3"), ("DARDL", "2023", "1"), ("EKGYO", "2023", "2")):
        g = I[(I.t == t) & (I.yil == y) & (I.per == p)]
        print(t, y, p, len(g), g.idx.tolist())
        for i in g.idx.head(1):
            h = s.get(f"https://www.kap.org.tr/tr/Bildirim/{i}", headers=H, timeout=120).text
            (R / "kap_ornek" / f"{t}_{y}_{p}.html.gz").write_bytes(gzip.compress(h.encode("utf-8")))


def ornek2(liste: str):
    """Bilinen bildirim numaralarinin ham sayfasi (gz)."""
    import gzip
    s = _oturum(); H = {k: v for k, v in K.BASLIK.items() if k != "Content-Type"}
    (R / "kap_ornek").mkdir(exist_ok=True)
    for i in liste.split(","):
        h = s.get(f"https://www.kap.org.tr/tr/Bildirim/{i}", headers=H, timeout=120).text
        (R / "kap_ornek" / f"{i}.html.gz").write_bytes(gzip.compress(h.encode("utf-8"))); print(i, len(h))

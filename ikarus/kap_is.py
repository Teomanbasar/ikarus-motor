"""28 Ara 2026 (Teoman onayi 23:37). KAP 'Yeni Is Iliskisi' ve ihale bildirimleri: yeni bilgi adayi. Canliya BAGLI DEGIL.
YALNIZ 2021 ve sonrasi toplanir. 2015-20 bilerek cekilmez: kural 2021-26'da kurulup kilitlendikten sonra tek seferlik sinav olacak
(claude/kar_artirma_plani_1228.md). BAS sabitini kural kilitlenmeden geriye alma.
  temel is_yokla : konu adlari ve sayfa bicimi (kisa)
  temel is_topla : liste -> data/kap_is.csv, metinler -> data/kap_is_metin.jsonl.gz (artimli; bitmezse KALAN yazar)"""
from __future__ import annotations

import gzip
import html as H
import json
import re
import time

import pandas as pd
import requests

from .data import DATA
from .kap import BASLIK, _cek

BAS = "2021-01-01"
LISTE, METIN, IZ = DATA / "kap_is.csv", DATA / "kap_is_metin.jsonl.gz", DATA / "kap_is_son.txt"
BASG = {k: v for k, v in BASLIK.items() if k != "Content-Type"}


def _duz(x):
    return str(x or "").replace("İ", "i").replace("I", "ı").lower()


def _uygun(r):
    k = _duz(r.get("subject")) + " " + _duz(r.get("title"))
    return "yeni iş ilişkisi" in k or "ihale" in k


def _oturum():
    s = requests.Session(); s.get("https://www.kap.org.tr/tr/", headers=BASG, timeout=60); return s


def _pencere(s, a, b):
    rows = _cek(s, f"{a:%Y-%m-%d}", f"{b:%Y-%m-%d}")
    if rows is not None and len(rows) >= 2000 and b > a:
        rows = []
        for g in pd.date_range(a, b):
            r1 = _cek(s, f"{g:%Y-%m-%d}", f"{g:%Y-%m-%d}")
            if r1 is None:
                return None
            if len(r1) >= 2000:
                print("uyari: tek gun dolu", g.date())
            rows += r1; time.sleep(0.4)
    return rows


def sayfa(s, idx):
    r = s.get(f"https://www.kap.org.tr/tr/Bildirim/{idx}", headers=BASG, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"sayfa {r.status_code}")
    h = r.text
    for a, b in (("\\u003c", "<"), ("\\u003e", ">"), ("\\u0026", "&"), ('\\"', '"'), ("\\n", " "), ("\\t", " ")):
        h = h.replace(a, b)
    h = re.sub(r"<style.*?</style>", " ", h, flags=re.S)
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", h)))


def yokla():
    s = _oturum(); L = []; say = {}; sec = []
    for a in ("2021-03-01", "2023-06-05", "2026-11-16"):
        a = pd.Timestamp(a); rows = _pencere(s, a, a + pd.Timedelta(days=2)) or []
        for r in rows:
            if r.get("disclosureClass") == "ODA" or "ODA" in str(r.get("disclosureType")):
                say[str(r.get("subject"))] = say.get(str(r.get("subject")), 0) + 1
        u = [r for r in rows if _uygun(r)]; L.append(f"{a:%Y-%m-%d}: {len(rows)} bildirim, uygun {len(u)}"); sec += u[:3]
    L.append("ODA konulari: " + str(sorted(say.items(), key=lambda x: -x[1])[:50]))
    for r in sec:
        L.append("HAM: " + str(r)[:900])
        try:
            t = sayfa(s, r["disclosureIndex"]); yer = [m.start() for m in re.finditer(r"İlişkisi|İhale", t)][:8]
            L.append(f"  uzunluk {len(t)}, konumlar {yer}"); i = yer[0] if yer else 0; L.append("  METIN: " + t[max(0, i - 300):i + 3500])
        except Exception as e:
            L.append(f"  HATA {e}")
        time.sleep(1.2)
    txt = "\n".join(L); (DATA.parent / "temel" / "is_yokla.txt").write_text(txt, encoding="utf-8"); print(txt[:3000])


TUTAR = re.compile(r"\d[\d.,]{4,}")


def govde(t):
    """Bildirim formu sayfanin ikinci yarisinda. 29 Ara duzeltme: 'Ozet Bilgi' capasi menuyu yakaliyordu, asil metin kaydedilmemisti."""
    t = t[20000:] if len(t) > 26000 else t
    t = re.sub(r'"(className|d|stroke|fill|viewBox|xmlns|href)":"[^"]*",?', "", t); t = re.sub(r"\s+", " ", t)
    return t[:20000], ""


def topla(butce_dk: float = 150):
    t0 = time.time(); s = _oturum(); gecen = lambda: (time.time() - t0) / 60
    # 1) liste
    eski = pd.read_csv(LISTE, dtype=str) if LISTE.exists() else pd.DataFrame(columns=["tarih", "hisse", "ilgili", "konu", "ozet", "index"])
    a = pd.Timestamp(IZ.read_text().strip()) if IZ.exists() else pd.Timestamp(BAS); a = max(a, pd.Timestamp(BAS)); son = pd.Timestamp.today().normalize(); yeni, bosluk = [], []
    while a <= son and gecen() < butce_dk:
        b = min(a + pd.Timedelta(days=2), son); rows = _pencere(s, a, b)
        if rows is None:
            bosluk.append(f"{a:%Y-%m-%d}"); print("bosluk", a.date())
        for r in rows or []:
            if _uygun(r):
                yeni.append({"tarih": str(r.get("publishDate") or ""), "hisse": str(r.get("stockCodes") or ""), "ilgili": str(r.get("relatedStocks") or ""), "konu": str(r.get("subject") or ""),
                             "ozet": str(r.get("summary") or "").replace("\n", " ")[:300], "index": str(r.get("disclosureIndex") or "")})
        a = b + pd.Timedelta(days=1); time.sleep(0.5)
    L = pd.concat([eski, pd.DataFrame(yeni)]).drop_duplicates("index"); L.to_csv(LISTE, index=False); IZ.write_text(f"{min(a, son):%Y-%m-%d}"); liste_tam = a > son
    print(f"liste: {len(yeni)} yeni, toplam {len(L)}, buraya kadar {a:%Y-%m-%d}, cekilemeyen pencere {bosluk}, {gecen():.0f} dk")
    # 2) metin (yeniden baslarsa kaldigi yerden)
    var = set()
    if METIN.exists():
        with gzip.open(METIN, "rt", encoding="utf-8") as f:
            var = {json.loads(x)["index"] for x in f if x.strip()}
    yap = [i for i in L["index"] if i not in var]; n = capasiz = dolu = 0; hata = {}
    with gzip.open(METIN, "at", encoding="utf-8") as f:
        for i in yap:
            if gecen() > butce_dk:
                break
            for k in range(4):
                try:
                    m, h = govde(sayfa(s, i)); f.write(json.dumps({"index": i, "metin": m, "hata": h}, ensure_ascii=False) + "\n"); n += 1; capasiz += bool(h)
                    dolu += len(TUTAR.findall(m)) > 0 and "Açıklama" in m
                    if n <= 2:
                        print("ornek", i, len(m), m[-7000:])
                    break
                except Exception as e:
                    hata[str(e)[:60]] = hata.get(str(e)[:60], 0) + 1; time.sleep(60 if "429" in str(e) else 3 * (k + 1))
            time.sleep(0.9)
    kalan = len(yap) - n
    print(f"metin: {n} yeni, metin dolu gorunen {dolu}, kalan {kalan}, hatalar {hata}, {gecen():.0f} dk")
    if butce_dk > 10 and (not liste_tam or kalan) and (n > 20 or yeni):      # ilerleme yoksa kendini yeniden baslatmaz
        print("KALAN is iliskisi verisi: devam edecek")


def kacan():
    """31 Ara: suzgec 'subject' disinda kalan siparis/sozlesme haberlerinin payi. Yalniz 2021+ ornek haftalar, getiri yok."""
    s = _oturum(); L = []; top = [0, 0]; ornek = []
    pat = re.compile(r"sözleşme imza|sipariş|yeni iş|iş ilişkisi|ihale|satış sözleşmesi|proje sözleşme")
    for a in pd.date_range("2021-02-01", "2026-11-30", freq="17W-MON"):
        r = _pencere(s, a, a + pd.Timedelta(days=4))
        if r is None:
            L.append(f"{a:%Y-%m-%d} alinamadi"); continue
        o = [x for x in r if x.get("stockCodes") and x.get("disclosureClass") == "ODA"]
        al = [x for x in o if _uygun(x)]; k = [x for x in o if not _uygun(x) and pat.search(_duz(x.get("summary")))]
        top[0] += len(al); top[1] += len(k); L.append(f"{a:%Y-%m-%d} alinan {len(al)} | baska baslikta aday {len(k)}")
        ornek += [f"{x.get('subject')} || {x.get('stockCodes')} || {x.get('summary')}" for x in k]; time.sleep(0.4)
    t = "\n".join(L + [f"TOPLAM alinan {top[0]} aday {top[1]}"] + ornek); (DATA.parent / "temel" / "is_kacan.txt").write_text(t, encoding="utf-8"); print(t[-1500:])

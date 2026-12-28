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

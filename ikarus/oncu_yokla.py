"""14 Ara: sektor oncu gosterge veri yoklamasi (Yahoo emtia vadelileri + TIM sektorel ihracat + OSD). -> temel/oncu_yokla_sonuc.txt"""
import re
import requests
import yfinance as yf
from .data import DATA

TIK = {"BZ=F": "Brent", "CL=F": "WTI", "RB=F": "benzin", "HO=F": "motorin/heating oil", "NG=F": "dogalgaz US",
       "TTF=F": "dogalgaz Avrupa", "HRC=F": "celik HRC", "HG=F": "bakir", "ALI=F": "aluminyum", "TIO=F": "demir cevheri",
       "ZW=F": "bugday", "ZC=F": "misir", "SB=F": "seker", "KC=F": "kahve", "CT=F": "pamuk", "LBS=F": "kereste",
       "JKS=F": "?", "UFV=F": "ure?", "MTF=F": "komur?", "SCO=F": "?"}


def yokla():
    L = ["== Yahoo vadeli (ilk tarih, gun sayisi, son fiyat)"]
    for t, ad in TIK.items():
        try:
            d = yf.download(t, start="2010-01-01", progress=False, auto_adjust=True)
            if len(d):
                L.append(f"  {t:7s} {ad:22s} {d.index.min():%Y-%m-%d} .. {d.index.max():%Y-%m-%d} n={len(d)} son={float(d['Close'].iloc[-1].squeeze()):.2f}")
            else:
                L.append(f"  {t:7s} {ad:22s} BOS")
        except Exception as e:
            L.append(f"  {t:7s} hata {str(e)[:80]}")
    H = {"User-Agent": "Mozilla/5.0"}
    for ad, url in [("tim_rakamlar", "https://tim.org.tr/tr/ihracat-rakamlari"),
                    ("tim_sektor", "https://tim.org.tr/tr/ihracat-rakamlari-sektorel"),
                    ("tim_ana", "https://tim.org.tr/tr"),
                    ("osd_ana", "https://www.osd.org.tr/"),
                    ("osd_istatistik", "https://www.osd.org.tr/osd-yayinlari/istatistikler"),
                    ("turkbesd", "https://www.turkbesd.org/"),
                    ("tcmb_cimento_tcmb", "https://www.tcma.org.tr/")]:
        try:
            r = requests.get(url, headers=H, timeout=40)
            dos = sorted(set(re.findall(r'href="([^"]+\.(?:xlsx?|csv|zip|pdf))"', r.text, flags=re.I)))[:30]
            lnk = sorted(set(u for u in re.findall(r'href="([^"]+)"', r.text) if re.search(r"ihracat|istatist|rakam|sektor|veri|uretim", u, re.I)))[:40]
            L.append(f"\n== {ad}: {r.status_code} {len(r.text)} kar\n   dosyalar: {dos}\n   ilgili linkler: {lnk}")
        except Exception as e:
            L.append(f"\n== {ad}: HATA {str(e)[:120]}")
    txt = "\n".join(L)
    (DATA.parent / "temel" / "oncu_yokla_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt[:5000])


def tim_liste():
    r = requests.get("https://tim.org.tr/tr/ihracat-rakamlari", headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
    lnk = sorted(set(re.findall(r'href="(/files/downloads/rakamlar/[^"]+)"', r.text)))
    (DATA / "tim_linkler.txt").write_text("\n".join(lnk), encoding="utf-8")
    L = [f"toplam {len(lnk)} dosya"]
    for y in ("2013", "2014", "2018", "2022", "2025", "2026"):
        L.append(f"== {y}")
        L += ["  " + u.split("/rakamlar/")[1][:110] for u in lnk if f"/rakamlar/{y}/" in u][:40]
    (DATA.parent / "temel" / "oncu_yokla2_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))

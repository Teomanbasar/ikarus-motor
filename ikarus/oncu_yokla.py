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


def tim_ornek():
    import io
    import pandas as pd
    lnk = (DATA / "tim_linkler.txt").read_text(encoding="utf-8").split("\n")
    sec = []
    for ym in ("2014/1/", "2016/6/", "2019/6/", "2025/11/"):
        ad = lambda u: u.split("/")[-1].lower()
        c = [u for u in lnk if f"/rakamlar/{ym}" in u and re.search(r"sektorel.bazda|_ihracat_rakamlari|_ihr_rakam", ad(u)) and not re.search(r"ulke|iller|yillik", ad(u))]
        sec += c[:1]
    sec += [u for u in lnk if re.search(r"/rakamlar/(2014/1|2025/11)/.*ulkelere-gore-sektorel", u)]
    L = []
    for u in sec:
        try:
            r = requests.get("https://tim.org.tr" + u.replace(" ", "%20"), headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
            x = pd.read_excel(io.BytesIO(r.content), header=None, sheet_name=None)
            for sh, df in list(x.items())[:2]:
                L.append(f"===== {u.split('/rakamlar/')[1][:80]} | sayfa {sh} | {df.shape}")
                for _, row in df.head(45).iterrows():
                    v = [str(z)[:22] for z in row.tolist() if str(z) != "nan"]
                    if v:
                        L.append("   " + " | ".join(v[:9]))
        except Exception as e:
            L.append(f"===== {u}: HATA {str(e)[:150]}")
    (DATA.parent / "temel" / "oncu_yokla3_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L)[:3000])


def tim_sayfalar():
    import io
    import pandas as pd
    lnk = (DATA / "tim_linkler.txt").read_text(encoding="utf-8").split("\n")
    L = []
    for pat in (r"/2017/6/sektorel_bazda", r"/2019/6/sektorel_bazda", r"/2022/6/2022-06-sektorel-bazda", r"/2025/11/2025-11-sektorel-bazda"):
        u = next((x for x in lnk if re.search(pat, x)), None)
        if not u:
            L.append(f"{pat}: yok"); continue
        r = requests.get("https://tim.org.tr" + u, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
        xs = pd.read_excel(io.BytesIO(r.content), header=None, sheet_name=None)
        L.append(f"===== {pat} sayfalar: {list(xs)}")
        for sh, df in xs.items():
            for _, row in df.iterrows():
                v = [str(z)[:14] for z in row.tolist() if str(z) != "nan"]
                if v and re.search(r"otomotiv|s e k t|sektör|tarih", " ".join(v[:2]), re.I):
                    L.append(f"   [{sh}] " + " | ".join(v[:15]))
    (DATA.parent / "temel" / "oncu_yokla4_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L))

"""Sektor oncu gosterge havuz testi: TIM sektorel ihracat ivmesi (14 Ara 2026).

Teoman: 'hangi hisse degil NE ZAMAN'; sistem iyi sirketi buluyor ama hareketin basladigi ani gec yakaliyor.
Mantik: ihracatci sektorde aylik ihracat (USD) bilancodan 1-3 ay once yayimlanir; satislardaki ivme sonraki
bilancolara ve fiyata yansir (oncu gosterge / 'nowcasting'; ornegin Huang-Zhou ve ozellikle sektor ihracat verisinin
hisse getirisini ongordugune dair kanitlar: Rapach vd. 2013 'industry interdependencies', Menzly-Ozbas 2010).
Veri: tim.org.tr aylik 'sektorel bazda' Excel dosyalari, 2013-01'den beri. Ay m verisi m+1 ayin 5'inden sonra bilinir.

topla(): data/tim_sektor.csv (sektor, yil, ay, deger; bin $). 14 Ara duzeltme: 2017+ dosyalari Ocak-Aralik sutunlu; ilk kosu yanlis sutun okudu (gecersiz).
test()  VERIYE BAKMADAN sabitlendi (14 Ara):
  ivme(s, m) = son 3 ayin yillik buyume ortalamasi - ondan onceki 3 ayin ortalamasi (USD).
  Her ay: haritadaki sektorler ivmeye gore ucte birlere; sektor getirisi = sektor hisselerinin 126 gun getirisi
  (piyasa ortancasina gore fazla) esit agirlik. d(m) = ust 1/3 ortalama - alt 1/3 ortalama.
  KABUL: d'nin Newey-West (6 gecikme) t'si >= 2 VE 2014-17, 2018-20, 2021-24, 2025+ donemlerinin HER BIRINDE ort d > 0.
  Bilgi (karara girmez): ivme > 0 / < 0 mutlak karsilastirma; sektor sektor ortalamalar.
  Kabul ederse: sektor ivme etiketi -> AL listesinde oncelik/filtre olarak portfoy testi (ayrica onceden sabitlenir).
"""
from __future__ import annotations

import gzip
import io
import json
import re
import time

import numpy as np
import pandas as pd
import requests

from . import data as D

R = D.ROOT / "temel"
F = D.DATA / "tim_sektor.csv"
AYLAR = ["ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik"]

# TIM sektor adi (kucuk harf, basi) -> anahtar. Sirasi onemli degil; 'celik' tam bas eslesmesi.
SEKTOR_ADI = {"otomotiv": "otomotiv", "çelik": "celik", "elektrik": "elektrik", "savunma": "savunma",
              "çimento": "cimento", "kimyevi maddeler ve": "kimya", "tekstil": "tekstil", "mobilya": "mobilya",
              "ağaç mamulleri": "mobilya", "iklimlendirme": "iklim", "makine": "makine", "demir ve demir dışı": "demir_dd",
              "hazırgiyim": "hazirgiyim", "deri": "deri", "halı": "hali", "gemi": "gemi"}

# Sektor -> BIST hisseleri (14 Ara, sonuca bakmadan; ihracati agirlikli sanayi sirketleri)
HARITA = {
    "otomotiv": ["FROTO", "TOASO", "OTKAR", "KARSN", "TTRAK", "BFREN", "FMIZP", "EGEEN", "JANTS", "PARSN", "DITAS"],
    "celik": ["EREGL", "KRDMD", "ISDMR", "CEMTS", "BRSAN", "BURCE", "IZMDC"],
    "elektrik": ["ARCLK", "VESTL", "VESBE", "KLMSN"],
    "savunma": ["ASELS", "SDTTR"],
    "cimento": ["AKCNS", "CIMSA", "OYAKC", "NUHCM", "BTCIM", "SISE"],
    "kimya": ["PETKM", "GUBRF", "SASA", "ALKIM", "BAGFS", "HEKTS", "AKSA"],
    "tekstil": ["YUNSA", "KORDS", "BOSSA", "ARSAN"],
    "mobilya": ["KARTN", "OLMIP", "YONGA"],
    "iklim": ["ALCAR"],
    "makine": ["KATMR"],
}


def _k(t: str) -> str:
    return str(t).replace("İ", "i").replace("I", "ı").lower().strip()


def _dosya_sec(lnk, y, m):
    ad = lambda u: u.split("/")[-1].split("?")[0].lower()
    c = [u for u in lnk if f"/rakamlar/{y}/{m}/" in u]
    for pat in (r"sektorel.bazda", rf"{AYLAR[m - 1]}_?\s?{y}_ihracat_rakamlari", r"_ihracat_rakamlari\d?\.", r"_ihr_rakam\.",
                rf"^{AYLAR[m - 1]}_?{y}_?ihracat.?rakamlari", rf"^{AYLAR[m - 1]}_{y}_ihr\."):
        s = [u for u in c if re.search(pat, ad(u)) and not re.search(r"ulke|iller|il_|yillik|alt-mal", ad(u))]
        if s:
            return s[0]
    return None


def _ayristir(icerik: bytes):
    xs = pd.read_excel(io.BytesIO(icerik), header=None, sheet_name=None)
    ad = next((n for n in xs if re.search(r"usd|u s d|\$|dolar", n, re.I)), next(iter(xs)))
    x = xs[ad]
    out = {"_sayfa": ad}
    for _, row in x.iterrows():
        v = row.tolist()
        txt = next((str(z) for z in v if isinstance(z, str) and z.strip()), None)
        if not txt:
            continue
        t = _k(re.sub(r"^[\sIVX]+\.\s*|^[A-Z]\.\s*", "", txt.strip()))
        key = next((k for a, k in SEKTOR_ADI.items() if t.startswith(a)), None)
        if not key or key in out:
            continue
        nums = [float(z) for z in v if isinstance(z, (int, float, np.floating)) and not (isinstance(z, float) and np.isnan(z))]
        if len(nums) >= 2 and nums[0] > 0:
            out[key] = (nums[0], nums[1])
    return out


def _ayristir_yeni(icerik: bytes):
    """2017+ bicimi: SEKTOR sayfasi, sutunlar OCAK..ARALIK (+TOPLAM), bin $."""
    x = pd.read_excel(io.BytesIO(icerik), header=None, sheet_name=0)
    out = {}
    for _, row in x.iterrows():
        v = row.tolist()
        txt = next((str(z) for z in v if isinstance(z, str) and z.strip()), None)
        if not txt:
            continue
        t = _k(re.sub(r"^[\s.IVX]+\.\s*|^[A-Z]\.\s*", "", txt.strip()))
        key = next((k for a, k in SEKTOR_ADI.items() if t.startswith(a)), None)
        if not key or key in out:
            continue
        nums = [float(z) for z in v if isinstance(z, (int, float, np.floating)) and not (isinstance(z, float) and np.isnan(z))]
        if len(nums) >= 12:
            out[key] = nums[:12]
    return out


def topla():
    """Seviye serisi (bin $): 2013-2016 aylik eski bicim dosyalari (bu ay + gecen yilin ayni ayi);
    2017+ her yilin SON dosyasi (Aralik; 2026'da en son ay) -> 12 ay kesinlesmis degerler.
    Not: 2017+ icin yil sonu (revize) degerler kullaniliyor; TIM revizyonlari kucuk, ama tam 'o gun bilinen' deger degil."""
    lnk = (D.DATA / "tim_linkler.txt").read_text(encoding="utf-8").split("\n")
    H = {"User-Agent": "Mozilla/5.0"}
    lev, eksik = {}, []
    al = lambda u: requests.get("https://tim.org.tr" + u.replace(" ", "%20"), headers=H, timeout=60)
    for y in range(2013, 2017):
        for m in range(1, 13):
            u = _dosya_sec(lnk, y, m)
            if not u:
                eksik.append(f"{y}-{m}"); continue
            try:
                p = _ayristir(al(u).content); p.pop("_sayfa", None)
                for s_, (a, b) in p.items():
                    lev[(s_, y, m)] = b
                    lev.setdefault((s_, y - 1, m), a)
            except Exception as e:
                eksik.append(f"{y}-{m}:hata {str(e)[:50]}")
            time.sleep(0.3)
    for y in range(2017, 2027):
        u = None
        for m in range(12, 0, -1):
            c = [x for x in lnk if f"/rakamlar/{y}/{m}/" in x and re.search(r"sektorel.bazda", x.split("/")[-1], re.I)]
            if c:
                u = c[0]; break
        if not u:
            eksik.append(f"{y}:dosya yok"); continue
        try:
            p = _ayristir_yeni(al(u).content)
            for s_, ay12 in p.items():
                for i, v in enumerate(ay12, 1):
                    if v > 0:
                        lev[(s_, y, i)] = v
            print(y, "dosya:", u.split("/")[-1][:50], "sektor", len(p))
        except Exception as e:
            eksik.append(f"{y}:hata {str(e)[:50]}")
    T = pd.DataFrame([{"sektor": k[0], "yil": k[1], "ay": k[2], "deger": v} for k, v in lev.items()]).sort_values(["sektor", "yil", "ay"])
    T.to_csv(F, index=False)
    yt = T[T.sektor.isin(["otomotiv", "celik", "kimya"])].groupby(["sektor", "yil"]).deger.sum().unstack(0) / 1e6
    print("Yillik toplam (milyar $) kontrol:\n", yt.round(1).to_string())
    print("eksik/sorunlu:", eksik)
    return T, eksik, yt


def _nw_t(x, lag=6):
    x = np.asarray(x, float); x = x[~np.isnan(x)]
    n = len(x)
    if n < 12:
        return np.nan
    e = x - x.mean()
    s = (e @ e) / n
    for k in range(1, lag + 1):
        s += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    return x.mean() / np.sqrt(s / n)


def test():
    T, eksik, yt = topla()
    L = ["SEKTOR ONCU GOSTERGE (TIM IHRACAT IVMESI) HAVUZ TESTI (14 Ara 2026).",
         "KABUL: d = ust 1/3 - alt 1/3 sektor 126g fazla getirisi; Newey-West t >= 2 ve 4 donemin her birinde ort d > 0.",
         f"veri: {len(T)} satir, eksik/sorunlu: {eksik[:30]}", "yillik toplam kontrol (milyar $):", yt.round(1).to_string(), ""]
    T["tarih"] = pd.to_datetime(dict(year=T.yil, month=T.ay, day=1))
    Lv = T.pivot_table(index="tarih", columns="sektor", values="deger").sort_index()
    Lv = Lv.reindex(pd.date_range(Lv.index.min(), Lv.index.max(), freq="MS"))
    P = Lv / Lv.shift(12) - 1
    ivme = P.rolling(3, min_periods=3).mean() - P.shift(3).rolling(3, min_periods=3).mean()
    hs = sorted({h for v in HARITA.values() for h in v})
    uni = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes())).keys()
    tum = D.prices(sorted(set(uni) | set(hs)), start="2013-01-01")
    Cx = pd.DataFrame({t: df["close"] for t, df in tum.items()}).sort_index()
    Cx = Cx[Cx.index >= "2013-06-01"]
    r = Cx.shift(-126) / Cx - 1
    Fx = r.sub(r.median(axis=1), axis=0)
    gun = Cx.index
    L.append("hisse kapsami: " + ", ".join(f"{s} {sum(h in Cx.columns for h in v)}/{len(v)}" for s, v in HARITA.items()))
    rows = []
    for m, sat in ivme.iterrows():
        bil = m + pd.DateOffset(months=1, days=4)
        j = gun.searchsorted(bil)
        if j >= len(gun):
            continue
        g = gun[j]
        for s, hl in HARITA.items():
            if s not in sat or pd.isna(sat[s]):
                continue
            v = [Fx.at[g, h] for h in hl if h in Fx.columns and not pd.isna(Fx.at[g, h])]
            if v:
                rows.append({"ay": m, "giris": g, "sektor": s, "ivme": sat[s], "f": float(np.mean(v))})
    A = pd.DataFrame(rows)
    A["yil"] = A.giris.dt.year
    d = []
    for m, g in A.groupby("ay"):
        if len(g) < 6:
            continue
        rk = g.ivme.rank(pct=True)
        d.append({"ay": m, "yil": g.yil.iloc[0], "d": g[rk >= 2 / 3].f.mean() - g[rk <= 1 / 3].f.mean()})
    Dd = pd.DataFrame(d)
    t = _nw_t(Dd.d.values)
    gecti = t >= 2
    L.append(f"\n== Ust 1/3 - alt 1/3 (aylik, {len(Dd)} ay): ort {100 * Dd.d.mean():+.1f} puan, ortanca {100 * Dd.d.median():+.1f}, "
             f"pozitif ay %{100 * (Dd.d > 0).mean():.0f}, NW t {t:+.2f}")
    for p, msk in (("2014-17", Dd.yil.between(2014, 2017)), ("2018-20", Dd.yil.between(2018, 2020)),
                   ("2021-24", Dd.yil.between(2021, 2024)), ("2025+", Dd.yil >= 2025)):
        x = Dd[msk].d
        ok = len(x) > 3 and x.mean() > 0
        gecti &= ok
        L.append(f"   {p}: n={len(x):3d} ort {100 * x.mean():+5.1f} (NW t {_nw_t(x.values):+.1f})")
    L.append(f"   KARAR: {'KABUL -> portfoy testi (ayrica sabitlenir)' if gecti else 'RET'}")
    L.append("\nBilgi (karara girmez):")
    pos, neg = A[A.ivme > 0].f, A[A.ivme < 0].f
    L.append(f"  ivme > 0: ort {100 * pos.mean():+.1f} (n {len(pos)}) | ivme < 0: ort {100 * neg.mean():+.1f} (n {len(neg)})")
    for s, g in A.groupby("sektor"):
        a, b = g[g.ivme > 0].f, g[g.ivme < 0].f
        L.append(f"  {s:10s} ivme>0 {100 * a.mean():+6.1f} (n {len(a):3d}) | ivme<0 {100 * b.mean():+6.1f} (n {len(b):3d})")
    son = ivme.iloc[-1].dropna().sort_values(ascending=False)
    L.append(f"\nSON AY ({ivme.index[-1]:%Y-%m}) ivme (puan): " + ", ".join(f"{s} {100 * v:+.1f}" for s, v in son.items()))
    txt = "\n".join(L)
    (R / "oncu_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)

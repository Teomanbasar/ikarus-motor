"""Banka sektoru zamanlama alarmi (13 Ara 2026). Teoman: 'hangi banka degil, bankayi NE ZAMAN alacagiz'.

Sinyaller (ekonomik mantik: bankalarin hareketi sektor capinda ve makroya bagli):
  S1 faiz_artis : politika faizi son 63 islem gununde >= +1 puan artti (ortodoks politikaya donus; marjlar oturur).
                  UYARI: 24 Kas bankalar2 testinde bu sinyalin sonucu GORULDU (+10,8, kazanma %80). Bu test onun icin
                  bagimsiz degil; yeni olan S2, S3 ve birlesik alarm.
  S2 reel_donus : reel faiz (politika - yillik TUFE, TUFE yayim gecikmesiyle: ay m verisi m+1 ayin 5'inden sonra bilinir)
                  bugun > 0 VE son 126 gun icinde < 0 olmus (eksiden artiya gecis penceresi).
  S3 yabanci    : son 13 haftada yurt disi yerlesiklerin net hisse alimi toplami > 0 (EVDS haftalik menkul kiymet ist.).
  ALARM = (S1 veya S2) ve S3.  S3 verisi olmayan haftalarda ALARM hesaplanmaz (ayrica 'S1 veya S2' de raporlanir).

Olcum: 21 islem gununde bir gozlem, 2014-06'dan; banka sepeti (12 banka esit agirlik) 126 gun getirisi,
       piyasa ortancasina gore fazla. Gozlemler ust uste biniyor -> bagimsiz alarm donemi sayisi ayrica yazilir.
KABUL (VERIYE BAKMADAN): ALARM acikken ortalama > kapaliyken ortalama; 2014-17, 2018-20, 2021-24, 2025+ donemlerinin
       HER BIRINDE (alarm acik gozlemi olmayan donem = gecemedi) VE toplamda en az 3 bagimsiz alarm donemi.
Sonuc otomatik alim kurali OLMAZ; Teoman'a alarm olarak gosterilir.
"""
from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd
import requests

from . import data as D
from . import portfoy_bt as PB

BANKALAR = ["AKBNK", "ALBRK", "GARAN", "HALKB", "ICBCT", "ISCTR", "KLNMA", "QNBTR", "SKBNK", "TSKB", "VAKBN", "YKBNK"]
R = D.ROOT / "temel"
FY = D.DATA / "yabanci_akis.csv"


def _evds(seri: str, bas="01-01-2010", frek=3):
    key = D.ayar("evds_key")
    url = f"{D.EVDS_URL}series={seri}&startDate={bas}&endDate=31-12-2099&type=json&frequency={frek}"
    r = requests.get(url, headers={"key": key}, timeout=60)
    r.raise_for_status()
    col = seri.replace(".", "_")
    w = {}
    for it in r.json().get("items", []):
        v = it.get(col)
        if v in (None, "", "null"):
            continue
        try:
            w[pd.to_datetime(str(it["Tarih"]), dayfirst=True)] = float(str(v).replace(",", ""))
        except Exception:
            pass
    return pd.Series(w, dtype=float).sort_index()


def tufe_uzun(L):
    """TUFE endeksi 2005'ten: EVDS TP.FG.J0 (2003=100, Ocak 2026'da biter) + data/tufe.csv (zincirli) ile ekle."""
    cs = D.tufe(update=True)
    key = D.ayar("evds_key")
    try:
        url = f"{D.EVDS_URL}series=TP.FG.J0&startDate=01-01-2005&endDate=31-12-2099&type=json&frequency=5"
        r = requests.get(url, headers={"key": key}, timeout=60)
        r.raise_for_status()
        w = {}
        for it in r.json()["items"]:
            v = it.get("TP_FG_J0")
            if v in (None, "", "null"):
                continue
            y, m = str(it["Tarih"]).split("-")[:2]
            w[pd.Timestamp(int(y), int(m), 1)] = float(str(v).replace(",", ""))
        ev = pd.Series(w, dtype=float).sort_index()
    except Exception as e:
        L.append(f"   TUFE EVDS hata: {e}")
        return cs
    ortak = ev.index.intersection(cs.index)
    if len(ortak):
        k = ortak[-1]
        cs2 = cs[cs.index > k] * (ev[k] / cs[k])
        out = pd.concat([ev[ev.index <= k], cs2])
    else:
        out = ev
    L.append(f"   TUFE: {out.index.min():%Y-%m}..{out.index.max():%Y-%m}")
    return out


def yabanci_akis(L):
    """EVDS 'bie_mknethar' veri grubunda hisse senedi net degisim serilerini bul, en uzun gecmisi birlestir."""
    key = D.ayar("evds_key")
    adaylar = []
    try:
        r = requests.get(f"{D.EVDS_URL}serieList/type=json&code=bie_mknethar", headers={"key": key}, timeout=60)
        r.raise_for_status()
        for s in r.json():
            ad = str(s.get("SERIE_NAME") or s.get("SERIE_NAME_ENG") or "")
            kod = str(s.get("SERIE_CODE") or "")
            L.append(f"   seri: {kod} | {ad[:110]} | {s.get('START_DATE')}..{s.get('END_DATE')}")
            if "hisse" in ad.lower().replace("İ", "i") and kod:
                adaylar.append(kod)
        # 13 Ara duzeltme: '1.1.1 Hisse Senedi' STOK serisi (M1), net alim degil. Net degisim = '2.1.1 Hisse Senedi' (M7).
        adaylar = ["TP.MKNETHAR.M7"]
    except Exception as e:
        L.append(f"   serieList hata: {e}")
    if not adaylar:
        adaylar = ["TP.MKNETHAR.M7"]
    best = pd.Series(dtype=float)
    for kod in adaylar:
        try:
            s = _evds(kod)
            L.append(f"   {kod}: {len(s)} hafta {s.index.min():%Y-%m-%d}..{s.index.max():%Y-%m-%d}" if len(s) else f"   {kod}: bos")
            if len(s) > len(best):
                best = s
        except Exception as e:
            L.append(f"   {kod}: hata {e}")
    if len(best):
        pd.DataFrame({"hafta": best.index, "net_milyon_usd": best.values}).to_csv(FY, index=False)
    return best


def test():
    L = ["BANKA ZAMANLAMA ALARMI (13 Ara 2026). Banka sepeti 126g, piyasa ortancasina gore fazla %. 21 gunde bir gozlem.",
         "KABUL: alarm acik > kapali, 4 donemin HER BIRINDE, ve >= 3 bagimsiz alarm donemi. S1 sonucu 24 Kas'ta gorulmustu (bagimsiz degil).", "",
         "Yabanci akis serileri (EVDS bie_mknethar):"]
    ya = yabanci_akis(L)
    tum = D.prices(sorted(set(json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes())).keys()) | set(BANKALAR)), start="2013-01-01")
    Cx = pd.DataFrame({t: df["close"] for t, df in tum.items()}).sort_index()
    Cx = Cx[Cx.index >= "2013-06-01"]
    gun = Cx.index
    r126 = Cx.shift(-126) / Cx - 1
    F = r126.sub(r126.median(axis=1), axis=0)
    bk = [t for t in BANKALAR if t in Cx.columns]
    sep = F[bk].mean(axis=1)
    # politika faizi
    fz = pd.Series({pd.Timestamp(d): v for d, v in PB.FAIZ}).sort_index()
    fzg = fz.reindex(fz.index.union(gun)).ffill().reindex(gun)
    s1 = (fzg - fzg.shift(63)) >= 1
    # reel faiz: yillik TUFE, ay m verisi (m+1 ay, 5. gun)'den sonra bilinir
    tf = tufe_uzun(L)
    yil = (tf / tf.shift(12) - 1) * 100
    yil.index = yil.index + pd.DateOffset(months=1, days=4)
    yg = yil.reindex(yil.index.union(gun)).ffill().reindex(gun)
    reel = fzg - yg
    s2 = (reel > 0) & (reel.rolling(126, min_periods=60).min() < 0)
    # yabanci: son 13 hafta toplam (hafta verisi ~6 gun gecikmeli yayimlanir: hafta sonu + 6 gun)
    if len(ya):
        yk = ya.copy(); yk.index = yk.index + pd.Timedelta(days=6)
        y13 = yk.rolling(13, min_periods=13).sum()
        y13g = y13.reindex(y13.index.union(gun)).ffill().reindex(gun)
        y13g[gun < yk.index.min() + pd.Timedelta(days=91)] = np.nan
    else:
        y13g = pd.Series(np.nan, index=gun)
    s3 = (y13g > 0).where(y13g.notna())
    grid = gun[(gun >= "2014-06-01")][::21]
    Z = pd.DataFrame({"f": sep.reindex(grid), "s1": s1.reindex(grid), "s2": s2.reindex(grid), "s3": s3.reindex(grid),
                      "reel": reel.reindex(grid), "faiz": fzg.reindex(grid), "y13": y13g.reindex(grid)})
    Z["yil"] = Z.index.year
    Z["s12"] = Z.s1 | Z.s2
    Z["alarm"] = (Z.s12 & (Z.s3 == True)).where(Z.s3.notna())
    Zf = Z.dropna(subset=["f"])
    donemler = (("2014-17", Zf.yil.between(2014, 2017)), ("2018-20", Zf.yil.between(2018, 2020)), ("2021-24", Zf.yil.between(2021, 2024)), ("2025+", Zf.yil >= 2025))

    def blok(ad, col):
        a = Zf[Zf[col].notna()]
        on, off = a[a[col] == True].f, a[a[col] == False].f
        kos = (a[col].astype(bool) != a[col].astype(bool).shift()).cumsum()
        ep = a[a[col] == True].groupby(kos[a[col] == True]).size()
        L.append(f"== {ad}: acik n {len(on)} ort {100 * on.mean():+.1f} kazanma %{100 * (on > 0).mean():.0f} | kapali n {len(off)} ort {100 * off.mean():+.1f} | bagimsiz donem {len(ep)}")
        gecti = len(ep) >= 3
        for p, m in donemler:
            b = a[m.reindex(a.index, fill_value=False)]
            o1, o0 = b[b[col] == True].f, b[b[col] == False].f
            if len(o1) == 0 or len(o0) == 0:
                L.append(f"   {p}: acik {len(o1)} / kapali {len(o0)} gozlem -> karsilastirma yok"); gecti = False; continue
            fark = 100 * (o1.mean() - o0.mean())
            gecti &= fark > 0
            L.append(f"   {p}: acik {100 * o1.mean():+5.1f} (n {len(o1)}) kapali {100 * o0.mean():+5.1f} (n {len(o0)}) fark {fark:+5.1f}")
        if len(ep):
            bas = a[a[col] == True].groupby(kos[a[col] == True]).apply(lambda g: f"{g.index[0]:%Y-%m}({len(g)})")
            L.append("   alarm donemleri: " + ", ".join(bas.values))
        return gecti

    L.append("")
    karar = blok("ALARM = (S1 veya S2) ve S3", "alarm")
    L.append(f"   KARAR: {'KABUL -> alarm olarak uygulamaya' if karar else 'RET'}")
    L.append("\nBilgi (karara girmez):")
    blok("S1 veya S2 (yabanci sartsiz, 2014'ten)", "s12")
    blok("S1 faiz artisi", "s1")
    blok("S2 reel faiz eksiden artiya", "s2")
    blok("S3 yabanci 13 hafta net alici", "s3")
    son = Z.iloc[-1]
    L.append(f"\nBUGUN ({Z.index[-1]:%Y-%m-%d}): politika %{son.faiz:.1f}, reel faiz {son.reel:+.1f} puan, yabanci 13 hafta "
             f"{son.y13:+.0f} mn$ | S1 {bool(son.s1)} S2 {bool(son.s2)} S3 {son.s3} -> ALARM {son.alarm}")
    txt = "\n".join(L)
    (R / "banka_zaman_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)

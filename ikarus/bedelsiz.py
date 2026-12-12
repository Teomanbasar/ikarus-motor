"""Bedelsiz sermaye artirimi duyurulari (KAP) ve olay testi — 13 Ara 2026.

Mantik ve literatur: bedelsiz (ic kaynaklardan) sermaye artirimi yonetimin gelecege guven isareti sayilir (sinyal hipotezi;
Grinblatt-Masulis-Titman 1984 hisse bolunmeleri; BIST'te bedelsiz duyurularinda pozitif anormal getiri bulan calismalar var).
Bizde soru: duyurudan SONRA (o gun bilinen bilgiyle) girilirse getiri kaliyor mu, yoksa fiyata hemen mi giriyor?

topla(): KAP tum bildirimler, tarih pencereleri; konu/ozet 'bedelsiz' gecenler -> data/bedelsiz.csv (artimli; KALAN ile devam).
test()  (VERIYE BAKMADAN sabitlendi):
  Olay = bir hissenin 'bedelsiz' gecen ilk KAP bildirimi (ayni hissede 180 gun icindeki sonrakiler ayni olay).
  Giris = bildirimden sonraki ilk islem gunu kapanisi. Getiri = 21/63/126 gun, piyasa ortancasina gore fazla.
  KABUL: 126 gun kirpik ortalama > 0 ve t >= 2, VE 2014-17, 2018-20, 2021-24, 2025+ donemlerinin HER BIRINDE kirpik ortalama > 0.
  Bilgi (karara girmez): duyuru oncesi 21 gun (fiyata onceden girmis mi), v3 >= 0,8 olan olaylar.
  Kabul ederse: canli kuralla portfoy testi (ornek: bedelsiz duyuran iyi bilancolu hisseye faz sarti beklenmeden giris).
"""
from __future__ import annotations

import time

import numpy as np
import pandas as pd
import requests

from . import data as D
from . import kap as K

F = D.DATA / "bedelsiz.csv"
R = D.ROOT / "temel"


def _n(t: str) -> str:
    return t.replace("İ", "i").replace("I", "ı").lower()


def topla(bas: str = "2014-01-01", gun: int = 7, butce_dk: float = 150):
    eski = pd.read_csv(F, dtype=str) if F.exists() else pd.DataFrame()
    t0 = time.time()
    s = requests.Session()
    s.get("https://www.kap.org.tr/tr/", headers={"User-Agent": K.BASLIK["User-Agent"]}, timeout=60)
    ilerleme = D.DATA / "bedelsiz_son.txt"
    a = pd.Timestamp(ilerleme.read_text().strip()) if ilerleme.exists() else pd.Timestamp(bas)
    son = pd.Timestamp.today().normalize()
    satir = []
    while a <= son and time.time() - t0 < butce_dk * 60:
        b = min(a + pd.Timedelta(days=gun - 1), son)
        rows = K._cek(s, a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d"))
        if rows is not None and len(rows) >= 2000 and b > a:
            rows = []
            for g in pd.date_range(a, b):
                rows += K._cek(s, g.strftime("%Y-%m-%d"), g.strftime("%Y-%m-%d")) or []
                time.sleep(0.3)
        if rows is None:
            time.sleep(10); continue  # ayni pencereyi tekrar dene
        for r in rows:
            b_ = r.get("basic", r) if isinstance(r, dict) else {}
            konu = str(b_.get("subject") or b_.get("title") or "")
            ozet = str(b_.get("summary") or "")
            if "bedelsiz" in _n(konu + " " + ozet):
                satir.append({"tarih": str(b_.get("publishDate") or ""), "hisse": str(b_.get("stockCodes") or b_.get("stockCode") or ""),
                              "konu": konu, "ozet": ozet[:300], "index": str(b_.get("disclosureIndex") or "")})
        a = b + pd.Timedelta(days=1)
        ilerleme.write_text(a.strftime("%Y-%m-%d"))
        time.sleep(0.4)
    yeni = pd.DataFrame(satir)
    tum = pd.concat([eski, yeni]).drop_duplicates(subset=["index"]) if len(yeni) else eski
    tum.to_csv(F, index=False)
    print(f"bedelsiz: {len(yeni)} yeni satir, dosyada {len(tum)}; tarandi {a:%Y-%m-%d}'e kadar")
    if a <= son:
        print("KALAN bedelsiz taramasi suruyor")
        return False
    return True


def test():
    B = pd.read_csv(F, dtype=str)
    B["tarih"] = pd.to_datetime(B.tarih.str[:10], format="%d.%m.%Y", errors="coerce")
    B = B.dropna(subset=["tarih"])
    lst = set(D.bist_list()["ticker"])
    ev = []
    for _, r in B.sort_values("tarih").iterrows():
        for h in [x.strip() for x in str(r.hisse).split(",")]:
            if h in lst:
                ev.append((h, r.tarih, r.konu))
    E = pd.DataFrame(ev, columns=["t", "tarih", "konu"]).sort_values(["t", "tarih"])
    keep, son = [], {}
    for r in E.itertuples():
        if r.t in son and (r.tarih - son[r.t]).days <= 180:
            continue
        son[r.t] = r.tarih; keep.append(r.Index)
    E = E.loc[keep].copy()
    px = D.prices(sorted(E.t.unique()), start="2013-01-01")
    Cx = pd.DataFrame({t: df["close"] for t, df in px.items()}).sort_index()
    try:
        from . import temel as T
        import gzip, json
        tum = D.prices(sorted(json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))), start="2013-01-01")
        Cm = pd.DataFrame({t: df["close"] for t, df in tum.items()}).sort_index()
    except Exception:
        Cm = Cx
    gun = Cm.index
    def fazla(k):
        r = Cm.shift(-k) / Cm - 1
        return r.sub(r.median(axis=1), axis=0)
    FF = {k: fazla(k) for k in (21, 63, 126)}
    rb = Cm / Cm.shift(21) - 1
    ONCE = rb.sub(rb.median(axis=1), axis=0)
    rows = []
    for r in E.itertuples():
        j = gun.searchsorted(r.tarih.normalize(), side="right")
        if j >= len(gun) or r.t not in Cm.columns:
            continue
        g = gun[j]
        rows.append({"t": r.t, "giris": g, "yil": g.year, **{f"f{k}": FF[k].at[g, r.t] for k in FF}, "once21": ONCE.at[gun[j - 1], r.t]})
    A = pd.DataFrame(rows)
    km = lambda x: 100 * x.clip(x.quantile(.05), x.quantile(.95)).mean() if len(x) > 10 else np.nan
    def tt(x):
        x = x.dropna(); x = x.clip(x.quantile(.05), x.quantile(.95))
        return x.mean() / (x.std() / np.sqrt(len(x))) if len(x) > 10 else np.nan
    L = ["BEDELSIZ DUYURU OLAY TESTI (13 Ara 2026). Giris = ilk KAP bildiriminden sonraki gun. Piyasa ortancasina gore fazla %, kirpik ort.",
         "KABUL: 126g kirpik ort > 0 ve t >= 2, ve 4 donemin her birinde > 0.", f"olay {len(A)}, hisse {A.t.nunique()}", ""]
    x = A.f126.dropna()
    gecti = km(x) > 0 and tt(x) >= 2
    L.append(f"tum: 21g {km(A.f21.dropna()):+.1f} | 63g {km(A.f63.dropna()):+.1f} | 126g {km(x):+.1f} (t {tt(x):+.1f}, ortanca {100 * x.median():+.1f}, "
             f"kazanan %{100 * (x > 0).mean():.0f}) | duyuru oncesi 21g {km(A.once21.dropna()):+.1f}")
    for p, m in (("2014-17", A.yil.between(2014, 2017)), ("2018-20", A.yil.between(2018, 2020)), ("2021-24", A.yil.between(2021, 2024)), ("2025+", A.yil >= 2025)):
        y = A[m].f126.dropna()
        ok = len(y) > 10 and km(y) > 0
        gecti &= ok
        L.append(f"  {p}: n={len(y):4d} 126g {km(y):+5.1f} (t {tt(y):+.1f}) 21g {km(A[m].f21.dropna()):+5.1f} | once21 {km(A[m].once21.dropna()):+5.1f}")
    L += ["", f"KARAR: {'KABUL -> portfoy testi' if gecti else 'RET'}"]
    txt = "\n".join(L)
    (R / "bedelsiz_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)

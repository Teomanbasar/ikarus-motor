"""Bankalar: KAP finansal rapor PDF'lerinden sermaye yeterliligi orani (SYR) — 13 Ara 2026.

Teoman: 'Is Yatirim disina cikip farkli yerlerden veri bulalim; klasik F/K, PD/DD disinda derin analiz'.
Kaynak: bankalarin KAP'taki ceyreklik 'Finansal Rapor' bildirimleri (BDDK formati PDF). Yoklama: temel/kaynak_yokla*_sonuc.txt.
Konsolide olmayan rapor tercih edilir (yoksa konsolide). Giris gunu = KAP yayim tarihi (o gun bilinen veri).

topla(): KAP dizini + PDF okuma -> data/banka_kap.csv (+ ileride takipteki/kur icin metin parcalari data/banka_kap_metin.jsonl.gz).
         Butce dolarsa 'KALAN' yazar, backtest.yml kendini yeniden baslatir.

TEST (13 Ara, VERIYE BAKMADAN sabitlendi; test disiplini 24 Kas):
  Olculer (ikisi de literaturde: sermaye tamponu yuksek banka kriz ve buyume doneminde daha iyi; Berger-Bouwman 2013,
  Demirguc-Kunt vd. 2013 'Bank capital: lessons from the financial crisis'; bizde ozkaynak/aktif t 2,7):
    1) syr      : SYR seviyesi (yuksek iyi)
    2) syr_deg  : SYR - bir yil onceki ayni donem SYR'si, puan (yuksek iyi; sermaye eriyen banka kotu)
  Yontem: her rapor donemi bankalar kendi icinde ucte birlere; KAP yayimindan sonraki ilk gun giris,
          126 gun getiri piyasa ortancasina gore (bankalar.test ile ayni cerceve).
  KABUL: t > 2 VE 4 donemin (2014-17, 2018-20, 2021-24, 2025+) HEPSINDE iyi 1/3 - kotu 1/3 ortanca farki > 0.
  Kabul eden olcu banka bilesenine eklenir ve canli kuralla portfoy testi ayrica yapilir. Sart sonradan esnetilmez.
"""
from __future__ import annotations

import gzip
import json
import re
import time

import numpy as np
import pandas as pd
import requests

from . import data as D
from . import kap as K

BANKALAR = ["AKBNK", "ALBRK", "GARAN", "HALKB", "ICBCT", "ISCTR", "KLNMA", "QNBTR", "SKBNK", "TSKB", "VAKBN", "YKBNK"]
FIDX = D.DATA / "banka_kap_idx.csv"
FV = D.DATA / "banka_kap.csv"
FM = D.DATA / "banka_kap_metin.jsonl.gz"
R = D.ROOT / "temel"
PARCA = ["takipteki krediler", "donuk alacak", "brüt tutar", "net yabancı para", "net bilanço pozisyon", "tüfe",
         "toplam nakdi krediler", "yabancı para net genel pozisyon"]


def _k(t: str) -> str:
    return t.replace("İ", "i").replace("I", "ı").lower()


def syr_bul(metin: str):
    """Toplam SYR (%). Once metin bicimi ('sermaye yeterliligi standart orani ... %X'),
    sonra tablo bicimi ('Sermaye Yeterliligi Orani (%) X'; Cekirdek / Ana sermaye satirlari atlanir)."""
    m = re.search(r"sermaye\s+yeterlili[gğ]i\s+standart\s+oran[ıi][^%]{0,120}?%\s*(\d{1,2}[.,]\d{1,2})", metin, flags=re.I)
    if m:
        return float(m.group(1).replace(",", ".")), "metin"
    for m in re.finditer(r"Sermaye\s+Yeterlili[gğ]i\s+Oran[ıi]\s*\(%\)\s*%?\s*(\d{1,2}[.,]\d{1,2})", metin, flags=re.I):
        once = _k(metin[max(0, m.start() - 12): m.start()])
        if "dek" in once or "ana" in once:
            continue
        return float(m.group(1).replace(",", ".")), "tablo"
    m = re.search(r"Sermaye\s+Yeterlili(?:k|[gğ]i)\s+Rasyosu\s*\(?%?\)?\s*(\d{1,2}[.,]\d{1,2})", metin, flags=re.I)
    if m:
        return float(m.group(1).replace(",", ".")), "rasyo"
    return None, None


def _pencereler(bas_yil=2014):
    son = pd.Timestamp.today().normalize()
    out = []
    for y in range(bas_yil, son.year + 1):
        for (a, b, yil, per) in ((f"{y}-04-10", f"{y}-05-31", y, 1), (f"{y}-07-10", f"{y}-09-05", y, 2),
                                 (f"{y}-10-10", f"{y}-11-30", y, 3), (f"{y}-01-20", f"{y}-03-31", y - 1, 4)):
            if pd.Timestamp(a) <= son:
                out.append((a, min(pd.Timestamp(b), son).strftime("%Y-%m-%d"), yil, per))
    return out


def _dizin(s, t0, butce):
    eski = pd.read_csv(FIDX, dtype=str) if FIDX.exists() else pd.DataFrame(columns=["pencere"])
    bitti = set(eski["pencere"])
    yeni = []
    for a, b, yil, per in _pencereler():
        if a in bitti or time.time() - t0 > butce:
            continue
        pa, pb = pd.Timestamp(a), pd.Timestamp(b)
        satir, tamam = [], True
        while pa <= pb:
            p2 = min(pa + pd.Timedelta(days=2), pb)
            rows = K._cek(s, pa.strftime("%Y-%m-%d"), p2.strftime("%Y-%m-%d"))
            if rows is None:
                tamam = False
            for r in rows or []:
                b_ = r.get("basic", r) if isinstance(r, dict) else {}
                kod = [k.strip() for k in str(b_.get("stockCodes") or b_.get("stockCode") or "").split(",")]
                h = next((k for k in kod if k in BANKALAR), None)
                if h and "finansal rapor" in _k(str(b_.get("subject") or b_.get("title") or "")):
                    satir.append({"pencere": a, "t": h, "yil": str(b_.get("year") or yil), "per": str(b_.get("period") or per),
                                  "tarih": str(b_.get("publishDate") or ""), "idx": str(b_.get("disclosureIndex") or "")})
            pa = p2 + pd.Timedelta(days=1)
            time.sleep(0.3)
        if tamam:
            yeni += satir or [{"pencere": a, "t": "", "yil": "", "per": "", "tarih": "", "idx": ""}]
    tum = pd.concat([eski, pd.DataFrame(yeni)], ignore_index=True) if yeni else eski
    tum.to_csv(FIDX, index=False)
    return tum, len(set(tum["pencere"])) >= len(_pencereler())


def topla(butce_dk: float = 150):
    t0 = time.time()
    butce = butce_dk * 60
    H = {"User-Agent": K.BASLIK["User-Agent"]}
    s = requests.Session()
    s.get("https://www.kap.org.tr/tr/", headers=H, timeout=60)
    idx, dizin_tamam = _dizin(s, t0, butce)
    idx = idx[idx["t"].fillna("") != ""].drop_duplicates("idx")
    eski = pd.read_csv(FV, dtype=str) if FV.exists() else pd.DataFrame(columns=["t", "yil", "per"])
    bitti = set(zip(eski["t"], eski["yil"], eski["per"]))
    yeni, kalan = [], 0
    gruplar = list(idx.sort_values("idx").groupby(["t", "yil", "per"], sort=False))
    for (t, y, p), g in gruplar:
        if (t, y, p) in bitti:
            continue
        if time.time() - t0 > butce:
            kalan += 1; continue
        bulunan = {}
        for _, r in g.head(14).iterrows():
            try:
                _, metin = K.ek_metin(s, r["idx"])
            except Exception as e:
                print("pdf hata", t, y, p, r["idx"], e); continue
            if len(metin) < 100_000:
                continue
            bas = _k(metin[:1500])
            tip = "solo" if "konsolide olmayan" in bas else ("kons" if "konsolide" in bas else "?")
            syr, yol = syr_bul(metin)
            if syr is None or tip in bulunan:
                continue
            bulunan[tip] = {"t": t, "yil": y, "per": p, "tip": tip, "syr": syr, "yol": yol, "tarih": r["tarih"], "idx": r["idx"]}
            parca = {}
            mk = _k(metin)
            for k in PARCA:
                i, ps = 0, []
                for _ in range(6):
                    j = mk.find(k, i)
                    if j < 0:
                        break
                    ps.append(re.sub(r"\s+", " ", metin[max(0, j - 150): j + 700])); i = j + len(k)
                parca[k] = ps
            with gzip.open(FM, "at", encoding="utf-8") as f:
                f.write(json.dumps({"t": t, "yil": y, "per": p, "tip": tip, "idx": r["idx"], "parca": parca}, ensure_ascii=False) + "\n")
            if "solo" in bulunan:
                break
        sec = bulunan.get("solo") or bulunan.get("kons") or bulunan.get("?")
        yeni.append(sec or {"t": t, "yil": y, "per": p, "tip": "", "syr": "", "yol": "bulunamadi", "tarih": "", "idx": ""})
        if len(yeni) % 20 == 0:
            pd.concat([eski, pd.DataFrame(yeni)], ignore_index=True).to_csv(FV, index=False)
    tum = pd.concat([eski, pd.DataFrame(yeni)], ignore_index=True)
    tum.to_csv(FV, index=False)
    ok = pd.to_numeric(tum["syr"], errors="coerce").notna()
    print(f"banka KAP: dizin {'tamam' if dizin_tamam else 'eksik'}, {len(tum)} banka-donem, SYR bulunan {ok.sum()}, bu kosuda {len(yeni)}")
    print(tum[ok].groupby("t").size().to_dict())
    if kalan or not dizin_tamam:
        print(f"KALAN {kalan}: banka KAP okuma suruyor")
        return False
    test()
    return True


def test():
    V = pd.read_csv(FV, dtype=str)
    V["syr"] = pd.to_numeric(V["syr"], errors="coerce")
    V = V[V.syr.between(5, 60)].copy()
    V["yil"] = V.yil.astype(int); V["per"] = V.per.astype(int)
    V["tarih"] = pd.to_datetime(V.tarih.str[:10], format="%d.%m.%Y", errors="coerce")
    V = V.dropna(subset=["tarih"])
    V["donem"] = V.yil * 10 + V.per
    once = V.set_index(["t", "tip", "yil", "per"])["syr"]
    V["syr_deg"] = [r.syr - once.get((r.t, r.tip, r.yil - 1, r.per), np.nan) for r in V.itertuples()]
    G = json.loads(gzip.decompress((R / "gecmis.json.gz").read_bytes()))
    tum = D.prices(sorted(set(G) | set(BANKALAR)), start="2013-01-01")
    Cx = pd.DataFrame({t: df["close"] for t, df in tum.items()}).sort_index()
    Cx = Cx[Cx.index >= "2013-06-01"]
    F126 = (Cx.shift(-126) / Cx - 1)
    F126 = F126.sub(F126.median(axis=1), axis=0)
    gun = Cx.index
    V["giris"] = [gun[min(gun.searchsorted(d, side="right"), len(gun) - 1)] for d in V.tarih]
    V["f126"] = [F126.at[g, t] if t in F126.columns else np.nan for g, t in zip(V.giris, V.t)]
    V["y"] = V.giris.dt.year
    L = ["BANKALAR: KAP PDF'lerinden SYR (13 Ara 2026). Kabul: t > 2 ve 4 donemin hepsinde iyi 1/3 - kotu 1/3 ortanca farki > 0.",
         f"banka {V.t.nunique()}, olay {len(V)}, donem {V.donem.min()}..{V.donem.max()}, tip {V.tip.value_counts().to_dict()}", ""]
    donemler = (("2014-17", V.y.between(2014, 2017)), ("2018-20", V.y.between(2018, 2020)), ("2021-24", V.y.between(2021, 2024)), ("2025+", V.y >= 2025))
    for c in ("syr", "syr_deg"):
        a = V[V[c].notna() & V.f126.notna()]
        rk = a[c].groupby(a.donem).rank(pct=True)
        u, l_ = a[rk >= 2 / 3].f126, a[rk <= 1 / 3].f126
        u2, l2 = u.clip(u.quantile(.05), u.quantile(.95)), l_.clip(l_.quantile(.05), l_.quantile(.95))
        t = (u2.mean() - l2.mean()) / np.sqrt(u2.var() / len(u2) + l2.var() / len(l2))
        per, hepsi = [], True
        for p, m in donemler:
            m = m.reindex(a.index)
            uu, ll = a[m & (rk >= 2 / 3)].f126, a[m & (rk <= 1 / 3)].f126
            if len(uu) > 3 and len(ll) > 3:
                fark = 100 * (uu.median() - ll.median()); hepsi &= fark > 0
                per.append(f"{p} {fark:+5.1f} (n {len(uu)}/{len(ll)})")
            else:
                per.append(f"{p} az"); hepsi = False
        karar = "KABUL" if (t > 2 and hepsi) else "RET"
        L.append(f"{c:8s} iyi 1/3 ort.ca {100 * u.median():+5.1f} (n {len(u)}) | kotu 1/3 {100 * l_.median():+5.1f} (n {len(l_)}) | t {t:+.1f} | {karar}")
        L.append(f"{'':8s} donem farki: " + " | ".join(per))
    son = V.sort_values("tarih").groupby("t").tail(1)
    L.append("\nson SYR: " + " | ".join(f"{r.t} {r.donem} %{r.syr:.1f} ({r.syr_deg:+.1f})" for r in son.sort_values("syr", ascending=False).itertuples()))
    txt = "\n".join(L)
    (R / "banka_syr_sonuc.txt").write_text(txt, encoding="utf-8")
    print(txt)

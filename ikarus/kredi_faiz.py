"""29 Ara 2026. EVDS bankalarca acilan TL kredi faizleri (akim, haftalik) -> data/kredi_faiz.csv. Yalniz test verisi (faiz bayragi). Komut: temel kredi_faiz"""
import pandas as pd, requests
from . import data as D


def topla():
    key = D.ayar("evds_key"); L = []
    for grup in ("bie_kt100h", "bie_ktf100h", "bie_kt100"):
        try:
            r = requests.get(f"{D.EVDS_URL}serieList/type=json&code={grup}", headers={"key": key}, timeout=60); r.raise_for_status()
            L += [f"{grup} {s.get('SERIE_CODE')} | {str(s.get('SERIE_NAME'))[:110]} | {s.get('START_DATE')}..{s.get('END_DATE')}" for s in r.json()][:30]
        except Exception as e:
            L.append(f"{grup}: {repr(e)[:120]}")
    out = {}
    for kod in ("TP.KTF17", "TP.KTF18", "TP.KTF12", "TP.APIFON4"):
        w = {}
        for a in range(2012, 2027, 3):     # uzun aralikta servis kesebiliyor
            try:
                r = requests.get(f"{D.EVDS_URL}series={kod}&startDate=01-01-{a}&endDate=31-12-{a + 2}&type=json", headers={"key": key}, timeout=60); r.raise_for_status()
                for it in r.json()["items"]:
                    v = it.get(kod.replace(".", "_"))
                    if v not in (None, "", "null"):
                        w[pd.to_datetime(str(it["Tarih"]), dayfirst=True)] = float(str(v).replace(",", ""))
            except Exception as e:
                L.append(f"{kod} {a}: {repr(e)[:120]}")
        s = pd.Series(w, dtype=float).sort_index(); out[kod] = s
        if len(s):
            L.append(f"{kod}: {len(s)} deger {s.index.min():%Y-%m-%d}..{s.index.max():%Y-%m-%d} | yil ort: " + " ".join(f"{y}:{v:.0f}" for y, v in s.groupby(s.index.year).mean().items()))
    pd.DataFrame(out).to_csv(D.DATA / "kredi_faiz.csv"); t = "\n".join(L); (D.ROOT / "temel" / "kredi_faiz.txt").write_text(t, encoding="utf-8"); print(t)

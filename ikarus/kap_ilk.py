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


def _iste(f, ad, deneme=8):
    """KAP 429 (cok istek) verirse Retry-After kadar, yoksa artan sureyle bekler; siniri zorlamaz."""
    for i in range(deneme):
        try:
            r = f()
            if r.status_code == 200:
                return r
            bek = int(r.headers.get("Retry-After") or 0) if str(r.headers.get("Retry-After") or "").isdigit() else 0
            bek = max(bek, 60 * (i + 1) if r.status_code == 429 else 5 * (i + 1))
            print(f"kap {ad} {r.status_code}, {bek} sn bekleniyor", flush=True)
        except requests.RequestException as e:
            bek = 10 * (i + 1); print("kap hata", ad, repr(e)[:100], flush=True)
        time.sleep(min(bek, 600))
    return None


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
        q = _iste(lambda: s.post(K.URL, json=K._govde(gs, gs), headers=K.BASLIK, timeout=90), gs)
        rows = q.json() if q is not None else None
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
        time.sleep(1.5)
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


FV = D.DATA / "kap_ilk.csv"
HEDEF = [("2022", "4"), ("2023", "1"), ("2023", "2"), ("2023", "3")]
BIRIM = {"TL": 1.0, "1.000 TL": 1e3, "1000 TL": 1e3, "1.000.000 TL": 1e6, "1000000 TL": 1e6}
KODLAR = ["1A", "1AA", "1AB", "1BL", "2A", "2AA", "2BA", "2N", "2O", "2OA", "3C", "3D", "3DF", "3Z", "4B", "4C", "4CB", "4CBC"]
_B, _G, _N = ("210",), ("310",), ("520",)
ETIKET = {"1A": (_B, "ifrs-full_CurrentAssets"), "1AA": (_B, "ifrs-full_CashAndCashEquivalents"), "1AB": (_B, "kap-fr_CurrentFinancialInvestments"),
          "1BL": (_B, "ifrs-full_Assets"), "2A": (_B, "ifrs-full_CurrentLiabilities"), "2BA": (_B, "ifrs-full_LongtermBorrowings"),
          "2N": (_B, "ifrs-full_Equity"), "2O": (_B, "ifrs-full_EquityAttributableToOwnersOfParent"), "2OA": (_B, "ifrs-full_IssuedCapital"),
          "3C": (_G, "ifrs-full_Revenue"), "3D": (_G, "ifrs-full_GrossProfit"), "3Z": (_G, "ifrs-full_ProfitLossAttributableToOwnersOfParent"),
          "4B": (_N, "ifrs-full_AdjustmentsForDepreciationAndAmortisationExpense"), "4C": (_N, "ifrs-full_CashFlowsFromUsedInOperatingActivities")}


def tablo(h: str):
    """KAP finansal rapor sayfasi -> (birim, nitelik, [(rol, etiket, tr ad, {sutun sirasi: deger})], sutun basliklari)."""
    h = h.replace("\\u003c", "<").replace("\\u003e", ">").replace('\\"', '"').replace("\\u0026", "&")
    br = re.search(r"Sunum Para Birimi</td>(?:\\r|\\n|\s)*<td>([^<]*)", h); nt = re.search(r"Finansal Tablo Niteliği</td>(?:\\r|\\n|\s)*<td>([^<]*)", h)
    out, bas, gorulen = [], {}, set()
    for blok in re.split(r'(?=<table class="financial-table tbl_)', h)[1:]:
        m = re.match(r'<table class="financial-table tbl_\w*?role_(\d+)"', blok)
        if not m or m.group(1) in gorulen:
            continue
        rol = m.group(1); gorulen.add(rol)
        ilk = blok.find('taxonomy-field-name">')
        bas[rol] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|\\r|\\n", " ", blok[:ilk if ilk > 0 else 3000]))[:600]
        for r in re.split(r'(?=<tr class="[a-z_]*role_)', blok)[1:]:
            a = re.search(r'taxonomy-field-name">([^<|]+)\|', r)
            if not a:
                continue
            tr = re.search(r'content-tr"[^>]*>([^<]*)</div>', r); v = {}
            for c, ic in re.findall(r'<td class="taxonomy-context-value col-order-class-(\d+)">(.*?)</td>', r, flags=re.S):
                x = re.search(r'title="(-?[\d.]+(?:E[+-]?\d+)?)"', ic)
                if x:
                    v[int(c)] = float(x.group(1))
            if v:
                out.append((rol, a.group(1), tr.group(1) if tr else "", v))
    return (br.group(1).strip() if br else None), (nt.group(1).strip() if nt else None), out, bas


def kalem(sat, sutun: int, carpan: float) -> dict:
    """Bizim kodlarla (Is Yatirim tanimi) kalemler; sutun 4 = cari donem, 5 = onceki donem."""
    def al(roller, ad):
        for rol, a, _, v in sat:
            if a == ad and rol.startswith(roller) and sutun in v:
                return v[sutun] * carpan
        return None
    o = {k: al(r, a) for k, (r, a) in ETIKET.items()}
    kv, uk = al(_B, "kap-fr_CurrentBorowings"), al(_B, "kap-fr_CurrentPortionOfNoncurrentBorrowings")
    o["2AA"] = None if kv is None and uk is None else (kv or 0) + (uk or 0)
    if o["3Z"] is None:
        o["3Z"] = al(_G, "ifrs-full_ProfitLoss")
    if o["2O"] is None:
        o["2O"] = o["2N"]
    # Is Yatirim'in faaliyet kari: brut kar + genel yonetim + pazarlama + ar-ge + diger faaliyet gelir/gider (giderler eksi isaretli)
    gd = [al(_G, "ifrs-full_AdministrativeExpense"), al(_G, "kap-fr_MarketingExpense") or al(_G, "ifrs-full_SellingExpense") or al(_G, "ifrs-full_DistributionCosts"),
          al(_G, "ifrs-full_ResearchAndDevelopmentExpense"), al(_G, "ifrs-full_OtherIncome"), al(_G, "ifrs-full_OtherExpenseByFunction")]
    es = al(_G, "ifrs-full_ProfitLossFromOperatingActivities")
    holding = any(rol == "310004" for rol, *_ in sat)
    o["3DF"] = (o["3D"] + sum(x or 0 for x in gd)) if holding and o["3D"] is not None else es
    yt = al(_N, "ifrs-full_CashFlowsFromUsedInInvestingActivities")
    o["4CB"] = None if o["4C"] is None else o["4C"] + (yt or 0)
    pay = [v[sutun] * carpan for rol, a, _, v in sat if rol.startswith(_N) and sutun in v and re.search(r"ProceedsFromIssu\w*(Share|Equity|Capital)|ProceedsFromCapital", a)]
    o["4CBC"] = max(pay, default=0.0) if o["4C"] is not None else None
    return o


def topla(butce_dk: float = 200, hedef=None):
    """Hedef donemlerin ilk konsolide raporu -> data/kap_ilk.csv (cari _c ve onceki donem _o sutunlari). Artimli."""
    dizin("2023-01-15", "2023-12-31", butce_dk=100)
    gun_ = set(pd.read_csv(FIDX, dtype=str).gun); eks = [g.strftime("%Y-%m-%d") for g in pd.date_range("2023-01-15", "2023-12-31") if g.strftime("%Y-%m-%d") not in gun_]
    if eks:   # eksik gun varken toplama: ilk rapor yerine duzeltme raporu secilebilir
        print(f"KALAN dizin gunu {len(eks)}: {eks[:5]}"); return
    I = pd.read_csv(FIDX, dtype=str); I = I[I.t.fillna("") != ""].copy()
    I["an"] = pd.to_datetime(I.tarih, format="%d.%m.%Y %H:%M:%S", errors="coerce")
    from . import temel as T
    G = T.gecmis_birlesik(); biz = {t for t, g in G.items() if g["grup"] != "UFRS"}
    I["h"] = [next((k.strip() for k in x.split(",") if k.strip() in biz), "") for x in I.t]
    I = I[I.h != ""].sort_values("an")
    eski = pd.read_csv(FV, dtype=str) if FV.exists() else pd.DataFrame(columns=["t", "yil", "per"])
    bitti = set(zip(eski.t, eski.yil, eski.per)); s = _oturum(); H = {k: v for k, v in K.BASLIK.items() if k != "Content-Type"}
    t0, yeni, kalan, sorun = time.time(), [], 0, []
    for (t, y, p), g in I.groupby(["h", "yil", "per"], sort=True):
        if (y, p) not in (hedef or HEDEF) or (t, y, p) in bitti:
            continue
        if time.time() - t0 > butce_dk * 60:
            kalan += 1; continue
        aday = []
        for r in g.head(4).itertuples():
            q = _iste(lambda: s.get(f"https://www.kap.org.tr/tr/Bildirim/{r.idx}", headers=H, timeout=120), r.idx, 5)
            if q is None:
                sorun.append((t, y, p, r.idx, "alinamadi"))
            else:
                b, n, sat, bas = tablo(q.text); aday.append((r, b, n, sat, bas))
            time.sleep(1.0)
            if aday and aday[-1][3] and str(aday[-1][2] or "").strip() == "Konsolide":
                break
        dolu = [a for a in aday if a[3]]
        if not dolu:
            sorun.append((t, y, p, "tablo yok", len(aday))); continue
        sec = next((a for a in dolu if str(a[2] or "").strip() == "Konsolide"), dolu[0])
        r, b, n, sat, bas = sec
        if b not in BIRIM:
            sorun.append((t, y, p, r.idx, f"birim {b}")); continue
        c, o = kalem(sat, 4, BIRIM[b]), kalem(sat, 5, BIRIM[b])
        yeni.append({"t": t, "yil": y, "per": p, "tarih": r.tarih, "idx": r.idx, "nitelik": n, "birim": b, "adet": len(g),
                     **{f"{k}_c": c.get(k) for k in KODLAR}, **{f"{k}_o": o.get(k) for k in KODLAR}})
        if len(yeni) % 100 == 0:
            pd.concat([eski, pd.DataFrame(yeni)], ignore_index=True).to_csv(FV, index=False); print(len(yeni), f"{time.time() - t0:.0f} sn", flush=True)
        if len(yeni) <= 2 or (p in ("2", "3") and len(yeni) % 400 == 0):
            print(t, y, p, {k: v[:300] for k, v in bas.items() if k.startswith("310")})
    tum = pd.concat([eski, pd.DataFrame(yeni)], ignore_index=True); tum.to_csv(FV, index=False)
    print(f"toplam {len(tum)}, bu kosuda {len(yeni)}, sorun {len(sorun)}: {sorun[:25]}")
    if kalan:
        print(f"KALAN {kalan}"); return
    saglama()


def saglama():
    """Bozulmamis Is Yatirim rakamlariyla kiyas: (a) 2023/03, 06, 09 cari bilanco; (b) onceki donem sutunu: 2021/12 ve 2022/03, 06, 09 gelir/nakit."""
    from . import temel as T
    G = T.gecmis_birlesik(); V = pd.read_csv(FV, dtype={"t": str, "yil": str, "per": str}); L = []
    say = {}; fark = []
    for r in V.to_dict("records"):
        y, m = int(r["yil"]), int(r["per"]) * 3; tab = {tuple(map(int, k.split("/"))): v for k, v in G.get(r["t"], {"tab": {}})["tab"].items()}
        for k in KODLAR:
            if k[0] in "12":
                if m == 12: continue
                a, b, ad = r.get(f"{k}_c"), (tab.get((y, m)) or {}).get(k), "cari bilanco"
            else:
                a, b, ad = r.get(f"{k}_o"), (tab.get((y - 1, m)) or {}).get(k), "onceki donem akim"
            if b is None or b != b:
                continue
            a = 0.0 if (a is None or a != a) and k in ("1AB", "2AA", "2BA", "4CBC") else a
            z = say.setdefault((ad, k), [0, 0, 0]); z[0] += 1
            if a is None or a != a: z[2] += 1; continue
            if abs(a - b) <= max(2000, 0.005 * abs(b)): z[1] += 1
            else: fark.append((r["t"], r["yil"], r["per"], k, a, b))
    L.append(f"KAP ILK SAGLAMA (24 Ara 2026): {len(V)} rapor, {V.t.nunique()} sirket; donem: {V.groupby(['yil', 'per']).size().to_dict()}; nitelik {V.nitelik.str.strip().value_counts().to_dict()}")
    for (ad, k), (n, ok, bos) in sorted(say.items()):
        L.append(f"  {ad:18s} {k:5s} n {n:5d} | tutan %{100 * ok / max(1, n):5.1f} | KAP'ta bos %{100 * bos / max(1, n):4.1f}")
    # ilk aciklanan / bugun kullandigimiz (TUFE ile cevrilen) net kar
    G2 = T.ilk_birim(G); rr = []
    for r in V.to_dict("records"):
        v = ((G2.get(r["t"]) or {"tab": {}})["tab"]); d = next((v[k] for k in v if tuple(map(int, k.split("/"))) == (int(r["yil"]), int(r["per"]) * 3)), {})
        for k in ("3Z", "3DF", "3C"):
            a, b = r.get(f"{k}_c"), d.get(k)
            if a == a and a and b: rr.append((r["yil"] + "/" + r["per"], k, b / a))
    q = pd.DataFrame(rr, columns=["d", "k", "o"]); L.append("\nBugunku testteki rakam / ilk aciklanan: ortanca [%25-%75], isareti ters olan %")
    for (d, k), g in q.groupby(["d", "k"]):
        L.append(f"  {d} {k:4s} n {len(g):4d} | {g.o.median():.2f} [{g.o.quantile(.25):.2f} - {g.o.quantile(.75):.2f}] | ters isaret %{100 * (g.o < 0).mean():.0f}")
    L.append("\nTutmayan ornekler: " + "; ".join(f"{a} {b}/{c} {k} KAP {x:.3g} IsY {z:.3g}" for a, b, c, k, x, z in fark[::max(1, len(fark) // 40)][:40]))
    txt = "\n".join(L); (R / "kap_ilk_saglama.txt").write_text(txt, encoding="utf-8"); print(txt)


def kayip(butce_dk=200):
    """24 Ara: hayatta kalma yanliligi. 2014-2022 her yil 20 Eki - 20 Kas arasinda finansal rapor veren butun sirketler (KAP), bugunku listede
    olmayanlar ve Yahoo'da fiyati kalanlar. Artimli: data/kap_kayip.csv; ozet temel/kap_kayip.txt."""
    F = D.DATA / "kap_kayip.csv"; s = _oturum(); t0 = time.time()
    V = pd.read_csv(F, dtype=str) if F.exists() else pd.DataFrame(columns=["gun", "t", "ad", "konu"])
    bitti = set(V.gun); yeni, anahtar, konu, kalan = [], None, {}, 0
    for y in range(2014, 2023):
        for g in pd.bdate_range(f"{y}-10-20", f"{y}-11-20"):
            gs = g.strftime("%Y-%m-%d")
            if gs in bitti: continue
            if time.time() - t0 > butce_dk * 60: kalan += 1; continue
            q = _iste(lambda: s.post(K.URL, json=K._govde(gs, gs), headers=K.BASLIK, timeout=90), gs)
            rows = q.json() if q is not None else None
            if rows is None: kalan += 1; continue
            n = 0
            for r in rows:
                b = r.get("basic", r); anahtar = anahtar or sorted(b); k_ = str(b.get("subject") or b.get("title") or "").strip()
                if "inansal" in k_ and "apor" in k_: konu[k_] = konu.get(k_, 0) + 1
                if "inansal" in k_ and "apor" in k_ and str(b.get("stockCodes") or "").strip():
                    yeni.append({"gun": gs, "t": str(b["stockCodes"]).strip(), "ad": str(b.get("companyTitle") or b.get("companyName") or b.get("title")), "konu": k_}); n += 1
            if not n: yeni.append({"gun": gs, "t": "", "ad": "", "konu": f"satir {len(rows)}"})
            time.sleep(1.5)
    V = pd.concat([V, pd.DataFrame(yeni)], ignore_index=True); V.to_csv(F, index=False)
    print("alanlar", anahtar); print("konular", sorted(konu.items(), key=lambda x: -x[1])[:8])
    if kalan: print(f"KALAN {kalan}"); return
    A = V[V.t.fillna("") != ""].copy(); A["y"] = A.gun.str[:4]
    bugun = set(D.bist_list().ticker); yok = {}
    for r in A.itertuples():
        ks = [k.strip() for k in r.t.split(",")]
        if not any(k in bugun for k in ks): z = yok.setdefault(r.t, [r.ad, set()]); z[0] = r.ad; z[1].add(r.y)
    kod = sorted({k.strip() for t in yok for k in t.split(",")}); fy = D.ham_kapanis(kod, start="2013-01-01") if kod else {}
    L = [f"KAP KAYIP SIRKETLER: {len(yok)} kod bugunku listede yok (tahvil ihraccisi / araci kurumlar dahil)", "yil: rapor veren: " + str(A.groupby("y").t.nunique().to_dict())]
    for t, (ad, ys) in sorted(yok.items()):
        f = next((fy[k.strip()] for k in t.split(",") if k.strip() in fy), None)
        L.append(f"{t} | {ad} | {min(ys)}-{max(ys)} | " + ("fiyat yok" if f is None else f"fiyat {f.index[0]:%Y-%m}..{f.index[-1]:%Y-%m}, {f.iloc[0]:.2f} -> {f.iloc[-1]:.2f}"))
    txt = "\n".join(L); (R / "kap_kayip.txt").write_text(txt, encoding="utf-8"); print(txt[:6000])


def takvim(bas="2013-07-01", butce_dk=200):
    """25 Ara: butun 'Finansal Rapor' bildirimlerinin yayin ani (2013-07 .. bugun). Az istek icin: yalniz finansal rapor sinifi (FR), 7 gunluk pencere.
    Suzgec once 2023'un iki yogun haftasinda mevcut dizinle (kap_fr_idx.csv, suzgecsiz ve gun gun toplandi) karsilastirilir; %99 tutmazsa durur.
    Artimli: data/kap_fr_takvim.csv. Butce dolarsa KALAN yazar, is akisi kendini yeniden baslatir."""
    F = D.DATA / "kap_fr_takvim.csv"; s = _oturum(); t0 = time.time()
    kol = ["hafta", "t", "yil", "per", "tarih", "idx", "kural", "konu"]
    V = pd.read_csv(F, dtype=str) if F.exists() else pd.DataFrame(columns=kol)

    def cek(a, b):
        g = {**K._govde(a.strftime("%Y-%m-%d"), b.strftime("%Y-%m-%d")), "disclosureClass": "FR"}
        q = _iste(lambda: s.post(K.URL, json=g, headers=K.BASLIK, timeout=120), f"{a:%Y-%m-%d}")
        if q is None:
            return None
        rows = q.json(); time.sleep(2.0)
        if len(rows) >= 2000 and b > a:   # pencere dolu: gun gun
            rows = []
            for g_ in pd.date_range(a, b):
                r = cek(g_, g_)
                if r is None:
                    return None
                rows += r
        elif len(rows) >= 2000:
            print("uyari: tek gun dolu", a, len(rows), flush=True)
        return rows

    def ayikla(rows, hafta):
        out = []
        for r in rows:
            b = r.get("basic", r); k_ = str(b.get("subject") or b.get("title") or "").strip()
            if k_ == "Finansal Rapor" and str(b.get("stockCodes") or "").strip():
                out.append({"hafta": hafta, "t": str(b["stockCodes"]).strip(), "yil": str(b.get("year")), "per": str(b.get("period")), "tarih": str(b.get("publishDate")),
                            "idx": str(b.get("disclosureIndex")), "kural": str(b.get("ruleType")), "konu": k_})
        return out

    if V.empty:   # suzgec saglamasi
        I = pd.read_csv(FIDX, dtype=str); I = I[I.t.fillna("") != ""]
        for a in ("2023-05-01", "2023-08-14"):
            a = pd.Timestamp(a); b = a + pd.Timedelta(days=6); rows = cek(a, b)
            if rows is None:
                raise RuntimeError("saglama cekilemedi")
            y = {r["idx"] for r in ayikla(rows, "")}; e = set(I[(I.gun >= f"{a:%Y-%m-%d}") & (I.gun <= f"{b:%Y-%m-%d}")].idx)
            print(f"saglama {a:%Y-%m-%d}: satir {len(rows)}, suzgecli {len(y)}, dizinde {len(e)}, ortak {len(y & e)}", flush=True)
            if len(y & e) < 0.99 * len(e):
                raise RuntimeError("FR suzgeci dizinle tutmuyor")
    bitti = set(V.hafta); yeni = []; kalan = 0; bugun = pd.Timestamp.today().normalize(); ornek = 0
    for a in pd.date_range(bas, bugun, freq="7D"):
        h = f"{a:%Y-%m-%d}"
        if h in bitti:
            continue
        if time.time() - t0 > butce_dk * 60:
            kalan += 1; continue
        rows = cek(a, min(a + pd.Timedelta(days=6), bugun))
        if rows is None:
            kalan += 1; continue
        if rows and ornek < 1:
            print("HAM", str(rows[0])[:700], flush=True); ornek += 1
        z = ayikla(rows, h); yeni += z or [{**dict.fromkeys(kol, ""), "hafta": h, "konu": f"satir {len(rows)}"}]
        if len(yeni) > 3000:
            V = pd.concat([V, pd.DataFrame(yeni)], ignore_index=True); V.to_csv(F, index=False); yeni = []
    V = pd.concat([V, pd.DataFrame(yeni, columns=kol)], ignore_index=True).drop_duplicates(["hafta", "idx"]); V.to_csv(F, index=False)
    A = V[V.t.fillna("") != ""].copy(); A["y"] = A.tarih.str.extract(r"(\d{4})")[0]
    print(f"takvim: {len(A)} rapor, {A.t.nunique()} kod, {time.time() - t0:.0f} sn"); print(A.groupby("y").agg(n=("idx", "size"), kod=("t", "nunique"), per_bos=("per", lambda x: int((~x.isin(["1", "2", "3", "4"])).sum())),
          yil_bos=("yil", lambda x: int((~x.fillna("").str.match(r"^20\d\d")).sum()))).to_string())
    if kalan:
        print(f"KALAN {kalan}")


def ceyrek_saglama(n=60):
    """25 Ara. TMS 29 ceyrek duzeltmesinin BAGIMSIZ sinamasi: KAP raporundaki ayri '3 Aylik' sutunu (6) ile testin ceyregi.
    eski: 6A - 3A dogrudan; yeni: onceki birikimli tutar TUFE ile cari ay birimine getirilir. Rastgele n sirket, 2024/06, 2024/09, 2025/06, 2025/09, ilk rapor."""
    import numpy as np
    from . import temel as T
    H_ = T.ilk_birim(T.gecmis_birlesik()); tf = D.tufe(update=False); cp = lambda y, m: float(tf[pd.Timestamp(y, m, 1)])
    ad = sorted(h for h, g in H_.items() if g["grup"] != "UFRS" and h not in T.TMS29_MUAF and all(f"{y}/{m}" in g["tab"] for y in (2024, 2025) for m in (3, 6, 9)))
    ad = list(np.random.default_rng(29).choice(ad, n, replace=False))
    V = pd.read_csv(D.DATA / "kap_fr_takvim.csv", dtype=str); V["z"] = pd.to_datetime(V.tarih, dayfirst=True, errors="coerce")
    V = V.assign(k=V.t.fillna("").str.split(",")).explode("k"); V["k"] = V.k.str.strip(); V = V[V.k.isin(ad)].sort_values("z")
    s = _oturum(); HD = {k: v for k, v in K.BASLIK.items() if k != "Content-Type"}; r, sorun = [], 0
    for h in ad:
        for y, m in ((2024, 6), (2024, 9), (2025, 6), (2025, 9)):
            g = V[(V.k == h) & (V.yil == str(y)) & (V.per == str(m // 3))]; dolu = None
            for i in g.idx.head(2):
                q = _iste(lambda: s.get(f"https://www.kap.org.tr/tr/Bildirim/{i}", headers=HD, timeout=120), i, 5); time.sleep(1.0)
                if q is None:
                    continue
                b, nt, sat, bas = tablo(q.text)
                if sat and b in BIRIM:
                    dolu = (b, sat)
                    if str(nt or "").strip() == "Konsolide":
                        break
            if dolu is None:
                sorun += 1; continue
            c4, c6 = kalem(dolu[1], 4, BIRIM[dolu[0]]), kalem(dolu[1], 6, BIRIM[dolu[0]]); a, p = H_[h]["tab"][f"{y}/{m}"], H_[h]["tab"][f"{y}/{m - 3}"]
            for kod in ("3C", "3DF", "3Z"):
                if None in (a.get(kod), p.get(kod), c4.get(kod), c6.get(kod)):
                    continue
                r.append((h, y, m, kod, c4[kod], a[kod], c6[kod], a[kod] - p[kod], a[kod] - p[kod] * cp(y, m) / cp(y, m - 3)))
    X = pd.DataFrame(r, columns=["t", "yil", "ay", "kod", "kap_kum", "test_kum", "kap_3ay", "eski", "yeni"]); X.to_csv(R / "ceyrek_saglama.txt", index=False)
    X["kum_ok"] = (X.test_kum / X.kap_kum - 1).abs() < 0.02; print(f"olcum {len(X)}, {X.t.nunique()} sirket, alinamayan {sorun}; birikimli tutar tutan %{100 * X.kum_ok.mean():.0f}")
    for ad_, Z in (("hepsi", X), ("birikimlisi tutanlar", X[X.kum_ok])):
        for kod, z in Z.groupby("kod"):
            o = z.kap_kum.abs().clip(lower=1); e, w = (z.eski - z.kap_3ay).abs(), (z.yeni - z.kap_3ay).abs(); p = z.kap_3ay.abs().clip(lower=1)
            print(f"  {ad_} {kod}: n {len(z)} | KAP 3 ay ile fark, ortanca %: eski {100 * (e / p).median():.1f}, yeni {100 * (w / p).median():.1f} | %2 icinde: eski %{100 * (e / p < .02).mean():.0f}, yeni %{100 * (w / p < .02).mean():.0f}"
                  f" | isareti ters: eski {int((np.sign(z.eski) != np.sign(z.kap_3ay)).sum())}, yeni {int((np.sign(z.yeni) != np.sign(z.kap_3ay)).sum())}")

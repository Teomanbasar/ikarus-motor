"""25 Ara 2026: Zippo'nun TradingView'de yayinladigi 'Ikarus Pro' ekran goruntusunden boleni (makro duzeltme katsayisi) bulma.
Goruntu: guncel fiyat 129.7, 365 gunluk duzeltilmis tepe 430.4 ve dip 118.3 (bugunku katsayiyla TL). Hisse adi gorunmuyor -> butun hisseler taranir."""
import numpy as np, pandas as pd
from . import data as D, banka_zaman as BZ
from .temel import R

HEDEF = (129.7, 430.4, 118.3)


def bul():
    tk = sorted(D.bist_list().ticker); px = D.prices(tk, start="2025-06-01"); ham = D.ham_kapanis(tk, start="2025-06-01")
    m3 = D.m3(); tf = BZ.tufe_uzun([]); L = []
    import yfinance as yf
    usd = yf.download("TRY=X", start="2025-06-01", progress=False)["Close"].squeeze(); xu = D.xu100(start="2025-06-01")
    usd.index = pd.DatetimeIndex(usd.index).tz_localize(None)
    aday = []
    for t, d in px.items():
        c = d.close.dropna()
        if len(c) < 100: continue
        s = c.iloc[-4:]
        if ((s / HEDEF[0] - 1).abs() < 0.004).any(): aday.append(t)
    L.append(f"son 4 gunde kapanisi ~{HEDEF[0]} olan: {aday}")
    son = []
    for t in aday:
        d = px[t].dropna(subset=["close"]); g = d.index[(d.close / HEDEF[0] - 1).abs() < 0.004][-1]; d = d[d.index <= g]; ix = d.index
        def ay(s_, k): 
            z = s_.copy(); z.index = z.index + pd.DateOffset(months=k); return z.reindex(z.index.union(ix)).ffill().reindex(ix)
        def gn(s_, lin=False):
            z = s_.reindex(s_.index.union(ix)).sort_index(); return (z.interpolate("time") if lin else z.ffill()).reindex(ix)
        F = {"sabit": pd.Series(1.0, index=ix), "M3 ay basi": ay(m3, 0), "M3 ay kapaninca": ay(m3, 1), "M3 +2 ay": ay(m3, 2), "M3 dogrusal": gn(m3, True),
             "TUFE ay basi": ay(tf, 0), "TUFE +1": ay(tf, 1), "TUFE +2": ay(tf, 2), "USD": gn(usd), "BIST100": gn(xu)}
        for f, s_ in F.items():
            for ad in ("mum", "heikin"):
                o, h, l, c = (d[k] / s_ for k in ("open", "high", "low", "close"))
                if ad == "heikin":
                    hc = (o + h + l + c) / 4; ho = hc.copy(); v = [float((o.iloc[0] + c.iloc[0]) / 2)]
                    for i in range(1, len(d)): v.append((v[-1] + float(hc.iloc[i - 1])) / 2)
                    ho = pd.Series(v, index=ix); h, l = pd.concat([h, ho, hc], axis=1).max(axis=1), pd.concat([l, ho, hc], axis=1).min(axis=1)
                w = ix > g - pd.Timedelta(days=365); k_ = float(s_.iloc[-1]); H, Lo = float(h[w].max() * k_), float(l[w].min() * k_)
                son.append((abs(np.log(H / HEDEF[1])) + abs(np.log(Lo / HEDEF[2])), t, f"{g:%Y-%m-%d}", f, ad, H, Lo, f"{h[w].idxmax():%Y-%m-%d}", f"{l[w].idxmin():%Y-%m-%d}"))
    for r in sorted(son)[:25]: L.append(f"hata {r[0]:.4f} | {r[1]} {r[2]} | {r[3]} | {r[4]} | tepe {r[5]:.1f} ({r[7]}) | dip {r[6]:.1f} ({r[8]})")
    txt = "\n".join(L); (R / "zippo_pro_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt)


def sekil():
    """Grafigin sekli (temel/zippo_pro_sekil.csv: piksel x -> eksen degeri) butun hisselerle kiyaslanir.
    x ekseni: 2025'in ilk bari 138, 2026'nin ilk bari 794, bar basina esit piksel. Eksen degeri = a * f(fiyat / katsayi) + b varsayilir."""
    I = pd.read_csv(R / "zippo_pro_sekil.csv"); tk = sorted(D.bist_list().ticker); px = D.prices(tk, start="2024-06-01"); xu = D.xu100(start="2024-06-01")
    cal = xu.index; i25, i26 = cal.searchsorted(pd.Timestamp("2025-01-01")), cal.searchsorted(pd.Timestamp("2026-01-01"))
    pb = (794 - 138) / (i26 - i25); L = [f"bar basina {pb:.3f} piksel, son takvim gunu {cal[-1]:%Y-%m-%d}, son grafik bari {(I.x.max() - 794) / pb + i26 - len(cal) + 1:+.1f} bar"]
    I["bar"] = np.rint(i25 + (I.x - 138) / pb).astype(int); I = I[(I.bar >= 0) & (I.bar < len(cal))]; Y = I.groupby("bar").orta.median(); Y.index = cal[Y.index]
    m3 = D.m3(); tf = BZ.tufe_uzun([])
    def ay(s_, k):
        z = s_.copy(); z.index = z.index + pd.DateOffset(months=k); return z.reindex(z.index.union(cal)).ffill().reindex(cal)
    F = {"sabit": pd.Series(1.0, index=cal), "M3": ay(m3, 1), "TUFE": ay(tf, 1), "BIST100": xu}
    son = []
    for t, d in px.items():
        d = d[["open", "high", "low", "close"]].reindex(cal); hc = d.mean(axis=1)
        for f, s_ in F.items():
            z = hc / s_
            for ad, w in (("dogrusal", z), ("log", np.log(z))):
                k = pd.concat([Y, w], axis=1, keys=["y", "w"]).dropna()
                if len(k) < 300: continue
                r = k.y.corr(k.w)
                if r > 0:
                    a, b = np.polyfit(k.w, k.y, 1); son.append((r * r, t, f, ad, len(k), a, b, float(d.close.dropna().iloc[-1]), float((k.y - a * k.w - b).abs().median())))
    son.sort(reverse=True)
    for r in son[:25]: L.append(f"R2 {r[0]:.4f} | {r[1]} | {r[2]} | {r[3]} | {r[4]} gun | son kapanis {r[7]:.2f} | ortanca sapma {r[8]:.4f} | a {r[5]:.6g} b {r[6]:.4f}")
    t = son[0][1]; d = px[t]; L += ["", t, d[["open", "high", "low", "close"]].tail(8).round(2).to_string(), "", "2025-10 sonrasi en yuksek 5 / en dusuk 5:",
        d.high[d.index >= "2025-12-20"].nlargest(5).round(2).to_string(), d.low[d.index >= "2025-12-20"].nsmallest(5).round(2).to_string()]
    d.round(4).to_csv(R / "zippo_pro_hisse.csv")
    txt = "\n".join(L); (R / "zippo_pro_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt)


def veri():
    import yfinance as yf
    a = D.prices(["ASTOR", "KRDMB"], start="2022-12-01")["ASTOR"]
    h = yf.download("ASTOR.IS", start="2022-12-01", auto_adjust=False, actions=True, progress=False)
    if isinstance(h.columns, pd.MultiIndex): h = h.droplevel(1, axis=1)
    h.index = pd.DatetimeIndex(h.index).tz_localize(None); h = h[["Open", "High", "Low", "Close", "Dividends", "Stock Splits"]].add_prefix("ham_")
    k = a.join(h, how="outer"); m3 = D.m3(); k["m3_x"] = m3.reindex(m3.index.union(k.index)).ffill().reindex(k.index)
    (R / "zippo_veri_sonuc.txt").write_text(k.round(5).to_csv(), encoding="utf-8"); (R / "zippo_m3_sonuc.txt").write_text(m3[m3.index >= "2022-06-01"].to_csv(), encoding="utf-8"); print(len(k))

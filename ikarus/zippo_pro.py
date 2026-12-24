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

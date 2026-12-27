"""27 Ara 2026. HEMEN AL / BEKLE (T1) + PORTFOY TESTI. Sartlar sonuctan ONCE sabit ve Teoman onayli (27 Ara 22:34):
proje belgesi T1_ve_portfoy_sartlari + teknik_giris_protokol_chatgpt_T1_1227. Yalniz test; canli degismez.
  temel t1_kapsam : getirisiz sayim.   temel t1 : sayim yeterliyse T1, ardindan (T1'den bagimsiz) portfoy testi.
Uygulama notlari (sonuctan once): gercek KAP tarihi olmayan rapor iki testte de olay degil. Portfoyde olaylar T1 ile ayni tanim, olgunluk sarti yok (30 Ekim 2026'ya kadar)."""
import os
import multiprocessing as mp
import numpy as np
import pandas as pd
from . import data as D, portfoy_bt as P, temel_bt2 as B

R = D.ROOT / "temel"
ARSIV = pd.Timestamp("2026-11-03")
SON = "2026-10-30"
DON = [("2015-17", "2015-01-01", "2017-12-31"), ("2018-20", "2018-01-01", "2020-12-31"), ("2021-24", "2021-01-01", "2024-12-31"),
       ("2025-26", "2025-01-01", SON), ("2015-2026", "2015-01-01", SON), ("2021-26", "2021-01-01", SON)]
DN = [d[0] for d in DON]
AL_ = ["AL cift tik", "AL tek tik"]
dnm = lambda q: 0 if q < 2018 * 4 else 1 if q < 2021 * 4 else 2 if q < 2025 * 4 else 3
ad_q = lambda q: f"{q // 4}/{q % 4 + 1}"
cey = lambda x: x.year * 4 + (x.month - 1) // 3
pp = lambda v: "-" if v != v else f"{100 * v:+.2f}"
W_ = {}


def hazirla():
    from . import firsat_bt as _FB, temel as _T
    KY = {}
    try:
        _T.BANKA_HAM_KULLAN = True; B.BIRIM_DUZ = True; B.KARNE = True; _FB.PIT = True; _FB.KAYIT = KY; P.OLAY_EK = lambda O, G: P.yayin_gercek(O, G, "cumartesi")
        P_, SP, _ = P._yt_panel(ha_hafta_duz=True)
    finally:
        _T.BANKA_HAM_KULLAN = False; B.BIRIM_DUZ = False; B.KARNE = False; _FB.PIT = False; _FB.KAYIT = None; P.OLAY_EK = None
    idx, C, S = P_[0], P_[1], P_[2]; z = C.columns
    al = lambda a: pd.DataFrame(P.EKSTRA[a]).reindex(index=idx, columns=z).values.astype(float)
    return P_, SP, KY["A"], al("BD"), (np.nan_to_num(al("LK")) > 0) & np.isfinite(C.values.astype(float))


def olaylar(P_, A, BD, LK):
    """Sirket-rapor basina tek olay: raporun v3 siralamasinda ilk kullanildigi kapanis t0; o gun teknik disi butun sartlar tamam. Getiriye bakmaz."""
    idx, C, S = P_[0], P_[1], P_[2]; z = C.columns; n_ = len(idx); Sv = S.values.astype(str); Vv = P_[4].values.astype(float)
    A = A[A.t.isin(z)].copy(); A["bd"] = A.bdonem.str[:4].astype(int) * 12 + A.bdonem.str[5:].astype(int)
    A["i"] = idx.get_indexer(A.giris); A["j"] = z.get_indexer(A.t); A = A[(A.i >= 0) & A.v3r.notna()]
    A["lk"] = LK[A.i.values, A.j.values] & ((A.giris - A.bilgi).dt.days <= 200); A["sue"] = pd.to_numeric(A.sue_nk, errors="coerce")
    ev = A[(A.groupby(["t", "bd"]).giris.transform("min") == A.giris) & (A.giris >= "2014-12-29")].copy(); say = {"yeni rapor": len(ev)}
    ev = ev[ev.v3r >= 0.80]; say["v3>=0,80"] = len(ev); ev = ev[ev.gercek == True]; say["gercek KAP tarihli"] = len(ev)
    ev = ev[ev.lk]; say["likit"] = len(ev); ev = ev[(ev.giris - ev.bilgi).dt.days <= 10]
    d = Sv[ev.i.values, ev.j.values]; say["ilk gun durumu"] = ", ".join(f"{a} {b}" for a, b in pd.Series(d).value_counts().items())
    ev = ev[np.isin(d, AL_ + ["BEKLE TEKNIK"])].copy(); ev = ev[ev.i + 1 < n_]
    if ev.duplicated(["t", "bd"]).any() or not (BD[ev.i, ev.j] == ev.bd).all() or not (Vv[ev.i, ev.j] >= 0.80).all():
        raise RuntimeError("GECERSIZ: olay eslestirme hatasi")
    ev["e0"] = ev.i + 1; ev["cq"] = [cey(idx[e]) for e in ev.e0]; ev = ev[ev.cq >= 2015 * 4]
    # karne ile ayni B evreninde kar surprizi ust ucte biri
    gr = {i: a for i, a in A[A.lk & (A.v3r >= 0.80) & A.i.isin(set(ev.i))].groupby("i")}; u = {}
    for i, a in gr.items():
        u.update({(i, j): x for j, x in zip(a.j, P.karne_yuzdelik(a.sue.values))})
    ev["u"] = [u.get((i, j), np.nan) for i, j in zip(ev.i, ev.j)]; ev["ust"] = ev.u > 2 / 3
    al = np.isin(Sv, AL_); tA, son = [], []
    for i, j, b in zip(ev.i, ev.j, ev.bd):   # ayni rapor yururlukteyken ilk AL
        w = np.where(BD[i:, j] > b)[0]; s = i + w[0] if len(w) else n_; k = np.where(al[i:s, j] & (BD[i:s, j] == b))[0]
        tA.append(i + k[0] if len(k) else -1); son.append(s)
    ev["tA"], ev["son"] = tA, son; ev["eA"] = np.where(ev.tA >= 0, ev.tA + 1, 10 ** 6); ev["ilkAL"] = al[ev.i.values, ev.j.values]
    assert ((ev.eA == ev.e0) == ev.ilkAL).all() and (ev.eA >= ev.e0).all()
    return ev.sort_values(["i", "t"]).reset_index(drop=True), A, say


def kapsam(ev, idx, say):
    n_ = len(idx); sg = pd.Series(np.arange(n_), index=[cey(x) for x in idx]).groupby(level=0).max()
    olg = {q for q, i in sg.items() if n_ - 1 - i >= 120 and 8060 <= q <= 2026 * 4 + 1}
    k = int(idx.searchsorted(ARSIV, side="right"))   # arsivin bittigi gunden sonraki ilk seans
    risk = ev[ev.cq.isin(olg) & (ev.e0 + 120 >= k) & (ev.son >= k) & ((ev.tA < 0) | (ev.tA >= k))]
    kot = set(risk.cq); g = ev[ev.cq.isin(olg - kot)].groupby("cq"); ns, ng = g.t.nunique(), g.e0.nunique()
    gq = sorted(q for q in olg - kot if ns.get(q, 0) >= 5 and ng.get(q, 0) >= 3); nq = [sum(dnm(q) == p for q in gq) for p in range(4)]; yet = len(gq) >= 24 and min(nq) >= 4
    L = [f"HEMEN AL / BEKLE (T1): SAYIM, getiriye bakilmadi. Veri sonu {idx[-1]:%Y-%m-%d}.", " | ".join(f"{a}: {b}" for a, b in say.items()),
         f"T1 tanimina uyan olay (butun donem) {len(ev)}; olgun ceyreklerde {int(ev.cq.isin(olg).sum())}",
         f"AL aramasi {ARSIV:%d.%m.%Y} sonrasina tasan olay {len(risk)} ({', '.join(risk.t + ' ' + risk.bdonem)}) -> cikarilan ceyrek: {', '.join(ad_q(q) for q in sorted(kot)) or 'yok'}", "",
         "donem | gecerli ceyrek | olay | sirket | giris gunu | ilk gun AL | sonradan AL | hic AL yok | ust ucte bir olay"]
    for p in range(4):
        w = ev[ev.cq.isin(gq) & (ev.cq.map(dnm) == p)]; L.append(f"  {DN[p]} | {nq[p]} | {len(w)} | {w.t.nunique()} | {w.e0.nunique()} | {int(w.ilkAL.sum())} | {int(((w.tA >= 0) & ~w.ilkAL).sum())} | {int((w.tA < 0).sum())} | {int(w.ust.sum())}")
    x = ev[ev.cq.isin(gq)]; g_ = x[(x.tA >= 0) & ~x.ilkAL]
    L += [f"  toplam gecerli ceyrek {len(gq)} (sart 24, her donemde 4) -> {'YETERLI' if yet else 'VERI YETERSIZ'} ; elenen: {', '.join(ad_q(q) for q in sorted(olg - set(gq))) or 'yok'}",
          f"  sonradan AL'de bekleme (seans) ortanca {(g_.eA - g_.e0).median():.0f}, %10-%90 {(g_.eA - g_.e0).quantile(.1):.0f}-{(g_.eA - g_.e0).quantile(.9):.0f}",
          "  surprize gore AL uretme payi (alt / orta / ust): " + " / ".join(f"%{100 * (x[(x.u > a) & (x.u <= b)].tA >= 0).mean():.0f}" for a, b in ((-1, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 2))),
          "  portfoyde bilanco yolu, ilk gun AL OLMAYAN olay (D1 / D2): " + " | ".join(f"{DN[p]} {int((~w.ilkAL).sum())} / {int((w.ust & ~w.ilkAL).sum())}" for p in range(4) for w in [ev[(ev.i < idx.searchsorted(pd.Timestamp(SON))) & (ev.cq.map(dnm) == p)]])]
    return gq, nq, yet, L


def t1(P_, SP, ev, A, gq):
    idx, C = P_[0], P_[1]; Cv = C.values.astype(float); Cf = C.ffill(limit=10).values.astype(float); SPv = np.nan_to_num(SP.values.astype(float))
    E = ev[ev.cq.isin(gq)].copy(); e0, j, eA = E.e0.values, E.j.values, E.eA.values; mal = lambda i: 0.002 + 0.5 * SPv[i, j]
    p0 = Cv[e0, j]; var0 = np.isfinite(p0); ea = np.where(eA < len(idx), eA, 0); pA = np.where(eA < len(idx), Cv[ea, j], np.nan); c0, cA = mal(e0), mal(ea); kayip = 0
    grA = {i: a.j.values for i, a in A[A.lk & A.i.isin(set(E.i))].groupby("i")}
    for h in (60, 120):
        H = e0 + h; pH = Cf[H, j]; kayip += int((var0 & ~np.isfinite(pH)).sum()); hem = np.where(var0, pH / np.where(var0, p0, 1) / (1 + c0), 1.0)
        gir = (eA <= H) & np.isfinite(pA); bek = np.where(gir, pH / np.where(gir, pA, 1) / (1 + cA), 1.0); Lk = np.ones(len(E))
        for n, (i, e, b) in enumerate(zip(E.i, e0, np.where(gir, eA, H))):
            m = grA[i]; m = m[np.isfinite(Cv[e, m])]; r = Cf[b, m] / Cv[e, m]; Lk[n] = np.nanmean(r)
        E[f"n{h}"], E[f"s{h}"] = bek - hem, Lk * bek - hem; E[f"hs{h}"], E[f"bs{h}"] = hem, bek; E[f"L{h}"] = Lk; E[f"hB{h}"] = Cf[np.where(gir, eA, H), j] / p0
        E[f"sn{h}"] = np.where(E.ilkAL, 0, np.where(gir, 1, 2))
    sifir = E.ilkAL & var0; dog = {"ilk gun AL'de fark sifir": bool((E.loc[sifir, ["n60", "n120", "s60", "s120"]].abs() < 1e-12).all().all()), "ileri fiyat kaybi 0": kayip == 0,
                                   "girilmeyende bekle = 1": bool((E[E.sn60 == 2].bs60 == 1).all() and (E[E.sn120 == 2].bs120 == 1).all()), "tekrar 0": not E.duplicated(["t", "bd"]).any()}
    qs = lambda W, c: W.groupby(["cq", "t"])[c].mean().groupby(level=0).mean()
    def ozet(W, c):
        f = qs(W, c); o, t, _ = P.karne_nw(f); return f, o, t, [f[[x for x in f.index if dnm(x) == p]].mean() for p in range(4)]
    f60, m60, t60, d60 = ozet(E, "n60"); f120, m120, t120, d120 = ozet(E, "n120")
    ts = sorted(E.t.unique()); lo = pd.Series({t: qs(E[E.t != t], "n60").mean() for t in ts}); lq = pd.Series({q: f60.drop(q).mean() for q in f60.index})
    def yon(s):
        return [s * m60 > 0 and s * t60 >= 3, s * m120 > 0, sum(s * a > 0 and s * b > 0 for a, b in zip(d60, d120)) >= 3, s * d60[3] >= 0 and s * d120[3] >= 0, (s * lo).min() > 0, (s * lq).min() > 0]
    b_, h_ = yon(1), yon(-1); gec = all(dog.values()); kar = "GECERSIZ" if not gec else "VERI YETERSIZ" if not np.isfinite(t60) else "BEKLE" if all(b_) else "HEMEN AL" if all(h_) else "BELIRSIZ"
    from scipy.stats import t as tt
    se = abs(m60 / t60); k_ = tt.ppf(.95, len(f60) - 1); L = ["", "T1 SONUC (puan; Bekle eksi Hemen; arti = beklemek iyi)", "  dogrulama: " + " | ".join(f"{a}: {'TAMAM' if b else 'HATA'}" for a, b in dog.items()) + f" | e0'da islem yok {int((~var0).sum())}"]
    for ad, W, a in (("ANA nakit", E, "n"), ("sepet (bilgi)", E, "s"), ("ust ucte bir, nakit (bilgi)", E[E.ust], "n"), ("ust ucte bir, sepet (bilgi)", E[E.ust], "s")):
        x, y = ozet(W, a + "60"), ozet(W, a + "120"); L.append(f"  {ad:28s} 60: {pp(x[1])} (t {x[2]:+.2f}) [{' / '.join(pp(v) for v in x[3])}] | 120: {pp(y[1])} (t {y[2]:+.2f}) [{' / '.join(pp(v) for v in y[3])}] | olay {len(W)}, ceyrek {len(x[0])}")
    L += [f"  60 seans yaklasik %90 aralik {pp(m60 - k_ * se)} .. {pp(m60 + k_ * se)}", f"  tek sirket cikinca 60: {pp(lo.min())} ({lo.idxmin()}) .. {pp(lo.max())} ({lo.idxmax()}) | tek ceyrek cikinca: {pp(lq.min())} ({ad_q(lq.idxmin())}) .. {pp(lq.max())} ({ad_q(lq.idxmax())})", "", "  SART | BEKLE | HEMEN AL"]
    L += [f"  {a} | {'TAMAM' if x else 'KALDI'} | {'TAMAM' if y else 'KALDI'}" for a, x, y in zip(["1 60 seans ve |t|>=3", "2 120 seans yonu", "3 en az 3 donem", "4 2025-26", "5 tek sirket", "6 tek ceyrek"], b_, h_)] + [f"  T1 KARARI: {kar}"]
    sep = ozet(E, "s60")[1]
    if kar == "HEMEN AL" and sep > 0:
        L.append("  NOT: sepet hesabi ters yonde; sonuc yalniz daha uzun hissede kaldigi icin")
    L += ["", "  ACIKLAMA (karar disi): sinif | olay 60/120 | D60'a katki | D120'ye katki | hisse / sepet degisimi (bekleme suresince, 60)"]
    for s, ad in enumerate(("ilk gun AL", "sonradan AL, girdi", "bitise kadar giris yok")):
        k = []
        for h in (60, 120):
            E["_x"] = np.where(E[f"sn{h}"] == s, E[f"n{h}"], 0.0); k.append(qs(E, "_x").mean())
        w = E[E.sn60 == s]; L.append(f"    {ad:24s} {len(w)}/{int((E.sn120 == s).sum())} | {pp(k[0])} | {pp(k[1])} | {pp(w.hB60.mean() - 1)} / {pp(w.L60.mean() - 1)}")
    L.append(f"  ortalama deger (60): hemen {pp(qs(E, 'hs60').mean() - 1)}, bekle {pp(qs(E, 'bs60').mean() - 1)}; hemenin onde oldugu ceyrek %{100 * (f60 < 0).mean():.0f}; gunluk degil olay ortancasi {pp(E[~E.ilkAL].n60.median())}")
    E.drop(columns=["_x"]).assign(gun=idx[E.i.values]).to_csv(D.ROOT / "backtest" / "t1_olay.csv", index=False, float_format="%.5g")
    return kar, m60, ozet(E[E.ust], "n60")[1], L


def _is(a):
    ad, dn, k, hj = a; (idx, C, S0, PC, VR, TK, xu, m3), SP = W_["P"]; S = W_["S"][ad]; _, b0, b1 = W_["DON"][dn]
    if hj is not None:   # sirketi cikar: sutun kalir ki kura esligi bozulmasin
        S = S.copy(); S.iloc[:, hj] = "VERI YOK"
    m = (idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)); o = int(np.argmax(m)); sr = np.random.default_rng([31, k]).random(C[m].shape)
    e, T, poz = P.sim(idx[m], C[m], S[m], PC[m], VR[m], TK[m], N=5, sira=sr, spread=SP[m], **P._CANLI2)
    v = e["deger"].values.astype(float); out = {"W": v[-1] / v[0], "dd": -(v / np.maximum.accumulate(v) - 1).min(), "nak": float((e["nakit"].values / v).mean()), "n": len(T)}
    if dn == 4 and hj is None:
        Cl = C[m].ffill().iloc[-1]; ac = pd.DataFrame([(t, gt, pd.NaT, gf, Cl[t], 100 * (Cl[t] / (gf * (1 + P.MAL)) - 1), "acik") for t, (_a, gf, gt) in poz.items()], columns=T.columns)
        T = pd.concat([T, ac], ignore_index=True) if len(ac) else T; T["ig"] = idx.searchsorted(pd.DatetimeIndex(T.giris)); T["j"] = C.columns.get_indexer(T.t)
        st = {}; ge = []
        for q in T.sort_values("ig").itertuples():
            c = st.get(q.t); ge.append((q.Index, c is not None and c <= q.giris and (q.giris - c).days <= 121))
            if str(q.neden).startswith("STOP"): st[q.t] = q.cikis
        T["geri"] = pd.Series(dict(ge)); yo = W_["YOL"][ad]; T["yol"] = [(i - 1, j) in yo and not g for i, j, g in zip(T.ig, T.j, T.geri)]
        out["T"] = T.assign(k=k); y = pd.Series(v, e.index); out["yil"] = y.groupby(y.index.year).last() / v[0]
    return a, out


def portfoy(P_, SP, ev, kosu=200):
    idx, C, S = P_[0], P_[1], P_[2]; xv = P_[6].values.astype(float); Sv = S.values.astype(str); son = idx.searchsorted(pd.Timestamp(SON), side="right"); YOL, SS = {"R": set()}, {"R": S}
    for ad, w in (("D1", ev), ("D2", ev[ev.ust])):
        w = w[~w.ilkAL & (w.i < son)]; assert (Sv[w.i, w.j] == "BEKLE TEKNIK").all(); X = S.values.copy(); X[w.i.values, w.j.values] = "AL tek tik"
        SS[ad] = pd.DataFrame(X, index=S.index, columns=S.columns); YOL[ad] = set(zip(w.i, w.j))
    W_.clear(); W_.update({"P": (P_, SP), "S": SS, "YOL": YOL, "DON": DON}); ctx = mp.get_context("fork")
    with ctx.Pool(os.cpu_count()) as pool:
        Q = dict(pool.imap_unordered(_is, [(ad, dn, k, None) for ad in SS for dn in range(6) for k in range(kosu)], chunksize=4))
    w_ = lambda ad, dn, c="W": np.array([Q[(ad, dn, k, None)][c] for k in range(kosu)], float); med = np.median; bist = []
    for _, b0, b1 in DON:
        mm = np.where((idx >= pd.Timestamp(b0)) & (idx <= pd.Timestamp(b1)))[0]; bist.append(xv[mm[-1]] / xv[mm[0]])
    TT = {ad: pd.concat([Q[(ad, 4, k, None)]["T"] for k in range(kosu)], ignore_index=True) for ad in SS}
    sk = lambda X: X.assign(l=np.log1p(X.getiri.astype(float) / 100) / 5).groupby("t").l.sum() / kosu
    en = {}; isl = []
    for ad in ("D1", "D2"):
        f = sk(TT[ad]).sub(sk(TT["R"]), fill_value=0).sort_values(ascending=False); en[ad] = f; hj = C.columns.get_loc(f.index[0]); isl += [(a, 4, k, hj) for a in ("R", ad) for k in range(kosu)]
    with ctx.Pool(os.cpu_count()) as pool:
        Q.update(dict(pool.imap_unordered(_is, list(dict.fromkeys(isl)), chunksize=4)))
    L = ["", f"PORTFOY TESTI. {kosu} eslenmis kosu, 5 hisse, faizsiz nakit, {DON[0][1]} - {SON}", "  donem | BIST100 | " + " | ".join(f"{a} ortanca (%10-%90)" for a in SS) + " | D1/R | D2/R | R'yi gecen D1, D2 | nakit R/D1/D2 | en buyuk dusus R/D1/D2"]
    for dn in range(6):
        x = {a: w_(a, dn) for a in SS}; L.append(f"  {DN[dn]:9s} | x{bist[dn]:.2f} | " + " | ".join(f"x{med(v):.3f} ({np.percentile(v, 10):.2f}-{np.percentile(v, 90):.2f})" for v in x.values()) + f" | {med(x['D1']) / med(x['R']):.4f} | {med(x['D2']) / med(x['R']):.4f} | {(x['D1'] > x['R']).sum()}, {(x['D2'] > x['R']).sum()} | "
            + "/".join(f"%{100 * w_(a, dn, 'nak').mean():.0f}" for a in SS) + " | " + "/".join(f"%{100 * med(w_(a, dn, 'dd')):.0f}" for a in SS))
    kar = {}; rg = np.random.default_rng(11); bi = rg.integers(0, kosu, (4000, kosu))
    for ad, tp, ks in (("D1", 1.10, 0.75), ("D2", 1.20, 0.80)):
        o = [med(w_(ad, d)) / med(w_("R", d)) for d in range(6)]; r, d = w_("R", 4), w_(ad, 4); f = en[ad]; hj = C.columns.get_loc(f.index[0]); g = lambda a: med([Q[(a, 4, k, hj)]["W"] for k in range(kosu)]); hr = g(ad) / g("R")
        yl = pd.DataFrame({k: np.log(Q[(ad, 4, k, None)]["yil"] / Q[("R", 4, k, None)]["yil"]) for k in range(kosu)}); yk = yl.diff().fillna(yl.iloc[:1]).mean(axis=1); yh = yk.sum() - yk.max()
        T = TT[ad]; yo = T[T.yol]; ny = med(yo.groupby("k").size().reindex(range(kosu), fill_value=0)); bo = med(d[bi], 1) / med(r[bi], 1); ed = med(w_(ad, 5)) / bist[5]
        st = [("1 ilk uc donem >= 1,00", min(o[:3]) >= 1, " / ".join(f"{v:.4f}" for v in o[:3])), ("2 2025-26 >= 0,95", o[3] >= .95, f"{o[3]:.4f}"), (f"3 toplam >= {tp:.2f}", o[4] >= tp, f"{o[4]:.4f} (kura %90 {np.percentile(bo, 5):.2f}-{np.percentile(bo, 95):.2f})"),
              (f"4 gecen kosu >= {int(ks * kosu)}", (d > r).sum() >= ks * kosu, f"{(d > r).sum()}/{kosu}"), ("5 2021-26 / BIST100 >= 1,15", ed >= 1.15, f"{ed:.4f} (R {med(w_('R', 5)) / bist[5]:.4f})"), (f"6 {f.index[0]} haric > 1,00", hr > 1, f"{hr:.4f}"), (f"7 en iyi yil ({yk.idxmax()}) haric fark > 0", yh > 0, f"{yh:+.4f}")]
        kar[ad] = "VERI YETERSIZ" if ny < 20 else "GECTI" if all(x[1] for x in st) else "KALDI"
        L += ["", f"  {ad} SARTLAR"] + [f"    {a}: {c} -> {'TAMAM' if b else 'KALDI'}" for a, b, c in st] + [f"    bilanco yolundan alis, kosu basina ortanca {ny:.0f} (sart 20)", f"    {ad} KARARI: {kar[ad]}"]
        dn_ = np.select([T.giris < "2018", T.giris < "2021", T.giris < "2025"], [0, 1, 2], 3); s = lambda w: f"{len(w) / kosu:.1f} alis, ort {w.getiri.mean():+.1f}, ortanca {w.getiri.median():+.1f}" if len(w) else "0"
        L += ["    bilgi | donem: yol alislari ; ayni koldaki diger alislar (getiri %)"] + [f"      {DN[p]}: {s(T[T.yol & (dn_ == p)])} ; {s(T[~T.yol & (dn_ == p)])}" for p in range(4)]
        L += ["    yil katkisi ln(D/R): " + ", ".join(f"{a} {b:+.3f}" for a, b in yk.items()), "    sirket katkisi: lehte " + ", ".join(f"{a} {b:+.3f}" for a, b in f.head(5).items()) + " | aleyhte " + ", ".join(f"{a} {b:+.3f}" for a, b in f[::-1].head(5).items())]
    return kar, L


def calistir(asama="kapsam", kosu=200):
    P_, SP, A, BD, LK = hazirla(); ev, A2, say = olaylar(P_, A, BD, LK); gq, nq, yet, L = kapsam(ev, P_[0], say)
    if asama == "kapsam" or not yet:
        txt = "\n".join(L); (R / ("t1_kapsam.txt" if asama == "kapsam" else "t1_sonuc.txt")).write_text(txt, encoding="utf-8"); print(txt, flush=True); return
    k1, d_, du, L1 = t1(P_, SP, ev, A2, gq); L += L1; (R / "t1_sonuc.txt").write_text("\n".join(L), encoding="utf-8")
    kp, L2 = portfoy(P_, SP, ev, kosu); L += L2 + ["", "BIRLIKTE OKUMA"]
    for ad, f in (("D1", d_), ("D2", du)):
        s = "canliya onerilebilir" if kp[ad] == "GECTI" and (k1 == "HEMEN AL" or (k1 == "BELIRSIZ" and f < 0)) else "degisiklik yok"
        L.append(f"  {ad}: portfoy {kp[ad]}, T1 {k1}, ilgili grupta 60 seans farki {pp(f)} -> {s}")
    txt = "\n".join(L); (R / "t1_sonuc.txt").write_text(txt, encoding="utf-8"); print(txt, flush=True)

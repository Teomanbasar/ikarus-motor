"""28 Ara 2026. 2021-26 KESIF (Teoman: 'once deneyelim'). Yalniz arastirma; canli degismez.
  temel kesif_panel : R panelini (fiyat, sinyal, bilanco olcusu) gecici 'gecici-panel' dalina yazar. Is bitince dal silinir."""
import subprocess
import tempfile
from pathlib import Path
import numpy as np
import pandas as pd
from . import data as D, portfoy_bt as P, temel_bt2 as B, engine as E


def panel_yaz(yer: Path, gonder=True):
    from . import firsat_bt as _FB, temel as _T
    KY, TABAN, PX, ON = {}, [], {}, {}
    d0, p0 = P.durumlar, D.prices
    def durum_(v3r, kotu, guncel, pct, o5, o20x, taban10, fz, ha):   # bilanco kusursuz olsaydi teknik durum ne olurdu
        n = len(pct); TABAN[-1].append(d0(np.ones(n), np.zeros(n, bool), np.ones(n, bool), pct, o5, o20x, taban10, fz, ha))
        return d0(v3r, kotu, guncel, pct, o5, o20x, taban10, fz, ha)
    def prices_(*a, **k):
        x = p0(*a, **k); PX.update(x); return x
    pa0 = P.panel
    def panel_(*a, **k):
        TABAN.append([]); r = pa0(*a, **k); ON[len(TABAN) - 1] = list(r[1].columns); return r
    OL = {}
    def ek_(O, G):
        O = P.yayin_gercek(O, G, "cumartesi"); OL["O"] = O; return O
    try:
        P.durumlar, D.prices, P.panel = durum_, prices_, panel_
        _T.BANKA_HAM_KULLAN = True; B.BIRIM_DUZ = True; B.KARNE = True; _FB.PIT = True; _FB.KAYIT = KY; P.OLAY_EK = ek_
        P_, SP, _ = P._yt_panel(ha_hafta_duz=True)
    finally:
        P.durumlar, D.prices, P.panel = d0, p0, pa0
        _T.BANKA_HAM_KULLAN = False; B.BIRIM_DUZ = False; B.KARNE = False; _FB.PIT = False; _FB.KAYIT = None; P.OLAY_EK = None
    idx, C, S, PC, VR, TK, xu, m3 = P_; z = C.columns; yer.mkdir(parents=True, exist_ok=True)
    assert len(TABAN) == 2, len(TABAN)
    BS = []
    for q in (0, 1):   # 0: c1 35, 1: c1 50
        o = {}
        for t, d in zip(ON[q], TABAN[q]):
            ix = PX[t].index
            if len(ix) != len(d):
                r = E.compute(PX[t], xu, m3, "D", sig_mod="faz"); ix = r.index
            o[t] = pd.Series(d, index=ix).reindex(idx)
        BS.append(pd.DataFrame(o).reindex(columns=z))
    x = xu.reindex(idx).ffill(); yuk = (x > x.rolling(200).mean()).shift(1).fillna(False).values
    BZ = BS[0].copy(); BZ.loc[yuk] = BS[1].loc[yuk]
    ex = lambda a: pd.DataFrame(P.EKSTRA[a]).reindex(index=idx, columns=z).values
    def kod(X):
        a = X.fillna("YOK").astype(str).values; u = np.unique(a); return u.astype("U30"), np.searchsorted(u, a).astype(np.int8)
    su, sk = kod(S); bu, bk = kod(BZ)
    pxm = lambda a: pd.DataFrame({t: PX[t][a] for t in z}).reindex(idx).values.astype(np.float32)
    np.savez_compressed(yer / "p1.npz", idx=idx.values.astype("datetime64[D]"), kol=np.array(z, dtype="U12"), C=C.values.astype(float), xu=xu.values.astype(float), S=sk, Sad=su, BZ=bk, BZad=bu)
    np.savez_compressed(yer / "p2.npz", PC=PC.values.astype(float), VR=VR.values.astype(float), TK=np.nan_to_num(TK.values.astype(float), nan=-1).astype(np.int8))
    np.savez_compressed(yer / "p3.npz", SP=SP.values.astype(float), LK=np.nan_to_num(ex("LK").astype(float)).astype(np.int8), BD=ex("BD").astype(np.float32), ES=ex("ES").astype(np.float32))
    np.savez_compressed(yer / "p4.npz", VOL=ex("VOL").astype(np.float32), H=pxm("high"), L=pxm("low"), O=pxm("open"), V=pxm("volume"))
    KY["A"].to_parquet(yer / "A.parquet") if False else KY["A"].to_pickle(yer / "A.pkl.gz"); KY["banka"].to_pickle(yer / "banka.pkl.gz"); OL["O"].to_pickle(yer / "O.pkl.gz")
    (yer / "surum.txt").write_text(f"pandas {pd.__version__} numpy {np.__version__} son {idx[-1]:%Y-%m-%d} hisse {len(z)}")
    print((yer / "surum.txt").read_text(), {f.name: round(f.stat().st_size / 1e6, 1) for f in yer.iterdir()}, flush=True)
    if gonder:
        g = lambda *a, **k: subprocess.run(["git", *a], check=True, capture_output=True, text=True, **k).stdout.strip()
        baslik = g("config", "--get", "http.https://github.com/.extraheader"); url = g("remote", "get-url", "origin")
        g("init", "-q", "-b", "gecici-panel", cwd=yer); g("add", ".", cwd=yer); g("-c", "user.name=ikarus-bot", "-c", "user.email=ikarus-bot@users.noreply.github.com", "commit", "-qm", "Gecici arastirma verisi", cwd=yer)
        g("-c", f"http.https://github.com/.extraheader={baslik}", "push", "-qf", url, "gecici-panel", cwd=yer); print("gonderildi", flush=True)


def calistir():
    panel_yaz(Path(tempfile.mkdtemp()) / "panel")

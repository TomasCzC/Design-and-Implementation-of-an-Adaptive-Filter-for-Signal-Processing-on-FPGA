"""Potlaceni odrazu od terenu v datech radaru CHMU filtrem LMS.

  d = nekorigovana odrazivost U (s rusenim)
  x = mapa terenu: median odrazu, ktere CHMU odstranil v drivejsich merenich
  e = vystup filtru. Porovnava se s korigovanou odrazivosti Z od CHMU.

  python radar_lms.py                       tabulka a grafy z modelu (stejna aritmetika jako VHDL)
  python radar_lms.py --ip 192.168.1.50     navic posle posledni mereni do desky
  python radar_lms.py --elevace vse         vsech 12 elevaci, bez knihovny numba dlouhe

Data: https://opendata.chmi.cz/meteorology/weather/radar/sites/ska/ (vol_u a vol_z),
soubory U_<cas>.hdf a Z_<cas>.hdf ve slozce --data. Potreba: h5py, matplotlib, pro rychlost numba.
"""
import argparse, csv, sys
from pathlib import Path
import numpy as np
import overeni_lms as o

try:
    from numba import njit
except ImportError:
    njit = None

DNO, ROZSAH, MU, TAPS = -32.0, 64.0, 655, 16      # -32 dBZ = zadne echo -> 0, 64 dB -> 1
STRED = TAPS // 4                                 # o kolik binu dopredu filtr vidi mapu
POKUSY = (("mapa sedi presne", 0, 0), ("kalibrace +6 dB", 0, 6), ("kalibrace -6 dB", 0, -6),
          ("posun o 1 bin", 1, 0), ("posun o 3 biny", 3, 0), ("posun o 3 biny a -6 dB", 3, -6))


# ---------------- filtr ----------------
def _jadro(x, d, mu):
    """Stejny vypocet jako overeni_lms.model_novy, zapsany po prvcich pro numba."""
    w, h, e = np.zeros(TAPS, np.int64), np.zeros(TAPS, np.int64), np.zeros(len(x), np.int64)
    for n in range(len(x)):
        for k in range(TAPS - 1, 0, -1):
            h[k] = h[k - 1]
        h[0] = min(max(x[n], -131072), 131071)
        s = 0
        for k in range(TAPS):
            s += w[k] * h[k]
        y = min(max((s + (1 << 22)) >> 23, -131072), 131071)
        chyba = min(max(min(max(d[n], -131072), 131071) - y, -131072), 131071)
        for k in range(TAPS):
            w[k] = min(max(((w[k] << 25) + mu * chyba * h[k] + (1 << 24)) >> 25, -16777216), 16777215)
        e[n] = chyba
    return e

jadro = njit(_jadro) if njit else (lambda x, d, mu: o.model_novy(x, d, mu)[:, 1])


def vstup(u, mapa):
    """Prevede dBZ na dvojice (x, d) v Q16.16, paprsek za paprskem."""
    q = lambda v: np.floor((v.ravel() - DNO) / ROZSAH * 65536 + 0.5).astype(np.int64)
    return np.column_stack([np.roll(q(mapa), -STRED), q(u)])

def na_dbz(e, tvar):
    return np.maximum(e.reshape(tvar) / 65536 * ROZSAH + DNO, DNO)


# ---------------- data ----------------
def nacti(slozka, typ, cas, elevace):
    import h5py
    with h5py.File(slozka / f"{typ}_{cas}.hdf") as f:
        g = f[f"dataset{elevace}/data1"]
        a, w = g["data"][()], g["what"].attrs
        return np.where((a == w["nodata"]) | (a == w["undetect"]), DNO, a * w["gain"] + w["offset"])

def najdi_mereni(slozka):
    """Casy dvojic U a Z. Mereni do 1 h po predchozim se vynecha, mapa by
    jinak obsahovala i okamzite ruseni."""
    from datetime import datetime, timedelta
    casy, vybrane = sorted(f.stem[2:] for f in slozka.glob("U_*.hdf") if (slozka / f"Z_{f.stem[2:]}.hdf").exists()), []
    for c in casy:
        t = datetime.strptime(c, "%Y%m%d%H%M%S")
        if not vybrane or t - vybrane[-1][1] > timedelta(hours=1):
            vybrane.append((c, t))
    return [c for c, _ in vybrane]

def poskod(mapa, posun, db):
    m = np.roll(mapa, posun, axis=1)
    return np.where(m > DNO, np.maximum(m + db, DNO), DNO)

def priprav(slozka, casy, cas, k):
    """U, Z a mapa terenu jen z mereni starsich nez cas."""
    stare = []
    for c in casy:
        if c < cas:
            z = nacti(slozka, "Z", c, k)
            stare.append(np.where(z > DNO, DNO, nacti(slozka, "U", c, k)))
    return nacti(slozka, "U", cas, k), nacti(slozka, "Z", cas, k), np.median(stare, axis=0)


# ---------------- vyhodnoceni ----------------
def oblasti(u, z, mapa):
    return {"celkem": np.ones(u.shape, bool), "teren": (u > DNO) & (z <= DNO) & (mapa > DNO),
            "ruseni mimo mapu": (u > DNO) & (z <= DNO) & (mapa <= DNO),
            "srazky mimo teren": (z > DNO) & (mapa <= DNO), "srazky pres teren": (z > DNO) & (mapa > DNO)}

class Soucty(dict):
    def pridej(self, klic, chyba):
        a = self.setdefault(klic, [0.0, 0]); a[0] += float((chyba ** 2).sum()); a[1] += chyba.size
    def rmse(self, klic):
        return (self[klic][0] / self[klic][1]) ** 0.5 if self.get(klic, (0, 0))[1] else float("nan")


def grafy(u, e, z, posuny, krivky, kam):
    import matplotlib; matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
    cm = LinearSegmentedColormap.from_list("modra", ["#dbe9fb", "#86b6ef", "#2a78d6", "#104281", "#0b2447"])
    f, ax = plt.subplots(1, 3, figsize=(12.5, 4.6), subplot_kw={"projection": "polar"})
    for a, (v, t) in zip(ax, ((u, "(a) vstup s rušením"), (e, "(b) výstup filtru LMS"), (z, "(c) korekce ČHMÚ"))):
        v = np.ma.masked_less_equal(v, DNO + 4)
        a.set_theta_zero_location("N"); a.set_theta_direction(-1)
        p = a.pcolormesh(np.deg2rad(np.arange(361)), np.arange(v.shape[1] + 1) * 0.4, v.T, cmap=cm, vmin=-20, vmax=45, rasterized=True)
        a.set_title(t, pad=12); a.set_xticks([0, np.pi], ["sever", "jih"]); a.grid(color="#c3c2b7", lw=.5)
        a.set_yticks([100, 200], ["100 km", "200 km"], color="#52514e", fontsize=8); a.spines["polar"].set_color("#c3c2b7")
    c = f.colorbar(p, ax=ax, shrink=.75, pad=.03); c.set_label("odrazivost [dBZ]"); c.outline.set_visible(False)
    f.savefig(kam / "radar_lms.pdf", dpi=300, bbox_inches="tight"); f.savefig(kam / "radar_lms.png", dpi=110, bbox_inches="tight")

    f, a = plt.subplots(figsize=(6.3, 3.3))
    for (nazev, y), barva in zip(krivky.items(), ("#f47230", "#257de0")):
        a.plot(posuny, y, color=barva, lw=2, marker="o", ms=6)
        a.annotate(nazev, (posuny[-1], y[-1]), xytext=(8, 0), textcoords="offset points", va="center")
    a.set(xlabel="posun mapy terénu [bin]", ylabel="chyba v místech terénu [dB]", ylim=(0, None), xticks=posuny)
    a.spines[["top", "right"]].set_visible(False); a.grid(axis="y", color="#e5e5e0", lw=.7); a.set_axisbelow(True)
    f.savefig(kam / "radar_posun.pdf", bbox_inches="tight"); f.savefig(kam / "radar_posun.png", dpi=130, bbox_inches="tight")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--data", type=Path, default=Path("C:/fpga/radar"))
    a.add_argument("--elevace", default="1", help="1 az 12 nebo vse")
    a.add_argument("--ip", help="adresa desky, napr. 192.168.1.50")
    a.add_argument("--blok", type=int, default=182)
    a = a.parse_args()
    vybrane = najdi_mereni(a.data)
    testy = vybrane[2:]
    if not testy:
        sys.exit(f"CHYBA: v {a.data} jsou potreba aspon 3 dvojice U_*.hdf a Z_*.hdf z ruznych hodin")
    elevace = range(1, 13) if a.elevace == "vse" else [int(a.elevace)]
    kam = o.BP / "results"; kam.mkdir(exist_ok=True)
    print(f"mereni: {len(vybrane)}, vyhodnocena: {len(testy)}, elevace: {a.elevace}, numba: {'ano' if njit else 'ne'}")

    S, posuny = Soucty(), list(range(0, 6))
    for k in elevace:
        for c in testy:
            u, z, mapa = priprav(a.data, vybrane, c, k)
            obl = oblasti(u, z, mapa)
            for posun, db in dict.fromkeys([(p, d) for _, p, d in POKUSY] + [(p, 0) for p in posuny]):
                m = poskod(mapa, posun, db); v = vstup(u, m)
                vysl = {"bez filtru": u, "odecet": np.maximum(u - (m - DNO), DNO), "LMS": na_dbz(jadro(v[:, 0], v[:, 1], MU), u.shape)}
                for n, r in vysl.items():
                    for jm, maska in obl.items():
                        S.pridej((posun, db, n, jm), (r - z)[maska])

    plocha = S[0, 0, "LMS", "celkem"][1]
    print(f"\nPresna mapa, chyba proti Z [dB]\n{'':20s}{'plocha':>8s}{'bez filtru':>12s}{'odecet':>9s}{'LMS':>8s}")
    for jm in ("celkem", "teren", "ruseni mimo mapu", "srazky mimo teren", "srazky pres teren"):
        print(f"{jm:20s}{100 * S[0, 0, 'LMS', jm][1] / plocha:7.1f}%" + "".join(f"{S.rmse((0, 0, n, jm)):{s}.1f}" for n, s in (("bez filtru", 12), ("odecet", 9), ("LMS", 8))))
    with open(kam / "radar_lms.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["pokus", "posun_binu", "kalibrace_dB", "teren_bez", "teren_odecet", "teren_LMS", "celkem_bez", "celkem_odecet", "celkem_LMS"])
        print(f"\nNepresna mapa, chyba v mistech terenu [dB]\n{'':26s}{'odecet':>8s}{'LMS':>8s}")
        for nazev, p, d in POKUSY:
            r = [S.rmse((p, d, n, jm)) for jm in ("teren", "celkem") for n in ("bez filtru", "odecet", "LMS")]
            w.writerow([nazev, p, d] + [f"{v:.2f}" for v in r]); print(f"{nazev:26s}{r[1]:8.1f}{r[2]:8.1f}")

    u, z, mapa = priprav(a.data, vybrane, testy[-1], 1)
    v = vstup(u, mapa); e = jadro(v[:, 0], v[:, 1], MU)
    if a.ip:
        import udp_klient
        print(f"\nDeska {a.ip}: posilam {len(v)} vzorku, 1 elevace")
        vystup, cas, op, _ = udp_klient.filtruj(a.ip, v, a.blok)
        spatne = int((vystup[:, 1] != e).sum())
        print(f"shoda:    {'vse stejne jako model' if not spatne else f'NESEDI {spatne} vzorku'}, opakovanych paketu {op}")
        print(f"rychlost: {len(v) / cas:.0f} vzorku/s, elevace za {cas:.1f} s (radar cele mereni kazdych 5 minut)")
        e = vystup[:, 1]
    grafy(u, na_dbz(e, u.shape), z, posuny, {"prosté odečtení": [S.rmse((p, 0, "odecet", "teren")) for p in posuny],
          "LMS": [S.rmse((p, 0, "LMS", "teren")) for p in posuny]}, kam)
    print(f"\nulozeno v results: radar_lms.csv, radar_lms.pdf, radar_posun.pdf")


if __name__ == "__main__":
    main()

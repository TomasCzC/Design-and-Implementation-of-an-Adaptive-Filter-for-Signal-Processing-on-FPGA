"""Co udela zretezeni s kvalitou filtrace.

Plne zretezene jadro prijme vzorek v kazdem taktu, ale chybu e(n) zna az o D taktu
pozdeji. Vahy se pak uci z e(n-D) a x(n-D), tedy algoritmem delayed LMS (DLMS).
Aritmetika je stejna jako v lms_filter_core_opt.vhd, D = 0 je nynejsi jadro.

  python vliv_zretezeni.py                       jen synteticky signal
  python vliv_zretezeni.py --data C:/fpga/radar  i radarova data
"""
import argparse, csv
from pathlib import Path
import numpy as np
from numba import njit
import overeni_lms as o
import radar_lms as r

ZPOZDENI, KROKY = (0, 1, 2, 4, 8, 16, 32), (0.01, 0.05, 0.1, 0.2)


@njit(cache=True)
def dlms(x, d, mu, D):
    M = 16; sat = lambda v, m: max(-m - 1, min(m, v)); e = np.zeros(len(x), np.int64); w = np.zeros(M, np.int64); xs = np.zeros(len(x) + M, np.int64)
    for n in range(len(x)):
        xs[n + M] = sat(x[n], 131071)
    for n in range(len(x)):
        if n > D:                                   # uceni z chyby stare D vzorku
            k = n - 1 - D
            for i in range(M):
                w[i] = sat(((w[i] << 25) + mu * e[k] * xs[k + M - i] + (1 << 24)) >> 25, 16777215)
        a = 0
        for i in range(M):
            a += w[i] * xs[n + M - i]
        e[n] = sat(sat(d[n], 131071) - sat((a + (1 << 22)) >> 23, 131071), 131071)
    return e


def main():
    a = argparse.ArgumentParser(); a.add_argument("--data", type=Path); a = a.parse_args()
    q = lambda v: np.floor(v * o.S + 0.5).astype(np.int64); s, x, d = o.uloha(20000, o.H1); x, d = q(x), q(d); radky = []
    assert np.array_equal(dlms(x, d, 655, 0), o.model_novy(x, d, 655)[:, 1]), "D = 0 musi byt nynejsi jadro"
    print("SNR po filtraci [dB], ustaleny stav\n  D " + "".join(f"   mu={m:<5}" for m in KROKY))
    for D in ZPOZDENI:
        v = []
        for mu in KROKY:
            y = np.mean([o.snr(s[-5000:], dlms(q(x_), q(d_), round(mu * 65536), D)[-5000:] / o.S) for s, x_, d_ in (o.uloha(20000, o.H1, k) for k in range(5))]); v.append(y)
        radky.append([D, *v]); print(f"{D:3d} " + "".join(f"{y:10.1f} " for y in v))
    if a.data:
        casy = r.najdi_mereni(a.data); print("\nRadar, elevace 1, chyba v mistech terenu [dB]\n  D   presna mapa   posun 3 biny"); 
        sady = []
        for c in casy[2:]:
            u, z, m0 = r.priprav(a.data, casy, c, 1); t = r.oblasti(u, z, m0)["teren"]
            sady.append([(r.vstup(u, r.poskod(m0, p, 0)), u.shape, z, t) for p in (0, 3)])
        for j, D in enumerate(ZPOZDENI):
            v = []
            for p in (0, 1):
                ch = np.concatenate([(r.na_dbz(dlms(w[:, 0], w[:, 1], r.MU, D), tvar) - z)[t] for w, tvar, z, t in (q_[p] for q_ in sady)]); v.append(float(np.sqrt(np.mean(ch ** 2))))
            radky[j] += v; print(f"{D:3d}{v[0]:12.2f}{v[1]:14.2f}")
    kam = o.BP / "results"; kam.mkdir(exist_ok=True)
    with open(kam / "vliv_zretezeni.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";"); w.writerow(["zpozdeni D", *(f"SNR, mu {m}" for m in KROKY)] + (["radar presna mapa", "radar posun 3"] if a.data else [])); w.writerows([[x if isinstance(x, int) else f"{x:.2f}" for x in q_] for q_ in radky])
    print("\nulozeno: results/vliv_zretezeni.csv")


if __name__ == "__main__":
    main()

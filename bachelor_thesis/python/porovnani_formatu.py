"""Porovnani ciselnych formatu pro LMS filtr (potlaceni sumu s referenci).

x = referencni sum, d = uzitecny signal + sum po pruchodu cestou h
y = odhad sumu, e = d - y = vycisteny signal
"""
import numpy as np

# ---- nastaveni ulohy --------------------------------------------------
N = 20000            # pocet vzorku
M = 16               # pocet vah
MU = 0.01            # krok uceni
USTALENI = 5000      # SNR se meri z poslednich USTALENI vzorku
SEEDS = range(5)     # opakovani s ruznym sumem
H = np.array([0.6, -0.35, 0.2, 0.1, -0.05])   # cesta sumu (filtr ji ma najit)

# ---- formaty: (cele bity vcetne znamenka, desetinne bity) --------------
# nazev: (data, vahy, zaokrouhleni)
FORMATY = {
    "Q16.16 jako ve VHDL": ((16, 16), (16, 16), "vhdl"),
    "Q16.16 zaokrouhleny": ((16, 16), (16, 16), "round"),
    "Q1.31":               ((1, 31), (1, 31), "round"),
    "data Q1.17, vahy Q1.17": ((1, 17), (1, 17), "round"),
    "data Q1.17, vahy Q2.23": ((1, 17), (2, 23), "round"),
    "data Q1.15, vahy Q1.15": ((1, 15), (1, 15), "round"),
}


def kvantuj(v, fmt, dolu=False):
    """Zaokrouhli na nejblizsi krok formatu a orizni na jeho rozsah."""
    cele, desetinne = fmt
    krok = 2.0 ** -desetinne
    mez = 2.0 ** (cele - 1)
    v = np.floor(v / krok + (0.0 if dolu else 0.5)) * krok
    return np.clip(v, -mez, mez - krok)


def lms(x, d, fmt=None):
    w, hist = np.zeros(M), np.zeros(M)
    e = np.zeros(len(x))
    wmax = 0.0
    if fmt:
        fd, fw, rezim = fmt
        x, d, mu = kvantuj(x, fd), kvantuj(d, fd), kvantuj(MU, (1, 17))
        if rezim == "vhdl":
            mu = kvantuj(MU, (16, 16), dolu=True)
    for n in range(len(x)):
        hist = np.roll(hist, 1)
        hist[0] = x[n]
        if fmt is None:
            e[n] = d[n] - w @ hist
            w = w + MU * e[n] * hist
        elif rezim == "vhdl":            # kazde nasobeni se orizne dolu
            y = np.sum(kvantuj(w * hist, fd, dolu=True))
            e[n] = d[n] - y
            mu_e = kvantuj(mu * e[n], fd, dolu=True)
            w = w + kvantuj(mu_e * hist, fw, dolu=True)
        else:                            # zaokrouhli se az vysledek
            y = kvantuj(w @ hist, fd)
            e[n] = kvantuj(d[n] - y, fd)
            w = kvantuj(w + mu * e[n] * hist, fw)
        wmax = max(wmax, np.max(np.abs(w)))
    return e, wmax


def snr_db(s, vystup):
    return 10 * np.log10(np.sum(s**2) / np.sum((vystup - s) ** 2))


def uloha(seed):
    rng = np.random.default_rng(seed)
    s = 0.3 * np.sin(2 * np.pi * 0.01 * np.arange(N))
    x = rng.uniform(-0.5, 0.5, N)
    return s, x, s + np.convolve(x, H)[:N]


if __name__ == "__main__":
    data = [uloha(k) for k in SEEDS]
    t = slice(-USTALENI, None)
    print(f"SNR pred filtraci: {np.mean([snr_db(s[t], d[t]) for s, x, d in data]):.1f} dB")
    print(f"{'format':26s}{'SNR po [dB]':>12s}{'odchylka od float':>20s}{'max |vaha|':>12s}")
    ref = [lms(x, d)[0] for s, x, d in data]
    for nazev, fmt in {"float (reference)": None, **FORMATY}.items():
        vysl = [lms(x, d, fmt) for s, x, d in data]
        snr = np.mean([snr_db(s[t], e[t]) for (s, _, _), (e, _) in zip(data, vysl)])
        rms = np.sqrt(np.mean([np.mean((e[t] - r[t]) ** 2) for (e, _), r in zip(vysl, ref)]))
        print(f"{nazev:26s}{snr:12.2f}{rms:20.1e}{max(v[1] for v in vysl):12.2f}")

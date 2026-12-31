"""Hledani nejmensich m a n ve formatu Qm.n pro data a vahy LMS filtru.

m = cele bity vcetne znamenka, n = desetinne bity
Kazdy parametr se meni zvlast, ostatni maji velkou rezervu.
"""
import numpy as np
import porovnani_formatu as p

SEEDS = range(3)
REZERVA = (4, 30)      # format, ktery vysledek prakticky neovlivni


def zmer(mu, n_vzorku, h, formaty):
    p.MU, p.N, p.H = mu, n_vzorku, np.array(h)
    data = [p.uloha(k) for k in SEEDS]
    t = slice(-p.USTALENI, None)

    def snr(fmt):
        return np.mean([p.snr_db(s[t], p.lms(x, d, fmt)[0][t]) for s, x, d in data])

    ref = snr(None)
    print(f"\nmu = {mu}, float = {ref:.2f} dB")
    for nazev, fmt in formaty:
        v = snr(fmt)
        print(f"  {nazev:16s}{v:8.2f} dB   rozdil {v - ref:+6.2f} dB")


H1 = [0.6, -0.35, 0.2, 0.1, -0.05]     # nejvetsi vaha 0.6
H2 = [1.2, -0.35, 0.2, 0.1, -0.05]     # nejvetsi vaha 1.2

if __name__ == "__main__":
    print("=== n pro DATA ===")
    f = [(f"data Q2.{n}", ((2, n), REZERVA, "round")) for n in (5, 7, 9, 11, 13, 15, 17)]
    zmer(0.01, 20000, H1, f)
    zmer(0.001, 60000, H1, f)

    print("\n=== n pro VAHY ===")
    f = [(f"vahy Q2.{n}", (REZERVA, (2, n), "round")) for n in (9, 11, 13, 15, 17, 19, 21, 23)]
    zmer(0.01, 20000, H1, f)
    zmer(0.001, 60000, H1, f)

    print("\n=== m pro VAHY (nejvetsi vaha 1.2) ===")
    zmer(0.01, 20000, H2, [(f"vahy Q{m}.23", (REZERVA, (m, 23), "round")) for m in (1, 2, 3)])

    print("\n=== m pro DATA (max |d| asi 1.25) ===")
    zmer(0.01, 20000, H2, [(f"data Q{m}.17", ((m, 17), REZERVA, "round")) for m in (1, 2, 3)])

    print("\n=== kandidati ===")
    k = [("Q2.16 + Q2.23", ((2, 16), (2, 23), "round")),
         ("Q2.14 + Q2.16", ((2, 14), (2, 16), "round")),
         ("Q1.17 + Q2.23", ((1, 17), (2, 23), "round"))]
    zmer(0.01, 20000, H2, k)
    zmer(0.001, 60000, H2, k)

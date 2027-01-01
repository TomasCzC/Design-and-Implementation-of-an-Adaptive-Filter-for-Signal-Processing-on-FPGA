"""Overeni bloku FFT: simulace VHDL proti celociselnemu modelu a proti numpy.fft."""
import sys, tempfile
import numpy as np
import fft_model as f
import overeni_lms as o

o.SOUBORY = [o.SRC / "dsp_constants_and_types.vhd", o.SRC / "fft_block.vhd", o.BP / "verification/tb_fft_block.vhd"]
o.TOP = "tb_fft_block"


def main():
    n, rng = np.arange(f.N), np.random.default_rng(3); S = o.S
    testy = {"jednotkovy impuls": (np.eye(1, f.N, 300)[0], np.zeros(f.N)),
             "sinus 0,3 a 0,01": (0.3 * np.sin(2 * np.pi * 50 * n / f.N), 0.01 * np.sin(2 * np.pi * 200.5 * n / f.N)),
             "sum do +-0,5": tuple(rng.uniform(-0.5, 0.5, (2, f.N))),
             "plny rozsah": tuple(rng.choice([-2.0, 131071 / S], (2, f.N))),
             "konstanta na mezi": (np.full(f.N, -2.0), np.full(f.N, -2.0)),
             "mimo rozsah": tuple(rng.uniform(-9, 9, (2, f.N)))}
    vstup = np.vstack([np.column_stack([np.floor(q * S + 0.5).astype(np.int64) for q in t]) for t in testy.values()])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        prikaz = o.prelozit(tmp); np.savetxt(f"{tmp}/vstup.txt", vstup, "%d"); o.spust(prikaz, tmp)
        v = np.loadtxt(f"{tmp}/vystup.txt", dtype=np.int64, ndmin=2)
    if len(v) != len(vstup):
        sys.exit("CHYBA: simulace nedobehla")
    ok = True; print(f"{'test':20s}{'shoda s modelem':>17s}{'odstup chyby od numpy':>24s}")
    for i, t in enumerate(testy):
        a, b = vstup[i * f.N:(i + 1) * f.N].T; h = v[i * f.N:(i + 1) * f.N]; sedi = np.array_equal(h[:, :2], f.fft(a, b)); ok &= sedi
        a, b = (np.clip(q, -131072, 131071) / S for q in (a, b)); ref = np.fft.fft((a + 1j * b) * (0.5 - 0.5 * np.cos(2 * np.pi * n / f.N))) / f.N
        chyba = (h[:, 0] + 1j * h[:, 1]) / 2 ** 22 - ref
        print(f"{t:20s}{'ano' if sedi else 'NE':>17s}{10 * np.log10(np.sum(np.abs(ref) ** 2) / np.sum(np.abs(chyba) ** 2)):21.1f} dB")
    print(f"vypocet trva {v[:, 2].max()} taktu, {v[:, 2].max() / 25e3:.2f} ms pri 25 MHz")
    if not ok:
        sys.exit("CHYBA: VHDL nesedi s modelem")


if __name__ == "__main__":
    main()

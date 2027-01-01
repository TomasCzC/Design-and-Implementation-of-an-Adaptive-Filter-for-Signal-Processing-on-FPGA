"""Simulace top_level s modelem firmwaru a priprava testu pro desku.

  1) pusti 1500 vzorku pres registry, synchronizaci a filtr a porovna je s modelem
  2) z prvnich vzorku vyrobi ../firmware/test_vektory.h pro test na desce
"""
import subprocess, sys, tempfile
import numpy as np
import fft_model
import overeni_lms as o

N, N_DESKA, MU, FFT_OD = 1500, 256, 655, 300      # FFT_OD je i v model_procesoru.vhd
o.SOUBORY = [o.SRC / f"{s}.vhd" for s in (
    "dsp_constants_and_types", "lms_filter_core_opt", "nlms_filter_core", "rls_filter_core",
    "filter_runner_controller", "metrics_computation_engine", "adaptive_filter_system", "fft_block")]
o.SOUBORY += [o.BP / "verification/model_procesoru.vhd", o.SRC / "top_level.vhd",
              o.BP / "verification/tb_top_firmware.vhd"]
o.TOP = "tb_top_firmware"

def main():
    s, x, d = o.uloha(N, o.H2)
    x, d = (np.floor(q * o.S + 0.5).astype(np.int64) for q in (x, d))
    ref = o.model_novy(x, d, MU)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        prikaz = o.prelozit(tmp)
        with open(f"{tmp}/vstup.txt", "w") as f:
            f.writelines(f"{a} {b}\n" for a, b in zip(x, d))
        o.spust(prikaz, tmp)
        v = np.loadtxt(f"{tmp}/vystup.txt", dtype=np.int64, ndmin=2)
        z = np.loadtxt(f"{tmp}/spektrum.txt", dtype=np.int64, ndmin=2)
    ok = len(v) == N and np.array_equal(v[:, :2], ref)
    spatne = int(np.sum(v[:, 2] != ref[:, 0]))
    print(f"s cekanim na 'hotovo':  {'vse shodne s Pythonem' if ok else 'NESEDI'} ({len(v)} vzorku)")
    print(f"bez cekani (puvodne):   spatne precteno {spatne} z {N} vzorku")
    print(f"vysledek je hotovy za:  {v[:, 3].min()} az {v[:, 3].max()} ns od nastaveni valid")
    u = slice(FFT_OD, FFT_OD + 1024); ok_fft = np.array_equal(z, fft_model.fft(d[u], ref[u, 1]))
    print(f"FFT blok v navrhu:      {'vse shodne s Pythonem' if ok_fft else 'NESEDI'} ({len(z)} binu)")
    if not (ok and ok_fft):
        sys.exit("CHYBA: vysledky nesedi, test_vektory.h se nezmenil")
    with open(o.BP / "firmware/test_vektory.h", "w", newline="\n") as f:
        f.write("/* Vygenerovano skriptem python/overeni_top.py, neupravovat rucne. */\n"
                "#ifndef TEST_VEKTORY_H\n#define TEST_VEKTORY_H\n#include <stdint.h>\n"
                f"#define TEST_N {N_DESKA}\n/* x, d, ocekavane y, ocekavane e (Q16.16) */\n"
                "static const int32_t test_vektory[TEST_N][4] = {\n")
        f.writelines(f"    {{{a}, {b}, {y}, {e}}},\n" for a, b, (y, e) in zip(x[:N_DESKA], d, ref))
        f.write("};\n#endif\n")
    print("zapsano firmware/test_vektory.h")

if __name__ == "__main__":
    main()

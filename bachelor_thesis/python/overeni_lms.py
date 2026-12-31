"""Overeni obou LMS jader: VHDL simulace proti celociselnemu modelu v Pythonu.

Pouziti (Windows):  python overeni_lms.py
Vysledky: ../results/overeni_lms.csv a uceni_lms.png (graf jen s matplotlib)
"""
import csv, os, shutil, subprocess, sys, tempfile
from pathlib import Path
import numpy as np

VIVADO = Path(os.environ.get("VIVADO_BIN", r"C:\AMDDesignTools\2026.1\Vivado\bin"))
BP = Path(__file__).resolve().parent.parent
SRC = BP / "fpga/BAP.srcs/sources_1/new"
SOUBORY = [SRC / "dsp_constants_and_types.vhd", SRC / "lms_filter_core.vhd",
           SRC / "lms_filter_core_opt.vhd", BP / "verification/tb_lms_porovnani.vhd"]
TOP = "tb_lms_porovnani"
S, M = 65536, 16


# ---------------- celociselne modely obou jader ----------------
def orez(v, bity):
    return np.clip(v, -(1 << (bity - 1)), (1 << (bity - 1)) - 1)

def zaokrouhli(v, n):
    return (v + (1 << (n - 1))) >> n

def model_puvodni(x, d, mu):
    """Q16.16, kazdy soucin se orezava dolu (bez saturace, zde nenastane)."""
    w, h, out = np.zeros(M, np.int64), np.zeros(M, np.int64), []
    for a, b in zip(x, d):
        h = np.roll(h, 1); h[0] = a
        y = int(((w * h) >> 16).sum()); e = int(b) - y
        w = w + ((((mu * e) >> 16) * h) >> 16)
        out.append((y, e))
    return np.array(out)

def model_novy(x, d, mu):
    """data Q2.16, vahy Q2.23, zaokrouhleni az na konci."""
    w, h, out = np.zeros(M, np.int64), np.zeros(M, np.int64), []
    for a, b in zip(x, d):
        h = np.roll(h, 1); h[0] = orez(a, 18)
        y = int(orez(zaokrouhli(int((w * h).sum()), 23), 18))
        e = int(orez(int(orez(b, 18)) - y, 18))
        w = orez(zaokrouhli((w << 25) + mu * e * h, 25), 25)
        out.append((y, e))
    return np.array(out)

def model_float(x, d, mu):
    w, h, e = np.zeros(M), np.zeros(M), np.zeros(len(x))
    for n in range(len(x)):
        h = np.roll(h, 1); h[0] = x[n]
        e[n] = d[n] - w @ h
        w = w + mu * e[n] * h
    return e


# ---------------- simulace ----------------
def spust(cmd, cwd):
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, errors="replace")
    if r.returncode or "Error:" in r.stdout or "Failure:" in r.stdout:
        sys.exit(f"CHYBA: {cmd[0]}\n{r.stdout}\n{r.stderr}")

def prelozit(cwd):
    if (VIVADO / "xvhdl.bat").exists():
        spust([VIVADO / "xvhdl.bat", "--2008", *SOUBORY], cwd)
        spust([VIVADO / "xelab.bat", TOP, "-s", "sim"], cwd)
        return [VIVADO / "xsim.bat", "sim", "-R"]
    if shutil.which("ghdl"):
        spust(["ghdl", "-a", "--std=08", *SOUBORY], cwd)
        spust(["ghdl", "-e", "--std=08", TOP], cwd)
        return ["ghdl", "-r", "--std=08", TOP]
    sys.exit("Nenasel jsem Vivado. Nastav promennou VIVADO_BIN na slozku ...\\Vivado\\bin")

def simuluj(prikaz, cwd, x, d, mu):
    vystup = Path(cwd, "vystup.txt")
    vystup.unlink(missing_ok=True)
    with open(Path(cwd, "vstup.txt"), "w") as f:
        f.write(f"{mu}\n" + "".join(f"{a} {b}\n" for a, b in zip(x, d)))
    spust(prikaz, cwd)
    v = np.loadtxt(vystup, dtype=np.int64, ndmin=2)
    assert len(v) == len(x), "simulace nedobehla do konce"
    return v


# ---------------- uloha: potlaceni sumu s referenci ----------------
def uloha(n, h, seed=0):
    rng = np.random.default_rng(seed)
    s = 0.3 * np.sin(2 * np.pi * 0.01 * np.arange(n))
    x = rng.uniform(-0.5, 0.5, n)
    return s, x, s + np.convolve(x, h)[:n]

def snr(s, e):
    return 10 * np.log10(np.sum(s**2) / np.sum((e - s) ** 2))

H1, H2 = [0.6, -0.35, 0.2, 0.1, -0.05], [1.2, -0.35, 0.2, 0.1, -0.05]
TESTY = [("vahy do 0.6, mu 0.01", 5000, H1, 0.01), ("vahy do 0.6, mu 0.002", 20000, H1, 0.002),
         ("vahy do 1.2, mu 0.01", 5000, H2, 0.01), ("vahy do 1.2, mu 0.002", 20000, H2, 0.002)]
KONEC = 2000      # SNR se meri z poslednich KONEC vzorku, kdy uz se filtr z vetsi casti naucil


if __name__ == "__main__":
    vysledky, krivky, ok = [], None, True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        prikaz = prelozit(tmp)

        # 1) nahodna data vcetne hodnot mimo rozsah (kontrola saturace noveho jadra)
        rng = np.random.default_rng(1)
        x, d = rng.integers(-4 * S, 4 * S, (2, 2000))
        v = simuluj(prikaz, tmp, x, d, S // 2)
        shoda = np.array_equal(v[:, 2:4], model_novy(x, d, S // 2))
        ok &= shoda
        print(f"saturace noveho jadra: {'OK' if shoda else 'NESEDI'}\n")

        # 2) potlaceni sumu
        print(f"{'test':24s}{'pred':>7s}{'float':>8s}{'puvodni':>9s}{'nove':>8s}   shoda s Pythonem")
        for nazev, n, h, mu in TESTY:
            s, x, d = uloha(n, h)
            xi, di, mi = (np.floor(q * S + 0.5).astype(np.int64) for q in (x, d, np.array(mu)))
            v = simuluj(prikaz, tmp, xi, di, int(mi))
            sa = np.array_equal(v[:, :2], model_puvodni(xi, di, int(mi)))
            sb = np.array_equal(v[:, 2:4], model_novy(xi, di, int(mi)))
            ok &= sa and sb
            t, ef = slice(-KONEC, None), model_float(x, d, int(mi) / S)
            r = [snr(s[t], q[t]) for q in (d, ef, v[:, 1] / S, v[:, 3] / S)]
            print(f"{nazev:24s}{r[0]:7.2f}{r[1]:8.2f}{r[2]:9.2f}{r[3]:8.2f}   {'OK' if sa and sb else 'NESEDI'}")
            vysledky.append([nazev, n, mu, *[f"{q:.2f}" for q in r], int(v[:, 4].max()), sa, sb])
            if mu == 0.002 and h is H1:
                krivky = [(j, (q - s) ** 2) for j, q in (("float", ef), ("původní Q16.16", v[:, 1] / S),
                                                        ("nové Q2.16 / Q2.23", v[:, 3] / S))]

    out = BP / "results"; out.mkdir(exist_ok=True)
    with open(out / "overeni_lms.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["test", "vzorku", "mu", "SNR pred [dB]", "SNR float [dB]", "SNR puvodni [dB]",
                    "SNR nove [dB]", "taktu na vzorek", "puvodni = Python", "nove = Python"])
        w.writerows(vysledky)
    try:
        import matplotlib; matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(8, 4.5))
        for (j, k), styl in zip(krivky, (dict(color="0.65", lw=5), dict(color="#c44e17", lw=1.8), dict(color="#1a5fb4", lw=1.8))):
            ax.plot(10 * np.log10(np.convolve(k, np.ones(1000) / 1000, "valid")), label=j, **styl)
        ax.set(xlabel="vzorek", ylabel="zbytkový šum [dB]", title="Učení LMS filtru, μ = 0,002 (VHDL simulace)")
        ax.grid(alpha=0.3); ax.legend(); fig.tight_layout(); fig.savefig(out / "uceni_lms.png", dpi=150)
    except ImportError:
        print("(graf preskocen, chybi matplotlib)")
    print("\nVSE V PORADKU" if ok else "\nNECO NESEDI")
    sys.exit(not ok)

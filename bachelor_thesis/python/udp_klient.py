"""Posle zasumeny signal do desky pres UDP a porovna odpoved s modelem v Pythonu.

  python udp_klient.py                      deska 192.168.1.50
  python udp_klient.py --ip 127.0.0.1       simulovana deska na tomto PC
Vystup: souhrn na obrazovce a hodnoty x, d, y, e v Q16.16 v souboru
  ../results/udp_deska.csv, u simulovane desky udp_simulace.csv
"""
import argparse, socket, struct, sys, time
import numpy as np
import overeni_lms as o

PORT, FLAG_RESET, FLAG_CHYBA, MU = 50000, 1, 0x8000, 655
ALGORITMY = ("LMS", "NLMS", "RLS", "?")


def posli(s, cil, seq, blok, flags, pokusu=5):
    """Posle jeden blok dvojic (x, d). Pri ztrate posle stejny paket znovu."""
    zprava = struct.pack(">4sIHH", b"FPGA", seq, len(blok), flags) + blok.astype(">i4").tobytes()
    for pokus in range(pokusu):
        s.sendto(zprava, cil)
        konec = time.perf_counter() + 0.5
        while (zbyva := konec - time.perf_counter()) > 0:
            s.settimeout(zbyva)
            try:
                data, _ = s.recvfrom(2048)
            except (socket.timeout, ConnectionResetError):   # Windows hlasi zavreny port takto
                break
            if len(data) != len(zprava):
                continue
            magic, rseq, n, rf = struct.unpack(">4sIHH", data[:12])
            if magic == b"FPGO" and rseq == seq and n == len(blok):
                return np.frombuffer(data[12:], ">i4").reshape(-1, 2).astype(np.int64), rf, pokus
    sys.exit(f"CHYBA: blok {seq}, deska {cil[0]} neodpovida. Postup je v LABORATOR.md.")


def filtruj(ip, vstup, blok=64, postup=None):
    """Vynuluje filtr na desce a posle vsechny dvojice (x, d) v Q16.16.
    Vraci (y, e), cas v sekundach, pocet opakovani a pocet paketu.
    postup(hotovo) se vola po kazdem paketu, pouziva ho radar_gui.py."""
    vystup, opakovani = [], 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        t0 = time.perf_counter()
        for seq, i in enumerate(range(0, len(vstup), blok)):
            r, rf, op = posli(sock, (ip, PORT), seq, vstup[i:i + blok], FLAG_RESET if seq == 0 else 0)
            if seq == 0 and (rf & 7):
                sys.exit(f"CHYBA: na desce je {ALGORITMY[rf & 3]}, zmrazeno {rf >> 2 & 1}. Prepni SW0, SW1 a SW2 dolu.")
            if rf & FLAG_CHYBA:
                sys.exit(f"CHYBA: filtr v bloku {seq} neodpovedel")
            vystup.append(r)
            opakovani += op
            if postup:
                postup(min(i + blok, len(vstup)))
        cas = time.perf_counter() - t0
    return np.vstack(vystup), cas, opakovani, seq + 1


def snr(cisty, odhad):
    return 10 * np.log10(np.sum(cisty ** 2) / np.sum((cisty - odhad) ** 2))


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--ip", default="192.168.1.50")
    a.add_argument("--vzorku", type=int, default=20000)
    a.add_argument("--blok", type=int, default=64, help="dvojic v paketu, 1 az 182")
    a = a.parse_args()
    if not 1 <= a.blok <= 182 or a.vzorku < 1:
        sys.exit("CHYBA: --blok musi byt 1 az 182, --vzorku aspon 1")

    s, x, d = o.uloha(a.vzorku, o.H2)
    vstup = np.column_stack([np.floor(q * o.S + 0.5).astype(np.int64) for q in (x, d)])
    vystup, cas, opakovani, paketu = filtruj(a.ip, vstup, a.blok)
    spatne = int(np.any(vystup != o.model_novy(vstup[:, 0], vstup[:, 1], MU), axis=1).sum())

    o.BP.joinpath("results").mkdir(exist_ok=True)
    soubor = "udp_simulace.csv" if a.ip.startswith("127.") else "udp_deska.csv"
    np.savetxt(o.BP / "results" / soubor, np.hstack([vstup, vystup]), "%d", ",", header="x,d,y,e", comments="")
    k = max(0, a.vzorku - 2000)
    print(f"vzorku:      {a.vzorku}, opakovanych paketu {opakovani}")
    print(f"shoda:       {'vse stejne jako Python' if not spatne else f'NESEDI {spatne} vzorku'}")
    print(f"rychlost:    {a.vzorku / cas:.0f} vzorku/s, {1e3 * cas / paketu:.2f} ms na paket")
    print(f"ulozeno:     results/{soubor}")
    print(f"SNR:         {snr(s[k:], d[k:]):.2f} dB pred, {snr(s[k:], vystup[k:, 1] / o.S):.2f} dB po filtraci")
    if spatne:
        sys.exit(1)


if __name__ == "__main__":
    main()

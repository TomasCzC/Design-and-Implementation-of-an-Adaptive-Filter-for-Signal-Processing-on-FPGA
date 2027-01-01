"""Posle zasumeny signal do desky pres UDP a porovna odpoved s modelem v Pythonu.

  python udp_klient.py                      deska 192.168.1.50
  python udp_klient.py --ip 127.0.0.1       simulovana deska na tomto PC
Vystup: souhrn na obrazovce a hodnoty x, d, y, e v Q16.16 v souboru
  ../results/udp_deska.csv, u simulovane desky udp_simulace.csv
"""
import argparse, socket, struct, sys, time
import numpy as np
import fft_model
import overeni_lms as o

PORT, FLAG_RESET, FLAG_CHYBA, MU = 50000, 1, 0x8000, 655
FLAG_FFT, FLAG_FFT_XY, FLAG_FFT_CTENI, FLAG_FFT_NENI = 2, 4, 8, 0x4000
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


def filtruj(ip, vstup, blok=64, postup=None, spektrum=None):
    """Vynuluje filtr na desce a posle vsechny dvojice (x, d) v Q16.16.
    Vraci (y, e), cas v sekundach, pocet opakovani a pocet paketu.
    postup(hotovo) se vola po kazdem paketu, pouziva ho aplikace.
    spektrum je slovnik: spektrum["xy"] voli signaly x, y misto d, e. Funkce do nej ulozi
    "od" (prvni vzorek) a "z" (1024 x 2 cisel z FFT bloku, None kdyz ho bitstream nema)."""
    vystup, opakovani = [], 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        t0 = time.perf_counter()
        od = (len(vstup) - 1024) // blok * blok if spektrum is not None and len(vstup) >= 1024 else -1
        for seq, i in enumerate(range(0, len(vstup), blok)):
            vlajky = (FLAG_RESET if seq == 0 else 0) | (FLAG_FFT | (FLAG_FFT_XY if spektrum["xy"] else 0) if i == od else 0)
            r, rf, op = posli(sock, (ip, PORT), seq, vstup[i:i + blok], vlajky)
            if seq == 0 and (rf & 7):
                sys.exit(f"CHYBA: na desce je {ALGORITMY[rf & 3]}, zmrazeno {rf >> 2 & 1}. Prepni SW0, SW1 a SW2 dolu.")
            if rf & FLAG_CHYBA:
                sys.exit(f"CHYBA: filtr v bloku {seq} neodpovedel")
            vystup.append(r)
            opakovani += op
            if postup:
                postup(min(i + blok, len(vstup)))
        cas = time.perf_counter() - t0
        if od >= 0:
            spektrum.update(od=od, z=cti_spektrum(sock, ip, seq + 1))
    return np.vstack(vystup), cas, opakovani, seq + 1


def cti_spektrum(sock, ip, seq):
    """Precte 1024 binu po 128. Vraci None, kdyz spektrum neni hotove ani po 20 pokusech."""
    casti, k, pokus = [], 0, 0
    while k < 1024:
        biny = np.arange(k, k + 128)
        r, rf, _ = posli(sock, (ip, PORT), seq, np.column_stack([biny, biny]), FLAG_FFT_CTENI); seq += 1
        if rf & FLAG_FFT_NENI:
            pokus += 1
            if pokus == 20:
                return None
            time.sleep(0.002); continue
        casti.append(r); k += 128
    return np.vstack(casti)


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
    spektrum = {"xy": False}
    vystup, cas, opakovani, paketu = filtruj(a.ip, vstup, a.blok, spektrum=spektrum)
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
    z = spektrum.get("z")
    if z is not None:
        u = slice(spektrum["od"], spektrum["od"] + 1024); rozdil = int((z != fft_model.fft(vstup[u, 1], vystup[u, 1])).sum())
    print(f"FFT blok:    {'v desce neni nebo nestihl odpovedet' if z is None else 'vse stejne jako model' if not rozdil else f'NESEDI {rozdil} hodnot'}")
    if spatne or z is None or rozdil:
        sys.exit(1)


if __name__ == "__main__":
    main()

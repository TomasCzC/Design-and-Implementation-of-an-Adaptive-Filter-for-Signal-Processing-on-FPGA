"""Nahrada desky na PC: odpovida na UDP stejne jako firmware/radar_udp.c.

  python simulovana_deska.py              ukonci se Ctrl+C
  python simulovana_deska.py --ztrata 20  zahodi kazdou 20. odpoved
"""
import argparse, socket, struct
import numpy as np
import fft_model

M, MU, PORT, MAX = 16, 655, 50000, 182


class Filtr:
    """Data Q2.16, vahy Q2.23, stejne vypocty jako lms_filter_core_opt.vhd."""
    def __init__(self):
        self.w, self.h = [0] * M, [0] * M

    def krok(self, x, d):
        sat = lambda v, b: max(-(1 << b - 1), min((1 << b - 1) - 1, v))
        self.h = [sat(x, 18)] + self.h[:-1]
        y = sat((sum(a * b for a, b in zip(self.w, self.h)) + (1 << 22)) >> 23, 18)
        e = sat(sat(d, 18) - y, 18)
        self.w = [sat(((a << 25) + MU * e * b + (1 << 24)) >> 25, 25) for a, b in zip(self.w, self.h)]
        return y, e


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--ztrata", type=int, default=0)
    ztrata = a.parse_args().ztrata
    filtr, posledni, odpoved, n = Filtr(), None, b"", 0
    sber, zdroj, spektrum = None, 0, None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", PORT))
        s.settimeout(0.5)                       # aby na Windows fungovalo Ctrl+C
        print(f"Simulovana deska na 127.0.0.1:{PORT}, konec Ctrl+C")
        while True:
            try:
                data, kdo = s.recvfrom(2048)
            except (socket.timeout, ConnectionResetError):
                continue
            if len(data) < 12:
                continue
            magic, seq, pocet, flags = struct.unpack(">4sIHH", data[:12])
            if magic != b"FPGA" or not 1 <= pocet <= MAX or len(data) < 12 + 8 * pocet:
                continue
            if flags & 1 or seq != posledni:
                vlajky = 0
                if flags & 1:
                    filtr = Filtr()
                if flags & 2:
                    sber, zdroj, spektrum = [], flags >> 2 & 1, None
                xd = np.frombuffer(data[12:12 + 8 * pocet], ">i4").reshape(-1, 2).tolist()
                if flags & 8:                   # cteni spektra, x je cislo binu
                    vlajky = 0x4000 if spektrum is None else 0
                    ye = np.zeros((pocet, 2), ">i4") if vlajky else spektrum[[x % 1024 for x, _ in xd]].astype(">i4")
                else:
                    ye = np.array([filtr.krok(x, d) for x, d in xd], ">i4")
                    if sber is not None:
                        sber += [(x, y) if zdroj else (d, e) for (x, d), (y, e) in zip(xd, ye.tolist())]
                        if len(sber) >= 1024:
                            spektrum, sber = fft_model.fft(*np.array(sber[:1024]).T), None
                odpoved, posledni = struct.pack(">4sIHH", b"FPGO", seq, pocet, vlajky) + ye.tobytes(), seq
            n += 1
            if not (ztrata and n % ztrata == 0):
                s.sendto(odpoved, kdo)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("konec")

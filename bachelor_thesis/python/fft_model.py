"""Celociselny model bloku fft_block.vhd a prepocet jeho vysledku na spektrum."""
import numpy as np

N, LOG_N = 1024, 10
_u = 2 * np.pi * np.arange(N) / N
_q = lambda r: np.floor(r * 65536 + 0.5).astype(np.int64)
OKNO, W_RE, W_IM = _q(0.5 - 0.5 * np.cos(_u)), _q(np.cos(_u[:N // 2])), _q(-np.sin(_u[:N // 2]))
OBRACENE = np.array([int(f"{i:010b}"[::-1], 2) for i in range(N)])


def fft(a, b):
    """a, b: 1024 vzorku v Q2.16. Vraci 1024 x 2 cisel v Q3.22, tedy DFT(a + jb) / 1024."""
    z = [(np.clip(np.asarray(v, np.int64), -131072, 131071) * OKNO + 512 >> 10)[OBRACENE] for v in (a, b)]
    for s in range(LOG_N):
        k = np.arange(N // 2); h = (k >> s << s + 1) | (k & (1 << s) - 1); d = h | 1 << s
        w = (k & (1 << s) - 1) << LOG_N - 1 - s; (re, im), wr, wi = z, W_RE[w], W_IM[w]
        pr, pi = re[d] * wr - im[d] * wi, re[d] * wi + im[d] * wr
        for v, p in ((re, pr), (im, pi)):
            t = v[h] << 16; v[h], v[d] = t + p + 65536 >> 17, t - p + 65536 >> 17
    return np.column_stack(z)


def spektra(v):
    """Oddeli oba realne signaly. Vraci dve jednostranna amplitudova spektra (bin 0 az 511),
    sinus o amplitude A uprostred binu da hodnotu A."""
    z = (v[:, 0] + 1j * v[:, 1]) / 2 ** 22; zk = np.conj(np.roll(z[::-1], 1))
    return tuple(4 * np.abs(q)[:N // 2] / 2 for q in (z + zk, z - zk))         # 4 = jednostranne 2x a zisk okna 0,5

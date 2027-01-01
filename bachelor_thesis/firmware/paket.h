#ifndef PAKET_H
#define PAKET_H
/*
 * Aplikacni protokol PC <-> deska (UDP, port 50000).
 *
 *   MAGIC  4 B   "FPGA", v odpovedi "FPGO"
 *   SEQ    4 B   poradove cislo, odpoved ho opakuje
 *   COUNT  2 B   pocet dvojic vzorku (1 az 182)
 *   FLAGS  2 B   dotaz: bit 0 = pred blokem vynulovat filtr
 *                       bit 1 = od tohoto bloku sbirat 1024 vzorku pro spektrum
 *                       bit 2 = spektrum signalu x a y (jinak d a e)
 *                       bit 3 = cteni spektra: x je cislo binu, odpoved (re, im) v Q3.22
 *                odpoved: bity 1:0 algoritmus, bit 2 zmrazene vahy, bit 14 spektrum neni hotove, bit 15 chyba filtru
 *   dale COUNT dvojic (x, d), v odpovedi (y, e), kazda hodnota 4 B v Q16.16
 *
 * Vsechna cisla jdou po siti od nejvyznamnejsiho bajtu.
 * Kdyz se odpoved ztrati, PC posle stejny paket znovu. Stejne SEQ se podruhe
 * nepocita, jen se zopakuje ulozena odpoved. Vahy filtru tak zustanou spravne.
 */
#include <stdint.h>
#include "filter_regs.h"

#define UDP_PORT       50000U
#define MAGIC_DOTAZ    0x46504741U
#define MAGIC_ODPOVED  0x4650474FU
#define HLAVICKA       12U
#define MAX_VZORKU     182U
#define MAX_PAKET      (HLAVICKA + 8U * MAX_VZORKU)

#define FLAG_RESET     0x0001U
#define FLAG_FFT       0x0002U
#define FLAG_FFT_XY    0x0004U
#define FLAG_FFT_CTENI 0x0008U
#define FLAG_FFT_NENI  0x4000U
#define FLAG_CHYBA     0x8000U

static uint32_t cti32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}

static uint32_t cti16(const uint8_t *p)
{
    return ((uint32_t)p[0] << 8) | p[1];
}

static void pis32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 24);
    p[1] = (uint8_t)(v >> 16);
    p[2] = (uint8_t)(v >> 8);
    p[3] = (uint8_t)v;
}

static void pis16(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 8);
    p[1] = (uint8_t)v;
}

/* Zpracuje dotaz delky n bajtu a do tx pripravi odpoved.
 * Vraci delku odpovedi, nebo 0, kdyz paket neni platny. */
static uint32_t zpracuj_paket(const uint8_t *rx, uint32_t n, uint8_t *tx)
{
    static uint32_t posledni_seq, posledni_delka;
    uint32_t seq, count, flags, dotaz, i, st, delka;
    int32_t y, e;

    if (n < HLAVICKA || cti32(rx) != MAGIC_DOTAZ)
        return 0;
    seq   = cti32(rx + 4);
    count = cti16(rx + 8);
    flags = cti16(rx + 10);
    delka = HLAVICKA + 8U * count;
    if (count == 0U || count > MAX_VZORKU || n < delka)
        return 0;

    if (!(flags & FLAG_RESET) && posledni_delka != 0U && seq == posledni_seq)
        return posledni_delka;               /* opakovany dotaz: odpoved je jeste v tx */

    st    = Xil_In32(STATUS_ADDR);
    dotaz = flags;
    flags = ((dotaz & FLAG_RESET) && filter_reset() != 0) ? FLAG_CHYBA : 0U;
    if (dotaz & FLAG_FFT)
        fft_start((dotaz & FLAG_FFT_XY) != 0U);
    flags |= STATUS_ALG(st) | (STATUS_FREEZE(st) << 2);

    for (i = 0; i < count; i++) {
        const uint8_t *vstup = rx + HLAVICKA + 8U * i;
        uint8_t *vystup = tx + HLAVICKA + 8U * i;

        y = 0;
        e = 0;
        if (dotaz & FLAG_FFT_CTENI) {
            if (fft_cti(cti32(vstup), &y, &e) != 0)
                flags |= FLAG_FFT_NENI;
        } else if (!(flags & FLAG_CHYBA) &&
            filter_sample((int32_t)cti32(vstup), (int32_t)cti32(vstup + 4), &y, &e) != 0)
            flags |= FLAG_CHYBA;
        pis32(vystup, (uint32_t)y);
        pis32(vystup + 4, (uint32_t)e);
    }
    pis32(tx, MAGIC_ODPOVED);
    pis32(tx + 4, seq);
    pis16(tx + 8, count);
    pis16(tx + 10, flags);
    posledni_seq = seq;
    posledni_delka = delka;
    return delka;
}
#endif

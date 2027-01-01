#ifndef FILTER_REGS_H
#define FILTER_REGS_H
/*
 * Pristup k LMS filtru pres registry AXI GPIO.
 * Adresy odpovidaji Address Editoru ve Vivadu (genesys2_radar_filter.bd).
 */
#include <stdint.h>
#include "xil_io.h"

#define CONTROL_BASEADDR   0x40010000U
#define D_SAMPLE_BASEADDR  0x40020000U
#define E_RESULT_BASEADDR  0x40030000U
#define X_SAMPLE_BASEADDR  0x40040000U
#define Y_RESULT_BASEADDR  0x40050000U
#define STATUS_ADDR        (CONTROL_BASEADDR + 0x8U)   /* kanal 2 */

#define CTRL_VALID         0x1U
#define CTRL_INIT_WEIGHTS  0x2U
#define CTRL_FFT_START     0x8U                        /* zacni sbirat 1024 vzorku */
#define CTRL_FFT_XY        0x10U                       /* spektrum x a y misto d a e */
#define CTRL_FFT_CTENI     0x20U                       /* v registrech y, e je spektrum */
#define CTRL_FFT_BIN(k)    ((uint32_t)(k) << 16)
#define STATUS_COUNT       0xFFFFU                     /* pocet hotovych vzorku */
#define STATUS_ALG(s)      (((s) >> 16) & 3U)          /* 0 LMS, 1 NLMS, 2 RLS */
#define STATUS_FREEZE(s)   (((s) >> 18) & 1U)

#define STATUS_FFT(s)      (((s) >> 19) & 1U)          /* spektrum je hotove */
#define STATUS_FFT_BIN(s)  (((s) >> 20) & 0x3FFU)

#define FFT_N              1024U
#define FILTER_TAPS        16
#define FILTER_TIMEOUT     100000U

/* Volba zdroje spektra zustava v ridicim registru i pri zpracovani vzorku. */
static uint32_t fft_zdroj;

/* Zpracuje jeden vzorek. Vraci 0, nebo -1, kdyz filtr neodpovi. */
static int filter_sample(int32_t x, int32_t d, int32_t *y, int32_t *e)
{
    uint32_t pred = Xil_In32(STATUS_ADDR) & STATUS_COUNT;
    uint32_t i;

    Xil_Out32(X_SAMPLE_BASEADDR, (uint32_t)x);
    Xil_Out32(D_SAMPLE_BASEADDR, (uint32_t)d);
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj | CTRL_VALID);
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj);

    for (i = 0; i < FILTER_TIMEOUT; i++) {
        if ((Xil_In32(STATUS_ADDR) & STATUS_COUNT) != pred) {
            *y = (int32_t)Xil_In32(Y_RESULT_BASEADDR);
            *e = (int32_t)Xil_In32(E_RESULT_BASEADDR);
            return 0;
        }
    }
    return -1;
}

/* Vynuluje vahy a nulovymi vzorky vyprazdni historii vstupu. */
static int filter_reset(void)
{
    int32_t y, e;
    int i;

    Xil_Out32(CONTROL_BASEADDR, fft_zdroj | CTRL_INIT_WEIGHTS);
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj);
    for (i = 0; i < FILTER_TAPS; i++) {
        if (filter_sample(0, 0, &y, &e) != 0)
            return -1;
    }
    return 0;
}

/* Spusti sber 1024 vzorku pro spektrum. xy = 0: signaly d a e, 1: x a y. */
static void fft_start(int xy)
{
    fft_zdroj = xy ? CTRL_FFT_XY : 0U;
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj);
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj | CTRL_FFT_START);
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj);
}

/* Precte jeden bin spektra v Q3.22. Vraci 0, nebo -1, kdyz spektrum neni hotove. */
static int fft_cti(uint32_t bin, int32_t *re, int32_t *im)
{
    uint32_t i, st;

    if (bin >= FFT_N || !STATUS_FFT(Xil_In32(STATUS_ADDR)))
        return -1;
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj | CTRL_FFT_CTENI | CTRL_FFT_BIN(bin));
    for (i = 0; i < FILTER_TIMEOUT; i++) {
        st = Xil_In32(STATUS_ADDR);
        if (STATUS_FFT_BIN(st) == bin) {
            *re = (int32_t)Xil_In32(Y_RESULT_BASEADDR);
            *im = (int32_t)Xil_In32(E_RESULT_BASEADDR);
            Xil_Out32(CONTROL_BASEADDR, fft_zdroj);
            return 0;
        }
    }
    Xil_Out32(CONTROL_BASEADDR, fft_zdroj);
    return -1;
}
#endif

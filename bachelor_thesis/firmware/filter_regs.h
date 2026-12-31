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
#define STATUS_COUNT       0xFFFFU                     /* pocet hotovych vzorku */
#define STATUS_ALG(s)      (((s) >> 16) & 3U)          /* 0 LMS, 1 NLMS, 2 RLS */
#define STATUS_FREEZE(s)   (((s) >> 18) & 1U)

#define FILTER_TAPS        16
#define FILTER_TIMEOUT     100000U

/* Zpracuje jeden vzorek. Vraci 0, nebo -1, kdyz filtr neodpovi. */
static int filter_sample(int32_t x, int32_t d, int32_t *y, int32_t *e)
{
    uint32_t pred = Xil_In32(STATUS_ADDR) & STATUS_COUNT;
    uint32_t i;

    Xil_Out32(X_SAMPLE_BASEADDR, (uint32_t)x);
    Xil_Out32(D_SAMPLE_BASEADDR, (uint32_t)d);
    Xil_Out32(CONTROL_BASEADDR, CTRL_VALID);
    Xil_Out32(CONTROL_BASEADDR, 0U);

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

    Xil_Out32(CONTROL_BASEADDR, CTRL_INIT_WEIGHTS);
    Xil_Out32(CONTROL_BASEADDR, 0U);
    for (i = 0; i < FILTER_TAPS; i++) {
        if (filter_sample(0, 0, &y, &e) != 0)
            return -1;
    }
    return 0;
}
#endif

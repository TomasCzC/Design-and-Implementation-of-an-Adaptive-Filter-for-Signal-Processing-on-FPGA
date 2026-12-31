/*
 * Test LMS filtru na desce bez Ethernetu (vypis pres USB UART).
 * Porovna filtr s hodnotami z Pythonu a VHDL simulace (test_vektory.h).
 */
#include "xil_printf.h"
#include "filter_regs.h"
#include "test_vektory.h"

int main(void)
{
    int kolo, i, chyby;
    int32_t y, e;
    uint32_t st;

    xil_printf("\r\n=== Test LMS filtru ===\r\n");
    xil_printf("Program bezi v pameti: %s\r\n",
               (uintptr_t)&main >= 0x80000000U ? "DDR3" : "BRAM");

    st = Xil_In32(STATUS_ADDR);
    xil_printf("Algoritmus: %d (0 = LMS), zmrazeno: %d\r\n",
               (int)STATUS_ALG(st), (int)STATUS_FREEZE(st));
    if (STATUS_ALG(st) != 0U || STATUS_FREEZE(st) != 0U) {
        xil_printf("CHYBA: prepni SW0, SW1 a SW2 dolu a spust test znovu\r\n");
        return -1;
    }

    for (kolo = 1; kolo <= 3; kolo++) {
        if (filter_reset() != 0) {
            xil_printf("CHYBA: filtr neodpovida\r\n");
            return -1;
        }
        chyby = 0;
        for (i = 0; i < TEST_N; i++) {
            if (filter_sample(test_vektory[i][0], test_vektory[i][1], &y, &e) != 0) {
                xil_printf("CHYBA: filtr neodpovida, vzorek %d\r\n", i);
                return -1;
            }
            if (y != test_vektory[i][2] || e != test_vektory[i][3]) {
                if (chyby < 5)
                    xil_printf("vzorek %d: y=%d (ma byt %d) e=%d (ma byt %d)\r\n", i,
                               (int)y, (int)test_vektory[i][2], (int)e, (int)test_vektory[i][3]);
                chyby++;
            }
        }
        xil_printf("Kolo %d: %d vzorku, %d chyb\r\n", kolo, TEST_N, chyby);
        if (chyby != 0) {
            xil_printf("NESEDI\r\n");
            return -1;
        }
    }
    xil_printf("VSE V PORADKU, deska pocita stejne jako Python\r\n");
    return 0;
}

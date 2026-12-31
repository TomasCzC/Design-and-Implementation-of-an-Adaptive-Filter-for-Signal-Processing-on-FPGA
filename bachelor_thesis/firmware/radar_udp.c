/*
 * Ethernetovy program pro MicroBlaze: prijme blok vzorku pres UDP,
 * prozene ho filtrem v FPGA a vysledek posle zpet.
 *
 * Deska: 192.168.1.50, port 50000 (pevna adresa, bez DHCP)
 *
 * Klavesy v terminalu (115200 Bd):
 *   0 az 4  zpozdeni hodin RGMII v PHY: 0 podle desky, 1 RX, 2 TX, 3 RX i TX, 4 zadne
 *   s       vypis pocitadel
 */
#include <string.h>
#include "xparameters.h"
#include "xil_cache.h"
#include "xuartlite_l.h"
#include "lwip/init.h"
#include "lwip/udp.h"
#include "lwip/etharp.h"
#include "netif/xadapter.h"
#include "netif/xaxiemacif.h"

#include "phy_rtl8211e.h"
#include "paket.h"

#define MAC_BASEADDR   0x40C00000U
#define UART_BASEADDR  0x40600000U
#define KROKU_KONTROLY 500000U           /* jak casto se kontroluje linka */

void lwip_init(void);

static struct netif sit;
static uint8_t rx_buf[MAX_PAKET], tx_buf[MAX_PAKET];
static uint32_t prijato, odeslano, zahozeno;

static void prijem(void *arg, struct udp_pcb *pcb, struct pbuf *p,
                   const ip_addr_t *adresa, u16_t port)
{
    uint32_t n, delka = 0;
    struct pbuf *q;

    (void)arg;
    if (p == NULL)
        return;
    prijato++;
    n = p->tot_len;
    if (n <= sizeof rx_buf) {
        pbuf_copy_partial(p, rx_buf, (u16_t)n, 0);
        delka = zpracuj_paket(rx_buf, n, tx_buf);
    }
    pbuf_free(p);
    if (delka == 0U) {
        zahozeno++;
        return;
    }
    q = pbuf_alloc(PBUF_TRANSPORT, (u16_t)delka, PBUF_RAM);
    if (q == NULL) {
        zahozeno++;
        return;
    }
    pbuf_take(q, tx_buf, (u16_t)delka);
    if (udp_sendto(pcb, q, adresa, port) == ERR_OK)
        odeslano++;
    pbuf_free(q);
}

static void vypis(void)
{
    xil_printf("ramce: prijate %d, s chybou CRC %d, odeslane %d | "
               "UDP: prijate %d, odpovedi %d, zahozene %d\r\n",
               (int)Xil_In32(MAC_BASEADDR + XAE_RXFL_OFFSET),
               (int)Xil_In32(MAC_BASEADDR + XAE_RXFCSERL_OFFSET),
               (int)Xil_In32(MAC_BASEADDR + XAE_TXFL_OFFSET),
               (int)prijato, (int)odeslano, (int)zahozeno);
}

int main(void)
{
    static const char *nazev[] = { "podle desky", "RX", "TX", "RX i TX", "zadne" };
    unsigned char mac_adresa[] = { 0x00, 0x0A, 0x35, 0x01, 0x02, 0x03 };
    ip_addr_t ip, maska, brana;
    xaxiemacif_s *port;
    XAxiEthernet *mac;
    struct udp_pcb *pcb;
    uint32_t krok = 0;
    int phy, rychlost, linka = 0;
    u16 id1, id2;

    Xil_ICacheEnable();
    Xil_DCacheEnable();
    xil_printf("\r\n=== LMS filtr pres Ethernet ===\r\n");

    phy_reset();
    lwip_init();
    IP4_ADDR(&ip, 192, 168, 1, 50);
    IP4_ADDR(&maska, 255, 255, 255, 0);
    IP4_ADDR(&brana, 192, 168, 1, 1);
    xil_printf("(dalsi dva radky od AMD o Marvell/TI a rychlosti 0 jsou v poradku)\r\n");
    if (xemac_add(&sit, &ip, &maska, &brana, mac_adresa, MAC_BASEADDR) == NULL) {
        xil_printf("CHYBA 1: jadro AXI Ethernet se nespustilo\r\n");
        return -1;
    }
    port = (xaxiemacif_s *)((struct xemac_s *)sit.state)->state;
    mac  = &port->axi_ethernet;

    phy = phy_najdi(mac);
    if (phy < 0) {
        xil_printf("CHYBA 2: PHY RTL8211E neodpovida na MDIO\r\n");
        return -1;
    }
    XAxiEthernet_PhyRead(mac, (u32)phy, PHY_ID1, &id1);
    XAxiEthernet_PhyRead(mac, (u32)phy, PHY_ID2, &id2);
    xil_printf("PHY na adrese %d, ID %x %x\r\n", phy, id1, id2);

    netif_set_default(&sit);
    netif_set_up(&sit);

    pcb = udp_new();
    if (pcb == NULL || udp_bind(pcb, IP_ADDR_ANY, UDP_PORT) != ERR_OK) {
        xil_printf("CHYBA 3: UDP port se neotevrel\r\n");
        return -1;
    }
    udp_recv(pcb, prijem, NULL);
    xil_printf("Cekam na 192.168.1.50:%d. Klavesy 0-4 zpozdeni RGMII, s pocitadla\r\n",
               (int)UDP_PORT);

    while (1) {
        xemacif_input(&sit);

        if (++krok >= KROKU_KONTROLY) {
            krok = 0;
            rychlost = phy_linka(mac, (u32)phy);
            if (rychlost != linka) {
                linka = rychlost;
                if (linka != 0) {
                    XAxiEthernet_SetOperatingSpeed(mac, (u16)linka);
                    port->eth_link_status = ETH_LINK_UP;
                    usleep(10000);
                    etharp_gratuitous(&sit);
                    xil_printf("Linka %d Mb/s\r\n", linka);
                } else {
                    xil_printf("Linka odpojena\r\n");
                }
            }
        }

        if (!XUartLite_IsReceiveEmpty(UART_BASEADDR)) {
            u8 k = XUartLite_RecvByte(UART_BASEADDR);
            if (k >= '0' && k <= '4') {
                phy_zpozdeni(mac, (u32)phy, k - '0');
                xil_printf("Zpozdeni RGMII v PHY: %s\r\n", nazev[k - '0']);
            }
            vypis();
        }
    }
}

#ifndef PHY_RTL8211E_H
#define PHY_RTL8211E_H
/*
 * Obsluha ethernetoveho obvodu RTL8211E-VL na desce Genesys 2.
 *
 * Knihovna lwIP od AMD zna jen obvody Marvell a TI. U RTL8211E vrati rychlost 0,
 * proto se tady rychlost zjisti a do jadra AXI Ethernet nastavi rucne.
 */
#include "xaxiethernet.h"
#include "xil_io.h"
#include "xil_printf.h"
#include "sleep.h"

#define PHY_RESET_REG    0x40000000U     /* AXI GPIO phy_reset_gpio, 0 = PHY v resetu */

#define PHY_BMCR         0U
#define PHY_ID1          2U
#define PHY_ID2          3U
#define PHY_PHYSR        17U             /* 15:14 rychlost, 13 plny duplex, 10 linka */
#define PHY_CFG          28U             /* strana 0xA4: 13 vnutit, 12 RXDLY, 11 TXDLY */
#define PHY_EXT_STRANA   30U
#define PHY_STRANA       31U

/* Nastaveni zpozdeni hodin RGMII o 2 ns uvnitr PHY */
#define ZP_PODLE_DESKY   0
#define ZP_RX            1
#define ZP_TX            2
#define ZP_RX_TX         3
#define ZP_ZADNE         4

static void phy_reset(void)
{
    Xil_Out32(PHY_RESET_REG + 4U, 0U);   /* vystup */
    Xil_Out32(PHY_RESET_REG, 0U);
    usleep(20000);
    Xil_Out32(PHY_RESET_REG, 1U);
    usleep(150000);
}

static int phy_najdi(XAxiEthernet *mac)
{
    uint32_t a;
    u16 id;

    for (a = 1; a < 32; a++) {
        XAxiEthernet_PhyRead(mac, a, PHY_ID1, &id);
        if (id == 0x001CU)               /* Realtek */
            return (int)a;
    }
    return -1;
}

static void phy_zpozdeni(XAxiEthernet *mac, uint32_t a, int volba)
{
    static const u16 bity[] = { 0x0000, 0x3000, 0x2800, 0x3800, 0x2000 };
    u16 v;

    XAxiEthernet_PhyWrite(mac, a, PHY_STRANA, 7);
    XAxiEthernet_PhyWrite(mac, a, PHY_EXT_STRANA, 0xA4);
    XAxiEthernet_PhyRead(mac, a, PHY_CFG, &v);
    XAxiEthernet_PhyWrite(mac, a, PHY_CFG, (u16)((v & ~0x3800U) | bity[volba]));
    XAxiEthernet_PhyWrite(mac, a, PHY_STRANA, 0);
    XAxiEthernet_PhyWrite(mac, a, PHY_BMCR, 0x1340);   /* 1000 Mb/s, novy autonegotiation */
}

/* Vraci rychlost linky v Mb/s, nebo 0, kdyz neni pripojeny kabel. */
static int phy_linka(XAxiEthernet *mac, uint32_t a)
{
    static const int rychlost[] = { 10, 100, 1000, 0 };
    u16 v;

    XAxiEthernet_PhyRead(mac, a, PHY_PHYSR, &v);
    return (v & 0x0400U) ? rychlost[v >> 14] : 0;
}
#endif

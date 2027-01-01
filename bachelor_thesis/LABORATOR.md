# Postup v laboratoři

Každý krok spusť, až když předchozí prošel. Když něco nesedí, vyfoť terminál a pokračuj podle tabulky dole.

## Vzít s sebou

- notebook s nabíječkou
- desku Genesys 2 se zdrojem 12 V (pokud je v laboratoři, ověř předem)
- 2 kabely micro-USB: jeden do konektoru JTAG (J17), druhý do UART (J15)
- ethernetový kabel
- USB adaptér na gigabitový Ethernet, pokud notebook nemá konektor RJ45

## Doma předem

1. `xsdb.bat nahraj_test.tcl kontrola` skončí `VSE PRIPRAVENO`.
2. PuTTY je nainstalované.
3. Adaptér má pevnou adresu 192.168.1.10, maska 255.255.255.0, brána prázdná.
4. `python udp_klient.py --ip 127.0.0.1` proti `simulovana_deska.py` hlásí `vse stejne jako Python`.

## 1. Zapojení

1. Přepínače SW0, SW1 a SW2 dolů (algoritmus LMS, váhy se učí).
2. Zdroj 12 V, oba USB kabely, zapnout.
3. Ve Správci zařízení najdi číslo portu `USB Serial Port (COMx)`.
4. PuTTY: Serial, COMx, 115200.

## 2. Filtr bez Ethernetu

    cd C:\fpga\bp\bachelor_thesis\firmware
    C:\AMDDesignTools\2026.1\Vitis\bin\xsdb.bat nahraj_test.tcl bram

V terminálu má být třikrát `256 vzorku, 0 chyb` a `VSE V PORADKU`. Totéž pak s `ddr`.
Oba výpisy ulož nebo vyfoť, patří do kapitoly 4.2.3.

## 3. Ethernet

    C:\AMDDesignTools\2026.1\Vitis\bin\xsdb.bat nahraj_test.tcl udp

1. Terminál: `PHY na adrese ...` a po zapojení kabelu `Linka 1000 Mb/s`.
2. Na PC `ping 192.168.1.50`.
3. Na PC ve složce `python`: `python udp_klient.py`

Má vyjít `vse stejne jako Python` a na řádku `FFT blok` `vse stejne jako model`. Rychlost z výpisu patří do tabulky 4.5.

## 4. Radarová data

Až projde krok 3:

    python aplikace.py

1. Vpravo nahoře zvol **Deska**, adresa `192.168.1.50`. Na stránce Radar dej **Spustit na desce**.
2. `Shoda desky s modelem` má být 100 %. Rychlost si zapiš.
3. **Uložit obrázek okna**, soubor je v `results`.
4. Totéž udělej na stránce **Signály**. V záložce Všechny grafy má být nad spektrem `FFT blok v desce`.

Bez grafického okna totéž udělá `python radar_lms.py --ip 192.168.1.50`.

## Když to nejde

| Co vidíš | Příčina | Co udělat |
|---|---|---|
| `no targets found` | JTAG kabel nebo ovladač | kabel do J17, zapnout desku, zkusit jiný port USB |
| terminál je prázdný | špatný COM nebo rychlost | kabel do J15, 115200 Bd, nahrát program znovu |
| `filtr neodpovida` | filtr nevrací stav | byl nahraný správný `top_level.bit`? |
| `FFT blok: v desce neni` | starý bitstream nebo starý program | nahrát nový `top_level.bit` a `radar_udp.elf` |
| filtr nejde vůbec a dřív šel | chyba nového sestavení | přejmenovat `C:\fpga\build_bez_fft` na `C:\fpga\build` a nahrát znovu |
| BRAM projde, DDR ne | paměť DDR3 | vypnout a zapnout desku, nahrát znovu |
| `CHYBA 2` | PHY nebo MDIO | vypnout a zapnout desku |
| `Linka` se neobjeví | kabel nebo adaptér | jiný kabel, svítí LED na konektoru? |
| linka je, ping nejde | časování RGMII | viz níže |
| ping jde, klient ne | firewall nebo jiný program | `ping` nechat běžet, vypsat počitadla klávesou `s` |

### Ladění RGMII

Při běžícím `ping -t 192.168.1.50` mačkej v terminálu postupně `0`, `1`, `2`, `3`, `4`.
Po každé počkej 5 s, až se linka znovu naváže, a stiskni `s`.

- roste „s chybou CRC“ nebo „prijate“ stojí: špatné zpoždění příjmu, zkus `1` nebo `3`
- „prijate“ i „odeslane“ rostou, ale ping nejde: špatné zpoždění vysílání, zkus `2` nebo `3`

Napiš si, která volba funguje, a řekni mi ji. Nastavím ji natrvalo.

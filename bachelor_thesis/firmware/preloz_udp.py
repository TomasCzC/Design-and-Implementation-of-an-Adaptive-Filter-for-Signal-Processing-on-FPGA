"""Prelozi ethernetovy program radar_udp.c s knihovnou lwIP pro MicroBlaze.

Spusteni:  C:\\AMDDesignTools\\2026.1\\Vitis\\bin\\vitis.bat -s preloz_udp.py
Vysledek:  C:/fpga/hotove/radar_udp.elf  (bezi z DDR3, do vnitrni pameti se nevejde)

Oprava chyby Vitis 2026.1: soubor lwip220.yaml v instalaci zacina znackou BOM,
Vitis ho na Windows neprecte a knihovnu lwIP nenabidne. Skript si knihovnu
zkopiruje do C:/fpga/vitis_repo, znacku odstrani a kopii Vitisu zaregistruje.
Instalaci nemeni.

Spojeni se serverem Vitisu na Windows obcas spadne (UNAVAILABLE, WSA Error 995).
Skript pak spusti novy server a zacne znovu v nove slozce, protoze tu predchozi
si Vitis necha zamcenou. Platforma a aplikace musi byt ve stejne slozce.
Hotova platforma se priste pouzije znovu, dokud se nezmeni bap.xsa.
"""
import os
import re
import shutil
import time
from pathlib import Path

import vitis

XSA = Path("C:/fpga/build/bap.xsa")
WS = Path("C:/fpga/vitis_ws_udp")          # slozky pokusu, vytvari jen tento skript
REPO = Path("C:/fpga/vitis_repo")
VEN = Path("C:/fpga/hotove")
ZDROJ = Path("C:/fpga/bp/bachelor_thesis/firmware")
SOUBORY = ["radar_udp.c", "phy_rtl8211e.h", "paket.h", "filter_regs.h"]
CPU = "microblaze_0"
DOMENA = f"standalone_{CPU}"
KNIHOVNY = ["lwip220", "xiltimer"]
ZNACKA = WS / "platforma_hotova.txt"
POKUSU = 6


def krok(text):
    print(f"KROK {text}", flush=True)


def smaz_slozku(cesta):
    """Smaze slozku i se soubory, ktere Vitis oznacil jen pro cteni."""
    def povol(funkce, soubor, _):
        os.chmod(soubor, 0o700)
        funkce(soubor)

    if cesta.exists():
        shutil.rmtree(cesta, onexc=povol)


def oprav_lwip():
    """Kopie knihovny lwIP s opravenym lwip220.yaml. Vraci cestu k repozitari."""
    koreny = [Path(vitis.__file__).resolve().parents[i] for i in (2, 3)]
    if os.environ.get("XILINX_VITIS"):
        koreny.append(Path(os.environ["XILINX_VITIS"]))
    cast = "ThirdParty/sw_services"
    zdroje = [d for k in koreny for d in sorted((k / "data/embeddedsw" / cast).glob("lwip220*"))
              if (d / "src/CMakeLists.txt").exists()]
    if not zdroje:
        raise SystemExit(f"CHYBA: v instalaci neni knihovna lwip220, hledano v {[str(k) for k in koreny]}")
    smaz_slozku(REPO)
    cil = REPO / cast / zdroje[-1].name
    shutil.copytree(zdroje[-1], cil)
    for y in (cil / "data").glob("*.yaml"):
        data = y.read_bytes()
        if data.startswith(b"\xef\xbb\xbf"):
            os.chmod(y, 0o666)
            y.write_bytes(data[3:])
            print(f"     opraven {y.name}")
    return REPO


def uprav_lscript(cesta):
    """Vsechno do DDR3 a vetsi zasobnik, lwIP ho potrebuje."""
    text = cesta.read_text()
    pameti = re.findall(r"^\s*(\w+)\s*:\s*ORIGIN", text, re.M)
    ddr = next((p for p in pameti if "mig" in p), None)
    if ddr is None:
        raise SystemExit(f"CHYBA: v lscript.ld neni pamet DDR3, jen {pameti}")
    text = re.sub(r">\s*(" + "|".join(pameti) + r")\b", f"> {ddr}", text)
    for co in ("_STACK_SIZE", "_HEAP_SIZE"):
        text, n = re.subn(rf"^({co}\s*=.*?)0x[0-9A-Fa-f]+(\s*;)", r"\g<1>0x10000\2", text, flags=re.M)
        if n == 0:
            raise SystemExit(f"CHYBA: v lscript.ld neni {co}")
    cesta.write_text(text)


def pridej_knihovny(cesta):
    """Zapise knihovny do USER_LINK_LIBRARIES v UserConfig.cmake."""
    text = cesta.read_text()
    seznam = "\n".join(f'"{k}"' for k in KNIHOVNY)
    text, n = re.subn(r"set\s*\(\s*USER_LINK_LIBRARIES\b[^)]*\)",
                      f"set(USER_LINK_LIBRARIES\n{seznam}\n)", text, count=1)
    if n == 0:
        raise SystemExit(f"CHYBA: v {cesta} neni USER_LINK_LIBRARIES")
    cesta.write_text(text)


PORTY = iter(range(53211, 54211))


def najdi_xpfm(kde):
    return next(kde.glob("platforma/**/export/**/*.xpfm"), None) or next(kde.rglob("*.xpfm"), None)


def hotova_slozka():
    """Slozka s prelozenou platformou z minula, nebo None."""
    if ZNACKA.exists() and ZNACKA.stat().st_mtime > XSA.stat().st_mtime:
        text = ZNACKA.read_text().strip()
        slozka = WS if text == "ok" else Path(text)
        if (slozka / "platforma").is_dir() and najdi_xpfm(slozka):
            return slozka
    return None


def sezeni(slozka, prace):
    """Spusti server, pusti praci(client) a server zase ukonci."""
    try:
        client = vitis.create_client(port=next(PORTY))
        client.set_workspace(path=slozka.as_posix())
        prace(client)
    finally:
        try:
            vitis.dispose()
        except Exception:
            pass                                        # server uz nemusi bezet
        time.sleep(3)


def udelej_platformu(client, slozka):
    krok("1/3 platforma s knihovnou lwIP")
    client.set_embedded_sw_repo(level="LOCAL", path=REPO.as_posix())
    platforma = client.create_platform_component(
        name="platforma", hw_design=XSA.as_posix(),
        os="standalone", cpu=CPU, domain_name=DOMENA)
    platforma.get_domain(DOMENA).set_lib(lib_name="lwip220")
    platforma.build()
    if najdi_xpfm(slozka) is None:
        raise SystemExit("CHYBA: platforma se neprelozila (chybi .xpfm)")
    for k in KNIHOVNY:
        if next(slozka.rglob(f"lib{k}.a"), None) is None:
            raise SystemExit(f"CHYBA: knihovna {k} se neprelozila")
    ZNACKA.write_text(slozka.as_posix())


def udelej_aplikaci(client, slozka):
    krok("2/3 aplikace radar_udp")
    app = client.create_app_component(
        name="radar_udp", platform=najdi_xpfm(slozka).as_posix(),
        domain=DOMENA, template="empty_application")
    app.import_files(from_loc=ZDROJ.as_posix(), files=SOUBORY, dest_dir_in_cmp="src")
    src = slozka / "radar_udp" / "src"
    uprav_lscript(src / "lscript.ld")
    pridej_knihovny(src / "UserConfig.cmake")
    krok("3/3 preklad")
    app.build()


def rychle():
    """Jen aplikace nad hotovou platformou. Vraci slozku, nebo None, kdyz to nejde."""
    slozka = hotova_slozka()
    if slozka is None:
        return None
    print("     platforma je hotova z minula", flush=True)
    try:
        smaz_slozku(slozka / "radar_udp")
        sezeni(slozka, lambda c: udelej_aplikaci(c, slozka))
        return slozka
    except Exception as e:
        print(f"     nad hotovou platformou to neslo ({str(e).splitlines()[0]}), delam vse znovu", flush=True)
        return None


def vse_znovu():
    """Platforma i aplikace v jednom sezeni. Pri vypadku spojeni zacne znovu."""
    krok("0/3 kopie knihovny lwIP")
    oprav_lwip()
    stare = [d for d in WS.iterdir()] if WS.exists() else []
    znak = time.strftime("%H%M%S")
    for pokus in range(1, POKUSU + 1):
        slozka = WS / f"p{znak}_{pokus}"
        slozka.mkdir(parents=True)
        try:
            sezeni(slozka, lambda c: (udelej_platformu(c, slozka), udelej_aplikaci(c, slozka)))
            break
        except Exception as e:
            if "UNAVAILABLE" not in str(e) or pokus == POKUSU:
                raise
            print(f"     spojeni s Vitisem spadlo (pokus {pokus} z {POKUSU}), zkousim znovu", flush=True)
    for d in stare:                                     # uklid, zamcene slozky zustanou na priste
        try:
            if d.is_dir():
                smaz_slozku(d)
        except OSError:
            pass
    return slozka


def main():
    if not XSA.exists():
        raise SystemExit(f"CHYBA: chybi {XSA}, nejdriv spust sestaveni.tcl")
    for s in SOUBORY:
        if not (ZDROJ / s).exists():
            raise SystemExit(f"CHYBA: chybi {ZDROJ / s}")

    slozka = rychle() or vse_znovu()
    elf = slozka / "radar_udp" / "build" / "radar_udp.elf"
    if not elf.exists():
        raise SystemExit("CHYBA: radar_udp.elf nevznikl, chyba je ve vypisu vyse")
    VEN.mkdir(parents=True, exist_ok=True)
    shutil.copy2(elf, VEN / elf.name)
    print(f"VYSLEDEK {VEN / elf.name}, {elf.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main()

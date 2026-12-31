"""Prelozi ethernetovy program radar_udp.c s knihovnou lwIP pro MicroBlaze.

Spusteni:  C:\\AMDDesignTools\\2026.1\\Vitis\\bin\\vitis.bat -s preloz_udp.py
Vysledek:  C:/fpga/hotove/radar_udp.elf  (bezi z DDR3, do vnitrni pameti se nevejde)

Oprava chyby Vitis 2026.1: soubor lwip220.yaml v instalaci zacina znackou BOM,
Vitis ho na Windows neprecte a knihovnu lwIP nenabidne. Skript si knihovnu
zkopiruje do C:/fpga/vitis_repo, znacku odstrani a kopii Vitisu zaregistruje.
Instalaci nemeni.
"""
import os
import re
import shutil
from pathlib import Path

import vitis

XSA = Path("C:/fpga/build/bap.xsa")
WS = Path("C:/fpga/vitis_ws_udp")          # vytvari jen tento skript, pokazde znovu
REPO = Path("C:/fpga/vitis_repo")
VEN = Path("C:/fpga/hotove")
ZDROJ = Path("C:/fpga/bp/bachelor_thesis/firmware")
SOUBORY = ["radar_udp.c", "phy_rtl8211e.h", "paket.h", "filter_regs.h"]
CPU = "microblaze_0"
DOMENA = f"standalone_{CPU}"
KNIHOVNY = ["lwip220", "xiltimer"]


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


def main():
    if not XSA.exists():
        raise SystemExit(f"CHYBA: chybi {XSA}, nejdriv spust sestaveni.tcl")
    for s in SOUBORY:
        if not (ZDROJ / s).exists():
            raise SystemExit(f"CHYBA: chybi {ZDROJ / s}")

    smaz_slozku(WS)
    WS.mkdir(parents=True)
    krok("0/3 kopie knihovny lwIP")
    repo = oprav_lwip()
    client = vitis.create_client(port=53211)       # pevny port, viz preloz_test.py
    try:
        client.set_workspace(path=WS.as_posix())
        client.set_embedded_sw_repo(level="LOCAL", path=repo.as_posix())

        krok("1/3 platforma s knihovnou lwIP")
        platforma = client.create_platform_component(
            name="platforma", hw_design=XSA.as_posix(),
            os="standalone", cpu=CPU, domain_name=DOMENA)
        try:
            platforma.get_domain(DOMENA).set_lib(lib_name="lwip220")
        except Exception:
            print("--- pro hledani chyby ---")
            for f in WS.rglob(".repo.yaml"):
                print(f, [r.strip() for r in f.read_text(errors="replace").splitlines() if "lwip" in r])
            for f in WS.rglob("lib_list.yaml"):
                print(f, re.findall(r"^    (\w+):", f.read_text(errors="replace"), re.M))
            raise
        platforma.build()
        xpfm = next(WS.glob("platforma/**/export/**/*.xpfm"), None) or next(WS.rglob("*.xpfm"), None)
        if xpfm is None:
            raise SystemExit("CHYBA: platforma se neprelozila (chybi .xpfm)")
        for k in KNIHOVNY:
            if next(WS.rglob(f"lib{k}.a"), None) is None:
                raise SystemExit(f"CHYBA: knihovna {k} se neprelozila")

        krok("2/3 aplikace radar_udp")
        app = client.create_app_component(
            name="radar_udp", platform=xpfm.as_posix(),
            domain=DOMENA, template="empty_application")
        app.import_files(from_loc=ZDROJ.as_posix(), files=SOUBORY, dest_dir_in_cmp="src")
        src = WS / "radar_udp" / "src"
        uprav_lscript(src / "lscript.ld")
        pridej_knihovny(src / "UserConfig.cmake")

        krok("3/3 preklad")
        app.build()
        elf = WS / "radar_udp" / "build" / "radar_udp.elf"
        if not elf.exists():
            raise SystemExit("CHYBA: radar_udp.elf nevznikl, chyba je ve vypisu vyse")
        VEN.mkdir(parents=True, exist_ok=True)
        shutil.copy2(elf, VEN / elf.name)
        print(f"VYSLEDEK {VEN / elf.name}, {elf.stat().st_size // 1024} kB")
    finally:
        vitis.dispose()


main()

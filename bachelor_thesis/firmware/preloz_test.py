"""Zalozi platformu z bap.xsa a prelozi test_filtru.c pro MicroBlaze.

Spusteni:  C:\\AMDDesignTools\\2026.1\\Vitis\\bin\\vitis.bat -s preloz_test.py
Vysledek:  C:/fpga/hotove/test_filtru_bram.elf   (vnitrni pamet, prvni test na desce)
           C:/fpga/hotove/test_filtru_ddr.elf    (stejny program v DDR3)

Port serveru je zadany pevne: bez nej Vitis na ceskych Windows pada pri cteni
vypisu serveru (UnicodeDecodeError).
"""
import os
import re
import shutil
from pathlib import Path

import vitis

XSA = Path("C:/fpga/build/bap.xsa")
WS = Path("C:/fpga/vitis_ws")
VEN = Path("C:/fpga/hotove")
ZDROJ = Path("C:/fpga/bp/bachelor_thesis/firmware")
SOUBORY = ["test_filtru.c", "filter_regs.h", "test_vektory.h"]
CPU = "microblaze_0"
DOMENA = f"standalone_{CPU}"


def nastav_pamet(lscript, hledej):
    """Presmeruje vsechny sekce linker skriptu do pameti, jejiz nazev obsahuje hledej."""
    text = lscript.read_text()
    pameti = re.findall(r"^\s*(\w+)\s*:\s*ORIGIN", text, re.M)
    cil = next((p for p in pameti if hledej in p), None)
    if cil is None:
        raise SystemExit(f"CHYBA: v lscript.ld neni pamet '{hledej}', jen {pameti}")
    text = re.sub(r">\s*(" + "|".join(pameti) + r")\b", f"> {cil}", text)
    lscript.write_text(text)
    return cil


def krok(text):
    print(f"KROK {text}", flush=True)


def main():
    if not XSA.exists():
        raise SystemExit(f"CHYBA: chybi {XSA}, nejdriv spust sestaveni.tcl")
    if WS.exists():
        raise SystemExit(f"CHYBA: slozka {WS} uz existuje, smaz ji a spust skript znovu")
    for s in SOUBORY:
        if not (ZDROJ / s).exists():
            raise SystemExit(f"CHYBA: chybi {ZDROJ / s}")

    WS.mkdir(parents=True)
    client = vitis.create_client(port=53210)
    try:
        client.set_workspace(path=WS.as_posix())

        krok("1/3 platforma z bap.xsa")
        platforma = client.create_platform_component(
            name="platforma", hw_design=XSA.as_posix(),
            os="standalone", cpu=CPU, domain_name=DOMENA)
        platforma.build()
        xpfm = next(WS.glob("platforma/**/export/**/*.xpfm"), None) or next(WS.rglob("*.xpfm"), None)
        if xpfm is None:
            raise SystemExit("CHYBA: platforma se neprelozila (chybi .xpfm)")

        krok("2/3 aplikace test_filtru")
        app = client.create_app_component(
            name="test_filtru", platform=xpfm.as_posix(),
            domain=DOMENA, template="empty_application")
        app.import_files(from_loc=ZDROJ.as_posix(), files=SOUBORY, dest_dir_in_cmp="src")

        krok("3/3 preklad do BRAM a DDR3")
        VEN.mkdir(parents=True, exist_ok=True)
        src = WS / "test_filtru" / "src"
        elf = WS / "test_filtru" / "build" / "test_filtru.elf"
        for nazev, hledej in (("bram", "bram"), ("ddr", "mig")):
            pamet = nastav_pamet(src / "lscript.ld", hledej)
            elf.unlink(missing_ok=True)          # vynuti nove linkovani
            os.utime(src / "test_filtru.c")
            app.build()
            if not elf.exists():
                raise SystemExit(f"CHYBA: ELF pro {nazev} nevznikl")
            cil = VEN / f"test_filtru_{nazev}.elf"
            shutil.copy2(elf, cil)
            print(f"VYSLEDEK {cil} -> {pamet}")
    finally:
        vitis.dispose()


main()

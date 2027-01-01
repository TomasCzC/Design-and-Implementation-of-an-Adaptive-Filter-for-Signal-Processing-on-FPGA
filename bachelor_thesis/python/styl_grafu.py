"""Jednotny vzhled grafu pro praci.

- zmerene a spoctene body jsou videt jako body, spojuji se, jen kdyz mezi nimi ma smysl prubeh
- body jsou krizky x; kdyz jich je pres 60 a slily by se, zustane jen cara
- vsechny cary jsou plne, rady se lisi barvou i jasem, aby sly rozeznat i cernobile
- desetinna carka, tisice oddelene mezerou, jednotka v kulate zavorce (CSN ISO 80000-1)
"""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

BARVY = {"cerna": "#8c8c8c", "oranzova": "#ee7f2d", "modra": "#0b3f94"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.linewidth": 0.8, "pdf.fonttype": 42, "xtick.direction": "in", "ytick.direction": "in",
                     "xtick.top": True, "ytick.right": True, "axes.grid": True, "grid.color": "#dcdcd6", "grid.linewidth": 0.6, "axes.axisbelow": True,
                     "legend.fancybox": False, "legend.edgecolor": "#3a3a3a", "legend.framealpha": 1.0, "legend.borderpad": 0.5, "patch.linewidth": 0.6})


def cislo(v, _=None):
    """12500 -> 12 500, 2.5 -> 2,5, -3 -> minus 3."""
    t = f"{abs(v):,.6f}".rstrip("0").rstrip(".").replace(",", "\u202f").replace(".", ",")
    return ("\u2212" if v < 0 and t != "0" else "") + t


def osy(a, x, y):
    a.set_xlabel(x); a.set_ylabel(y)
    for o in (a.xaxis, a.yaxis):
        o.set_major_formatter(FuncFormatter(cislo))


def rada(a, x, y, popis, barva, velikost=6, tloustka=1.3):
    a.plot(x, y, label=popis, color=BARVY[barva], ls="-", lw=tloustka, marker="x" if len(x) <= 60 else None, ms=velikost, mew=1.3)


def uloz(f, cesta):
    """Ulozi PDF do prace a PNG na nahled."""
    f.savefig(cesta.with_suffix(".pdf"), bbox_inches="tight", dpi=300); f.savefig(cesta.with_suffix(".png"), bbox_inches="tight", dpi=150); plt.close(f)

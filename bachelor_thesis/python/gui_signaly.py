"""Stranka Signaly: adaptivni filtry na syntetickych a nactenych signalech.

Algoritmy, jejich parametry a nacitani souboru jsou ze semestralniho projektu
(slozka semestral_project/src). LMS s 16 koeficienty jde spustit i na desce.
"""
import csv, json, sys, time, warnings
from datetime import datetime
from pathlib import Path
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout,
                               QHBoxLayout, QHeaderView, QMenu,
                                QPushButton, QSpinBox, QVBoxLayout, QWidget)
from pyqtgraph.exporters import ImageExporter
import fft_model
import overeni_lms as o
import radar_lms as r
from gui_spolecne import BARVY, TEXT2, Desetinne, Stranka, body_pri_priblizeni, bunky, cz, graf, karta, karty_cisel, legenda, stitek, tabulka, zalozky

sys.path.insert(0, str(o.BP.parent / "semestral_project"))
from src.config import LIMITS, PARAMS, PRESETS
from src.filters.fft_utils import fft_mag
warnings.filterwarnings("ignore", category=SyntaxWarning)      # hlasky z knihovny padasip
from src.filters.filter_runner import enforce_runtime_stability, run_padasip_filter

FPGA = "LMS v FPGA (Q2.16/Q2.23)"
ULOHY = ("Šum přes neznámou cestu", "Síťové rušení", "Bez reference (zpoždění)", "Šum z generátoru, známý čistý signál",
         "ANC: signál tak, jak je", "System ID / Relative (d = x)")
REFERENCE = ("Sinus", "Tři harmonické", "Zpožděný vstup")
KRITERIA = (("mse", "MSE", "střední kvadrát chyby e po ustálení"), ("jmin", "J_min", "nejmenší MSE, jaké jde s tímto počtem koeficientů dosáhnout"),
            ("emse", "EMSE", "MSE − J_min"), ("misadj", "Misadjustment", "EMSE / J_min"), ("pred", "SNR před filtrem (dB)", "proti čistému signálu"),
            ("po", "SNR po filtru (dB)", "proti čistému signálu"), ("zisk", "ΔSNR (dB)", "zlepšení filtrem"), ("n90", "N90 (vzorků)", "chyba klesla o 90 % cesty k ustálené hodnotě"))
ZNAK = {"mu": "μ", "lambd": "λ", "eps": "ε", "alpha": "α", "ro": "ρ", "order": "řád", "ifc": "regularizace"}
NEJVIC = 100_000            # delsi signal se zkrati


# ---------------- vypocet, bez grafiky ----------------
def nacti_soubor(cesta, trida=0, zaznam=0):
    """Vraci (signal, vzorkovaci kmitocet nebo None, jednotka)."""
    pripona, jednotka = Path(cesta).suffix.lower(), "–"
    if pripona == ".hea":
        from src.signals.ecg_loader import load_ecg; s, fs = load_ecg(cesta); jednotka = "mV"
    elif pripona in (".h5", ".hdf5"):
        from src.signals.radio_loader import load_radio_hdf5; s, fs = load_radio_hdf5(cesta, class_id=trida, index=zaznam)
    else:
        from src.signals.csv_loader import load_csv_signal; s, fs = load_csv_signal(cesta)
    return np.nan_to_num(np.abs(s) if np.iscomplexobj(s) else np.asarray(s, float)), fs, jednotka


def normuj(s):
    """Vrchol 0,3, aby se signal i s rusenim vesel do Q2.16. Vraci (signal, meritko zpet)."""
    if len(s) < 200:
        raise ValueError(f"signál má jen {len(s)} vzorků, je potřeba aspoň 200")
    s = s - np.median(s); vrchol = np.abs(s).max()
    if vrchol == 0:
        raise ValueError("signál je konstantní")
    return 0.3 * s / vrchol, vrchol / 0.3


def reference(s, fs, druh, f, zpozdeni):
    w = 2 * np.pi * f / fs * np.arange(len(s))
    if druh == 0:
        return 0.5 * np.sin(w)
    if druh == 1:
        x = np.sin(w) + np.sin(2 * w) + np.sin(3 * w); return 0.5 * x / np.abs(x).max()
    return np.r_[np.zeros(zpozdeni), s[:-zpozdeni]]


def priprav(s, fs, u):
    """Vraci x, d, cisty signal (nebo None) a True, kdyz je vysledkem chyba e (jinak vystup y)."""
    rng, n, uloha = np.random.default_rng(u["seed"]), len(s), u["uloha"]
    if u["zpozdeni"] >= n:
        raise ValueError("zpoždění je delší než signál")
    if uloha == 1 or (uloha == 4 and u["ref"] < 2):
        if u["f"] * (3 if uloha == 4 and u["ref"] == 1 else 1) >= fs / 2:
            raise ValueError("kmitočet reference je nad polovinou vzorkovacího")
    if uloha == 3:
        return s + 0.3 * rng.normal(u["stred"], u["std"], n), s, s, False
    if uloha == 4:
        return reference(s, fs, u["ref"], u["f"], u["zpozdeni"]), s, None, True
    if uloha == 5:
        return s, s.copy(), None, False
    if uloha == 0:
        x = rng.uniform(-0.5, 0.5, n); v = np.convolve(x, o.H1)[:n]
    elif uloha == 1:
        w = 2 * np.pi * u["f"] / fs * np.arange(n); x, v = 0.5 * np.sin(w), np.sin(w + 1)
    else:
        v = rng.uniform(-1, 1, n)
    d = s + v * np.sqrt(np.mean(s ** 2) / np.mean(v ** 2) / 10 ** (u["snr"] / 10))
    return (reference(d, fs, 2, 0, u["zpozdeni"]) if uloha == 2 else x), d, s, uloha != 2


def filtruj(alg, x, d, taps, par):
    """Vraci (y, e). Vektor vstupu ma pred zacatkem signalu nuly."""
    if alg == FPGA:
        q = o.model_novy if r.njit is None else None
        X, D = (np.floor(v * o.S + 0.5).astype(np.int64) for v in (x, d))
        e = q(X, D, r.MU)[:, 1] if q else r.jadro(X, D, r.MU)
        return d - e / o.S, e / o.S
    X = np.lib.stride_tricks.sliding_window_view(np.r_[np.zeros(taps - 1), x], taps)[:, ::-1]
    # stejny start jako v hardwaru: padasip by jinak zacal s nahodnymi vahami
    y, e, _ = run_padasip_filter(alg, d, X, {**enforce_runtime_stability(alg, par, LIMITS), "w": "zeros"})
    if not np.all(np.isfinite(y)):
        raise ValueError("filtr diverguje, zmenši krok μ")
    return y, e

def klouzavy(v, okno):
    c = np.cumsum(np.r_[0, v]); return (c[okno:] - c[:-okno]) / okno


def hodnoceni(s, zarusen, x, d, e, vysl, taps):
    """Kriteria z posledni ctvrtiny (ustaleny stav) a krivka uceni v dB. Bez cisteho signalu s nejde urcit SNR."""
    n = len(d); k, okno = n * 3 // 4, max(20, n // 50); h = dict.fromkeys(("pred", "po", "zisk"), np.nan)
    if s is not None:
        snr = lambda v: 10 * np.log10(np.sum(s[k:] ** 2) / max(np.sum((v[k:] - s[k:]) ** 2), 1e-30))
        h.update(pred=snr(zarusen), po=snr(vysl)); h["zisk"] = h["po"] - h["pred"]
    # J_min: nejlepsi pevny filtr pro stejny usek (metoda nejmensich ctvercu)
    X = np.lib.stride_tricks.sliding_window_view(np.r_[np.zeros(taps - 1), x], taps)[k:, ::-1]; D = d[k:]
    h["mse"] = float(np.mean(e[k:] ** 2))
    if len(D) > 2 * taps:
        w = np.linalg.lstsq(X.T @ X, X.T @ D, rcond=1e-12)[0]; jmin = float(np.mean((D - X @ w) ** 2))
        h["jmin"] = jmin; h["emse"] = max(h["mse"] - jmin, 0.0); h["misadj"] = h["emse"] / jmin if jmin > 1e-11 else np.nan
    else:
        h["jmin"] = h["emse"] = h["misadj"] = np.nan
    ee = klouzavy(e ** 2, okno); hranice = h["mse"] + 0.1 * (ee[0] - h["mse"]); dole = np.flatnonzero(ee <= hranice)
    h["n90"] = int(dole[0]) + okno if ee[0] > 1.2 * h["mse"] and len(dole) else np.nan
    kr = 10 * np.log10(np.maximum(klouzavy((vysl - s) ** 2, okno) if s is not None else ee, 1e-12))
    dole = np.flatnonzero(kr <= kr[k:].mean() + 3) if len(kr) > k else np.array([], int)
    h.update(krivka=kr, okno=okno, ustaleni=int(dole[0]) + okno if len(dole) else np.nan)
    return h


def zarusen(uloha, x, d):
    return x if uloha == 3 else d


class Prace(QObject):
    """Vypocet mimo hlavni vlakno. Funkce f dostane funkci pro prubezne vysledky."""
    dil, konec = Signal(object), Signal(object)

    def __init__(self, f):
        super().__init__(); self.f = f

    def spust(self):
        try:
            v = self.f(self.dil.emit)
        except Exception as err:            # poskozeny soubor nebo divergence nesmi shodit okno
            v = err
        self.konec.emit(v)


class Cislo(QWidget):
    """Cislo s volbou jednotky; hodnota() je vzdy v zakladni jednotce."""
    def __init__(self, x, jednotky, lo, hi, akce):
        super().__init__(); h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6); self.n, self.lo, self.hi = jednotky, lo, hi
        self.c = Desetinne(0, 0, 1e12); self.j = QComboBox(); self.j.addItems(list(jednotky)); h.addWidget(self.c, 1); h.addWidget(self.j)
        self.nastav(x); self.c.valueChanged.connect(akce); self.j.currentIndexChanged.connect(akce)

    def hodnota(self):
        return min(max(self.c.value() * self.n[self.j.currentText()], self.lo), self.hi)

    def nastav(self, x):
        self.j.setCurrentIndex(0); self.c.setValue(x / self.n[self.j.currentText()])


class Signaly(Stranka):
    def __init__(self, lista):
        super().__init__(lista); self.cesta, self.surovy, self.por_vlakno, self.vyp_vlakno, self.znovu = None, None, None, None, False
        self.par = {k: dict(v) for k, v in PARAMS.items()}; self.taps_n, self.hotovo = 16, False
        self.casovac = QTimer(self, singleShot=True, interval=150); self.casovac.timeout.connect(self.prepocitej)
        self.zalozky = zalozky(); self.panel.addWidget(self.zalozky, 10)
        self._zal_signal(); self._zal_uloha(); self._zal_algoritmus(); self.konec_panelu()
        b = QPushButton("Uložit grafy…"); m = QMenu(b); m.addAction("Všechny (PNG a CSV)…", self.uloz_vse); m.addSeparator()
        self.panel.insertWidget(self.panel.count() - 1, b); b.setMenu(m)
        b = QPushButton("Vrátit výchozí nastavení"); b.clicked.connect(self.reset); self.panel.addWidget(b)

        h, self.karty = karty_cisel((("pred", "SNR před filtrem"), ("po", "SNR po filtru"), ("zisk", "Zlepšení"), ("ustaleni", "Ustálení (vzorků)"),
                                     ("shoda", "Shoda desky s modelem"), ("rychlost", "Rychlost desky")))
        self.obsah.addLayout(h); self.pohled = zalozky(); self.obsah.addWidget(self.pohled, 1)
        self._prehled(); self._grafy(); self._kriteria()
        for klic, t in (("vstup", "Vstup"), ("vystup", "Výstup y"), ("chyba", "Chyba e"), ("mse", "MSE"), ("spektrum", "Spektrum")):
            m.addAction(t + "…", lambda k=klic: self.uloz_graf(k))
        for g in (self.g_cas, self.g_uc, *self.grafy.values()):
            body_pri_priblizeni(g)
        self.hotovo = True; self._zdroj(); self._uloha(); self._parametry()

    # ---------------- levy panel ----------------
    def _zalozka(self, nazev):
        w = QWidget(objectName="stranka"); v = QVBoxLayout(w); v.setContentsMargins(0, 12, 0, 0); v.setSpacing(8); self.zalozky.addTab(w, nazev)
        return v

    def _vyber(self, v, polozky, akce):
        c = QComboBox(); c.addItems(list(polozky)); c.setMinimumContentsLength(8); c.currentIndexChanged.connect(akce); v.addWidget(c)
        return c

    def _formular(self, v, radky):
        w = QWidget(); f = QFormLayout(w); f.setContentsMargins(0, 0, 0, 0); v.addWidget(w)
        for t, p in radky:
            f.addRow(t, p)
        return w, f

    def _desetinne(self, x, lo, hi, krok, mist=3):
        c = Desetinne(x, lo, hi, krok, mist); c.valueChanged.connect(self.zmena); return c

    def _cele(self, x, lo, hi, akce=None):
        c = QSpinBox(minimum=lo, maximum=hi, value=x); c.setKeyboardTracking(False); c.valueChanged.connect(akce or self.zmena); return c

    def _zal_signal(self):
        v = self._zalozka("Signál"); hz = {"Hz": 1, "kHz": 1e3, "MHz": 1e6}
        self.zdroj = self._vyber(v, ("Generátor (sinus)", "Soubor (EKG, CSV, HDF5)"), self._zdroj)
        self.fs = Cislo(1000, hz, 1, 1e9, self.zmena); self.f0 = Cislo(10, hz, 0, 5e8, self.zmena); self.T = Cislo(10, {"s": 1, "ms": 1e-3, "µs": 1e-6}, 1e-9, 1e6, self.zmena)
        self.seed = self._cele(0, 0, 999999)
        self.w_gen, self.f_gen = self._formular(v, (("fs", self.fs), ("f0", self.f0), ("délka", self.T), ("seed šumu", self.seed)))
        self.w_soubor = QWidget(); g = QVBoxLayout(self.w_soubor); g.setContentsMargins(0, 0, 0, 0); g.setSpacing(8); v.addWidget(self.w_soubor)
        self.soubor = QPushButton("Otevřít soubor…"); self.soubor.clicked.connect(self.otevri); g.addWidget(self.soubor)
        self.w_radio = QWidget(); r_ = QVBoxLayout(self.w_radio); r_.setContentsMargins(0, 0, 0, 0); g.addWidget(self.w_radio)
        b = QPushButton("Názvy tříd (classes.json)…"); b.clicked.connect(self.otevri_tridy); r_.addWidget(b)
        self.trida = QComboBox(); self.trida.currentIndexChanged.connect(self._novy_soubor); self.zaznam = self._cele(0, 0, 10 ** 6, self._novy_soubor)
        self._formular(r_, (("třída", self.trida), ("záznam", self.zaznam)))
        self.usek_od, self.usek_do = self._desetinne(0, 0, 1e9, 1), self._desetinne(0, 0, 1e9, 1)
        self._formular(g, (("úsek od (s)", self.usek_od), ("délka (s)", self.usek_do)))
        g.addWidget(stitek("Délka 0 je celý signál. Úsek jde vybrat i tažením v grafu Vstup.", "popis", True)); v.addStretch(1)

    def _zal_uloha(self):
        v = self._zalozka("Úloha"); self.uloha = self._vyber(v, ULOHY, self._uloha); self.popis = stitek("", "popis", True); v.addWidget(self.popis)
        self.snr = self._desetinne(0, -40, 60, 1, 1); self.stred = self._desetinne(0, -1, 1, 0.05); self.std = self._desetinne(0.5, 0, 1.5, 0.05)
        self.ref = QComboBox(); self.ref.addItems(REFERENCE); self.ref.currentIndexChanged.connect(self._uloha)
        self.f_ref = self._desetinne(50, 0.001, 1e9, 1); self.zpozdeni = self._cele(1, 1, 10000)
        self.w_ul, self.f_ul = self._formular(v, (("SNR před (dB)", self.snr), ("střed šumu", self.stred), ("STD šumu", self.std), ("reference", self.ref),
                                                  ("kmitočet (Hz)", self.f_ref), ("zpoždění (vz.)", self.zpozdeni))); v.addStretch(1)

    def _zal_algoritmus(self):
        v = self._zalozka("Algoritmus"); self.alg = self._vyber(v, [FPGA] + list(PARAMS), self._parametry)
        self.preset = QComboBox(); self.preset.activated.connect(self._preset); v.addWidget(self.preset)
        self.ram = QWidget(); self.form = QFormLayout(self.ram); self.form.setContentsMargins(0, 0, 0, 0); v.addWidget(self.ram); v.addStretch(1)

    # ---------------- prave zalozky ----------------
    def _prehled(self):
        w = QWidget(objectName="stranka"); o_ = QVBoxLayout(w); o_.setContentsMargins(0, 12, 0, 0); o_.setSpacing(12); self.pohled.addTab(w, "Přehled")
        k, hl, g = karta("Průběh v čase"); self.g_cas = graf("čas (s)", "amplituda"); g.addWidget(self.g_cas); o_.addWidget(k, 3)
        legenda(hl, (("s rušením", BARVY["vstup"]), ("po filtru", BARVY["lms"]), ("čistý signál", BARVY["chmu"])))
        b = QPushButton("Celý signál"); b.clicked.connect(lambda: self.vstup is not None and self.g_cas.setXRange(self.t[0], self.t[-1], padding=0)); hl.addWidget(b)
        self.k_d, self.k_v, self.k_s = (self._cara(self.g_cas, b, w) for b, w in (("vstup", 1), ("lms", 2), ("chmu", 1.2))); self.g_cas.setMouseEnabled(True, False)
        dole = QHBoxLayout(); dole.setSpacing(12); o_.addLayout(dole, 3)
        k, _, g = karta("Učení"); self.g_uc = graf("vzorek", "zbytkové rušení (dB)"); g.addWidget(self.g_uc); dole.addWidget(k, 1); self.t_uc = k.titulek
        self.k_uc = self._cara(self.g_uc, "lms", 2); self.g_uc.setMouseEnabled(False, False)
        k, hl, g = karta("Porovnání algoritmů"); self.b_por = QPushButton("Porovnat"); self.b_csv = QPushButton("Uložit CSV"); self.b_csv.setEnabled(False)
        self.b_por.clicked.connect(self.porovnej); self.b_csv.clicked.connect(self.uloz_csv); hl.addWidget(self.b_por); hl.addWidget(self.b_csv)
        self.tab = tabulka(["Algoritmus", "SNR po (dB)", "MSE (dB)", "Ustálení", "Výpočet (ms)"]); g.addWidget(self.tab); dole.addWidget(k, 1)

    def _grafy(self):
        w = QWidget(objectName="stranka"); g = QGridLayout(w); g.setContentsMargins(0, 12, 0, 0); g.setSpacing(12); self.pohled.addTab(w, "Všechny grafy"); self.grafy = {}
        for klic, t, osa, r_, s_, sirka in (("vstup", "Vstup", "amplituda", 0, 0, 1), ("vystup", "Výstup filtru y", "amplituda", 0, 1, 1), ("chyba", "Chyba e", "amplituda", 1, 0, 1),
                                           ("mse", "MSE (průměr po úsecích)", "MSE (dB)", 1, 1, 1), ("spektrum", "Spektrum (FFT)", "amplituda (dB)", 2, 0, 2)):
            k, hl, v = karta(t); self.t_spektrum = k.titulek; q = self.grafy[klic] = graf("kmitočet (Hz)" if klic == "spektrum" else "čas (s)", osa); v.addWidget(q); g.addWidget(k, r_, s_, 1, sirka)
            if klic == "spektrum":
                legenda(hl, (("před filtrem", BARVY["vstup"]), ("po filtru", BARVY["lms"]))); self.db = QCheckBox("v dB", checked=True); self.db.toggled.connect(self.kresli); hl.addWidget(self.db)
        for k in ("vystup", "chyba", "mse"):
            self.grafy[k].setXLink(self.grafy["vystup"]) if k != "vystup" else None
        self.k_vst, self.k_y, self.k_e, self.k_mse = (self._cara(self.grafy[k], b, 1.2) for k, b in (("vstup", "vstup"), ("vystup", "lms"), ("chyba", "chmu"), ("mse", "lms")))
        self.k_s1, self.k_s2 = self._cara(self.grafy["spektrum"], "vstup", 1.2), self._cara(self.grafy["spektrum"], "lms", 1.4)
        self.oblast = pg.LinearRegionItem(brush=(46, 138, 240, 40)); self.oblast.sigRegionChangeFinished.connect(self._z_grafu); self.grafy["vstup"].addItem(self.oblast)

    def _kriteria(self):
        k, _, g = karta("Tabulka kritérií"); w = QWidget(objectName="stranka"); v = QVBoxLayout(w); v.setContentsMargins(0, 12, 0, 0); v.addWidget(k, 1); self.pohled.addTab(w, "Kritéria")
        self.krit = tabulka(["Kritérium", "Hodnota", "Význam"]); self.krit.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch); self.krit.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        g.addWidget(self.krit); g.addWidget(stitek("Hodnoty jsou z poslední čtvrtiny signálu. MSE, J_min a EMSE platí pro signál normovaný na vrchol 0,3. SNR jde spočítat, jen když je znám čistý signál.", "popis", True))

    def _cara(self, g, barva, sirka):
        c = g.plot(pen=pg.mkPen(BARVY[barva], width=sirka)); c.setDownsampling(auto=True, method="peak"); c.setClipToView(True); return c

    # ---------------- volby ----------------
    def zamek(self, ano):
        for i in range(3):
            self.zalozky.widget(i).setEnabled(not ano)
        self.b_por.setEnabled(not ano and not self.por_vlakno); self.oblast.setMovable(not ano)

    def rezim(self, deska):
        super().rezim(deska)
        if deska and self.alg.currentText() != FPGA:
            self.alg.setCurrentText(FPGA)                     # deska umi jen tento filtr
        self.alg.setEnabled(not deska)

    def _zdroj(self, *_):
        s = self.zdroj.currentIndex() == 1; self.w_soubor.setVisible(s)
        for w in (self.f0, self.T):
            self.f_gen.setRowVisible(w, not s)
        self.f_gen.labelForField(self.fs).setText("fs (když není v souboru)" if s else "fs"); self.f_gen.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.w_radio.setVisible(s and bool(self.cesta) and Path(self.cesta).suffix.lower() in (".h5", ".hdf5")); self.oblast.setVisible(s); self.zmena()

    def _uloha(self, *_):
        u, r_ = self.uloha.currentIndex(), self.ref.currentIndex()
        for w, ano in ((self.snr, u < 3), (self.stred, u == 3), (self.std, u == 3), (self.ref, u == 4), (self.f_ref, u == 1 or (u == 4 and r_ < 2)), (self.zpozdeni, u == 2 or (u == 4 and r_ == 2))):
            self.f_ul.setRowVisible(w, ano)
        self.popis.setText(("K signálu se přidá šum, který prošel neznámou soustavou. Filtr ji hledá, výsledek je e.", "K signálu se přidá sinus. Výsledek je e.",
                            "K signálu se přidá šum a filtr ho předpovídá ze zpožděného vstupu. Výsledek je y.", "Jako v semestrálce: vstup je signál se šumem, požadovaný je čistý signál. Výsledek je y.",
                            "Nic se nepřidává. Filtr odečte to, co souvisí s referencí. Výsledek je e.", "Vstup a požadovaný signál jsou totožné, filtr se učí jen propustit signál.")[u]); self.zmena()

    def otevri(self):
        f, _ = QFileDialog.getOpenFileName(self, "Otevřít signál", "", "Signály (*.hea *.csv *.txt *.h5 *.hdf5)")
        if f:
            self.otevri_cestu(f)

    def otevri_cestu(self, f):
        self.cesta = f; self.soubor.setText(Path(f).name); self.usek_od.setValue(0); self.usek_do.setValue(0)
        if Path(f).suffix.lower() in (".h5", ".hdf5"):
            try:
                import h5py
                with h5py.File(f) as h:
                    n = h["Y"].shape[1]
            except Exception as err:
                self.stav.setText(f"Soubor nejde otevřít: {err}"); return
            self.trida.blockSignals(True); self.trida.clear(); self.trida.addItems([f"třída {i}" for i in range(n)]); self.trida.blockSignals(False)
        self._novy_soubor(); self._zdroj()

    def otevri_tridy(self):
        f, _ = QFileDialog.getOpenFileName(self, "Názvy tříd", "", "JSON (*.json)")
        if f:
            self.nacti_tridy(f)

    def nacti_tridy(self, f):
        try:
            n = [str(k) for k in json.loads(Path(f).read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError) as err:
            self.stav.setText(f"Názvy tříd nejdou načíst: {err}"); return
        if len(n) != self.trida.count():
            self.stav.setText(f"V souboru je {len(n)} názvů, data mají {self.trida.count()} tříd."); return
        for i, t in enumerate(n):
            self.trida.setItemText(i, t)

    def _novy_soubor(self, *_):
        self.surovy = None; self.zmena()

    def _parametry(self, *_):
        while self.form.rowCount():
            self.form.removeRow(0)
        alg = self.alg.currentText(); self.preset.clear(); self.preset.setVisible(alg != FPGA)
        if alg == FPGA:
            self.form.addRow(stitek("16 koeficientů, μ = 0,01 (pevně v hardwaru)", "popis", True))
        else:
            self.preset.addItem("Předvolba…"); self.preset.addItems(list(PRESETS[alg]))
            t = self._cele(self.taps_n, 1, 512, self._taps); self.form.addRow("koeficientů", t)
            for k, (lo, hi) in LIMITS[alg].items():
                if k == "order":
                    w = self._cele(int(self.par[alg][k]), int(lo), int(hi), lambda x, k=k: self._par(k, x))
                else:
                    w = Desetinne(self.par[alg][k], lo, hi, self.par[alg][k] / 5, 9); w.valueChanged.connect(lambda x, k=k: self._par(k, x))
                self.form.addRow(ZNAK.get(k, k), w)
        self.zmena()

    def _taps(self, n):
        self.taps_n = n; self.zmena()

    def _par(self, k, x):
        self.par[self.alg.currentText()][k] = x; self.zmena()

    def _preset(self, i):
        if i > 0:
            alg = self.alg.currentText(); self.par[alg].update(PRESETS[alg][self.preset.itemText(i)]); self._parametry(); self.preset.setCurrentIndex(i)

    def reset(self):
        if self.vlakno:
            return
        self.par = {k: dict(v) for k, v in PARAMS.items()}; self.taps_n = 16; self.cesta = self.surovy = None; self.soubor.setText("Otevřít soubor…")
        for w, x in ((self.fs, 1000), (self.f0, 10), (self.T, 10)):
            w.nastav(x)
        for w, x in ((self.seed, 0), (self.snr, 0), (self.stred, 0), (self.std, 0.5), (self.f_ref, 50), (self.zpozdeni, 1), (self.usek_od, 0), (self.usek_do, 0), (self.zaznam, 0)):
            w.setValue(x)
        for w in (self.zdroj, self.uloha, self.ref, self.alg):
            w.setCurrentIndex(0)
        self.tab.setRowCount(0); self.b_csv.setEnabled(False); self._zdroj(); self._uloha(); self._parametry()

    # ---------------- vypocet ----------------
    def zmena(self, *_):
        if self.hotovo:
            self.vstup = None; self.spustit.setEnabled(False); self.casovac.start()      # do prepoctu nejde nic poslat na desku

    def pocita(self):
        return self.casovac.isActive() or self.vyp_vlakno is not None

    def prepocitej(self):
        if self.vyp_vlakno:
            self.znovu = True; return
        if self.zdroj.currentIndex() == 1 and not self.cesta:
            self.stav.setText("Otevři soubor se signálem."); return
        u = dict(uloha=self.uloha.currentIndex(), seed=self.seed.value(), snr=self.snr.value(), stred=self.stred.value(), std=self.std.value(), ref=self.ref.currentIndex(), f=self.f_ref.value(), zpozdeni=self.zpozdeni.value())
        alg, taps = self.alg.currentText(), 16 if self.alg.currentText() == FPGA else self.taps_n
        z = dict(cesta=self.cesta if self.zdroj.currentIndex() == 1 else None, surovy=self.surovy, trida=max(self.trida.currentIndex(), 0), zaznam=self.zaznam.value(),
                 fs=self.fs.hodnota(), f0=self.f0.hodnota(), T=self.T.hodnota(), od=self.usek_od.value(), delka=self.usek_do.value())
        par = dict(self.par.get(alg, {})); self.stav.setText("Počítám…"); self.vyp_vlakno = self._vlakno(lambda _: spocitej(z, u, alg, taps, par), None, self._spocitano)

    def _vlakno(self, f, dil, konec):
        t = QThread(self); t.prace = Prace(f); t.prace.moveToThread(t); t.started.connect(t.prace.spust)
        if dil:
            t.prace.dil.connect(dil)
        t.prace.konec.connect(konec); t.start(); return t

    def _spocitano(self, v):
        self.vyp_vlakno.quit(); self.vyp_vlakno.wait(); self.vyp_vlakno = None
        if self.znovu or self.casovac.isActive():
            self.znovu = False; self.casovac.start(); return
        if isinstance(v, Exception):
            self.stav.setText(f"Nejde spočítat: {v}"); return
        for k, x in v.items():
            setattr(self, k, x)
        self.vstup = np.column_stack([np.floor(q * o.S + 0.5).astype(np.int64) for q in (self.x, self.d)]); self.model_e = np.round(self.e * o.S).astype(np.int64)
        self.spustit.setEnabled(self.vlakno is None); self.zahod_desku(); self.t = self.t0 + np.arange(len(self.d)) / self.fs_; alg = self.alg.currentText()
        self.stav.setText(" ".join(filter(None, (self.poznamka, "" if self.lista.deska() else "Model počítá stejnou aritmetikou jako VHDL." if alg == FPGA else "Výpočet v plovoucí řádové čárce."))))
        if self.surovy is not None and self.zdroj.currentIndex() == 1:
            self.oblast.blockSignals(True); self.oblast.setBounds((0, len(self.surovy[0]) / self.fs_)); self.oblast.setRegion((self.t[0], self.t[-1])); self.oblast.blockSignals(False)
        self.kresli(); self.g_cas.setXRange(self.t[-min(100, len(self.t))], self.t[-1], padding=0.01)
        a = len(self.surovy[0]) / self.fs_ if self.zdroj.currentIndex() == 1 else None      # u souboru je v grafu Vstup cely zaznam
        for k in ("vstup", "vystup", "chyba", "mse"):
            self.grafy[k].setXRange(*((0, a) if k == "vstup" and a else (self.t[0], self.t[-1])), padding=0.01); self.grafy[k].enableAutoRange(axis="y")

    def chci_spektrum(self):
        return {"xy": not self.ch}                          # FFT blok dostane signal pred filtrem a vysledek

    def _z_grafu(self):
        a, b = self.oblast.getRegion()
        for w, x in ((self.usek_od, a), (self.usek_do, max(b - a, 0.001))):
            w.blockSignals(True); w.setValue(x); w.blockSignals(False)
        self.zmena()

    def kresli(self, *_):
        if self.vstup is None:
            return
        y, e = (self.y, self.e) if self.deska_e is None else (self.deska_e[:, 0] / o.S, self.deska_e[:, 1] / o.S)
        v, z, m = e if self.ch else y, zarusen(self.uloha.currentIndex(), self.x, self.d), self.meritko; h = self.h if self.deska_e is None else hodnoceni(self.s, z, self.x, self.d, e, v, 16)
        for k, j in (("pred", " dB"), ("po", " dB"), ("zisk", " dB"), ("ustaleni", "")):
            self.karty[k].setText(cz(h[k], 1 if j else 0, j))
        self.k_d.setData(self.t, z * m); self.k_v.setData(self.t, v * m); self.k_s.setData(self.t, self.s * m) if self.s is not None else self.k_s.setData([], [])
        for g in (self.g_cas, self.grafy["vstup"], self.grafy["vystup"], self.grafy["chyba"]):
            g.setLabel("left", f"amplituda ({self.jednotka})" if self.jednotka != "–" else "amplituda", color=TEXT2)
        self.g_uc.setLabel("left", "zbytkové rušení (dB)" if self.s is not None else "MSE (dB)", color=TEXT2); i = np.arange(0, len(h["krivka"]), h["okno"]); self.k_uc.setData(i + h["okno"], h["krivka"][i])      # jeden bod = prumer z useku, useky se neprekryvaji
        self.k_y.setData(self.t, y * m); self.k_e.setData(self.t, e * m); o_ = h["okno"]; m2 = 10 * np.log10(np.maximum(klouzavy(e ** 2, o_)[::o_], 1e-12)); self.k_mse.setData(self.t[o_ - 1::o_][:len(m2)], m2)
        if self.zdroj.currentIndex() == 1:                          # cely soubor, aby slo tazenim vybrat usek
            c = self.surovy[0]; self.k_vst.setData(np.arange(len(c)) / self.fs_, c)
        else:
            self.k_vst.setData(self.t, z * m)
        k = len(v) // 2
        fpga = self.spektrum["z"] if self.spektrum and self.spektrum.get("z") is not None else None
        if fpga is None:                                            # spektrum az po ustaleni
            spektra = [fft_mag(sig[k:] * np.hanning(len(sig) - k) * 2, self.fs_) for sig in (z, v)]; spektra = [(f, 2 * a) for f, a in spektra]
        else:
            spektra = [(np.arange(512) * self.fs_ / 1024, a) for a in fft_model.spektra(fpga)]
        self.t_spektrum.setText("Spektrum (FFT na PC)" if fpga is None else "Spektrum (FFT blok v desce, 1024 bodů)")
        for kr, (f, a) in zip((self.k_s1, self.k_s2), spektra):
            a = a * m; kr.setData(f, 20 * np.log10(np.maximum(a, 1e-6)) if self.db.isChecked() else a)
        self.grafy["spektrum"].setLabel("left", "amplituda (dB)" if self.db.isChecked() else "amplituda", color=TEXT2); self.grafy["spektrum"].autoRange()
        for g in (self.g_cas, self.g_uc, *self.grafy.values()):
            g.uprav_body()
        for i, (k, t, vyznam) in enumerate(KRITERIA):
            x = h[k]; bunky(self.krit, i, [t, "–" if not np.isfinite(x) else cz(x, 0) if k == "n90" else cz(x, 2) if k in ("pred", "po", "zisk") else f"{x:.3g}".replace(".", ",").replace("-", "−"), "   " + vyznam], (0, 2))

    # ---------------- porovnani a ukladani ----------------
    def porovnej(self):
        if self.vstup is None or self.por_vlakno:
            return
        s, x, d, ch, z, taps, par = self.s, self.x, self.d, self.ch, zarusen(self.uloha.currentIndex(), self.x, self.d), self.taps_n, {k: dict(v) for k, v in self.par.items()}
        self.hlava = f"úloha: {self.uloha.currentText()}, {len(d)} vzorků, {taps} koeficientů (FPGA vždy 16), " + "; ".join(f"{k} {v}" for k, v in par.items())

        def f(dil):
            for alg in [FPGA] + list(PARAMS):
                t = time.perf_counter()
                try:
                    n = 16 if alg == FPGA else taps; y, e = filtruj(alg, x, d, n, par.get(alg, {})); cas = time.perf_counter() - t
                    h = hodnoceni(s, z, x, d, e, e if ch else y, n); dil([alg.split(" (")[0], cz(h["po"]), cz(10 * np.log10(max(h["mse"], 1e-12))), cz(h["ustaleni"], 0), cz(1e3 * cas, 0)])
                except Exception:                                   # jeden algoritmus nesmi zastavit porovnani
                    dil([alg.split(" (")[0], "diverguje", "–", "–", "–"])
        self.tab.setRowCount(0); self.vysledky = []; self.b_por.setEnabled(False); self.b_csv.setEnabled(False); self.por_vlakno = self._vlakno(f, self._radek, self._konec_porovnani)

    def _radek(self, t):
        bunky(self.tab, self.tab.rowCount(), t); self.vysledky.append(t)

    def _konec_porovnani(self, _):
        self.por_vlakno.quit(); self.por_vlakno.wait(); self.por_vlakno = None; self.b_por.setEnabled(self.vlakno is None); self.b_csv.setEnabled(True)

    def uloz_csv(self):
        kam = o.BP / "results"; kam.mkdir(exist_ok=True); f = kam / f"porovnani_{datetime.now():%Y%m%d_%H%M%S}.csv"
        with open(f, "w", newline="", encoding="utf-8-sig") as g:
            w = csv.writer(g, delimiter=";"); w.writerow([self.hlava]); w.writerow(["algoritmus", "SNR po (dB)", "MSE (dB)", "ustálení (vzorků)", "výpočet v PC (ms)"]); w.writerows(self.vysledky)
        self.stav.setText(f"Uloženo: results/{f.name}")

    def _zapis(self, klic, f):
        g = self.grafy[klic]
        if f.suffix.lower() == ".csv":
            c = [k.getOriginalDataset() for k in g.getPlotItem().listDataItems()]
            np.savetxt(f, np.column_stack([c[0][0]] + [k[1] for k in c]), delimiter=",", header="x," + ",".join("y" + str(i + 1) for i in range(len(c))) if len(c) > 1 else "x,y", comments="")
        else:
            self.pohled.setCurrentIndex(1); QApplication.processEvents(); e = ImageExporter(g.getPlotItem()); e.parameters()["width"] = 1600; e.export(str(f))

    def uloz_graf(self, klic):
        if self.vstup is None:
            self.stav.setText("Není co uložit."); return
        f, _ = QFileDialog.getSaveFileName(self, "Uložit graf", f"{klic}.png", "PNG (*.png);;CSV (*.csv)")
        if f:
            f = Path(f); f = f if f.suffix.lower() in (".png", ".csv") else f.with_name(f.name + ".png"); self._uloz([(klic, f)])

    def uloz_vse(self):
        if self.vstup is None:
            self.stav.setText("Není co uložit."); return
        s = QFileDialog.getExistingDirectory(self, "Složka pro grafy")
        if s:
            self._uloz([(k, Path(s) / f"{k}.{p}") for k in self.grafy for p in ("png", "csv")])

    def _uloz(self, co):
        try:
            for k, f in co:
                self._zapis(k, f)
        except OSError as err:
            self.stav.setText(f"Uložit nejde: {err}"); return
        self.stav.setText(f"Uloženo souborů: {len(co)}.")


def spocitej(z, u, alg, taps, par):
    """Cely vypocet pro stranku: signal, uloha, filtr, kriteria."""
    poznamka, t0, surovy, jednotka = "", 0.0, z["surovy"], "–"
    if z["cesta"]:
        surovy = surovy or nacti_soubor(z["cesta"], z["trida"], z["zaznam"]); c, fs, jednotka = surovy; fs = float(fs or z["fs"])
        a = int(z["od"] * fs); b = a + int(z["delka"] * fs) if z["delka"] else len(c); c, t0 = c[a:b], a / fs
    else:
        fs, n = z["fs"], int(min(z["fs"] * z["T"], NEJVIC + 1))
        if not 0 < z["f0"] < fs / 2:
            raise ValueError("kmitočet f0 musí být mezi nulou a polovinou fs")
        c = np.sin(2 * np.pi * z["f0"] * np.arange(n) / fs)
    if len(c) > NEJVIC:
        c = c[:NEJVIC]; poznamka = "Použito prvních 100 000 vzorků."
    s, meritko = normuj(c)
    if taps >= len(s):
        raise ValueError("koeficientů musí být méně než vzorků")
    x, d, cisty, ch = priprav(s, fs, u); y, e = filtruj(alg, x, d, taps, par); vysl = e if ch else y
    if z["cesta"] and u["uloha"] < 4:
        poznamka += " Rušení je k souboru přidané uměle."
    return dict(surovy=surovy, s=cisty, x=x, d=d, y=y, e=e, ch=ch, fs_=fs, t0=t0, meritko=meritko, jednotka=jednotka, poznamka=poznamka.strip(),
                h=hodnoceni(cisty, zarusen(u["uloha"], x, d), x, d, e, vysl, taps))

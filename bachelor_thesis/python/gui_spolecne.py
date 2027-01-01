"""Spolecne casti aplikace: vzhled, karty, grafy a vypocet na desce."""
from datetime import datetime
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QPainterPath, QValidator
from PySide6.QtWidgets import (QAbstractItemView, QDoubleSpinBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
                               QSlider, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)
import fft_model
import overeni_lms as o
import udp_klient

POZADI, PANEL, LINKA, TEXT, TEXT2, MODRA = "#101418", "#181d23", "#2a313a", "#eef1f4", "#98a2ad", "#338ced"
BARVY = {"vstup": "#e76624", "odecet": "#d28e05", "lms": "#338ced", "chmu": "#00a888"}
STYL = f"""
* {{ color: {TEXT}; font-family: 'Segoe UI Variable Text', 'Segoe UI', 'DejaVu Sans'; font-size: 13px; }}
QMainWindow, #plocha {{ background: {POZADI}; }}
#postranni {{ background: {PANEL}; border-right: 1px solid {LINKA}; }}
#karta {{ background: {PANEL}; border: 1px solid {LINKA}; border-radius: 10px; }}
QLabel {{ background: transparent; }}
#lista {{ background: {PANEL}; border-bottom: 1px solid {LINKA}; }}
#nazev {{ font-size: 17px; font-weight: 600; }}
#zalozka {{ background: transparent; border: 0; border-bottom: 2px solid transparent; border-radius: 0; padding: 15px 14px; color: {TEXT2}; font-size: 14px; }}
#zalozka:hover {{ color: {TEXT}; }}
#zalozka:checked {{ background: transparent; color: {TEXT}; border-bottom: 2px solid {MODRA}; }}
#nadpis {{ font-weight: 600; }}
#popis {{ color: {TEXT2}; font-size: 12px; }}
#cislo {{ font-size: 25px; font-weight: 600; }}
QComboBox, QLineEdit {{ background: {POZADI}; border: 1px solid {LINKA}; border-radius: 7px; padding: 7px 10px; }}
QComboBox:focus, QLineEdit:focus {{ border-color: {MODRA}; }}
QComboBox::drop-down {{ border: 0; width: 26px; }}
QComboBox::down-arrow {{ image: none; width: 0; height: 0; border-left: 4px solid {POZADI}; border-right: 4px solid {POZADI}; border-top: 5px solid {TEXT2}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINKA}; selection-background-color: {MODRA}; }}
QPushButton {{ background: {POZADI}; border: 1px solid {LINKA}; border-radius: 7px; padding: 8px 12px; }}
QPushButton:hover {{ border-color: {MODRA}; }}
QPushButton:checked {{ background: #1d3f63; border-color: {MODRA}; }}
QPushButton:disabled {{ color: #5d6670; border-color: {LINKA}; }}
#hlavni {{ background: #1f6fc4; border: 0; font-weight: 600; padding: 10px; }}
#hlavni:hover {{ background: #2a7fd8; }}
#hlavni:disabled {{ background: #26303b; }}
QDoubleSpinBox, QSpinBox {{ background: {POZADI}; border: 1px solid {LINKA}; border-radius: 7px; padding: 6px 8px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{ width: 0; }}
QTableWidget {{ background: transparent; border: 0; gridline-color: {LINKA}; }}
QHeaderView::section {{ background: transparent; color: {TEXT2}; border: 0; border-bottom: 1px solid {LINKA}; padding: 6px; }}
QHeaderView, QTableCornerButton::section {{ background: transparent; border: 0; }}
QTableWidget::item {{ border-bottom: 1px solid {LINKA}; padding: 4px; }}
QTableWidget::item:selected {{ background: #1d3f63; }}
QTabWidget::pane {{ border: 0; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {TEXT2}; border: 0; border-bottom: 2px solid {LINKA}; padding: 7px 10px; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {MODRA}; }}
#stranka {{ background: transparent; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {TEXT2}; border-radius: 4px; background: {POZADI}; }}
QCheckBox::indicator:checked {{ background: {MODRA}; border-color: {MODRA}; }}
QMenu {{ background: {PANEL}; color: {TEXT}; border: 1px solid {LINKA}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; }}
QMenu::item:selected {{ background: #1d3f63; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: {LINKA}; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {LINKA}; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINKA}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {MODRA}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QProgressBar {{ background: {LINKA}; border: 0; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {MODRA}; border-radius: 3px; }}
"""


def stitek(text, jmeno="", zalomit=False):
    w = QLabel(text); w.setObjectName(jmeno); w.setWordWrap(zalomit)
    return w


def karta(nadpis, sirka=14):
    """Ramecek s nadpisem. Vraci (ramecek, radek nadpisu, svisle rozlozeni)."""
    k = QFrame(objectName="karta"); v = QVBoxLayout(k); v.setContentsMargins(sirka, 10, sirka, 8); v.setSpacing(4)
    h = QHBoxLayout(); t = stitek(nadpis, "nadpis"); h.addWidget(t); h.addStretch(1); v.addLayout(h)
    k.titulek = t
    return k, h, v

def karty_cisel(polozky):
    """Rada karet s velkym cislem. Vraci (rozlozeni, slovnik popisku)."""
    h = QHBoxLayout(); h.setSpacing(12); d = {}
    for klic, t in polozky:
        k = QFrame(objectName="karta"); g = QVBoxLayout(k); g.setContentsMargins(14, 10, 14, 10); g.setSpacing(2)
        c = stitek("–", "cislo"); g.addWidget(stitek(t, "popis")); g.addWidget(c); h.addWidget(k, 1); d[klic] = c
    return h, d

class Desetinne(QDoubleSpinBox):
    """Pole pro desetinne cislo. Bere carku i tecku a nepise zbytecne nuly."""
    def __init__(self, x, lo, hi, krok=1.0, mist=6):
        super().__init__(decimals=mist, minimum=lo, maximum=hi, singleStep=krok); self.setKeyboardTracking(False); self.setValue(x)

    def textFromValue(self, v):
        t = f"{v:.{self.decimals()}f}"; return (t.rstrip("0").rstrip(".") if "." in t else t).replace(".", ",")

    def valueFromText(self, t):
        try:
            return float(t.replace(",", ".").replace(" ", ""))
        except ValueError:
            return self.value()

    def validate(self, t, i):
        try:
            v = float(t.replace(",", ".").replace(" ", "")); return (QValidator.Acceptable if self.minimum() <= v <= self.maximum() else QValidator.Intermediate), t, i
        except ValueError:
            return (QValidator.Intermediate if t.strip() in ("", "-", ",", ".", "-,", "-.") or t.lower().rstrip("+-").endswith("e") else QValidator.Invalid), t, i


def zalozky():
    z = QTabWidget(); z.setDocumentMode(True); z.tabBar().setDrawBase(False); z.tabBar().setExpanding(False); return z


def tabulka(sloupce):
    t = QTableWidget(0, len(sloupce)); t.setHorizontalHeaderLabels(sloupce); t.verticalHeader().hide(); t.verticalHeader().setDefaultSectionSize(26); t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers); t.setSelectionBehavior(QAbstractItemView.SelectRows); t.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); t.viewport().setAutoFillBackground(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents); t.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch); return t


def bunky(t, i, hodnoty, vlevo=(0,)):
    if i == t.rowCount():
        t.insertRow(i)
    for j, w in enumerate(hodnoty):
        b = QTableWidgetItem(w); b.setTextAlignment((Qt.AlignLeft if j in vlevo else Qt.AlignRight) | Qt.AlignVCenter); t.setItem(i, j, b)


class Osa(pg.AxisItem):
    """Popisky s desetinnou carkou a mezerou mezi tisici."""
    def tickStrings(self, hodnoty, meritko, krok):
        return [t.replace("-", "−").replace(".", ",") if "e" in t or len(t.split(".")[0].lstrip("-")) < 5 else
                f"{float(t):,.0f}".replace(",", "\u202f").replace("-", "−") for t in super().tickStrings(hodnoty, meritko, krok)]


def krizek():
    c = QPainterPath(); c.moveTo(-0.5, -0.5); c.lineTo(0.5, 0.5); c.moveTo(-0.5, 0.5); c.lineTo(0.5, -0.5); return c


KRIZEK = krizek()


def body_pri_priblizeni(g, nejvic=120):
    """Vzorky jsou krizky x. Ukazou se, jakmile jich je videt tak malo, ze se neslijou."""
    def uprav(*_):
        a, b = g.getPlotItem().getViewBox().viewRange()[0]
        for c in g.getPlotItem().listDataItems():
            x = c.getOriginalDataset()[0]; n = 0 if x is None or not len(x) else int(((x >= a) & (x <= b)).sum()); chci = KRIZEK if 0 < n <= nejvic else None
            if c.opts["symbol"] is not chci:
                c.setSymbolBrush(None); c.setSymbolPen(pg.mkPen(c.opts["pen"].color(), width=1.5)); c.setSymbolSize(8); c.setSymbol(chci)
    g.getPlotItem().getViewBox().sigXRangeChanged.connect(uprav); g.uprav_body = uprav


def graf(x, y):
    g = pg.PlotWidget(background=PANEL, axisItems={k: Osa(k) for k in ("bottom", "left")}); p = g.getPlotItem(); p.setMenuEnabled(False); p.hideButtons(); p.showGrid(y=True, alpha=0.12)
    for osa, t in (("bottom", x), ("left", y)):
        p.setLabel(osa, t, color=TEXT2); p.getAxis(osa).setPen(LINKA); p.getAxis(osa).setTextPen(TEXT2); p.getAxis(osa).enableAutoSIPrefix(False)
    return g

def legenda(h, polozky):
    for t, b in polozky:
        h.addWidget(stitek(f"<span style='color:{b}'>━━</span>&nbsp; {t}")); h.addSpacing(10)

def cz(v, mist=1, jednotka=""):
    v = round(float(v), mist) + 0.0 if np.isfinite(v) else v       # + 0.0 odstrani zaporne nuly
    return (f"{v:.{mist}f}".replace("-", "−").replace(".", ",") + jednotka) if np.isfinite(v) else "–"


class Deska(QObject):
    """Vypocet na desce bezi v samostatnem vlakne, okno zustava ovladatelne."""
    postup, hotovo, chyba = Signal(int), Signal(object, float, int), Signal(str)

    def __init__(self, ip, vstup, spektrum=None):
        super().__init__(); self.ip, self.vstup, self.spektrum = ip, vstup, spektrum

    def spust(self):
        try:
            minule = [-1]

            def postup(n):
                p = 100 * n // len(self.vstup)
                if p != minule[0]:
                    minule[0] = p; self.postup.emit(p)
            v, cas, op, _ = udp_klient.filtruj(self.ip, self.vstup, 182, postup, self.spektrum)
            self.hotovo.emit(v, cas, op)
        except SystemExit as e:
            self.chyba.emit(str(e).replace("CHYBA: ", ""))
        except OSError as e:
            self.chyba.emit(f"síť: {e}")


class Stranka(QWidget):
    """Zaklad obou stranek: postranni panel, obsah a spusteni na desce.
    Potomek ma self.vstup (x, d v Q16.16), self.model_e a metody kresli a zamek."""
    def __init__(self, lista):
        super().__init__(objectName="plocha"); self.lista, self.vlakno, self.deska_e = lista, None, None
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        w = QWidget(objectName="postranni"); w.setFixedWidth(290); self.panel = QVBoxLayout(w)
        self.panel.setContentsMargins(20, 16, 20, 18); self.panel.setSpacing(8); h.addWidget(w)
        self.obsah = QVBoxLayout(); self.obsah.setContentsMargins(20, 18, 20, 18); self.obsah.setSpacing(12); h.addLayout(self.obsah, 1)

    def konec_panelu(self):
        self.spustit = QPushButton("Spustit na desce", objectName="hlavni"); self.spustit.clicked.connect(self.spust_desku)
        self.pruh = QProgressBar(textVisible=False); self.stav = stitek("", "popis", True); self.stav.setMinimumHeight(66); self.stav.setAlignment(Qt.AlignTop)
        for w in (self.spustit, self.pruh, self.stav):
            self.panel.addWidget(w)
        self.panel.addStretch(1)
        b = QPushButton("Uložit obrázek okna"); b.clicked.connect(self.uloz); self.panel.addWidget(b)

    def posuvnik(self, lo, hi, x):
        t = stitek("", "popis"); s = QSlider(Qt.Horizontal, minimum=lo, maximum=hi, value=x, pageStep=1)
        s.valueChanged.connect(self.zmena); self.panel.addWidget(t); self.panel.addWidget(s)
        return s, t

    def rezim(self, deska):
        self.spustit.setVisible(deska); self.pruh.setVisible(deska); self.pruh.setValue(0)
        self.stav.setText("" if deska else "Model počítá stejnou aritmetikou jako VHDL.")
        if not deska and self.deska_e is not None:
            self.zahod_desku(); self.kresli()

    def chci_spektrum(self):
        return None                                     # stranka Radar spektrum nepotrebuje

    def zahod_desku(self):
        self.deska_e = self.spektrum = None
        for k in ("shoda", "rychlost"):
            self.karty[k].setText("–")

    def spust_desku(self):
        if self.vlakno or getattr(self, "vstup", None) is None:
            return
        self.adresa = self.lista.ip.text().strip()
        self.zamek(True); self.lista.zamek(True); self.spustit.setEnabled(False); self.pruh.setValue(0)
        self.stav.setText(f"Posílám {len(self.vstup):,} vzorků…".replace(",", " "))
        self.vlakno = QThread(self); self.prace = Deska(self.adresa, self.vstup, self.chci_spektrum()); self.prace.moveToThread(self.vlakno)
        self.vlakno.started.connect(self.prace.spust); self.prace.postup.connect(self.pruh.setValue)
        self.prace.hotovo.connect(self._hotovo); self.prace.chyba.connect(self._chyba); self.vlakno.start()

    def _konec(self):
        self.vlakno.quit(); self.vlakno.wait(); self.vlakno = None
        self.zamek(False); self.lista.zamek(False); self.spustit.setEnabled(True)

    def _hotovo(self, v, cas, op):
        self._konec(); self.deska_e, self.spektrum = v, self.prace.spektrum; spatne = int((v[:, 1] != self.model_e).sum())
        self.karty["shoda"].setText("100 %" if not spatne else f"{spatne} chyb")
        self.karty["rychlost"].setText(f"{len(v) / cas / 1000:,.0f} tis./s".replace(",", " "))
        self.stav.setText(f"Hotovo za {cz(cas)} s, opakovaných paketů {op}. " +
                          ("Pozor, 127.0.0.1 je simulovaná deska, ne FPGA." if self.adresa.startswith("127.") else "Grafy ukazují výsledek z desky.") + self.zprava_fft())
        self.kresli()

    def zprava_fft(self):
        """Porovna spektrum z FFT bloku s modelem."""
        if self.spektrum is None:
            return ""
        if "od" not in self.spektrum:
            return " Na FFT je potřeba aspoň 1024 vzorků."
        if self.spektrum["z"] is None:
            return " FFT blok v desce neodpověděl, spektrum je z PC."
        u, xy = slice(self.spektrum["od"], self.spektrum["od"] + 1024), self.spektrum["xy"]
        ref = fft_model.fft(self.vstup[u, 0 if xy else 1], self.deska_e[u, 0 if xy else 1]); n = int((self.spektrum["z"] != ref).sum())
        return " Spektrum je z FFT bloku, shoda 100 %." if not n else f" FFT blok se od modelu liší v {n} hodnotách."

    def _chyba(self, t):
        self._konec(); self.pruh.setValue(0); self.stav.setText(f"Nepovedlo se: {t}")

    def uloz(self):
        kam = o.BP / "results"; kam.mkdir(exist_ok=True); f = kam / f"okno_{datetime.now():%Y%m%d_%H%M%S}.png"
        self.window().grab().save(str(f)); self.stav.setText(f"Uloženo: results/{f.name}")

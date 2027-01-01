"""Adaptive Filter: graficke rozhrani bakalarske prace.

  python -m pip install -r requirements.txt
  python aplikace.py                     radarova data ve slozce C:/fpga/radar
  python aplikace.py --data <slozka>

Stranka Radar:   potlaceni odrazu od terenu v datech CHMU
Stranka Signaly: adaptivni filtry ze semestralniho projektu na syntetickych a nactenych signalech
Vpravo nahore se voli, jestli LMS pocita model v PC, nebo deska pres Ethernet.
"""
import argparse, sys
from pathlib import Path
import pyqtgraph as pg
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QButtonGroup, QHBoxLayout, QLineEdit, QMainWindow, QPushButton, QStackedWidget, QVBoxLayout, QWidget
from gui_radar import Radar
from gui_signaly import Signaly
from gui_spolecne import STYL, o, stitek


class Lista(QWidget):
    def __init__(self):
        super().__init__(objectName="lista"); self.setFixedHeight(54)
        h = QHBoxLayout(self); h.setContentsMargins(20, 0, 20, 0); h.setSpacing(6)
        h.addWidget(stitek("Adaptive Filter", "nazev")); h.addSpacing(24); self.stranky, self.vypocet = QButtonGroup(self), QButtonGroup(self)
        for i, t in enumerate(("Radar", "Signály")):
            b = QPushButton(t, checkable=True, objectName="zalozka"); self.stranky.addButton(b, i); h.addWidget(b)
        h.addStretch(1); h.addWidget(stitek("Filtr LMS počítá", "popis"))
        for i, t in enumerate(("Model v PC", "Deska")):
            b = QPushButton(t, checkable=True); self.vypocet.addButton(b, i); h.addWidget(b)
        self.ip = QLineEdit("192.168.1.50"); self.ip.setFixedWidth(130); self.ip.setToolTip("IP adresa desky"); h.addWidget(self.ip)
        self.stranky.button(0).setChecked(True); self.vypocet.button(0).setChecked(True)

    def deska(self):
        return self.vypocet.checkedId() == 1

    def zamek(self, ano):
        for w in (*self.stranky.buttons(), *self.vypocet.buttons(), self.ip):
            w.setEnabled(not ano)


class Aplikace(QMainWindow):
    def __init__(self, slozka):
        super().__init__(); self.setWindowTitle("Adaptive Filter"); self.resize(1440, 900); self.setMinimumSize(1180, 760)
        ikona = o.BP.parent / "semestral_project/src/assets/icons/icon.ico"
        if ikona.exists():
            self.setWindowIcon(QIcon(str(ikona)))
        w = QWidget(objectName="plocha"); self.setCentralWidget(w); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        self.lista = Lista(); v.addWidget(self.lista); self.zasobnik = QStackedWidget(); v.addWidget(self.zasobnik, 1)
        self.radar, self.signaly = Radar(self.lista, slozka), Signaly(self.lista)
        for s in (self.radar, self.signaly):
            self.zasobnik.addWidget(s)
        self.lista.stranky.idClicked.connect(self.zasobnik.setCurrentIndex); self.lista.vypocet.idToggled.connect(lambda *_: self._rezim()); self._rezim()

    def _rezim(self):
        d = self.lista.deska(); self.lista.ip.setVisible(d)
        for s in (self.radar, self.signaly):
            s.rezim(d)

    def closeEvent(self, e):
        if self.radar.vlakno or self.signaly.vlakno or self.signaly.por_vlakno or self.signaly.vyp_vlakno:
            e.ignore()                                      # vlakno musi nejdriv dobehnout


def main():
    a = argparse.ArgumentParser(); a.add_argument("--data", type=Path, default=Path("C:/fpga/radar")); a = a.parse_args()
    app = QApplication(sys.argv[:1]); app.setStyle("Fusion"); app.setStyleSheet(STYL); pg.setConfigOptions(antialias=True)
    okno = Aplikace(a.data); okno.show(); sys.exit(app.exec())


if __name__ == "__main__":
    main()

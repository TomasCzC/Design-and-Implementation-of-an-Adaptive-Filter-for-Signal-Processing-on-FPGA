"""Stranka Radar: potlaceni odrazu od terenu v datech CHMU."""
import functools
from datetime import datetime
from pathlib import Path
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QGraphicsEllipseItem, QHBoxLayout,
                               QLabel, QPushButton, QVBoxLayout, QWidget)
import radar_lms as r
from gui_spolecne import BARVY, KRIZEK, PANEL, TEXT2, Stranka, bunky, cz, graf, karta, karty_cisel, legenda, stitek, tabulka, zalozky

ELEVACE = (0.1, 0.5, 0.9, 1.3, 1.7, 2.2, 3.2, 4.5, 6.3, 8.7, 13.7, 21.6)
LUT = np.array([pg.mkColor(b).getRgb() for b in r.BARVY_CHMU], np.uint8)          # stupnice CHMU
OBLASTI = (("celkem", "celkem"), ("teren", "terén"), ("ruseni mimo mapu", "rušení mimo mapu"), ("srazky mimo teren", "srážky mimo terén"), ("srazky pres teren", "srážky přes terén"))
METODY = (("vstup", "bez filtru", BARVY["vstup"]), ("odecet", "odečtení mapy", "#9aa4b2"), ("lms", "LMS", BARVY["lms"]))
nacti = functools.lru_cache(maxsize=24)(r.priprav)


class Mapa(QFrame):
    """Radarova mapa. Kliknuti nebo tazeni vybere paprsek."""
    azimut = Signal(int)
    ukazatel = Signal(str)
    BODU, DOSAH = 640, 260.0

    def __init__(self, nadpis):
        super().__init__(objectName="karta")
        v = QVBoxLayout(self); v.setContentsMargins(12, 10, 12, 8); v.setSpacing(4)
        self.nadpis = nadpis if isinstance(nadpis, QWidget) else stitek(nadpis, "nadpis")
        self.nadpis.setFixedHeight(32); v.addWidget(self.nadpis)
        self.graf = pg.PlotWidget(background=PANEL); v.addWidget(self.graf, 1)
        p = self.graf.getPlotItem(); p.hideAxis("left"); p.hideAxis("bottom"); p.hideButtons(); p.setMenuEnabled(False)
        p.setAspectLocked(True); p.setRange(xRange=(-265, 265), yRange=(-265, 265), padding=0); p.setMouseEnabled(False, False)
        self.obraz = pg.ImageItem(axisOrder="row-major"); self.obraz.setLookupTable(LUT); self.obraz.setLevels((0, 15))
        self.podklad = QGraphicsEllipseItem(-self.DOSAH, -self.DOSAH, 2 * self.DOSAH, 2 * self.DOSAH); self.podklad.setBrush(pg.mkBrush("#d3d6d9")); self.podklad.setPen(pg.mkPen(None)); p.addItem(self.podklad)
        p.addItem(self.obraz)
        for km in (100, 200):
            k = QGraphicsEllipseItem(-km, -km, 2 * km, 2 * km); k.setPen(pg.mkPen("#7d858d", width=1)); p.addItem(k)
            t = pg.TextItem(f"{km} km", color="#1b1f24", anchor=(0.5, 1), fill=pg.mkBrush(211, 214, 217, 190)); t.setPos(0, km); p.addItem(t)
        self.paprsek = pg.PlotDataItem(pen=pg.mkPen("#111111", width=1.8, style=Qt.DashLine)); p.addItem(self.paprsek)
        self.graf.scene().sigMouseMoved.connect(self._pohyb)
        self.graf.scene().sigMouseClicked.connect(lambda e: self._vyber(e.scenePos()))
        s = (np.arange(self.BODU) + 0.5) / self.BODU * 2 * self.DOSAH - self.DOSAH
        x, y = np.meshgrid(s, s)
        self._km, self._az = np.hypot(x, y), (np.degrees(np.arctan2(x, y)) % 360).astype(int) % 360
        self.data, self.bin_km = None, 0.4

    def _bod(self, scena):
        b = self.graf.getPlotItem().vb.mapSceneToView(scena)
        return np.hypot(b.x(), b.y()), int(np.degrees(np.arctan2(b.x(), b.y())) % 360) % 360

    def _pohyb(self, scena):
        if self.data is None or not self.graf.sceneBoundingRect().contains(scena):
            return
        km, az = self._bod(scena); b = int(km / self.bin_km)
        if b < self.data.shape[1]:
            v = self.data[az, b]
            self.ukazatel.emit(f"azimut {az}°, {km:.0f} km: " + ("bez echa" if v <= r.DNO else f"{v:.1f} dBZ"))
        if QApplication.mouseButtons() & Qt.LeftButton:
            self.azimut.emit(az)

    def _vyber(self, scena):
        self.azimut.emit(self._bod(QPointF(scena))[1])

    def ukaz(self, data, bin_km):
        self.data, self.bin_km = data, bin_km
        b = (self._km / bin_km).astype(int); mimo = b >= data.shape[1]
        v = data[self._az, np.where(mimo, 0, b)].astype(np.float32)
        v = np.clip(np.floor((v - r.PRAH) / 4), 0, 14) + np.where(mimo | (v < r.PRAH), np.nan, 0.5)      # cislo stupne, pod 4 dBZ nic
        self.obraz.setImage(v, autoLevels=False)
        self.obraz.setRect(-self.DOSAH, -self.DOSAH, 2 * self.DOSAH, 2 * self.DOSAH)      # az po setImage, predtim neni znama velikost

    def oznac(self, az):
        a = np.radians(az + 0.5); self.paprsek.setData([0, self.DOSAH * np.sin(a)], [0, self.DOSAH * np.cos(a)])


class Radar(Stranka):
    def __init__(self, lista, slozka):
        super().__init__(lista); self.slozka, self.az, self.vstup = slozka, 20, None
        self.casovac = QTimer(self, singleShot=True, interval=40); self.casovac.timeout.connect(self.prepocitej)
        v = self.panel; v.addWidget(stitek("Potlačení odrazů od terénu v datech radaru Skalky", "popis", True)); v.addSpacing(8)
        v.addWidget(stitek("Měření", "nadpis"))
        self.cas = QComboBox(); self.cas.currentIndexChanged.connect(self.zmena); v.addWidget(self.cas)
        self.elevace = QComboBox(); self.elevace.addItems([f"Elevace {e:.1f}°".replace(".", ",") for e in ELEVACE])
        self.elevace.currentIndexChanged.connect(self.zmena); v.addWidget(self.elevace)
        b = QPushButton("Otevřít složku s daty"); b.clicked.connect(self.vyber_slozku); v.addWidget(b); v.addSpacing(12)
        v.addWidget(stitek("Nepřesnost mapy terénu", "nadpis"))
        self.posun, self.t_posun = self.posuvnik(0, 8, 0); self.kalibrace, self.t_kal = self.posuvnik(-10, 10, 0)
        b = QPushButton("Vrátit přesnou mapu"); b.clicked.connect(lambda: (self.posun.setValue(0), self.kalibrace.setValue(0))); v.addWidget(b); v.addSpacing(12)
        self.konec_panelu()
        h, self.karty = karty_cisel((("vstup", "Chyba v místech terénu: bez filtru"), ("odecet", "Prosté odečtení mapy"), ("lms", "Filtr LMS"),
                                     ("shoda", "Shoda desky s modelem"), ("rychlost", "Rychlost desky")))
        self.obsah.addLayout(h); self.pohled = zalozky(); self.obsah.addWidget(self.pohled, 1); self._mapy(); self._chyby()
        self.pohled.currentChanged.connect(self.kresli); self.nacti_slozku()

    def _zalozka(self, nazev):
        w = QWidget(objectName="stranka"); v = QVBoxLayout(w); v.setContentsMargins(0, 12, 0, 0); v.setSpacing(12); self.pohled.addTab(w, nazev); return v

    def _mapy(self):
        obsah = self._zalozka("Mapy")
        self.prostredni = QComboBox(); self.prostredni.addItems(["Výstup filtru LMS", "Prosté odečtení mapy", "Mapa terénu (vstup x)"])
        self.prostredni.currentIndexChanged.connect(self.kresli)
        self.mapy = [Mapa("Vstup s rušením"), Mapa(self.prostredni), Mapa("Korekce ČHMÚ")]
        m = QHBoxLayout(); m.setSpacing(12)
        for x in self.mapy:
            x.azimut.connect(self.nastav_azimut); x.ukazatel.connect(lambda t: self.kde.setText(t)); m.addWidget(x, 1)
        obsah.addLayout(m, 3)
        l = QHBoxLayout(); self.kde = stitek("Najeď na mapu, kliknutím vybereš paprsek", "popis"); l.addWidget(self.kde); l.addStretch(1)
        l.addWidget(stitek("dBZ", "popis"))                                   # legenda po stupnich jako na snimcich CHMU
        pas = QHBoxLayout(); pas.setSpacing(0); l.addLayout(pas)
        for db, b in zip(r.STUPNE, r.BARVY_CHMU):
            c = QLabel(str(db)); c.setAlignment(Qt.AlignCenter); c.setFixedSize(26, 18); jas = pg.mkColor(b).lightness()
            c.setStyleSheet(f"background:{b}; color:{'#ffffff' if jas < 115 or db in (4, 8, 12, 16, 52, 56) else '#000000'}; font-size:11px; font-weight:600;"); pas.addWidget(c)
        obsah.addLayout(l)
        k, hl, g = karta(""); self.t_paprsek = k.titulek; self.profil = graf("vzdálenost (km)", "odrazivost (dBZ)"); self.krivky = {}
        self.profil.setMouseEnabled(False, False); self.profil.setYRange(r.DNO, 70, padding=0.02)
        for klic, sirka in (("vstup", 1.5), ("lms", 2.2), ("chmu", 1.8)):
            self.krivky[klic] = self.profil.plot(pen=pg.mkPen(BARVY[klic], width=sirka))
        legenda(hl, (("vstup", BARVY["vstup"]), ("po filtru LMS", BARVY["lms"]), ("korekce ČHMÚ", BARVY["chmu"])))
        g.addWidget(self.profil); obsah.addWidget(k, 2)

    def _chyby(self):
        """Chyba proti korekci CHMU podle oblasti a podle posunu mapy, pro zvolene mereni a elevaci."""
        obsah = self._zalozka("Chyby podle oblastí"); leg = [(t, b) for _, t, b in METODY]
        k, hl, g = karta("Chyba proti korekci ČHMÚ"); legenda(hl, leg); self.g_obl = graf("", "chyba (dB)"); self.g_obl.setMouseEnabled(False, False); g.addWidget(self.g_obl); obsah.addWidget(k, 3)
        self.g_obl.getAxis("bottom").setTicks([[(i, t) for i, (_, t) in enumerate(OBLASTI)]]); self.sloupce = []
        for i, (_, _, b) in enumerate(METODY):
            s = pg.BarGraphItem(x=np.arange(len(OBLASTI)) + 0.25 * (i - 1), height=np.zeros(len(OBLASTI)), width=0.23, brush=b, pen=None); self.g_obl.addItem(s); self.sloupce.append(s)
        dole = QHBoxLayout(); dole.setSpacing(12); obsah.addLayout(dole, 2)
        k, _, g = karta("Hodnoty"); self.tab = tabulka(["Oblast", "Plocha", "Bez filtru", "Odečtení", "LMS"]); g.addWidget(self.tab); dole.addWidget(k, 1)
        k, hl, g = karta("Terén: vliv posunu mapy (model)"); legenda(hl, leg[1:]); self.g_pos = graf("posun mapy (počet binů)", "chyba (dB)"); self.g_pos.setMouseEnabled(False, False); g.addWidget(self.g_pos); dole.addWidget(k, 1)
        self.k_pos = [self.g_pos.plot(pen=pg.mkPen(b, width=2), symbol=KRIZEK, symbolSize=10, symbolBrush=None, symbolPen=pg.mkPen(b, width=2)) for _, _, b in METODY[1:]]
        self.zde = pg.InfiniteLine(angle=90, pen=pg.mkPen(TEXT2, style=Qt.DashLine)); self.g_pos.addItem(self.zde)

    def _kresli_chyby(self):
        rmse = lambda v, m: float(np.sqrt(np.mean((v - self.z)[m] ** 2))) if m.any() else np.nan
        obl = r.oblasti(self.u, self.z, self.m0); h = np.array([[rmse(v, obl[k]) for k, _ in OBLASTI] for v in (self.u, self.odecet, self.lms)])
        for s, v in zip(self.sloupce, h):
            s.setOpts(height=np.nan_to_num(v))
        for i, (k, t) in enumerate(OBLASTI):
            bunky(self.tab, i, [t.replace("\n", " "), cz(100 * obl[k].mean(), 1, " %")] + [cz(v, 1, " dB") for v in h[:, i]])
        vid = [r.viditelnost(self.u, self.z, self.m0, v) for v in (self.u, self.odecet, self.lms)]
        for i, (t, k) in enumerate((("viditelné odrazy terénu", 0), ("ztracené srážky", 2))):
            bunky(self.tab, len(OBLASTI) + i, [t, "od 4 dBZ"] + [cz(100 * v[k] / v[k + 1], 1, " %") if v[k + 1] else "–" for v in vid])
        body = []
        for p in range(9):
            m = r.poskod(self.m0, p, self.kalibrace.value()); v = r.vstup(self.u, m)
            body.append((rmse(np.maximum(self.u - (m - r.DNO), r.DNO), self.teren), rmse(r.na_dbz(r.jadro(v[:, 0], v[:, 1], r.MU), self.u.shape), self.teren)))
        for k, y in zip(self.k_pos, zip(*body)):
            k.setData(range(9), y)
        self.zde.setValue(self.posun.value()); self.g_pos.setYRange(0, np.nanmax(body) if np.isfinite(body).any() else 1)

    def zamek(self, ano):
        for w in (self.cas, self.elevace, self.posun, self.kalibrace):
            w.setEnabled(not ano)

    def vyber_slozku(self):
        s = QFileDialog.getExistingDirectory(self, "Složka se soubory U_*.hdf a Z_*.hdf", str(self.slozka))
        if s:
            self.slozka = Path(s); self.nacti_slozku()

    def nacti_slozku(self):
        self.casy = r.najdi_mereni(self.slozka); testy = self.casy[2:]
        self.cas.blockSignals(True); self.cas.clear()
        for c in testy:
            self.cas.addItem(datetime.strptime(c, "%Y%m%d%H%M%S").strftime("%d. %m. %Y  %H:%M UTC"), c)
        self.cas.setCurrentIndex(len(testy) - 1); self.cas.blockSignals(False)
        if testy:
            self.prepocitej()
        else:
            self.stav.setText(f"Ve složce {self.slozka} nejsou aspoň tři dvojice U a Z z různých hodin. Vyber jinou složku.")

    def zmena(self):
        km = self.posun.value() * (0.4 if self.elevace.currentIndex() < 8 else 0.2)
        self.t_posun.setText(f"Posun mapy: {self.posun.value()} × bin ({km:.1f} km)".replace(".", ","))
        db = self.kalibrace.value()
        self.t_kal.setText("Kalibrace: " + (f"{db:+d} dB".replace("-", "−") if db else "0 dB"))
        if hasattr(self, "casovac"):
            self.casovac.start()

    def prepocitej(self):
        if self.cas.currentData() is None:
            return
        self.zmena(); self.casovac.stop()
        k = self.elevace.currentIndex() + 1; self.bin_km = 0.4 if k <= 8 else 0.2
        try:
            self.u, self.z, m0 = nacti(self.slozka, tuple(self.casy), self.cas.currentData(), k)
        except (OSError, KeyError) as e:
            self.stav.setText(f"Data nejdou přečíst: {e}"); return
        self.m0 = m0; self.mapa = r.poskod(m0, self.posun.value(), self.kalibrace.value())
        self.vstup = r.vstup(self.u, self.mapa); self.model_e = r.jadro(self.vstup[:, 0], self.vstup[:, 1], r.MU)
        self.odecet = np.maximum(self.u - (self.mapa - r.DNO), r.DNO); self.teren = r.oblasti(self.u, self.z, m0)["teren"]
        self.zahod_desku()
        self.kresli()

    def kresli(self, *_):
        if self.vstup is None:
            return
        self.lms = r.na_dbz(self.model_e if self.deska_e is None else self.deska_e[:, 1], self.u.shape)
        for klic, v in (("vstup", self.u), ("odecet", self.odecet), ("lms", self.lms)):
            e = (v - self.z)[self.teren]
            self.karty[klic].setText(cz(np.sqrt(np.mean(e ** 2)), 1, " dB") if e.size else "–")
        if self.pohled.currentIndex() == 1:
            self._kresli_chyby(); return
        for m, v in zip(self.mapy, (self.u, (self.lms, self.odecet, self.mapa)[self.prostredni.currentIndex()], self.z)):
            m.ukaz(v, self.bin_km)
        self.nastav_azimut(self.az)

    def nastav_azimut(self, az):
        self.az = az
        for m in self.mapy:
            m.oznac(az)
        if hasattr(self, "lms"):
            km = (np.arange(self.u.shape[1]) + 0.5) * self.bin_km
            for k, v in (("vstup", self.u), ("lms", self.lms), ("chmu", self.z)):
                self.krivky[k].setData(km, v[az])
            self.profil.setXRange(0, km[-1], padding=0); self.t_paprsek.setText(f"Řez paprskem, azimut {az}°")

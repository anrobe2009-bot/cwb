"""Zwei Symbole in der Taskleiste: arbeitet CWB, und wie viele Hintergrundprozesse laufen.

Reine Anzeige, ohne Ansagen. Die Farben sind fest und folgen bewusst nicht dem
Schalter "Farbe", sie muessen auf heller und dunkler Leiste lesbar bleiben.
"""

import logging
import sys

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

try:
    from .barrierefrei import nach_vorn
    from .zielfenster import eigenes_fenster_nach_vorn
except ImportError:
    from barrierefrei import nach_vorn
    from zielfenster import eigenes_fenster_nach_vorn

log = logging.getLogger("cwb.taskleiste")

TAKT_MS = 1000
GROESSEN = (16, 22, 24, 32, 48, 64)
# Die Leiste setzt das spaeter angemeldete Symbol links vor das fruehere.
VERSATZ_MS = 700


def lage(fenster_liste) -> tuple[bool, int]:
    """(arbeitet, Hintergrundprozesse) ueber alle offenen Werkbaenke."""
    arbeitet, anzahl = False, 0
    for fenster in list(fenster_liste):
        arbeitet = bool(fenster._auftrag_aktiv()) or arbeitet
        # Alle Werkbaenke lesen dasselbe Register, darum nicht addieren.
        anzahl = max(anzahl, fenster._hintergrund_stand.anzahl)
    return arbeitet, anzahl


def zahltext(anzahl: int) -> str:
    return "9+" if anzahl > 9 else str(anzahl)


def klartext(arbeitet: bool, anzahl: int) -> str:
    zustand = "arbeitet" if arbeitet else "läuft nicht"
    wort = "Hintergrundprozess" if anzahl == 1 else "Hintergrundprozesse"
    return f"CWB {zustand}, {anzahl} {wort}"


def _leinwand(groesse: int) -> tuple[QPixmap, QPainter]:
    bild = QPixmap(groesse, groesse)
    bild.fill(Qt.transparent)
    maler = QPainter(bild)
    maler.setRenderHint(QPainter.Antialiasing)
    maler.scale(groesse / 100, groesse / 100)
    return bild, maler


def _zustandsbild(arbeitet: bool, groesse: int) -> QPixmap:
    """Arbeitet: gruener Kreis. Sonst: rotes Quadrat. Ohne Rand, volle Flaeche."""
    bild, maler = _leinwand(groesse)
    maler.setPen(Qt.NoPen)
    if arbeitet:
        maler.setBrush(QColor("#00ff00"))
        maler.drawEllipse(QRectF(0, 0, 100, 100))
    else:
        maler.setBrush(QColor("#ff0000"))
        maler.drawRect(QRectF(0, 0, 100, 100))
    maler.end()
    return bild


def _zahlbild(anzahl: int, groesse: int) -> QPixmap:
    """Weisse Zahl auf Schwarz mit hellem Rand."""
    bild, maler = _leinwand(groesse)
    maler.setPen(QPen(QColor("#e6e6e6"), 7))
    maler.setBrush(QColor("#000000"))
    maler.drawRect(QRectF(3.5, 3.5, 93, 93))

    # Die Zahl als Umriss einpassen, so ist sie von der Systemschrift unabhaengig gross.
    schrift = QFont()
    schrift.setPixelSize(100)
    schrift.setWeight(QFont.Black)
    pfad = QPainterPath()
    pfad.addText(QPointF(0, 0), schrift, zahltext(anzahl))
    rahmen = pfad.boundingRect()
    if not rahmen.isEmpty():
        hoch = 78 / rahmen.height()
        # "9+" wird schmaler gestellt, damit es nicht an Hoehe verliert.
        breit = min(82 / rahmen.width(), hoch * 1.2)
        hoch = min(hoch, breit * 1.4)
        maler.translate(50, 50)
        maler.scale(breit, hoch)
        maler.translate(-rahmen.center())
        maler.fillPath(pfad, QColor("#ffffff"))
    maler.end()
    return bild


def _symbol(zeichne, wert) -> QIcon:
    icon = QIcon()
    for groesse in GROESSEN:
        icon.addPixmap(zeichne(wert, groesse))
    return icon


def holen(fenster) -> None:
    """Holt ein CWB-Fenster nach vorn, auch aus der Minimierung."""
    if fenster is None:
        return
    ketten = [fenster]
    while ketten[-1].parentWidget() is not None:
        ketten.append(ketten[-1].parentWidget().window())
    for teil in reversed(ketten):
        if teil.isMinimized():
            teil.setWindowState(teil.windowState() & ~Qt.WindowMinimized)
        teil.show()
    nach_vorn(fenster)
    # Unter X11 haelt die Fensterverwaltung activateWindow sonst zurueck.
    if sys.platform == "linux":
        eigenes_fenster_nach_vorn(int(fenster.winId()))


class Taskleiste(QObject):
    """Ohne Taskleiste bleiben die Symbole unsichtbar. Qt traegt sie nach, sobald
    eine erscheint (etwa beim Autostart vor der GNOME-Erweiterung)."""

    def __init__(self, anwendung, fenster_liste, fenster_waehlen):
        super().__init__(anwendung)
        self._fenster_liste = fenster_liste
        self._fenster_waehlen = fenster_waehlen
        self._stand = None
        self.zustand = QSystemTrayIcon(self)
        self.zahl = QSystemTrayIcon(self)
        self.menues, self.eintraege = [], []
        for symbol in (self.zustand, self.zahl):
            # GNOME reagiert ohne Menue nicht auf einen einfachen Klick und zeigt
            # keinen Tooltip, darum steht der Klartext auch im einzigen Eintrag.
            menue = QMenu()
            eintrag = menue.addAction("")
            eintrag.triggered.connect(self.fenster_holen)
            symbol.setContextMenu(menue)
            symbol.activated.connect(self._angeklickt)
            anwendung.aboutToQuit.connect(symbol.hide)
            self.menues.append(menue)
            self.eintraege.append(eintrag)
        self.aktualisieren()
        self.zahl.show()
        QTimer.singleShot(VERSATZ_MS, self, self.zustand.show)
        self._uhr = QTimer(self, interval=TAKT_MS)
        self._uhr.timeout.connect(self.aktualisieren)
        self._uhr.start()

    def aktualisieren(self) -> None:
        try:
            stand = lage(self._fenster_liste())
            if stand == self._stand:
                return
            arbeitet, anzahl = stand
            text = klartext(arbeitet, anzahl)
            self.zustand.setIcon(_symbol(_zustandsbild, arbeitet))
            self.zahl.setIcon(_symbol(_zahlbild, anzahl))
            for symbol, eintrag in zip((self.zustand, self.zahl), self.eintraege):
                symbol.setToolTip(text)
                eintrag.setText(f"{text}. Fenster nach vorn holen")
            self._stand = stand
        except Exception:  # noqa: BLE001
            log.exception("Taskleistensymbole nicht aktualisiert")

    def _angeklickt(self, grund) -> None:
        if grund != QSystemTrayIcon.ActivationReason.Context:
            self.fenster_holen()

    def fenster_holen(self) -> None:
        try:
            holen(self._fenster_waehlen())
        except Exception:  # noqa: BLE001
            log.exception("CWB-Fenster nicht nach vorn geholt")

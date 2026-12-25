"""
CWB - Code Workbench
Kachelreihe unter dem Fortschrittsbalken.

Enthaelt nur die staendig gebrauchten Befehle. Jede Kachel ist eine
Schaltflaeche mit eigener Pastellfarbe, einem Symbol und kleinem Text
darunter. Die Reihe verteilt die Breite gleichmaessig und bricht vor
der ersten zu schmalen Kachel um. Schrift und Farben kommen aus stil.qss.

Alle selteneren Befehle bleiben ueber ihre Tastenkuerzel erreichbar,
die Hilfe (F1) liest sie vor.
"""

import logging
from functools import partial

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

try:
    from .pfade import log_einrichten
except ImportError:
    from pfade import log_einrichten

log_einrichten()
log = logging.getLogger("cwb.tastenleiste")

# Die Ansage bei Mauszeiger liegt nicht mehr hier: sie gilt fuer das ganze
# Fenster und steht in core/zeigeransage.py. Jede Kachel traegt dafuer nur
# ihren Vorlesetext im barrierefreien Namen.

# Kacheln, deren Sichtbarkeit sich in den Einstellungen (Reiter "Kacheln")
# einzeln abschalten laesst - erkannt an der urspruenglichen Beschriftung,
# die als Kennung erhalten bleibt (core/fenster.py, `_kachel_eintraege`).
# Not-Aus und die Zugriffsplakette (Nur lesen / Lesen und Schreiben) stehen
# bewusst nicht darin: beide bleiben immer sichtbar. "Trotzdem hier
# ausfuehren" ebenfalls nicht: die blendet sich von selbst ein und aus,
# je nachdem ob ein Auftrag vorgemerkt ist (core/fenster.py, `_vormerkung_zeigen`).
KACHELN_SCHALTBAR = [
    "Ansage abbrechen",
    "Letzte Antwort",
    "Bericht-Text kopieren",
    "Bericht-Datei kopieren",
    "Berichtordner öffnen",
    "Warteschlange leeren",
    "Neu starten",
    "Projekt wechseln",
    "Einstellungen",
]

# Vorbelegung, solange einstellungen.json noch keinen Wert unter
# "sichtbare_kacheln" hat.
KACHELN_VOREINSTELLUNG = [
    "Neu starten",
    "Projekt wechseln",
    "Einstellungen",
    "Bericht-Text kopieren",
]


class Kachel(QPushButton):
    """Eine flache Kachel: Symbol oben, kleiner Text darunter.

    Die beiden Beschriftungen sind QLabel innerhalb der Schaltflaeche, damit
    Symbol und Text in stil.qss verschieden gross sein koennen. Sie nehmen
    keine Mausklicks an, jeder Klick landet auf der Schaltflaeche selbst.
    """

    def __init__(self, symbol: str, beschriftung: str, taste: str, farbe: str):
        super().__init__()
        self.setObjectName("kachel")
        self.setProperty("farbe", farbe)
        self.setProperty("ansage", beschriftung)
        self.setAccessibleName(beschriftung)
        self.setAccessibleDescription(f"Tastenkürzel {taste}" if taste else "")
        self.setToolTip(f"{beschriftung}  ({taste})" if taste else beschriftung)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        aufbau = QVBoxLayout(self)
        # Auch der vier Pixel breite Fokusrahmen muss frei bleiben.
        aufbau.setContentsMargins(5, 5, 5, 5)
        aufbau.setSpacing(2)

        self.symbol_feld = QLabel(symbol)
        self.symbol_feld.setObjectName("kachelsymbol")
        self.text_feld = QLabel(beschriftung)
        self.text_feld.setObjectName("kacheltext")
        # Die Breite bestimmt die Reihe. Eine Mindestbreite pro Spalte
        # wuerde das Verkleinern schon vor dem Umbruch verhindern.
        self.text_feld.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.symbol_feld.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.voller_text = beschriftung
        # Eigener Merker statt isHidden(): solange das Fenster noch nicht
        # angezeigt wurde, gilt in Qt jede Kachel als verborgen. Danach liesse
        # sich nicht unterscheiden, welche absichtlich ausgeblendet ist.
        self.verborgen = False

        for feld in (self.symbol_feld, self.text_feld):
            feld.setAlignment(Qt.AlignCenter)
            feld.setAttribute(Qt.WA_TransparentForMouseEvents)
            feld.setFocusPolicy(Qt.NoFocus)
            aufbau.addWidget(feld)

    def keyPressEvent(self, ereignis) -> None:
        """Leertaste klickt von Haus aus; die Eingabetaste tut es hier auch,
        damit eine Kachel mit beiden Tasten ausloesbar ist."""
        if ereignis.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not ereignis.isAutoRepeat() and self.isEnabled():
                self.click()
            ereignis.accept()
            return
        super().keyPressEvent(ereignis)

    def sizeHint(self) -> QSize:
        """QPushButton kennt die beiden eingebetteten Labels nicht."""
        rand = self.layout().contentsMargins()
        symbol = self.symbol_feld.sizeHint()
        text = self.text_feld.sizeHint()
        hoehe = (max(symbol.height(), self.symbol_feld.fontMetrics().height())
                 + max(text.height(), self.text_feld.fontMetrics().height())
                 + rand.top() + rand.bottom() + self.layout().spacing())
        return QSize(max(symbol.width(), text.width()) + rand.left() + rand.right(),
                     hoehe)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.sizeHint().height())

    def beschriften(self, text: str, ansage: str = "", symbol: str = "") -> None:
        """Aendert den kleinen Text und, wenn angegeben, Vorlesetext und
        Symbol. Der Kurzhinweis geht mit, damit Auge und Ohr dasselbe sagen."""
        self.voller_text = text
        self.text_feld.setText(text)
        if symbol:
            self.symbol_feld.setText(symbol)
        self.updateGeometry()
        if ansage:
            self.setAccessibleName(ansage)
            taste = str(self.accessibleDescription()).replace("Tastenkürzel ", "")
            self.setToolTip(f"{ansage}  ({taste})" if taste else ansage)

    def einfaerben(self, farbe: str) -> None:
        """Wechselt die Pastellfarbe. Welche Farbe wie aussieht, steht in
        stil.qss; hier steht nur ihre Nummer beziehungsweise ihr Name."""
        if str(self.property("farbe")) == str(farbe):
            return
        self.setProperty("farbe", str(farbe))
        self.style().polish(self)
        self.update()


class Kachelreihe(QWidget):
    """Reihe der staendig gebrauchten Befehle, die umbrechen darf.

    `eintraege` ist eine Liste aus (symbol, beschriftung, taste, farbe, ziel).
    Die Kacheln teilen sich die verfuegbare Breite gleichmaessig. Wird das
    Fenster so schmal, dass sie nebeneinander nicht mehr lesbar sind, ruecken
    sie in eine zweite und dritte Zeile - die Reihe zwingt das Fenster nie,
    breit zu bleiben.
    """

    def __init__(self, eintraege):
        super().__init__()
        self.setObjectName("kachelreihe")
        self.setAccessibleName("Befehlskacheln")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        self.raster = QGridLayout(self)
        # Zahl der Spalten, die gerade gilt. Erst ein Wechsel raeumt neu ein,
        # sonst wuerde jedes Groessenereignis das Raster umbauen.
        self._spalten = 0

        self.kacheln: list[Kachel] = []
        for symbol, beschriftung, taste, farbe, ziel in eintraege:
            if not callable(ziel):
                log.error("Kachel ohne aufrufbares Ziel: %s (%r)", beschriftung, ziel)
                continue
            kachel = Kachel(symbol, beschriftung, taste, farbe)
            # Zwei getrennte Verbindungen: erst die Logzeile, dann das Ziel
            # selbst - unmittelbar, ohne Zwischenschritt. Damit steht im Log
            # der echte Methodenname, und keine Huelle kann eine Ausnahme des
            # Ziels verschlucken.
            kachel.clicked.connect(partial(self._kachel_merken, beschriftung, ziel))
            kachel.clicked.connect(ziel)
            self.kacheln.append(kachel)
            log.info(
                "Kachel angelegt: %s (Taste %s) → %s",
                beschriftung, taste or "keine", getattr(ziel, "__name__", ziel),
            )
        self._einraeumen(len(self.kacheln) or 1)
        log.info(
            "Kacheln insgesamt angelegt: %d von %d", len(self.kacheln), len(eintraege)
        )

    # -- Umbruch ------------------------------------------------------------

    def _sichtbare(self) -> list[Kachel]:
        """Nur die Kacheln, die gerade gezeigt werden. Ausgeblendete zaehlen
        beim Umbruch nicht mit und hinterlassen keine Luecke im Raster."""
        return [kachel for kachel in self.kacheln if not kachel.verborgen]

    def _wunschbreite(self) -> int:
        """Breite, die eine Kachel gern haette - gemessen an der breitesten.
        Sie kommt aus Schrift und Stilblatt, nicht aus einer festen Zahl."""
        return max((kachel.sizeHint().width() for kachel in self._sichtbare()),
                   default=1)

    def minimumSizeHint(self) -> QSize:
        """Im Scrollbereich muss mindestens eine volle Kachel Platz haben."""
        masse = super().minimumSizeHint()
        rand = self.raster.contentsMargins()
        masse.setWidth(self._wunschbreite() + rand.left() + rand.right())
        return masse

    def _spalten_berechnen(self) -> int:
        """Wie viele Kacheln nebeneinander passen, ohne dass eine unter ihre
        Wunschbreite gedrueckt wird. Mindestens eine, hoechstens alle."""
        sichtbare = self._sichtbare()
        if not sichtbare:
            return 1
        rand = self.raster.contentsMargins()
        abstand = max(self.raster.horizontalSpacing(), 0)
        breite = self.width() - rand.left() - rand.right()
        wunsch = self._wunschbreite() + abstand
        if wunsch <= 0 or breite <= 0:
            return len(sichtbare)
        passen = int((breite + abstand) // wunsch)
        return max(1, min(len(sichtbare), passen))

    def _einraeumen(self, spalten: int) -> None:
        """Raeumt die sichtbaren Kacheln in so viele Spalten ein. Alle Spalten
        dehnen sich gleich, damit die Kacheln gleich breit bleiben."""
        sichtbare = self._sichtbare()
        if spalten == self._spalten or not sichtbare:
            return
        try:
            for spalte in range(self.raster.columnCount()):
                self.raster.setColumnStretch(spalte, 0)
            for kachel in self.kacheln:
                self.raster.removeWidget(kachel)
            for nummer, kachel in enumerate(sichtbare):
                self.raster.addWidget(kachel, nummer // spalten, nummer % spalten)
            for spalte in range(spalten):
                self.raster.setColumnStretch(spalte, 1)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Kacheln nicht neu eingeräumt: %s", fehler)
            return
        self._spalten = spalten
        log.info("Kachelreihe umgebrochen: %d Spalten, %d Zeilen", spalten,
                 (len(sichtbare) + spalten - 1) // spalten)

    def event(self, ereignis) -> bool:
        # Auch eine neue Aufschrift, ein DPI-Wechsel oder das nachtraeglich
        # geladene Stilblatt kann die Spaltenzahl ohne Resize aendern.
        if ereignis.type() == QEvent.LayoutRequest and hasattr(self, "kacheln"):
            self._einraeumen(self._spalten_berechnen())
        return super().event(ereignis)

    def resizeEvent(self, ereignis) -> None:
        super().resizeEvent(ereignis)
        self._einraeumen(self._spalten_berechnen())

    def _kachel_merken(self, beschriftung: str, ziel) -> None:
        """Schreibt nur die Logzeile, dass der Klick angekommen ist. Das Ziel
        haengt als eigene Verbindung am selben Signal."""
        log.info("Kachel gedrückt: %s → %s", beschriftung,
                 getattr(ziel, "__name__", ziel))

    # -- Laufzeit -----------------------------------------------------------

    def _kachel_suchen(self, ansage: str) -> Kachel | None:
        """Findet eine Kachel ueber ihre urspruengliche Beschriftung. Die
        bleibt als Kennung erhalten, auch wenn die Aufschrift wechselt."""
        for kachel in self.kacheln:
            if str(kachel.property("ansage")) == ansage:
                return kachel
        log.warning("Kachel nicht gefunden: %s", ansage)
        return None

    def kachel_beschriften(self, ansage: str, text: str, neue_ansage: str = "",
                           symbol: str = "") -> None:
        """Aendert Text, Vorlesetext und Symbol einer Kachel."""
        kachel = self._kachel_suchen(ansage)
        if kachel is not None:
            kachel.beschriften(text, neue_ansage, symbol)

    def kachel_zeigen(self, ansage: str, sichtbar: bool) -> None:
        """Blendet eine Kachel ein oder aus. Ausgeblendet ist sie weder zu
        sehen noch mit der Tabulatortaste erreichbar; die uebrigen Kacheln
        ruecken auf, weil das Raster danach neu eingeraeumt wird."""
        kachel = self._kachel_suchen(ansage)
        if kachel is None or kachel.verborgen == (not sichtbar):
            return
        try:
            kachel.verborgen = not sichtbar
            kachel.setVisible(sichtbar)
            # Erzwingt das Neueinraeumen: sonst haelte die gemerkte
            # Spaltenzahl das Raster in seiner alten Aufteilung fest.
            self._spalten = 0
            self._einraeumen(self._spalten_berechnen())
        except Exception as fehler:  # noqa: BLE001
            log.exception("Kachel nicht umgeschaltet (%s): %s", ansage, fehler)
            return
        log.info("Kachel %s: %s", "eingeblendet" if sichtbar else "ausgeblendet",
                 ansage)

    def kachel_faerben(self, ansage: str, farbe: str) -> None:
        """Wechselt die Farbe einer Kachel, etwa wenn sie einen anderen
        Zustand anzeigt."""
        kachel = self._kachel_suchen(ansage)
        if kachel is not None:
            kachel.einfaerben(farbe)

"""Zwei feste Reihen für die Anzeigen im Ausgabekopf."""

import logging
from time import monotonic

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

try:
    from .barrierefrei import beschreibung_setzen
    from .lebenszeichen import Projektaktivitaet
    from .grundlagen import (  # noqa: F401  (richtet das Log ein)
        LOG_DATEI, SUCHE_MINDEST_AUFTRAEGE, such_effizienz_details,
    )
except ImportError:
    from barrierefrei import beschreibung_setzen
    from lebenszeichen import Projektaktivitaet
    from grundlagen import (  # noqa: F401
        LOG_DATEI, SUCHE_MINDEST_AUFTRAEGE, such_effizienz_details,
    )

log = logging.getLogger("cwb.kopfzeile")

# Taetigkeit je Zustand, falls die Sitzung keine eigene mitschickt. Steht im
# Aktivitaetsbalken (core/fenster.py), nie ein Dateiname oder Pfad.
ZUSTAND_TAETIGKEIT = {
    "arbeitet": "arbeitet",
    "bereit": "wartet",
    "schaerft": "denkt",
    "denkt": "denkt",
    "liest": "liest",
    "sucht": "sucht",
    "schreibt": "schreibt",
    "fuehrt_aus": "führt aus",
    "netz": "liest",
    "wartet": "wartet",
    "fertig": "fertig",
    "abgebrochen": "abgebrochen",
    "fehler": "Fehler",
}

# Aufschrift des Schreibrechts. Nennt dauerhaft den geltenden Zustand, nie
# eine Aufforderung. Angezeigt wird sie einzig an der Kachel ZUGRIFF_KENNUNG
# (F10, core/fenster.py); die beiden Woerter stehen hier, weil fenster.py sie
# von hier bezieht.
ZUGRIFF_NUR_LESEN = "Nur lesen"
ZUGRIFF_SCHREIBEN = "Lesen und Schreiben"

def zahl_lang(anzahl: int) -> str:
    """Volle Zahl mit Punkt als Tausendertrenner: 342858 -> '342.858'."""
    return f"{int(anzahl):,}".replace(",", ".")


class Schrumpffeld(QLabel):
    """Textfeld mit Zugriff auf den vollständigen Text."""

    def voller_text(self) -> str:
        return self.text()


class KlickbaresFeld(Schrumpffeld):
    """Wie Schrumpffeld, zusaetzlich mit einem Klick-Signal - fuer die
    Warteanzeige (Block 60): Antippen oder Anklicken der Zahl oeffnet
    "Warteschlange verwalten" direkt, ohne den Umweg ueber Umschalt+F4."""

    geklickt = Signal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Per Tabulator erreichbar; Eingabe- oder Leertaste wirkt wie ein Klick.
        self.setFocusPolicy(Qt.StrongFocus)

    def mousePressEvent(self, ereignis) -> None:
        if ereignis.button() == Qt.LeftButton:
            self.geklickt.emit()
        super().mousePressEvent(ereignis)

    def keyPressEvent(self, ereignis) -> None:
        if ereignis.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            if not ereignis.isAutoRepeat():
                self.geklickt.emit()
            ereignis.accept()
            return
        super().keyPressEvent(ereignis)


class SchalterChip(QPushButton):
    """Fordert das Umschalten an. Der Zustand kommt vom vorhandenen Setzer."""

    def __init__(self, name: str, objektname: str):
        super().__init__(f"{name}: aus")
        self.setObjectName(objektname)
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setStyleSheet(f"#{objektname}:focus {{ border-color: #ffcc33; }}")

    def keyPressEvent(self, ereignis) -> None:
        if ereignis.key() in (Qt.Key_Return, Qt.Key_Enter):
            if not ereignis.isAutoRepeat():
                self.click()
            ereignis.accept()
            return
        super().keyPressEvent(ereignis)


def _zustandssymbol(widget, ok: bool) -> QIcon:
    """Haken (ok) oder Kreuz als Symbol neben dem Text - die Form, damit der
    Zustand nicht nur an der Farbe haengt. Die Groesse folgt der Schrift."""
    kante = max(10, int(widget.fontMetrics().height() * 0.7))
    karte = QPixmap(kante, kante)
    karte.fill(Qt.transparent)
    maler = QPainter(karte)
    try:
        maler.setRenderHint(QPainter.Antialiasing)
        farbe = QColor("#6fdc8c") if ok else QColor("#ff6b6b")
        maler.setPen(QPen(farbe, max(2.0, kante / 6), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        r = kante / 5
        if ok:
            maler.drawPolyline(QPolygonF([
                QPoint(int(r), int(kante * 0.55)).toPointF(),
                QPoint(int(kante * 0.42), int(kante - r * 1.2)).toPointF(),
                QPoint(int(kante - r), int(r * 1.2)).toPointF(),
            ]))
        else:
            maler.drawLine(int(r), int(r), int(kante - r), int(kante - r))
            maler.drawLine(int(kante - r), int(r), int(r), int(kante - r))
    finally:
        maler.end()
    return QIcon(karte)


def such_effizienz_stufe(prozent: int | None) -> str:
    """Block 81: ordnet die Such-Effizienz einer von vier Farbstufen zu
    (stil.qss, Eigenschaft "effizienzstufe") - leer, solange noch kein Wert
    vorliegt. Ab 100 % gruenlich, darunter roetlich, in zwei Abstufungen je
    Richtung statt stufenlos: eine echte stufenlose Farbmischung liesse sich
    in Qt-Stylesheets nicht aus einer Zahl berechnen, feste Stufen reichen
    fuer die Einordnung "besser/schlechter als üblich" aus."""
    if prozent is None:
        return ""
    if prozent >= 150:
        return "sehr_gut"
    if prozent >= 100:
        return "gut"
    if prozent >= 70:
        return "mittel"
    return "schlecht"


# Breitester Text des Felds; die Feldbreite richtet sich danach, nicht nach dem Wert.
SUCHE_BREITESTER_TEXT = "Effizienz 100 %"


def such_effizienz_feldtext(details: dict) -> tuple[str, str]:
    """Kurztext und Vorlesesatz des Such-Effizienz-Felds: "Effizienz 63 %" aus
    gespart / (gespart + tatsaechlich benoetigte Zugriffe). Ohne Daten (zu
    wenige Auftraege, kein Grundwert oder Nenner 0) "Effizienz –". Nie breiter als
    SUCHE_BREITESTER_TEXT."""
    gespart = max(0, int(details.get("gespart_zugriffe") or 0))
    auftraege = int(details.get("auftraege") or 0)
    schnitt = details.get("schnitt")
    benoetigt = round(schnitt * auftraege) if schnitt and auftraege else 0
    nenner = gespart + benoetigt
    if (details.get("grundwert") is None or auftraege < SUCHE_MINDEST_AUFTRAEGE
            or nenner <= 0):
        return "Effizienz –", "Such-Effizienz noch nicht bekannt."
    prozent = min(100, max(0, round(gespart / nenner * 100)))
    return (f"Effizienz {prozent} %",
            f"Such-Effizienz {prozent} Prozent, gespart ca. {gespart} Zugriffe.")


def such_effizienz_einordnung(prozent: int | None) -> str:
    """Block 81: der barrierefreie Wortlaut zur Zahl - "besser"/"schlechter"/
    "wie üblich" statt nur der nackten Prozentzahl, wie im Auftrag verlangt."""
    if prozent is None:
        return ""
    if prozent == 100:
        return "wie üblich"
    return "besser als üblich" if prozent > 100 else "schlechter als üblich"


class ZeilenFluss(QLayout):
    """Reiht seine Kinder nebeneinander ein und bricht in eine neue Zeile um,
    sobald die Breite nicht mehr reicht (Block 81) - anders als die
    Kachelreihe (core/tastenleiste.py, gleich breite Kacheln in einem
    Raster mit fester Spaltenzahl) muessen hier unterschiedlich breite
    Felder verpackt werden, ein Raster mit gemeinsamen Spaltenbreiten wuerde
    viel Platz verschenken. Erzwingt nie eine Mindestbreite: wie viele
    Zeilen fuer die aktuelle Breite noetig sind, meldet `heightForWidth` an
    das Layout, das die Kopfzeile in core/fenster.py traegt."""

    def __init__(self, parent=None, abstand: int = 6):
        super().__init__(parent)
        self._eintraege: list = []
        self.setSpacing(abstand)

    def addItem(self, item) -> None:
        self._eintraege.append(item)

    def count(self) -> int:
        return len(self._eintraege)

    def itemAt(self, index: int):
        return self._eintraege[index] if 0 <= index < len(self._eintraege) else None

    def takeAt(self, index: int):
        return self._eintraege.pop(index) if 0 <= index < len(self._eintraege) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, breite: int) -> int:
        return self._anordnen(QRect(0, 0, breite, 0), nur_messen=True)

    def setGeometry(self, rect) -> None:
        super().setGeometry(rect)
        self._anordnen(rect, nur_messen=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        groesse = QSize()
        for eintrag in self._eintraege:
            groesse = groesse.expandedTo(eintrag.minimumSize())
        rand = self.contentsMargins()
        groesse += QSize(rand.left() + rand.right(), rand.top() + rand.bottom())
        return groesse

    def _anordnen(self, rect, nur_messen: bool) -> int:
        """Packt jedes sichtbare Element so weit nach rechts, wie es passt,
        und beginnt sonst eine neue Zeile. `nur_messen` berechnet nur die
        noetige Hoehe (heightForWidth), ohne die Kinder zu verschieben -
        gebraucht, solange `rect` noch keine echte Geometrie trägt."""
        x, y = rect.x(), rect.y()
        zeilenhoehe = 0
        abstand = self.spacing()
        for eintrag in self._eintraege:
            widget = eintrag.widget()
            # isHidden() statt isVisible(): ein Feld, das (noch) keinen
            # sichtbaren Vorfahren hat - etwa beim allerersten Einrichten,
            # bevor das Hauptfenster gezeigt wird - meldet isVisible() faelschlich
            # als False, obwohl es niemand absichtlich ausgeblendet hat.
            if widget is not None and widget.isHidden():
                continue
            masse = eintrag.sizeHint()
            if isinstance(widget, QWidget) and eintrag.hasHeightForWidth():
                breite = min(masse.width(), rect.width())
                masse = QSize(breite, eintrag.heightForWidth(breite))
            naechstes_x = x + masse.width()
            if naechstes_x > rect.x() + rect.width() and zeilenhoehe > 0:
                x = rect.x()
                y += zeilenhoehe + abstand
                naechstes_x = x + masse.width()
                zeilenhoehe = 0
            if not nur_messen:
                eintrag.setGeometry(QRect(QPoint(x, y), masse))
            x = naechstes_x + abstand
            zeilenhoehe = max(zeilenhoehe, masse.height())
        return y + zeilenhoehe - rect.y()


class Kopfzeilenreihe(QHBoxLayout):
    """Hält die Felder nebeneinander und passt bei Bedarf ihre Schrift an."""

    def __init__(self):
        super().__init__()
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(6)
        self.skalierbare_felder = []
        self.reservefeld = None
        self.hervorgehobenes_feld = None
        self._originalstile = {}
        self._letzte_anpassung = None

    def minimumSize(self) -> QSize:
        return QSize(0, self.sizeHint().height())

    def schrift_zuruecksetzen(self) -> None:
        for feld, stil in self._originalstile.items():
            feld.setStyleSheet(stil)
            feld.setMinimumHeight(0)
            feld.setMaximumHeight(16777215)
        self._originalstile.clear()
        self._letzte_anpassung = None

    def _schrift_hervorheben(self) -> None:
        feld = self.hervorgehobenes_feld
        if feld is None:
            return
        feld.ensurePolished()
        stil = self._originalstile.setdefault(feld, feld.styleSheet())
        groesse = feld.font().pointSizeF() * 1.25
        feld.setStyleSheet(f"{stil} #{feld.objectName()} {{ font-size: {groesse:.2f}pt; }}")

    def _schrift_einpassen(self, felder, sichtbar, platz, mindestschrift=1.0) -> bool:
        """Verkleinert die Schrift und prüft die tatsächlichen Qt-Maße."""
        bedarf = sum(feld.sizeHint().width() for feld in sichtbar)
        if bedarf <= platz:
            return True
        breite_der_felder = sum(feld.sizeHint().width() for feld in felder)
        if not breite_der_felder:
            return False
        faktor = max(0.0, 1 - (bedarf - platz) / breite_der_felder)
        groessen = {feld: feld.font().pointSizeF() for feld in felder}
        for feld in felder:
            self._originalstile.setdefault(feld, feld.styleSheet())
            # Die Höhe der Reihe bleibt beim horizontalen Skalieren stabil.
            feld.setFixedHeight(feld.sizeHint().height())
        while True:
            for feld, groesse in groessen.items():
                stil = self._originalstile[feld]
                schrift = min(groesse, max(mindestschrift, groesse * faktor))
                feld.setStyleSheet(f"{stil} #{feld.objectName()} {{ font-size: {schrift:.2f}pt; }}")
            if sum(feld.sizeHint().width() for feld in sichtbar) <= platz:
                return True
            if faktor * max(groessen.values()) <= mindestschrift:
                return False
            faktor = max(0.0, faktor - 0.05)

    def _anpassungsschluessel(self, breite, felder):
        return breite, tuple(
            (feld, feld.text() if isinstance(feld, (QLabel, QPushButton)) else None,
             feld.sizeHint().width()) for feld in felder
        )

    def setGeometry(self, rect: QRect) -> None:
        sichtbar = [
            widget for index in range(self.count())
            if (widget := self.itemAt(index).widget()) is not None and not widget.isHidden()
        ]
        if self._anpassungsschluessel(rect.width(), sichtbar) != self._letzte_anpassung:
            self.schrift_zuruecksetzen()
            self._schrift_hervorheben()
            skalierbar = [feld for feld in sichtbar if feld in self.skalierbare_felder]
            platz = rect.width() - self.spacing() * max(0, len(sichtbar) - 1)
            mindestschrift = 7.0 if self.reservefeld is not None else 1.0
            passt = self._schrift_einpassen(skalierbar, sichtbar, platz, mindestschrift)
            if not passt and self.reservefeld in sichtbar:
                # Wenn die Such-Effizienz allein nicht ausreicht, geben
                # beide Textfelder Platz ab. Der Kopieren-Knopf bleibt lesbar.
                self.schrift_zuruecksetzen()
                self._schrift_hervorheben()
                self._schrift_einpassen([*skalierbar, self.reservefeld], sichtbar, platz)
            self._letzte_anpassung = self._anpassungsschluessel(rect.width(), sichtbar)
            # Die Box-Anordnung muss die gerade geänderten Schriftmaße übernehmen.
            self.invalidate()
        super().setGeometry(rect)


class Ausgabekopf(QWidget):
    """Die Kopfzeile ueber dem Ausgabefeld. Sie zeigt nur an; entschieden wird
    nichts hier. Das Fenster setzt die Werte, die Kopfzeile stellt sie dar."""

    bruecke_umschalten_angefordert = Signal()
    leitstand_umschalten_angefordert = Signal()
    such_effizienz_angetippt = Signal()
    lebenszeichen_rot = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ausgabekopf")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName("Kopfzeile der Ausgabe")

        self.nur_lesen = False
        self._status_text = "Verbinde …"

        # Rohwerte der Anzeigen und der Aufträge für fremde Projekte.
        self._sicherheit_internet = False
        self._sicherheit_loeschen = False
        self._sicherheit_installieren = False
        self._freigaben_namen: list = []
        self._bruecke_an = False
        self._bruecke_wartende = 0
        self._bruecke_not_aus = False
        self._leitstand_an = False
        self._modell_lang = ""
        self._warte_anzahl = 0
        self._eingang_fremde: dict = {}
        self._eingang_anzahl = 0
        self._kopieren_knopf = None

        aufbau = QVBoxLayout(self)
        aufbau.setContentsMargins(0, 0, 0, 0)
        aufbau.setSpacing(6)
        aufbau.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)

        self._statusreihe = quer = Kopfzeilenreihe()
        aufbau.addLayout(quer)

        # Die Reihe beginnt mit dem Sicherheitshinweis. Taetigkeit und
        # bearbeitete Datei stehen gross im Aktivitaetsbalken oben
        # (core/fenster.py), das Schreibrecht einzig an der Kachel
        # ZUGRIFF_KENNUNG (F10) - beides steht nicht mehr hier. Kurzer Text,
        # solange mindestens einer der drei Rueckfrage-Schalter aus den
        # Einstellungen (Internet, Loeschen im Projekt, Installieren) an
        # ist. Ab Werk sind alle drei aus, das Feld bleibt dann leer.
        self.sicherheitshinweis = Schrumpffeld("")
        self.sicherheitshinweis.setObjectName("sicherheitshinweis")
        self.sicherheitshinweis.setAccessibleName("Rückfrage-Ausnahmen")
        self.sicherheitshinweis.setAlignment(Qt.AlignCenter)
        self.sicherheitshinweis.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        quer.addWidget(self.sicherheitshinweis)

        # Zahl der Ordner, die ausserhalb des Projekts ohne Rueckfrage
        # gelesen und geschrieben werden duerfen (Einstellungen, Reiter
        # Freigaben). Bei keiner Freigabe bleibt das Feld leer.
        self.freigabenanzeige = Schrumpffeld("")
        self.freigabenanzeige.setObjectName("freigabenanzeige")
        self.freigabenanzeige.setAccessibleName("Aktive Freigaben")
        self.freigabenanzeige.setAlignment(Qt.AlignCenter)
        self.freigabenanzeige.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        quer.addWidget(self.freigabenanzeige)

        self.bruecke_anzeige = SchalterChip("Brücke", "brueckenanzeige")
        self.bruecke_anzeige.clicked.connect(self.bruecke_umschalten_angefordert)
        self._bruecke_zeichnen()
        quer.addWidget(self.bruecke_anzeige)

        self.leitstand_anzeige = SchalterChip("Leitstand", "leitstandanzeige")
        self.leitstand_anzeige.clicked.connect(self.leitstand_umschalten_angefordert)
        quer.addWidget(self.leitstand_anzeige)

        # Modellanzeige (Block 70, Teil B): der Name des tatsaechlich
        # verbundenen Modells - anders als die meisten Felder hier dauerhaft
        # sichtbar, nie leer. core/fenster.py setzt den Wert ueber
        # modell_zeigen(), sobald die Sitzung (neu) verbunden ist.
        self.modellanzeige = Schrumpffeld("")
        self.modellanzeige.setObjectName("modellanzeige")
        self.modellanzeige.setAccessibleName("Modell")
        quer.addStretch()
        quer.addWidget(self.modellanzeige)
        quer.hervorgehobenes_feld = self.modellanzeige

        self.such_effizienz = KlickbaresFeld("")
        self.such_effizienz.setObjectName("such_effizienz")
        self.such_effizienz.setAccessibleName("Such-Effizienz")
        self.such_effizienz.setCursor(Qt.PointingHandCursor)
        self.such_effizienz.geklickt.connect(self.such_effizienz_angetippt)
        for feld in (self.modellanzeige, self.such_effizienz):
            feld.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            feld.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            feld.setStyleSheet(
                f"#{feld.objectName()} {{ color: #FFD54A; font-weight: bold; }}"
                # Fokus (Tabulator): goldene Flaeche mit dunkler Schrift. Muss
                # hier stehen, weil dieses Blatt die Farbe aus stil.qss ueberstimmt.
                f"#{feld.objectName()}:focus {{ background-color: #ffcc33; color: #101216; }}"
            )
        quer.skalierbare_felder = [
            self.sicherheitshinweis, self.freigabenanzeige, self.bruecke_anzeige,
            self.leitstand_anzeige, self.modellanzeige,
        ]
        self._zweite_reihe = Kopfzeilenreihe()
        aufbau.addLayout(self._zweite_reihe)

        self.warteanzeige = KlickbaresFeld("Warteschlange 0")
        self.warteanzeige.setObjectName("warteanzeige")
        self.warteanzeige.setAccessibleName("Warteschlange")
        self.warteanzeige.setCursor(Qt.PointingHandCursor)
        self.warteanzeige.setAlignment(Qt.AlignCenter)
        self.warteanzeige.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._zweite_reihe.addWidget(self.warteanzeige)
        self._zweite_reihe.addStretch()
        self._zweite_reihe.addWidget(self.such_effizienz)
        self._zweite_reihe.hervorgehobenes_feld = self.such_effizienz
        self._zweite_reihe.skalierbare_felder = [self.such_effizienz]
        self._zweite_reihe.reservefeld = self.warteanzeige
        self._warteschlange_zeichnen()
        self._bruecke_zeichnen()
        self._leitstand_zeichnen()
        self._such_effizienz_zeichnen()
        self._sicherheitshinweis_zeichnen()
        self._freigaben_zeichnen()

        self._lebenszeichen = QLabel()
        self._lebenszeichen.setObjectName("lebenszeichen")
        self._lebenszeichen.setTextFormat(Qt.PlainText)
        self._lebenszeichen.setToolTip(
            "Seit Auftragsstart oder dem letzten beobachteten Lebenszeichen. "
            "Ausgaben und geänderte Projektdateien setzen den Zähler zurück. "
            "Bei Rot kann der Ausführer weiterhin arbeiten."
        )
        aufbau.addWidget(self._lebenszeichen)
        self._lebenszeichen.hide()
        self._lebenszeichen_uhr = QTimer(self, interval=1000)
        self._lebenszeichen_uhr.timeout.connect(self._lebenszeichen_zeichnen)
        self._lebenszeichen_quelle = ""
        self._projektaktivitaet = None
        self._letzte_ausgabe = None
        self._lebenszeichen_stufe = None

    def lebenszeichen_starten(self, quelle, projekt) -> None:
        self.lebenszeichen_stoppen()
        self._lebenszeichen_quelle = quelle
        self._letzte_ausgabe = monotonic()
        self._projektaktivitaet = Projektaktivitaet(projekt)
        self._lebenszeichen_zeichnen()
        self._lebenszeichen.show()
        self._lebenszeichen_uhr.start()

    def lebenszeichen_stoppen(self) -> None:
        self._lebenszeichen_uhr.stop()
        if self._projektaktivitaet is not None:
            self._projektaktivitaet.stoppen()
        self._projektaktivitaet = None
        self._lebenszeichen_quelle = ""
        self._letzte_ausgabe = None
        self._lebenszeichen_stufe = None
        self._lebenszeichen.hide()

    def lebenszeichen_melden(self, quelle: str) -> None:
        if self._letzte_ausgabe is not None and quelle == self._lebenszeichen_quelle:
            self._letzte_ausgabe = monotonic()
            self._lebenszeichen_zeichnen()

    def _lebenszeichen_zeichnen(self) -> None:
        if self._letzte_ausgabe is None:
            return
        dateizeit = self._projektaktivitaet.letzte_aenderung
        zuletzt = max(self._letzte_ausgabe, dateizeit or self._letzte_ausgabe)
        sekunden = int(monotonic() - zuletzt)
        if sekunden >= 300:
            stufe, form, farbe = "Rot", "■", "#b91c1c"
        elif sekunden >= 60:
            stufe, form, farbe = "Gelb", "▲", "#facc15"
        else:
            stufe, form, farbe = "Grün", "●", "#15803d"
        text = f"Letzte Aktivität vor {sekunden} s"
        self._lebenszeichen.setText(f"{form}  {text}")
        self._lebenszeichen.setAccessibleName(f"{text}, {stufe}")
        if stufe == self._lebenszeichen_stufe:
            return
        self._lebenszeichen_stufe = stufe
        schrift = "#171717" if stufe == "Gelb" else "#ffffff"
        self._lebenszeichen.setStyleSheet(
            f"QLabel#lebenszeichen {{ background-color: {farbe}; color: {schrift}; padding: 2px 6px; }}"
        )
        if stufe == "Rot":
            self.lebenszeichen_rot.emit()

    def kopieren_knopf_setzen(self, widget: QWidget) -> None:
        """Setzt den vorhandenen Kopieren-Knopf rechts neben die Warteschlange."""
        if widget is self._kopieren_knopf:
            return
        if self._kopieren_knopf is not None:
            self._zweite_reihe.removeWidget(self._kopieren_knopf)
            self._kopieren_knopf.hide()
            self._kopieren_knopf.setParent(None)
        self._kopieren_knopf = widget
        self._zweite_reihe.insertWidget(1, widget)
        widget.show()

    def masse_festlegen(self) -> None:
        """Passt die beiden Reihen nach einem Schriftwechsel erneut an."""
        for reihe in (self._statusreihe, self._zweite_reihe):
            reihe.schrift_zuruecksetzen()
            reihe.invalidate()
        self._such_effizienz_breite()
        self.layout().activate()

    # -- Warteschlange ------------------------------------------------------

    def warteschlange_zeigen(self, anzahl: int) -> None:
        """Zeigt, wie viele Auftraege hinter dem laufenden warten."""
        self._warte_anzahl = max(0, int(anzahl))
        self._warteschlange_zeichnen()

    def _warteschlange_zeichnen(self) -> None:
        try:
            anzahl = self._warte_anzahl
            self.warteanzeige.setText(f"Warteschlange {anzahl}")
            if anzahl == 0:
                satz = "Warteschlange leer, es wartet kein Auftrag."
            elif anzahl == 1:
                satz = ("Ein Auftrag wartet. Warteschlange leeren mit F4, "
                         "einzeln verwalten mit Umschalt+F4 oder durch "
                         "Antippen dieses Feldes.")
            else:
                satz = (f"{anzahl} Aufträge warten. Warteschlange leeren mit F4, "
                         "einzeln verwalten mit Umschalt+F4 oder durch "
                         "Antippen dieses Feldes.")
            self.warteanzeige.setToolTip(satz)
            beschreibung_setzen(self.warteanzeige, satz)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Warteanzeige nicht gesetzt: %s", fehler)

    # -- Eingangsordner, fremde Projekte (Block 63) --------------------------

    def eingang_fremde_zeigen(self, projekte: dict) -> None:
        """Übernimmt die Zahl der Auftragsdateien für andere Projekte."""
        self._eingang_fremde = dict(projekte)
        self._eingang_fremde_zeichnen()

    def _eingang_fremde_zeichnen(self) -> None:
        self._eingang_anzahl = sum(self._eingang_fremde.values())

    # -- Statusmeldung ------------------------------------------------------

    @property
    def status_text(self) -> str:
        """Die gemerkte Meldung ohne den angehaengten Nur-Lesen-Hinweis."""
        return self._status_text

    def status_zeigen(self, text: str) -> None:
        """Einzige Stelle, die die Statusmeldung merkt. Ein eigenes Feld hat
        sie nicht mehr; gesprochen wird sie ohnehin ganz."""
        self._status_text = text
        self.status_zeichnen()

    def nur_lesen_setzen(self, an: bool) -> None:
        """Merkt den Nur-Lesen-Zustand fuer die Statusmeldung. Angezeigt wird
        er einzig an der Kachel ZUGRIFF_KENNUNG (F10, core/fenster.py); ein
        zweites Feld dafuer gibt es hier nicht mehr."""
        self.nur_lesen = bool(an)
        self.status_zeichnen()

    def sicherheitshinweis_setzen(
        self,
        internet_ohne_rueckfrage: bool,
        loeschen_ohne_rueckfrage: bool,
        installieren_ohne_rueckfrage: bool = False,
    ) -> None:
        """Zeigt ein kurzes Zeichen, solange mindestens einer der drei
        Rueckfrage-Schalter (Einstellungen, Reiter Verhalten) an ist. Sind
        alle drei aus, bleibt das Feld leer."""
        self._sicherheit_internet = internet_ohne_rueckfrage
        self._sicherheit_loeschen = loeschen_ohne_rueckfrage
        self._sicherheit_installieren = installieren_ohne_rueckfrage
        self._sicherheitshinweis_zeichnen()

    def _sicherheitshinweis_zeichnen(self) -> None:
        try:
            teile = []
            if self._sicherheit_internet:
                teile.append("Internet")
            if self._sicherheit_loeschen:
                teile.append("Löschen")
            if self._sicherheit_installieren:
                teile.append("Installieren")
            if teile:
                self.sicherheitshinweis.setText("⚠ " + " · ".join(teile))
                satz = "Ohne Rückfrage erlaubt: " + " und ".join(teile) + "."
            else:
                self.sicherheitshinweis.setText("")
                satz = "Keine Rückfrage-Ausnahme aktiv."
            # Verborgen statt einer leeren Flaeche (Block 81): sonst stuende
            # bei den meisten Projekten dauerhaft eine leere Box in der Reihe.
            self.sicherheitshinweis.setVisible(bool(teile))
            self.sicherheitshinweis.setToolTip(satz)
            beschreibung_setzen(self.sicherheitshinweis, satz)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Sicherheitshinweis nicht gesetzt: %s", fehler)

    def bruecke_zeigen(self, an: bool, wartende: int = 0, not_aus: bool = False) -> None:
        """Zeigt den Bruecken-Status als vollstaendiges Wort (Einstellungen,
        Reiter Verhalten, Umschalt+F8). Block 81: anders als die meisten
        Felder hier dauerhaft sichtbar - "Brücke: an" oder "Brücke: aus"
        steht immer als ein Textstueck da, nie das blosse Wort "Brücke"
        ohne seinen Zustand. Der Zustand ist an Farbe UND Form erkennbar:
        gruen mit Haken (an), rot mit Kreuz (aus), kraeftig rot mit Kreuz bei
        "Brücke aus – N warten". Not-Aus steht ausdruecklich als "Not-Aus"
        da."""
        self._bruecke_an = bool(an)
        self._bruecke_wartende = max(0, int(wartende or 0))
        self._bruecke_not_aus = bool(not_aus) and not self._bruecke_an
        self._bruecke_zeichnen()

    def _bruecke_zeichnen(self) -> None:
        try:
            an = self._bruecke_an
            wartende = getattr(self, "_bruecke_wartende", 0)
            not_aus = getattr(self, "_bruecke_not_aus", False)
            if an:
                zustand, text = "an", "Brücke: an"
                satz = "Brücke an: Claude im Browser kann Aufträge schicken."
            elif not_aus:
                zustand, text = "not_aus", "Brücke: Not-Aus"
                satz = "Brücke aus durch Not-Aus."
            elif wartende > 0:
                zustand, text = "warnung", f"Brücke aus – {wartende} warten"
                satz = (f"Achtung: Brücke aus, {wartende} "
                        f"{'Auftrag wartet' if wartende == 1 else 'Aufträge warten'}.")
            else:
                zustand, text = "aus", "Brücke: aus"
                satz = "Brücke aus."
            chip = self.bruecke_anzeige
            chip.setText(text)
            chip.setToolTip(satz)
            beschreibung_setzen(chip, satz)
            chip.setIcon(_zustandssymbol(chip, zustand == "an"))
            lehre = max(10, int(chip.fontMetrics().height() * 0.7))
            chip.setIconSize(QSize(lehre, lehre))
            if chip.property("bruecke_zustand") != zustand:
                chip.setProperty("bruecke_zustand", zustand)
                chip.style().unpolish(chip)
                chip.style().polish(chip)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Brücken-Statushinweis nicht gesetzt: %s", fehler)

    def leitstand_zeigen(self, an: bool) -> None:
        """Uebernimmt den Leitstand-Zustand fuer dieses Projekt."""
        self._leitstand_an = bool(an)
        self._leitstand_zeichnen()

    def _leitstand_zeichnen(self) -> None:
        try:
            an = self._leitstand_an
            self.leitstand_anzeige.setText("Leitstand: an" if an else "Leitstand: aus")
            satz = "Leitstand an: entscheidet nachts selbst über den Nachtplan." if an \
                else "Leitstand aus."
            self.leitstand_anzeige.setToolTip(satz)
            beschreibung_setzen(self.leitstand_anzeige, satz)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Leitstand-Statushinweis nicht gesetzt: %s", fehler)

    def freigaben_zeigen(self, namen: list) -> None:
        """Zeigt, wie viele Ordner ausserhalb des Projekts ohne Rueckfrage
        freigegeben sind (Einstellungen, Reiter Freigaben). Bei keiner
        Freigabe bleibt das Feld leer."""
        self._freigaben_namen = list(namen)
        self._freigaben_zeichnen()

    def _freigaben_zeichnen(self) -> None:
        try:
            namen = self._freigaben_namen
            anzahl = len(namen)
            text = f"Freigaben {anzahl}" if anzahl else ""
            self.freigabenanzeige.setText(text)
            # Verborgen statt leerer Flaeche (Block 81): ohne Freigabe soll
            # hier dauerhaft nichts stehen.
            self.freigabenanzeige.setVisible(anzahl > 0)
            if anzahl == 0:
                satz = "Keine Freigabe aktiv."
            else:
                satz = f"{anzahl} Freigaben aktiv: " + ", ".join(namen) + "."
            self.freigabenanzeige.setToolTip(satz)
            beschreibung_setzen(self.freigabenanzeige, satz)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Freigabenanzeige nicht gesetzt: %s", fehler)

    def such_effizienz_zeigen(self, prozent: int | None) -> None:
        """Aktualisiert die Such-Effizienz. Bestehende Aufrufer übergeben Prozent."""
        self._such_effizienz_zeichnen()

    def _such_effizienz_zeichnen(self) -> None:
        try:
            details = such_effizienz_details()
            text, satz = such_effizienz_feldtext(details)
            beschreibung = f"{satz} {details.get('hinweis', '')}".strip()
            self.such_effizienz.setText(text)
            self.such_effizienz.setToolTip(beschreibung)
            beschreibung_setzen(self.such_effizienz, beschreibung)
            self._such_effizienz_breite()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Such-Effizienz nicht gesetzt: %s", fehler)

    def _such_effizienz_breite(self) -> None:
        """Haelt das Feld schmal: Breite nach dem breitesten Text, nicht nach
        dem aktuellen Wert (Schrift bestimmt das Mass, keine festen Pixel)."""
        feld = self.such_effizienz
        breite = feld.fontMetrics().horizontalAdvance(SUCHE_BREITESTER_TEXT) \
            + 2 * feld.fontMetrics().averageCharWidth()
        feld.setMinimumWidth(breite)
        feld.setMaximumWidth(breite)

    def modell_zeigen(self, lang: str, kurz: str = "") -> None:
        """Zeigt den Namen des tatsaechlich verbundenen Modells (Block 70,
        Teil B) - anders als die meisten Felder hier dauerhaft, nie leer.
        `lang` kommt fertig aus core/modelle.py (`anzeige_name`); `kurz`
        bleibt als Parameter erhalten, weil core/fenster.py beide Werte aus
        derselben Funktion entpackt, wird seit Block 81 aber nicht mehr
        angezeigt - es gibt keinen Kurzmodus mehr, der ihn bräuchte."""
        self._modell_lang = lang
        self._modell_zeichnen()

    def _modell_zeichnen(self) -> None:
        try:
            self.modellanzeige.setText(self._modell_lang)
            satz = f"Modell {self._modell_lang}." if self._modell_lang else "Modell unbekannt."
            self.modellanzeige.setToolTip(satz)
            beschreibung_setzen(self.modellanzeige, satz)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Modellanzeige nicht gesetzt: %s", fehler)

    def status_zeichnen(self) -> None:
        """Legt die gemerkte Meldung samt Nur-Lesen-Zustand als Beschreibung
        und Kurzhinweis an die Kopfzeile. Platz kostet das keinen."""
        zusatz = "   ●  NUR LESEN" if self.nur_lesen else ""
        voll = f"{self._status_text}{zusatz}"
        try:
            self.setToolTip(voll)
            beschreibung_setzen(self, voll)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Statusmeldung nicht gesetzt: %s", fehler)

    # -- Tokenverbrauch -----------------------------------------------------

    def verbrauch_zeigen(self, verbrauch: dict) -> None:
        """Kompatibilitaetsmethode fuer den Aufruf aus fenster.py."""

    def tag_zeigen(self, heute: int) -> None:
        """Kompatibilitaetsmethode fuer den Aufruf aus fenster.py."""

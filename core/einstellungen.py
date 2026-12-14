"""
CWB - Code Workbench
Einstellungsseite (F12, Kachel "Einstellungen").

Sieben Reiter; passt der Inhalt eines Reiters nicht auf die Seite, wird
dort gerollt statt abgeschnitten:

- Sprache   Sprachausgabe in drei Stufen, Ausgabeweg, Stimme, Tempo,
            Probehoeren
- Toene     Hauptschalter und drei Gruppen, je mit Probehoeren
- Verhalten Zwischenablage, Bericht, Mauszeiger-Ansage fuer das ganze
  Fenster (core/zeigeransage.py), drei Rueckfrage-Ausnahmen (Internet,
  Loeschen im Projektordner, Installieren - alle drei ab Werk aus,
  core/sicherheit.py wertet sie aus, core/kopfzeile.py zeigt sie an),
  Tokenverbrauch je Tag. Keine Modellwahl mehr hier (Block 662): der
  Standard ist immer Sonnet, ein anderes Modell gilt nur per "#MODELL#
  name" im Auftrag - core/kopfzeile.py zeigt nur noch lesend, welches
  Modell gerade wirklich verbunden ist.
- Kacheln   je eine Checkbox fuer jede abschaltbare Kachel der Kachelreihe
            (core/tastenleiste.py). Not-Aus und die Zugriffsplakette bleiben
            immer sichtbar und stehen deshalb nicht hier. Tastenkuerzel
            wirken unabhaengig von der Sichtbarkeit immer.
- Skills    reine Anzeige der geladenen Skills, Ordner oeffnen
- Pfade     Projektordner, Skill-Ordner; dieselben Angaben wie bei der
            Ersteinrichtung, jederzeit aenderbar
- Projekte  gepflegte Zusatzliste: Projekte ausserhalb des Projektordners,
            mit Ordnerdialog hinzugefuegt, frei benannt, entfernbar
- Freigaben gepflegte Liste von Ordnern ausserhalb des Projekts, in denen
            core/sicherheit.py (Ordnergrenze) ohne Rueckfrage liest und
            schreibt - mit Ordnerdialog hinzugefuegt, entfernbar. Skill-
            Ordner, Claude-Temp-Ordner und cwb-werkzeuge stehen darin nur
            noch als Voreintraege. Die Sperrliste fuer Zugangsdaten und
            die verbotenen Befehle gelten in jeder Freigabe unveraendert
            weiter. core/kopfzeile.py zeigt die Anzahl aktiver Freigaben.

Gewechselt wird mit Strg+Tabulator (vorwaerts), Strg+Umschalt+Tabulator
(rueckwaerts) und mit den Pfeiltasten, sobald die Reiterleiste den Fokus hat.
Bei jedem Wechsel sagt CWB den Reiternamen und seine Nummer an.

Jede Aenderung wirkt sofort auf den laufenden Sprecher und wird in
einstellungen.json gesichert. Nichts muss bestaetigt werden.

Alles ist mit der Tastatur erreichbar. Beim Anspringen sagt CWB selbst an,
was unter dem Fokus liegt - unabhaengig davon, ob ein Screenreader laeuft.
Escape schliesst.

Aussehen kommt vollstaendig aus stil.qss. Hier steht keine Farbe und keine
Groesse, nur Objektnamen, ueber die das Stilblatt zugreift.
"""

import logging
import os
import sys
import threading
from datetime import date, datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QSize, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

try:
    from .ersteinrichtung import Pfadzeile
    from .grundlagen import (
        TAGE_AUFBEWAHRT,
        heutiger_tag,
        stil_verzoegert,
        tagesverbrauch_lesen,
    )
    from .kopfzeile import zahl_lang
    from . import leitstand
    from . import schluessel as schluesselmodul
    from .revolver import SCHLUESSEL_AUS, SCHLUESSEL_REIHENFOLGE, reihenfolge_aus_werten
    from .pfade import (
        LEITSTAND_ZUGANG_DATEI,
        VERSION,
        freigabe_entfernen,
        freigabe_hinzufuegen,
        freigaben_lesen,
        log_einrichten,
        projektwurzel,
        projektwurzel_merken,
        projektwurzel_vorschlag,
        skill_ordner,
        skill_ordner_merken,
        zusatzprojekt_entfernen,
        zusatzprojekt_hinzufuegen,
        zusatzprojekte_lesen,
    )
    from .tastenleiste import KACHELN_SCHALTBAR, KACHELN_VOREINSTELLUNG
    from .barrierefrei import name_setzen, tab_reihenfolge_setzen
    from .sprache import (
        MODI,
        STUFEN,
        TON_GRUPPEN_PROBE,
        TON_GRUPPEN_STANDARD,
        TON_GRUPPEN_TITEL,
        Sprecher,
    )
except ImportError:
    from ersteinrichtung import Pfadzeile
    from grundlagen import (
        TAGE_AUFBEWAHRT,
        heutiger_tag,
        stil_verzoegert,
        tagesverbrauch_lesen,
    )
    from kopfzeile import zahl_lang
    import schluessel as schluesselmodul
    from revolver import SCHLUESSEL_AUS, SCHLUESSEL_REIHENFOLGE, reihenfolge_aus_werten
    import leitstand
    from pfade import (
        LEITSTAND_ZUGANG_DATEI,
        VERSION,
        freigabe_entfernen,
        freigabe_hinzufuegen,
        freigaben_lesen,
        log_einrichten,
        projektwurzel,
        projektwurzel_merken,
        projektwurzel_vorschlag,
        skill_ordner,
        skill_ordner_merken,
        zusatzprojekt_entfernen,
        zusatzprojekt_hinzufuegen,
        zusatzprojekte_lesen,
    )
    from tastenleiste import KACHELN_SCHALTBAR, KACHELN_VOREINSTELLUNG
    from barrierefrei import name_setzen, tab_reihenfolge_setzen
    from sprache import (
        MODI,
        STUFEN,
        TON_GRUPPEN_PROBE,
        TON_GRUPPEN_STANDARD,
        TON_GRUPPEN_TITEL,
        Sprecher,
    )

CWB_WURZEL = Path(__file__).resolve().parent.parent
LOG_DATEI = CWB_WURZEL / "cwb_fehler.log"

log_einrichten()
log = logging.getLogger("cwb.einstellungen")

# Skills liegen im eingestellten Skill-Ordner (Reiter "Pfade", Vorschlag
# `.claude/skills` im Benutzerordner) und, projektbezogen, im Projekt selbst.
SKILLS_IM_PROJEKT = Path(".claude") / "skills"

# Nur der Kopf einer SKILL.md wird gebraucht; der Rest kann lang sein.
SKILL_KOPF_ZEICHEN = 4000
SKILL_BESCHREIBUNG_ZEICHEN = 160

PROBESATZ = "Größe, Prüfung und Änderung. Fertig, drei Dateien geändert."

# Wartezeit, bevor eine getippte Tempoaenderung gesichert und angesagt wird.
TEMPO_RUHE_MS = 400

AUSGABEWEGE = [
    ("edge", "Edge, natürliche Stimme, braucht Internet"),
    ("sapi", "SAPI, Windows-Bordstimme, immer verfügbar")
    if sys.platform == "win32" else
    ("espeak-ng", "eSpeak NG, lokale Stimme, braucht kein Internet"),
]


# ---------------------------------------------------------------------------
# Skills einlesen - reine Anzeige, es wird nichts geschrieben
# ---------------------------------------------------------------------------

def _kopfangaben(text: str) -> dict:
    """Liest die Angaben aus dem YAML-Kopf einer SKILL.md.

    Bewusst kein YAML-Paket: gebraucht werden nur die flachen Zeilen
    `name:` und `description:` zwischen den beiden Trennlinien."""
    zeilen = text.splitlines()
    if not zeilen or zeilen[0].strip() != "---":
        return {}
    werte: dict[str, str] = {}
    for zeile in zeilen[1:]:
        if zeile.strip() == "---":
            break
        if not zeile[:1].strip() or ":" not in zeile:
            continue
        schluessel, _, wert = zeile.partition(":")
        werte[schluessel.strip().lower()] = wert.strip().strip("\"'")
    return werte


def skills_lesen(ordner: Path, herkunft: str) -> list[dict]:
    """Alle SKILL.md unterhalb eines Ordners, je mit Name, Beschreibung,
    Herkunft und Pfad. Fehlt der Ordner, ist die Liste leer."""
    gefunden: list[dict] = []
    try:
        if not ordner.is_dir():
            return gefunden
        unterordner = sorted(p for p in ordner.iterdir() if p.is_dir())
    except OSError as fehler:
        log.error("Skill-Ordner nicht lesbar (%s): %s", ordner, fehler)
        return gefunden

    for unter in unterordner:
        datei = unter / "SKILL.md"
        if not datei.is_file():
            continue
        try:
            kopf = _kopfangaben(
                datei.read_text(encoding="utf-8", errors="replace")[:SKILL_KOPF_ZEICHEN]
            )
        except OSError as fehler:
            log.error("SKILL.md nicht lesbar (%s): %s", datei, fehler)
            kopf = {}
        beschreibung = kopf.get("description", "")
        if len(beschreibung) > SKILL_BESCHREIBUNG_ZEICHEN:
            beschreibung = beschreibung[:SKILL_BESCHREIBUNG_ZEICHEN].rstrip() + " …"
        gefunden.append(
            {
                "name": kopf.get("name", unter.name),
                "beschreibung": beschreibung or "ohne Beschreibung",
                "herkunft": herkunft,
                "ordner": unter,
            }
        )
    log.info("Skills gefunden in %s: %d", ordner, len(gefunden))
    return gefunden


class SchluesselPruefer(QObject):
    """Fragt bei OpenRouter in einem eigenen Faden ab, ob der gespeicherte
    Schluessel angenommen wird (kostenlos, kein Token-Verbrauch). Das Signal
    traegt nur das Kurzergebnis zurueck, nie den Schluessel."""

    fertig = Signal(str)

    def starten(self, datei=None, oeffnen=None) -> None:
        threading.Thread(target=self._pruefen, args=(datei, oeffnen), daemon=True).start()

    def _pruefen(self, datei, oeffnen) -> None:
        try:
            ergebnis = schluesselmodul.testen(datei, oeffnen)
        except Exception as fehler:  # noqa: BLE001
            log.error("Schlüsseltest gescheitert: %s", type(fehler).__name__)
            ergebnis = f"unklar ({type(fehler).__name__})"
        self.fertig.emit(ergebnis)


# ---------------------------------------------------------------------------
# Stimmenliste im Hintergrund holen
# ---------------------------------------------------------------------------

class StimmenLader(QObject):
    """Holt die deutschen Stimmen in einem eigenen Faden.

    Der Abruf geht ins Netz und dauert im schlechten Fall Sekunden; im
    Hauptfaden wuerde die Einstellungsseite so lange stehen bleiben. Das
    Signal traegt das Ergebnis zurueck in den Hauptfaden."""

    fertig = Signal(list)

    def starten(self) -> None:
        threading.Thread(target=self._holen, daemon=True).start()

    def _holen(self) -> None:
        try:
            stimmen = Sprecher.stimmen_auflisten()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Stimmenliste nicht abrufbar: %s", fehler)
            stimmen = []
        self.fertig.emit(stimmen)


# ---------------------------------------------------------------------------
# Bausteine der Seite
# ---------------------------------------------------------------------------

# Deutsche Monatsnamen von Hand: die Spracheinstellung des Systems ist nicht
# verlaesslich, und vorgelesen werden soll der Monat ausgeschrieben.
MONATE = (
    "Januar", "Februar", "März", "April", "Mai", "Juni",
    "Juli", "August", "September", "Oktober", "November", "Dezember",
)


def _sortschluessel(text: str) -> str:
    """Deutsche Sortierung fuer die Einstellungsseite: Gross-/Kleinschreibung
    egal, Umlaute wie ae/oe/ue, ss fuer ß."""
    return (text.casefold().replace("ä", "ae").replace("ö", "oe")
            .replace("ü", "ue").replace("ß", "ss"))


def _tag_lesbar(tag: str) -> str:
    """Aus '2026-09-05' wird '5. September 2026'. Laesst sich der Schluessel
    nicht deuten, bleibt er unveraendert stehen."""
    try:
        wann = date.fromisoformat(tag)
    except (TypeError, ValueError):
        return str(tag)
    return f"{wann.day}. {MONATE[wann.month - 1]} {wann.year}"


# ---------------------------------------------------------------------------
# Schalter, Stufenwahl und Zeilen, die sich der Breite anpassen. Ein
# QCheckBox/QRadioButton kann seinen Text nicht umbrechen und wird dadurch
# so breit wie der laengste Satz - die Reiterseite bekaeme eine waagerechte
# Bildlaufleiste. Die Umbruch-Fassungen zeichnen Kaestchen/Knopf selbst und
# legen den Text als umbrechende Beschriftung daneben; Name, Zustand,
# Signale und Tastaturbedienung bleiben die der Qt-Klassen.
# ---------------------------------------------------------------------------

def _umbruch_klasse(basis, element, inhalt):
    class Umbruch(basis):
        def __init__(self, text: str = "", eltern: QWidget | None = None):
            super().__init__(text, eltern)
            self._textlabel = QLabel(text, self)
            self._textlabel.setObjectName("schaltertext")
            self._textlabel.setWordWrap(True)
            self._textlabel.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            regel = QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            regel.setHeightForWidth(True)
            self.setSizePolicy(regel)

        def setText(self, text: str) -> None:
            super().setText(text)
            self._textlabel.setText(text)

        def _zusatz(self) -> tuple[int, int]:
            """Breite und Hoehe, die Kaestchen, Abstaende und Rahmen
            zusaetzlich zum Text brauchen."""
            masse = self._textlabel.fontMetrics()
            einzeln = super().sizeHint()
            breite = masse.horizontalAdvance(self.text())
            return (max(0, einzeln.width() - breite),
                    max(0, einzeln.height() - masse.height()))

        def minimumSizeHint(self) -> QSize:
            zusatz_b, zusatz_h = self._zusatz()
            masse = self._textlabel.fontMetrics()
            return QSize(zusatz_b + masse.averageCharWidth() * 6,
                         zusatz_h + masse.height())

        def hasHeightForWidth(self) -> bool:
            return True

        def heightForWidth(self, breite: int) -> int:
            zusatz_b, zusatz_h = self._zusatz()
            return zusatz_h + self._textlabel.heightForWidth(max(1, breite - zusatz_b))

        def resizeEvent(self, ereignis) -> None:
            super().resizeEvent(ereignis)
            self._text_platzieren()

        def _text_platzieren(self) -> None:
            zusatz_b, zusatz_h = self._zusatz()
            optionen = QStyleOptionButton()
            self.initStyleOption(optionen)
            links = self.style().subElementRect(inhalt, optionen, self).left()
            rechts = max(0, zusatz_b - links)
            self._textlabel.setGeometry(
                links, zusatz_h // 2,
                max(1, self.width() - links - rechts),
                max(1, self.height() - zusatz_h))

        def paintEvent(self, ereignis) -> None:
            maler = QStylePainter(self)
            optionen = QStyleOptionButton()
            self.initStyleOption(optionen)
            optionen.text = ""
            maler.drawControl(element, optionen)

    return Umbruch


UmbruchSchalter = _umbruch_klasse(
    QCheckBox, QStyle.CE_CheckBox, QStyle.SE_CheckBoxContents)
UmbruchWahlknopf = _umbruch_klasse(
    QRadioButton, QStyle.CE_RadioButton, QStyle.SE_RadioButtonContents)


class Umbruchzeile(QWidget):
    """Mehrere Elemente nebeneinander; wird der Platz knapp (gemessen an der
    Schriftgroesse, nicht an Pixeln), stehen sie untereinander."""

    def __init__(self, elemente: list[tuple[QWidget, int]], zeichen: int = 34):
        super().__init__()
        self.setObjectName("gruppenzeile")
        self._zeichen = zeichen
        self._gewichte = tuple(gewicht for _widget, gewicht in elemente)
        self._aufbau = QBoxLayout(QBoxLayout.LeftToRight, self)
        self._aufbau.setContentsMargins(0, 0, 0, 0)
        for widget, gewicht in elemente:
            self._aufbau.addWidget(widget, gewicht)
        self._nebeneinander = True

    def _soll_nebeneinander(self, breite: int) -> bool:
        return breite >= self.fontMetrics().averageCharWidth() * self._zeichen

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, breite: int) -> int:
        neben = self._soll_nebeneinander(breite)
        if neben != self._nebeneinander:
            self._richtung(neben)
        return self._aufbau.heightForWidth(breite)

    def resizeEvent(self, ereignis) -> None:
        super().resizeEvent(ereignis)
        neben = self._soll_nebeneinander(self.width())
        if neben != self._nebeneinander:
            self._richtung(neben)

    def _richtung(self, neben: bool) -> None:
        self._nebeneinander = neben
        self._aufbau.setDirection(
            QBoxLayout.LeftToRight if neben else QBoxLayout.TopToBottom)
        for index, gewicht in enumerate(self._gewichte):
            self._aufbau.setStretch(index, gewicht if neben else 0)
        self._aufbau.invalidate()
        self.updateGeometry()



class Gruppe(QFrame):
    """Eine Karte mit Ueberschrift; die Bereiche der Seite sehen alle gleich
    aus. Der Inhalt kommt ueber `zeile` oder `feld` hinein."""

    def __init__(self, titel: str, hinweis: str = ""):
        super().__init__()
        self.setObjectName("gruppe")
        self.setAccessibleName(titel)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        self.aufbau = QVBoxLayout(self)

        ueberschrift = QLabel(titel)
        ueberschrift.setObjectName("gruppentitel")
        ueberschrift.setWordWrap(True)
        self.aufbau.addWidget(ueberschrift)

        if hinweis:
            zusatz = QLabel(hinweis)
            zusatz.setObjectName("gruppenhinweis")
            zusatz.setWordWrap(True)
            self.aufbau.addWidget(zusatz)

    def feld(self, widget: QWidget) -> QWidget:
        """Ein Bedienelement ueber die volle Breite."""
        self.aufbau.addWidget(widget)
        return widget

    def zeile(self, beschriftung: str, widget: QWidget) -> QWidget:
        """Beschriftung links, Bedienelement rechts; bei wenig Platz die
        Beschriftung ueber dem Element. Beide wachsen mit."""
        text = QLabel(beschriftung)
        text.setObjectName("feldname")
        text.setWordWrap(True)
        # Die Beschriftung gehoert zum Bedienelement: Screenreader nennen sie
        # als Namen, die Zugriffstaste der Beschriftung springt dorthin.
        text.setBuddy(widget)
        if not widget.accessibleName():
            widget.setAccessibleName(beschriftung)
        self._schmal_erlauben(widget)
        self.aufbau.addWidget(Umbruchzeile([(text, 2), (widget, 3)]))
        return widget

    def nebeneinander(self, links: QWidget, rechts: QWidget) -> None:
        """Zwei Bedienelemente in einer Zeile, etwa Schalter und Probe; bei
        wenig Platz untereinander."""
        self._schmal_erlauben(links)
        self._schmal_erlauben(rechts)
        self.aufbau.addWidget(Umbruchzeile([(links, 3), (rechts, 1)]))

    @staticmethod
    def _schmal_erlauben(widget: QWidget) -> None:
        """Auswahlfelder duerfen schmaler werden als ihr laengster Eintrag
        (der Text wird dann gekuerzt), statt die Seite zu verbreitern."""
        if isinstance(widget, QComboBox):
            widget.setSizeAdjustPolicy(
                QComboBox.AdjustToMinimumContentsLengthWithIcon)
            widget.setMinimumContentsLength(4)


# ---------------------------------------------------------------------------
# Reiterleiste mit Zeilenumbruch: ein QTabWidget versteckt ueberzaehlige
# Reiter hinter Rollpfeilen oder schneidet sie ab, sobald das Fenster
# schmaler ist als die Summe aller Reiterbreiten. Hier bricht die Leiste
# stattdessen in eine zweite Zeile um - jeder Reiter bleibt sichtbar und
# erreichbar, egal wie klein das Fenster oder wie gross die Systemschrift.
# ---------------------------------------------------------------------------

class Gleichraster(QLayout):
    """Legt seine Kinder in gleich breiten Spalten und gleich hohen Zeilen
    aus. Wie viele Spalten es werden, haengt von der Breite ab: bevorzugt
    eine Zahl, die die Kinder ohne Rest auf volle Zeilen verteilt (bei zehn
    Reitern also 10, 5, 2 oder 1 Spalte), damit jede Zeile ganz gefuellt ist
    und rechts kein leerer Rest bleibt. Anders als ein Fliesslayout kennt
    es keine ungleich breiten Knoepfe."""

    def __init__(self, eltern: QWidget | None = None):
        super().__init__(eltern)
        self._eintraege: list = []
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, eintrag) -> None:
        self._eintraege.append(eintrag)

    def count(self) -> int:
        return len(self._eintraege)

    def itemAt(self, index: int):
        if 0 <= index < len(self._eintraege):
            return self._eintraege[index]
        return None

    def takeAt(self, index: int):
        if 0 <= index < len(self._eintraege):
            return self._eintraege.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientations:
        return Qt.Orientations()

    def hasHeightForWidth(self) -> bool:
        return True

    def _zelle(self) -> QSize:
        """Breite des breitesten und Hoehe des hoechsten Kindes."""
        zelle = QSize(0, 0)
        for eintrag in self._eintraege:
            zelle = zelle.expandedTo(eintrag.sizeHint())
        return zelle

    def _spalten(self, breite: int) -> int:
        anzahl = len(self._eintraege)
        if anzahl == 0:
            return 1
        zelle_breite = self._zelle().width()
        abstand = self.spacing()
        verfuegbar = breite - self.contentsMargins().left() - self.contentsMargins().right()

        def passt(spalten: int) -> bool:
            return spalten * zelle_breite + (spalten - 1) * abstand <= verfuegbar

        for zeilen in range(1, anzahl + 1):
            if anzahl % zeilen == 0 and passt(anzahl // zeilen):
                return anzahl // zeilen
        for spalten in range(anzahl, 1, -1):  # kein glatter Teiler passt
            if passt(spalten):
                return spalten
        return 1

    def heightForWidth(self, breite: int) -> int:
        return self._auslegen(QRect(0, 0, breite, 0), wirklich=False)

    def setGeometry(self, rechteck: QRect) -> None:
        super().setGeometry(rechteck)
        self._auslegen(rechteck, wirklich=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        zelle = self._zelle()
        raender = self.contentsMargins()
        return QSize(zelle.width() + raender.left() + raender.right(),
                     zelle.height() + raender.top() + raender.bottom())

    def _auslegen(self, rechteck: QRect, wirklich: bool) -> int:
        raender = self.contentsMargins()
        wirksam = rechteck.adjusted(
            raender.left(), raender.top(), -raender.right(), -raender.bottom())
        anzahl = len(self._eintraege)
        if anzahl == 0:
            return raender.top() + raender.bottom()
        spalten = self._spalten(rechteck.width())
        zeilen = -(-anzahl // spalten)
        abstand = self.spacing()
        zeilenhoehe = self._zelle().height()
        if wirklich:
            for index, eintrag in enumerate(self._eintraege):
                zeile, spalte = divmod(index, spalten)
                # Ganzzahlige Aufteilung ohne Luecken: jede Zeile fuellt die
                # volle Breite, Rundungsreste verteilen sich auf die Spalten.
                x0 = wirksam.x() + (wirksam.width() - (spalten - 1) * abstand) * spalte // spalten + spalte * abstand
                x1 = wirksam.x() + (wirksam.width() - (spalten - 1) * abstand) * (spalte + 1) // spalten + spalte * abstand
                y = wirksam.y() + zeile * (zeilenhoehe + abstand)
                eintrag.setGeometry(QRect(x0, y, x1 - x0, zeilenhoehe))
        return (raender.top() + raender.bottom()
                + zeilen * zeilenhoehe + (zeilen - 1) * abstand)


class Reiterleiste(QWidget):
    """Ersetzt die Reiterleiste eines QTabWidget: ein einziger Tabulator-
    Stopp fuer die ganze Leiste, Pfeiltasten wechseln den aktiven Reiter -
    wie bei QTabBar. Anders als QTabBar bricht sie bei Platzmangel um,
    statt Reiter seitlich zu verstecken."""

    aktuelleStelleGewechselt = Signal(int)

    def __init__(self, eltern: QWidget | None = None):
        super().__init__(eltern)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Reiter")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._knoepfe: list[QToolButton] = []
        self._stelle = -1
        Gleichraster(self)  # setzt sich als Layout dieses Widgets selbst ein
        # Die Leiste behaelt die Hoehe, die ihre Zeilen brauchen; wird es
        # eng, schrumpft der Seiteninhalt (er rollt), nie die Reiter.
        regel = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        regel.setHeightForWidth(True)
        self.setSizePolicy(regel)

    def anzahl(self) -> int:
        return len(self._knoepfe)

    def text(self, stelle: int) -> str:
        if 0 <= stelle < len(self._knoepfe):
            return self._knoepfe[stelle].text()
        return ""

    def hinzufuegen(self, titel: str) -> int:
        neue_stelle = len(self._knoepfe)
        knopf = QToolButton(self)
        knopf.setText(titel)
        knopf.setCheckable(True)
        knopf.setFocusPolicy(Qt.NoFocus)
        knopf.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        knopf.clicked.connect(partial(self._angeklickt, neue_stelle))
        self.layout().addWidget(knopf)
        self._knoepfe.append(knopf)
        if self._stelle < 0:
            self.stelle_setzen(0)
        self._namen_aktualisieren()
        return neue_stelle

    def stelle(self) -> int:
        return self._stelle

    def _namen_aktualisieren(self) -> None:
        """Jeder Reiter heisst "Titel, Reiter x von y" und ist als ausgewaehlt
        oder nicht ausgewaehlt erkennbar; die Leiste nennt den aktiven Reiter.
        Ein Screenreader liest so beim Pfeiltasten-Wechsel den neuen Reiter
        samt Stelle vor."""
        try:
            anzahl = len(self._knoepfe)
            for index, knopf in enumerate(self._knoepfe):
                zustand = "ausgewählt" if index == self._stelle else "nicht ausgewählt"
                name_setzen(knopf, f"{knopf.text()}, Reiter {index + 1} von {anzahl}, "
                                   f"{zustand}")
            if 0 <= self._stelle < anzahl:
                name_setzen(self, f"Reiter: {self._knoepfe[self._stelle].text()}, "
                                  f"{self._stelle + 1} von {anzahl}, ausgewählt")
        except Exception as fehler:  # noqa: BLE001
            log.warning("Reiternamen nicht gesetzt: %s", fehler)

    def stelle_setzen(self, stelle: int) -> None:
        if not 0 <= stelle < len(self._knoepfe) or stelle == self._stelle:
            return
        self._stelle = stelle
        for index, knopf in enumerate(self._knoepfe):
            knopf.setChecked(index == stelle)
        self._namen_aktualisieren()
        self.aktuelleStelleGewechselt.emit(stelle)

    def _angeklickt(self, stelle: int) -> None:
        self.stelle_setzen(stelle)
        self.setFocus()

    def _fokus_markieren(self, hat_fokus: bool) -> None:
        """Der Fokusrahmen gehoert nur an den aktiven Knopf, nie um die ganze
        Leiste: stil.qss wertet dazu die Eigenschaft `leistenfokus` aus."""
        for knopf in self._knoepfe:
            knopf.setProperty("leistenfokus", bool(hat_fokus))
            knopf.style().unpolish(knopf)
            knopf.style().polish(knopf)
            knopf.update()

    def focusInEvent(self, ereignis) -> None:
        super().focusInEvent(ereignis)
        self._fokus_markieren(True)

    def focusOutEvent(self, ereignis) -> None:
        super().focusOutEvent(ereignis)
        self._fokus_markieren(False)

    def keyPressEvent(self, ereignis) -> None:
        if not self._knoepfe:
            super().keyPressEvent(ereignis)
            return
        if ereignis.key() in (Qt.Key_Right, Qt.Key_Down):
            self.stelle_setzen((self._stelle + 1) % len(self._knoepfe))
            return
        if ereignis.key() in (Qt.Key_Left, Qt.Key_Up):
            self.stelle_setzen((self._stelle - 1) % len(self._knoepfe))
            return
        super().keyPressEvent(ereignis)


class ReiterAnsicht(QWidget):
    """Ersatz fuer QTabWidget aus `Reiterleiste` (umbrechende Reiter) und
    einem QStackedWidget fuer die Seiten. Bietet dieselbe schmale
    Schnittstelle, die der Rest der Datei benutzt: addTab, count,
    currentIndex, setCurrentIndex, tabText, tabBar, currentChanged."""

    currentChanged = Signal(int)

    def __init__(self, eltern: QWidget | None = None):
        super().__init__(eltern)
        aufbau = QVBoxLayout(self)
        aufbau.setContentsMargins(0, 0, 0, 0)
        self._leiste = Reiterleiste(self)
        self._stapel = QStackedWidget(self)
        self._stapel.setObjectName("reiterstapel")
        aufbau.addWidget(self._leiste)
        aufbau.addWidget(self._stapel, 1)
        self._leiste.aktuelleStelleGewechselt.connect(self._stapel.setCurrentIndex)
        self._leiste.aktuelleStelleGewechselt.connect(self.currentChanged)

    def addTab(self, seite: QWidget, titel: str) -> int:
        seite.setAccessibleName(f"{titel}, Inhalt")
        self._stapel.addWidget(seite)
        return self._leiste.hinzufuegen(titel)

    def count(self) -> int:
        return self._leiste.anzahl()

    def currentIndex(self) -> int:
        return self._leiste.stelle()

    def setCurrentIndex(self, stelle: int) -> None:
        self._leiste.stelle_setzen(stelle)

    def tabText(self, stelle: int) -> str:
        return self._leiste.text(stelle)

    def tabBar(self) -> Reiterleiste:
        return self._leiste


# ---------------------------------------------------------------------------
# Die Seite selbst
# ---------------------------------------------------------------------------

class EinstellungenFenster(QDialog):
    """Einstellungsseite. Liest und schreibt ueber die uebergebenen
    Funktionen, damit dieses Modul nichts von fenster.py wissen muss."""

    def __init__(self, eltern, sprecher, lesen, schreiben, projekt_pfad=None,
                 pausetaste_status=None):
        super().__init__(eltern)
        self.sprecher = sprecher
        self._lesen = lesen
        self._schreiben = schreiben
        self._projekt_pfad = Path(projekt_pfad) if projekt_pfad else None
        self._skills: list[dict] = []
        self._verbrauchstage: list[tuple[str, int]] = []
        self._zusatzprojekte: list[dict] = []
        self._freigaben: list[dict] = []
        # Welche der beiden Screenshot-Hotkeys (core/pausetaste.py) dieser
        # CWB-Prozess tatsaechlich bekommen hat - leer, wenn gar nicht erst
        # versucht (z.B. in Tests ohne Werkbank).
        self._pausetaste_status: dict[str, bool] = dict(pausetaste_status or {})

        self.setObjectName("einstellungen")
        self.setWindowTitle(f"CWB {VERSION} — Einstellungen")
        self.setAccessibleName("Einstellungen")
        self.setAccessibleDescription(
            "Zehn Reiter: Freigaben, Kacheln, Leitstand, Pfade, Projekte, "
            "Revolver, Skills, Sprache, Töne, Verhalten. Strg und Tabulator "
            "wechselt den Reiter, "
            "Escape schließt."
        )

        self._aufbauen()
        self._fokusansage_anmelden()
        self._groesse_setzen(eltern)

        self._lader = StimmenLader(self)
        self._lader.fertig.connect(self._stimmen_eintragen)
        self._lader.starten()

    # -- Aufbau -------------------------------------------------------------

    def _groesse_setzen(self, eltern) -> None:
        """Groesse relativ zum Bildschirm, nicht in festen Pixeln: hoechstens
        85 Prozent von Bildschirmbreite und -hoehe, egal wie gross das
        Elternfenster oder die Systemschrift ist. Nach unten laesst sich das
        Fenster deutlich weiter verkleinern, weil jeder Reiterinhalt in
        einem Rollbereich liegt (siehe `_reiterseite`)."""
        bildschirm = self.screen() or QGuiApplication.primaryScreen()
        if bildschirm is None:
            return
        verfuegbar = bildschirm.availableGeometry()
        hoechstbreite = int(verfuegbar.width() * 0.85)
        hoechsthoehe = int(verfuegbar.height() * 0.85)
        try:
            self.setMaximumSize(hoechstbreite, hoechsthoehe)
            self.setMinimumSize(
                min(320, hoechstbreite), min(240, hoechsthoehe)
            )
            breite, hoehe = hoechstbreite, hoechsthoehe
            if eltern is not None:
                breite = min(int(eltern.width() * 0.82), hoechstbreite)
                hoehe = min(int(eltern.height() * 0.88), hoechsthoehe)
            self.resize(breite, hoehe)
        except Exception as fehler:  # noqa: BLE001
            log.warning("Fenstergröße nicht setzbar: %s", fehler)

    def resizeEvent(self, ereignis) -> None:
        """Skaliert das Stilblatt wie das Hauptfenster: schrumpft diese
        Seite, wird auch hier Schrift und Abstand kleiner, statt dass Text
        abgeschnitten wird (siehe zusätzlich `setWordWrap` am Gruppentitel)."""
        super().resizeEvent(ereignis)
        stil_verzoegert(self.width(), self.height())

    def _aufbauen(self) -> None:
        aufbau = QVBoxLayout(self)

        titel = QLabel(f"Einstellungen — CWB {VERSION}")
        titel.setObjectName("einstellungstitel")
        aufbau.addWidget(titel)

        hinweis = QLabel(
            "Strg und Tabulator wechselt den Reiter, Pfeiltasten ebenso. "
            "Tabulator wechselt das Element, Leertaste schaltet um. "
            "Escape schließt. Jede Änderung wirkt sofort."
        )
        hinweis.setObjectName("einstellungshinweis")
        hinweis.setWordWrap(True)
        aufbau.addWidget(hinweis)

        self.reiter = ReiterAnsicht()
        self.reiter.setObjectName("einstellungsreiter")
        self.reiter.setAccessibleName("Bereich")
        self.reiter.setAccessibleDescription(
            "Strg und Tabulator wechselt den Reiter, Pfeiltasten ebenso"
        )
        # Reicht die Breite nicht fuer alle Reiter, bricht die Leiste in eine
        # zweite Zeile um (siehe `Reiterleiste`), statt Reiter zu verstecken.
        self.reiter.tabBar().setObjectName("reiterleiste")
        self.reiter.tabBar().setAccessibleName("Reiter")
        # Reihenfolge der Reiter: alphabetisch nach der Beschriftung (ae/oe/ue
        # wie a/o/u einsortiert).
        self.reiter.addTab(self._reiterseite(self._gruppe_freigaben()), "Freigaben")
        self.reiter.addTab(self._reiterseite(self._gruppe_kacheln()), "Kacheln")
        self.reiter.addTab(self._reiterseite(self._gruppe_leitstand()), "Leitstand")
        self.reiter.addTab(self._reiterseite(self._gruppe_pfade()), "Pfade")
        self.reiter.addTab(self._reiterseite(self._gruppe_projekte()), "Projekte")
        self.reiter.addTab(self._reiterseite(self._gruppe_revolver()), "Revolver")
        self.reiter.addTab(self._reiterseite(self._gruppe_skills()), "Skills")
        self.reiter.addTab(
            self._reiterseite(self._gruppe_stufe(), self._gruppe_sprache()), "Sprache"
        )
        self.reiter.addTab(self._reiterseite(self._gruppe_toene()), "Töne")
        self.reiter.addTab(self._reiterseite(self._gruppe_verhalten()), "Verhalten")
        self.reiter.currentChanged.connect(self._reiter_gewechselt)
        aufbau.addWidget(self.reiter, 1)

        self._reiterkuerzel_anlegen()

        self.schliessen = QPushButton("Schließen")
        self.schliessen.setObjectName("schliessen")
        self.schliessen.setAccessibleName("Schließen")
        self.schliessen.setAccessibleDescription("Schließt die Einstellungen, wie Escape")
        self.schliessen.clicked.connect(self.reject)
        aufbau.addWidget(self.schliessen)

    # -- Reiter -------------------------------------------------------------

    @staticmethod
    def _reiterseite(*gruppen: "Gruppe") -> QWidget:
        """Haengt eine oder mehrere Karten oben in eine Reiterseite und legt
        sie in einen Rollbereich. Die Streckung darunter haelt den Inhalt
        oben, statt ihn ueber die Hoehe zu zerren; reicht die Fensterhoehe
        nicht, wird gerollt statt abgeschnitten - so laesst sich das Fenster
        auch deutlich kleiner ziehen, ohne dass etwas verschwindet."""
        seite = QWidget()
        seite.setObjectName("reiterseite")
        seitenaufbau = QVBoxLayout(seite)
        for gruppe in gruppen:
            seitenaufbau.addWidget(gruppe)
        seitenaufbau.addStretch(1)

        rollbereich = QScrollArea()
        rollbereich.setObjectName("reiterrollbereich")
        rollbereich.setFrameShape(QFrame.NoFrame)
        rollbereich.setWidgetResizable(True)
        rollbereich.setWidget(seite)
        return rollbereich

    def _reiterkuerzel_anlegen(self) -> None:
        """Strg+Tabulator vor, Strg+Umschalt+Tabulator zurueck. Die Pfeiltasten
        beherrscht die Reiterleiste von sich aus, sobald sie den Fokus hat."""
        for folge, ziel in (
            ("Ctrl+Tab", self._reiter_weiter),
            ("Ctrl+Shift+Tab", self._reiter_zurueck),
            ("Ctrl+PgDown", self._reiter_weiter),
            ("Ctrl+PgUp", self._reiter_zurueck),
        ):
            kuerzel = QShortcut(QKeySequence(folge), self)
            kuerzel.setContext(Qt.WindowShortcut)
            kuerzel.activated.connect(ziel)

    def _reiter_weiter(self) -> None:
        self._reiter_springen(1)

    def _reiter_zurueck(self) -> None:
        self._reiter_springen(-1)

    def _reiter_springen(self, schritt: int) -> None:
        anzahl = self.reiter.count()
        if anzahl < 2:
            return
        self.reiter.setCurrentIndex((self.reiter.currentIndex() + schritt) % anzahl)

    def _reiter_gewechselt(self, stelle: int) -> None:
        """Sagt den neuen Reiter an, damit der Wechsel auch ohne Screenreader
        hoerbar ist, und setzt den Fokus auf die Reiterleiste - von dort führen
        Pfeiltasten weiter und Tabulator in den Inhalt."""
        if not 0 <= stelle < self.reiter.count():
            return
        titel = self.reiter.tabText(stelle)
        log.info("Reiter gewechselt: %s", titel)
        self.reiter.tabBar().setFocus()
        self.sprecher.sprich(f"{titel}. Reiter {stelle + 1} von {self.reiter.count()}.")

    # -- Bereich Sprachausgabe ----------------------------------------------

    def _gruppe_stufe(self) -> Gruppe:
        """Wie viel gesprochen wird. Drei Stufen, jede enthaelt die kleinere.
        Die Wahl wirkt sofort und steht in einstellungen.json unter
        'sprache' -> 'stufe'."""
        gruppe = Gruppe(
            "Sprachausgabe",
            "Ab Werk spricht CWB nur Meldungen. Läuft ein Screenreader, liest "
            "der ohnehin vor, worauf der Fokus steht.",
        )

        self.stufen_schalter: dict[int, QRadioButton] = {}
        for stufe, titel, erklaerung in STUFEN:
            schalter = UmbruchWahlknopf(f"{titel} — {erklaerung}")
            schalter.setObjectName("stufenwahl")
            schalter.setAccessibleName(titel)
            schalter.setAccessibleDescription(erklaerung)
            schalter.setToolTip(erklaerung)
            schalter.setChecked(stufe == self.sprecher.stufe)
            schalter.toggled.connect(partial(self._stufe_gewaehlt, stufe, titel))
            gruppe.feld(schalter)
            self.stufen_schalter[stufe] = schalter

        # Neben einem Screenreader (NVDA, Orca) sprechen zwei Stimmen
        # durcheinander. "Automatisch" lässt CWB dann nur sagen, was der
        # Screenreader nicht von allein vorliest.
        self.modus_wahl = QComboBox()
        self.modus_wahl.setObjectName("moduswahl")
        self.modus_wahl.setAccessibleName("Eigene Sprachausgabe")
        self.modus_wahl.setAccessibleDescription(
            "Automatisch: neben einem Screenreader spricht CWB nur, was dieser nicht "
            "von allein vorliest. Immer: CWB spricht stets. Aus: CWB spricht nie."
        )
        for kennung, titel, erklaerung in MODI:
            self.modus_wahl.addItem(titel, kennung)
            self.modus_wahl.setItemData(self.modus_wahl.count() - 1, erklaerung,
                                        Qt.ToolTipRole)
        self.modus_wahl.setCurrentIndex(
            max(0, self.modus_wahl.findData(getattr(self.sprecher, "modus", "automatisch")))
        )
        self.modus_wahl.currentIndexChanged.connect(self._modus_gewechselt)
        gruppe.zeile("Eigene Sprachausgabe", self.modus_wahl)
        return gruppe

    def _modus_gewechselt(self, _stelle: int) -> None:
        modus = str(self.modus_wahl.currentData())
        titel = self.modus_wahl.currentText()
        try:
            self.sprecher.modus_setzen(modus)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Modus der eigenen Sprachausgabe nicht setzbar: %s", fehler)
            return
        log.info("Eigene Sprachausgabe gewählt: %s", modus)
        # Läuft ein Screenreader, liest er die neue Auswahl selbst vor; CWB
        # spricht dann nicht noch einmal. Ohne ihn bestätigt CWB die Wahl.
        try:
            if any(self.sprecher.screenreader_stand()):
                return
        except Exception as fehler:  # noqa: BLE001
            log.warning("Screenreader-Stand nicht lesbar: %s", fehler)
        if modus != "aus":
            self.sprecher.sprich(f"Eigene Sprachausgabe: {titel}.", art="immer")

    def _stufe_gewaehlt(self, stufe: int, titel: str, an: bool) -> None:
        """Die Ansage geht mit `art="immer"` durch: sonst bliebe gerade die
        Wahl der kleinsten Stufe unbestaetigt."""
        if not an:
            return
        try:
            self.sprecher.stufe_setzen(stufe)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Sprachstufe nicht setzbar: %s", fehler)
            return
        log.info("Sprachstufe gewaehlt: %d (%s)", stufe, titel)
        self.sprecher.sprich(f"Sprachausgabe: {titel}.", art="immer")

    # -- Bereich Sprache ----------------------------------------------------

    def _gruppe_sprache(self) -> Gruppe:
        gruppe = Gruppe(
            "Sprache",
            "Stimme und Tempo gelten ab dem nächsten gesprochenen Satz.",
        )

        self.weg_wahl = QComboBox()
        self.weg_wahl.setObjectName("wegwahl")
        self.weg_wahl.setAccessibleName("Ausgabeweg")
        self.weg_wahl.setAccessibleDescription(
            "Edge klingt natürlicher und braucht Internet. "
            + ("SAPI ist immer da" if sys.platform == "win32" else
               "eSpeak NG spricht lokal, wenn es installiert ist")
        )
        for kennung, beschriftung in AUSGABEWEGE:
            self.weg_wahl.addItem(beschriftung, kennung)
        stelle = self.weg_wahl.findData(self.sprecher.weg)
        if stelle < 0:
            # Ein anderer Weg ist eingestellt (etwa NVDA). Er bleibt sichtbar,
            # solange der Nutzer ihn nicht selbst wechselt.
            self.weg_wahl.addItem(f"{self.sprecher.weg}, unverändert lassen",
                                  self.sprecher.weg)
            stelle = self.weg_wahl.count() - 1
        self.weg_wahl.setCurrentIndex(stelle)
        self.weg_wahl.currentIndexChanged.connect(self._weg_gewechselt)
        gruppe.zeile("Ausgabeweg", self.weg_wahl)

        self.stimmen_wahl = QComboBox()
        self.stimmen_wahl.setObjectName("stimmenwahl")
        self.stimmen_wahl.setAccessibleName("Stimme")
        self.stimmen_wahl.setAccessibleDescription(
            "Deutsche Stimmen für den Ausgabeweg Edge"
        )
        self.stimmen_wahl.addItem(f"{self.sprecher.stimme} (Liste wird geladen)",
                                  self.sprecher.stimme)
        self.stimmen_wahl.currentIndexChanged.connect(self._stimme_gewechselt)
        gruppe.zeile("Stimme", self.stimmen_wahl)

        self.tempo_wahl = QSpinBox()
        self.tempo_wahl.setObjectName("tempowahl")
        self.tempo_wahl.setAccessibleName("Sprechtempo")
        self.tempo_wahl.setAccessibleDescription(
            "Null ist die Normalgeschwindigkeit, Pfeiltasten ändern in Fünferschritten"
        )
        self.tempo_wahl.setRange(-50, 80)
        self.tempo_wahl.setSingleStep(5)
        self.tempo_wahl.setSuffix(" Prozent")
        self.tempo_wahl.setValue(int(self.sprecher.tempo))
        self.tempo_wahl.valueChanged.connect(self._tempo_geaendert)
        gruppe.zeile("Tempo", self.tempo_wahl)

        # Wird beim Tippen mehrfach angestossen; gesichert und angesagt wird
        # erst, wenn der Nutzer kurz nicht mehr dreht.
        self._tempo_uhr = QTimer(self)
        self._tempo_uhr.setSingleShot(True)
        self._tempo_uhr.setInterval(TEMPO_RUHE_MS)
        self._tempo_uhr.timeout.connect(self._tempo_uebernehmen)

        probe = QPushButton("Probe hören")
        probe.setObjectName("probe")
        probe.setAccessibleName("Stimme probe hören")
        probe.setAccessibleDescription("Spricht einen Beispielsatz mit den jetzigen Werten")
        probe.clicked.connect(self._stimme_proben)
        gruppe.feld(probe)
        return gruppe

    def _weg_gewechselt(self, _stelle: int) -> None:
        weg = str(self.weg_wahl.currentData())
        try:
            self.sprecher.weg_setzen(weg)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Ausgabeweg nicht setzbar: %s", fehler)
            return
        log.info("Ausgabeweg gewechselt auf %s", self.sprecher.weg)
        self.sprecher.sprich(f"Ausgabeweg {self.sprecher.weg}.")

    def _stimme_gewechselt(self, _stelle: int) -> None:
        stimme = self.stimmen_wahl.currentData()
        if not stimme or stimme == self.sprecher.stimme:
            return
        try:
            self.sprecher.stimme_setzen(str(stimme))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Stimme nicht setzbar: %s", fehler)
            return
        log.info("Stimme gewechselt auf %s", stimme)
        self.sprecher.sprich("Diese Stimme spricht ab jetzt.")

    def _tempo_geaendert(self, _wert: int) -> None:
        self._tempo_uhr.start()

    def _tempo_uebernehmen(self) -> None:
        tempo = int(self.tempo_wahl.value())
        try:
            self.sprecher.stimme_setzen(self.sprecher.stimme, tempo)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Tempo nicht setzbar: %s", fehler)
            return
        log.info("Tempo gesetzt auf %+d Prozent", tempo)
        self.sprecher.sprich(f"Tempo {tempo:+d} Prozent.")

    def _stimme_proben(self) -> None:
        # Probehoeren gilt in jeder Stufe: sonst bliebe die Schaltflaeche stumm.
        self.sprecher.sprich(PROBESATZ, art="immer")

    def _stimmen_eintragen(self, stimmen: list) -> None:
        """Traegt die im Hintergrund geholten Stimmen ein. Laeuft im
        Hauptfaden, weil das Signal aus dem Ladefaden hierher zurueckspringt."""
        if not stimmen:
            self.stimmen_wahl.setItemText(0, f"{self.sprecher.stimme} (Liste nicht abrufbar)")
            log.warning("Keine Stimmen eingetragen, Liste war leer")
            return

        self.stimmen_wahl.blockSignals(True)
        self.stimmen_wahl.clear()
        for name, geschlecht, land in stimmen:
            kurz = name.split("-")[-1].replace("Neural", "")
            self.stimmen_wahl.addItem(f"{kurz}, {geschlecht}, {land}", name)
        stelle = self.stimmen_wahl.findData(self.sprecher.stimme)
        if stelle < 0:
            self.stimmen_wahl.addItem(self.sprecher.stimme, self.sprecher.stimme)
            stelle = self.stimmen_wahl.count() - 1
        self.stimmen_wahl.setCurrentIndex(stelle)
        self.stimmen_wahl.blockSignals(False)
        log.info("Stimmen eingetragen: %d", len(stimmen))

    # -- Bereich Toene ------------------------------------------------------

    def _gruppe_toene(self) -> Gruppe:
        gruppe = Gruppe(
            "Töne",
            "Kurze Signaltöne begleiten die Arbeit. Alle drei Gruppen sind ab Werk "
            "an; wem die Arbeitstöne bei langen Aufträgen zu viel werden, schaltet "
            "nur diese Gruppe ab.",
        )
        werte = self._toene_lesen()

        self.toene_aus = UmbruchSchalter("Alle Töne aus")
        self.toene_aus.setObjectName("toeneaus")
        self.toene_aus.setAccessibleName("Alle Töne aus")
        self.toene_aus.setAccessibleDescription(
            "Hauptschalter, hat Vorrang vor den drei Gruppen"
        )
        self.toene_aus.setChecked(bool(werte.get("alle_aus", False)))
        self.toene_aus.toggled.connect(self._toene_aus_geschaltet)
        gruppe.feld(self.toene_aus)

        self.ton_schalter: dict[str, QCheckBox] = {}
        for kennung, standard in sorted(
                TON_GRUPPEN_STANDARD.items(),
                key=lambda paar: _sortschluessel(TON_GRUPPEN_TITEL[paar[0]])):
            titel = TON_GRUPPEN_TITEL[kennung]
            schalter = UmbruchSchalter(titel)
            schalter.setObjectName("tongruppe")
            schalter.setAccessibleName(titel)
            schalter.setChecked(bool(werte.get(kennung, standard)))
            schalter.toggled.connect(partial(self._tongruppe_geschaltet, kennung))
            self.ton_schalter[kennung] = schalter

            probe = QPushButton("Probe hören")
            probe.setObjectName("probe")
            probe.setAccessibleName(f"{titel} probe hören")
            probe.setAccessibleDescription("Spielt einen Ton dieser Gruppe")
            probe.clicked.connect(partial(self._ton_proben, kennung))

            gruppe.nebeneinander(schalter, probe)
        return gruppe

    def _toene_lesen(self) -> dict:
        werte = self._werte_lesen().get("toene", {})
        return werte if isinstance(werte, dict) else {}

    def _toene_aus_geschaltet(self, an: bool) -> None:
        self._ton_merken("alle_aus", an)
        self.sprecher.sprich("Alle Töne aus." if an else "Töne wieder an.")

    def _tongruppe_geschaltet(self, kennung: str, an: bool) -> None:
        self._ton_merken(kennung, an)
        self.sprecher.sprich(
            f"{TON_GRUPPEN_TITEL[kennung]}: {'an' if an else 'aus'}."
        )

    def _ton_merken(self, schluessel: str, an: bool) -> None:
        werte = self._werte_lesen()
        toene = werte.get("toene")
        if not isinstance(toene, dict):
            toene = {}
        toene[schluessel] = bool(an)
        werte["toene"] = toene
        self._sichern(werte)
        try:
            self.sprecher.toene_uebernehmen(toene)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Toneinstellung nicht übernommen: %s", fehler)

    def _ton_proben(self, kennung: str) -> None:
        """Spielt den Beispielton der Gruppe, auch wenn sie gerade aus ist -
        sonst bliebe die Schaltflaeche stumm und niemand wuesste warum."""
        try:
            self.sprecher.ton_probe(TON_GRUPPEN_PROBE[kennung])
        except Exception as fehler:  # noqa: BLE001
            log.exception("Probeton gescheitert (%s): %s", kennung, fehler)

    # -- Bereich Verhalten --------------------------------------------------

    # -- Revolver (Patronen) --------------------------------------------------

    def _gruppe_revolver(self) -> Gruppe:
        """Reihenfolge der Patronen (Claude, Codex, Kimi, MiniMax, DeepSeek)
        mit An/Aus je Patrone. Leertaste schaltet die Patrone, Strg+Pfeil
        hoch/runter verschiebt sie; die Knoepfe tun dasselbe. Jede Aenderung
        wird sofort gesichert und angesagt."""
        gruppe = Gruppe(
            "Revolver",
            "Welche Patrone einen Auftrag zuerst bekommt und wohin er bei "
            "erschöpftem Kontingent ausweicht. Leertaste schaltet die Patrone "
            "an oder aus, Strg und Pfeil nach oben oder unten verschiebt sie.",
        )
        werte = self._werte_lesen()
        reihe, aus = reihenfolge_aus_werten(werte)

        self.revolver_liste = QListWidget()
        self.revolver_liste.setObjectName("revolverliste")
        self.revolver_liste.setAccessibleName("Reihenfolge der Patronen")
        self.revolver_liste.setAccessibleDescription(
            "Leertaste schaltet die Patrone an oder aus, Strg und Pfeil nach "
            "oben oder unten verschiebt sie.")
        self.revolver_liste.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        for name in reihe:
            eintrag = QListWidgetItem(name)
            eintrag.setFlags(eintrag.flags() | Qt.ItemIsUserCheckable)
            eintrag.setCheckState(Qt.Unchecked if name in aus else Qt.Checked)
            self.revolver_liste.addItem(eintrag)
        self.revolver_liste.setCurrentRow(0)
        gruppe.feld(self.revolver_liste)

        self.revolver_hoch = QPushButton("Nach oben")
        self.revolver_hoch.setAccessibleName("Patrone nach oben")
        self.revolver_runter = QPushButton("Nach unten")
        self.revolver_runter.setAccessibleName("Patrone nach unten")
        self.revolver_an_aus = QPushButton("An oder aus")
        self.revolver_an_aus.setAccessibleName("Patrone an oder aus schalten")
        gruppe.feld(Umbruchzeile(
            [(self.revolver_hoch, 1), (self.revolver_runter, 1),
             (self.revolver_an_aus, 1)], zeichen=40))
        self.revolver_hoch.clicked.connect(partial(self._revolver_verschieben, -1))
        self.revolver_runter.clicked.connect(partial(self._revolver_verschieben, 1))
        self.revolver_an_aus.clicked.connect(self._revolver_umschalten)
        self.revolver_liste.itemChanged.connect(self._revolver_geaendert)
        for folge, richtung in (("Ctrl+Up", -1), ("Ctrl+Down", 1)):
            kuerzel = QShortcut(QKeySequence(folge), self.revolver_liste)
            kuerzel.setContext(Qt.WidgetShortcut)
            kuerzel.activated.connect(partial(self._revolver_verschieben, richtung))

        self.kontingent_ausweichen_extern = self._schalter(
            gruppe,
            "kontingent_ausweichen_extern",
            "Bei leerem Claude-Kontingent auf andere Patronen ausweichen",
            "Ist Claude leer, geht der Auftrag an die nächste eingeschaltete "
            "Patrone, statt zu warten. Dabei geht der Quelltext an den "
            "jeweiligen Anbieter (OpenAI, OpenRouter). Aus: CWB wartet.",
            bool(werte.get("kontingent_ausweichen_extern", True)),
        )
        self.chat_reserve_punkte = self._grenze_zahl(
            gruppe,
            "chat_reserve_punkte_pro_tag",
            "Chat-Reserve (Punkte pro Tag)",
            "Prozentpunkte des Claude-Wochenkontingents, die für den Chat "
            "übrig bleiben. 0 heißt automatisch: CWB misst den Chat-Verbrauch "
            "(Startwert 5). Ein Wert über 0 gilt fest und hat Vorrang.",
            0, 20, " Punkte", int(werte.get("chat_reserve_punkte_pro_tag", 0) or 0),
        )
        self.chat_reserve_punkte.setSpecialValueText("automatisch (gemessen)")
        self.claude_woche_manuell = self._grenze_zahl(
            gruppe,
            "claude_woche_manuell",
            "Claude-Woche von Hand (Prozent)",
            "Verbrauchte Prozent des Claude-Wochenkontingents, wenn du den Wert "
            "selbst kennst. Er hat Vorrang vor Messung und Schätzung und gilt 24 "
            "Stunden, danach gilt er als veraltet. 0 heißt kein Wert.",
            0, 100, " %", int(werte.get("claude_woche_manuell", 0) or 0),
        )
        self.claude_woche_manuell.setSpecialValueText("kein Wert")
        self.claude_woche_manuell.valueChanged.connect(self._woche_manuell_zeit)
        self.kontingent_leser_an = self._schalter(
            gruppe,
            "kontingent_leser_an",
            "Kontingent von Claude und Codex jede Minute prüfen",
            "Claude: aus dem Ratenlimit-Ereignis des Claude-Programms, ohne Browser. "
            "Ohne Messwert wird die Woche nach der Uhr geschätzt (Donnerstag 10 Uhr "
            "bis Donnerstag 10 Uhr). Codex: aus den Codex-Sitzungsdateien. Danach "
            "plant CWB Wechsel und Rückkehr. Aus: Claude wartet nach Meldungstext "
            "oder 30 Minuten.",
            bool(werte.get("kontingent_leser_an", False)),
        )
        self._schluesselfeld_anlegen(gruppe)
        self.sparmodus_wochenkontingent = self._schalter(
            gruppe,
            "sparmodus_wochenkontingent",
            "Sparmodus bei knappem Wochenkontingent",
            "Erreicht die Wochenauslastung laut Claude Agent SDK die unten "
            "eingestellte Schwelle, laufen nur noch Aufträge mit der Zeile "
            "„Dringend: ja“ sofort; alle anderen warten, bis die Auslastung "
            "wieder darunter liegt. Steht der Schalter aus, laufen alle "
            "Aufträge wie gewohnt durch. Ab Werk an.",
            bool(werte.get("sparmodus_wochenkontingent", True)),
        )
        self.sparmodus_schwelle_prozent = self._grenze_zahl(
            gruppe,
            "sparmodus_schwelle_prozent",
            "Schwelle für Sparmodus",
            "Ab dieser Wochenauslastung (siehe Kontingent-Anzeige in der "
            "Kopfzeile) hält der Sparmodus neue, nicht dringende Aufträge "
            "zurück - wirkt nur, wenn der Schalter oben an ist. Ab Werk "
            "95 %.",
            50, 99, " %",
            int(werte.get("sparmodus_schwelle_prozent", 95)),
        )
        return gruppe

    # -- OpenRouter-Schluessel (nie angezeigt, nie geloggt) ----------------------

    def _schluesselfeld_anlegen(self, gruppe: Gruppe) -> None:
        """Maskiertes Eingabefeld, Speichern-Knopf, Statuszeile und
        Verbindungstest. Der Schluessel verlaesst das Feld nur Richtung
        Schluesseldatei (Rechte 600) und wird danach sofort geleert."""
        titel = QLabel("OpenRouter-Schlüssel (für Kimi, MiniMax, DeepSeek)")
        titel.setObjectName("feldname")
        titel.setWordWrap(True)
        gruppe.feld(titel)
        self.schluessel_feld = QLineEdit()
        self.schluessel_feld.setObjectName("schluesselfeld")
        self.schluessel_feld.setEchoMode(QLineEdit.Password)
        self.schluessel_feld.setAccessibleName("OpenRouter-Schlüssel eingeben")
        self.schluessel_feld.setAccessibleDescription(
            "Schlüssel hier einfügen und die Eingabetaste drücken. Er wird nicht "
            "angezeigt und nicht vorgelesen.")
        self.schluessel_feld.setPlaceholderText("Schlüssel einfügen, dann Eingabetaste")
        gruppe.feld(self.schluessel_feld)

        self.schluessel_speichern = QPushButton("Schlüssel speichern")
        self.schluessel_speichern.setAccessibleName("OpenRouter-Schlüssel speichern")
        self.schluessel_testen = QPushButton("Verbindung testen")
        self.schluessel_testen.setAccessibleName("OpenRouter-Verbindung testen")
        self.schluessel_testen.setAccessibleDescription(
            "Fragt kostenlos ab, ob OpenRouter den Schlüssel annimmt. Kein Modellaufruf, "
            "kein Verbrauch.")
        gruppe.feld(Umbruchzeile(
            [(self.schluessel_speichern, 1), (self.schluessel_testen, 1)], zeichen=44))

        self.schluessel_status = QLabel(schluesselmodul.status())
        self.schluessel_status.setObjectName("gruppenhinweis")
        self.schluessel_status.setWordWrap(True)
        self.schluessel_status.setAccessibleName("Zustand des OpenRouter-Schlüssels")
        self.schluessel_status.setAccessibleDescription(self.schluessel_status.text())
        gruppe.feld(self.schluessel_status)

        self._schluessel_datei = None  # Standardpfad; Tests koennen ihn ersetzen
        self._schluessel_oeffnen = None
        self._schluessel_pruefer = SchluesselPruefer(self)
        self._schluessel_pruefer.fertig.connect(self._schluessel_test_fertig)
        self.schluessel_speichern.clicked.connect(self._schluessel_speichern)
        self.schluessel_feld.returnPressed.connect(self._schluessel_speichern)
        self.schluessel_testen.clicked.connect(self._schluessel_testen)

    def _woche_manuell_zeit(self, *_ignoriert) -> None:
        """Merkt, wann der Von-Hand-Wert gesetzt wurde (veraltet nach 24 Stunden)."""
        werte = self._werte_lesen()
        werte["claude_woche_manuell_zeit"] = datetime.now().astimezone().isoformat(
            timespec="seconds")
        self._sichern(werte)

    def _schluessel_melden(self, text: str) -> None:
        self.schluessel_status.setText(text)
        self.schluessel_status.setAccessibleDescription(text)
        self.sprecher.sprich(text + ".")

    def _schluessel_speichern(self, *_ignoriert) -> None:
        eingabe = self.schluessel_feld.text()
        ok, meldung = schluesselmodul.speichern(eingabe, self._schluessel_datei)
        self.schluessel_feld.clear()
        del eingabe
        self._schluessel_melden(meldung if ok else f"{meldung} {schluesselmodul.status(self._schluessel_datei)}")

    def _schluessel_testen(self, *_ignoriert) -> None:
        if schluesselmodul.status(self._schluessel_datei) != schluesselmodul.STATUS_GESPEICHERT:
            self._schluessel_melden("Schlüssel fehlt")
            return
        self.schluessel_testen.setEnabled(False)
        self.sprecher.sprich("Verbindung wird getestet.")
        self._schluessel_pruefer.starten(self._schluessel_datei, self._schluessel_oeffnen)

    def _schluessel_test_fertig(self, ergebnis: str) -> None:
        self.schluessel_testen.setEnabled(True)
        self._schluessel_melden(f"Verbindung: {ergebnis}")

    def _revolver_sichern(self) -> bool:
        namen, aus = [], []
        for zeile in range(self.revolver_liste.count()):
            eintrag = self.revolver_liste.item(zeile)
            namen.append(eintrag.text())
            if eintrag.checkState() != Qt.Checked:
                aus.append(eintrag.text())
        werte = self._werte_lesen()
        werte[SCHLUESSEL_REIHENFOLGE] = namen
        werte[SCHLUESSEL_AUS] = aus
        if self._sichern(werte):
            return True
        self.sprecher.sprich("Revolver-Einstellung konnte nicht gespeichert werden.")
        return False

    def _revolver_geaendert(self, eintrag: QListWidgetItem) -> None:
        an = eintrag.checkState() == Qt.Checked
        if not self._revolver_sichern():
            self.revolver_liste.blockSignals(True)
            eintrag.setCheckState(Qt.Unchecked if an else Qt.Checked)
            self.revolver_liste.blockSignals(False)
            return
        self.sprecher.sprich(f"{eintrag.text()}: {'an' if an else 'aus'}.")

    def _revolver_umschalten(self) -> None:
        eintrag = self.revolver_liste.currentItem()
        if eintrag is not None:
            eintrag.setCheckState(
                Qt.Unchecked if eintrag.checkState() == Qt.Checked else Qt.Checked)

    def _revolver_verschieben(self, richtung: int, *_ignoriert) -> None:
        zeile = self.revolver_liste.currentRow()
        ziel = zeile + richtung
        if zeile < 0 or not 0 <= ziel < self.revolver_liste.count():
            self.sprecher.sprich("Ganz oben." if richtung < 0 else "Ganz unten.")
            return
        self.revolver_liste.blockSignals(True)
        eintrag = self.revolver_liste.takeItem(zeile)
        self.revolver_liste.insertItem(ziel, eintrag)
        self.revolver_liste.setCurrentRow(ziel)
        self.revolver_liste.blockSignals(False)
        if not self._revolver_sichern():
            self.revolver_liste.blockSignals(True)
            self.revolver_liste.insertItem(zeile, self.revolver_liste.takeItem(ziel))
            self.revolver_liste.setCurrentRow(zeile)
            self.revolver_liste.blockSignals(False)
            return
        self.sprecher.sprich(f"{eintrag.text()}: Platz {ziel + 1} von "
                             f"{self.revolver_liste.count()}.")

    def _gruppe_verhalten(self) -> Gruppe:
        gruppe = Gruppe("Verhalten", "Was CWB von sich aus tut.")
        werte = self._werte_lesen()

        if sys.platform == "win32":
            self._schalter(
                gruppe, "windows_autostart", "Autostart bei der Windows-Anmeldung",
                "Speichert die gewünschte Einstellung für die spätere Einrichtung.",
                bool(werte.get("windows_autostart", False)),
            )

        self.mauszeiger_ansage = self._schalter(
            gruppe,
            "mauszeiger_ansage",
            "Ansage bei Mauszeiger",
            "Sagt jedes Bedien- und Anzeigefeld an, sobald der Mauszeiger kurz "
            "darauf ruht — im ganzen Fenster und auf dieser Seite.",
            bool(werte.get("mauszeiger_ansage", False)),
        )
        self.auto_projektwechsel = self._schalter(
            gruppe,
            "auto_projektwechsel",
            "Automatisch Projekt wechseln",
            "Steht dieser Schalter an, wechselt CWB im Leerlauf von selbst zu "
            "einem anderen bekannten Projekt, sobald dort ein Auftrag aus dem "
            "Eingangsordner oder der Brücke wartet - wie F9, nur ohne "
            "eigenes Zutun (Block 70, Teil C). Kein Wechsel, solange ein "
            "eigener Auftrag läuft, die Warteschlange nicht leer ist oder "
            "eine Kontingent-Pause läuft. Ab Werk an.",
            bool(werte.get("auto_projektwechsel", True)),
        )
        self.bericht_als_zip = self._schalter(
            gruppe,
            "bericht_als_zip",
            "Bericht als ZIP-Datei",
            "Legt die gespeicherte Berichtdatei als ZIP ab, und die Kachel "
            "„Bericht-Datei kopieren“ legt diese ZIP-Fassung in die "
            "Zwischenablage. Kommt beim Hochladen in den Chat zuverlässiger "
            "an als eine lose Textdatei. Steht der Schalter aus, wird die "
            "Textdatei direkt abgelegt.",
            bool(werte.get("bericht_als_zip", True)),
        )
        self.bericht_kopieren = self._schalter(
            gruppe,
            "bericht_kopieren",
            "Bericht nach jedem Auftrag kopieren",
            "Legt Auftrag, Antwort, geänderte Dateien und Tokenverbrauch in die "
            "Zwischenablage.",
            bool(werte.get("bericht_kopieren", True)),
        )
        self.bruecke_aktiv = self._schalter(
            gruppe,
            "bruecke_aktiv",
            "Brücke zu claude.ai im Browser",
            "Fragt alle fünf Sekunden einen eigenen Server-Dienst ab und "
            "nimmt so Aufträge von Claude im Browser an, ohne dass Blöcke "
            "von Hand kopiert werden müssen (Vorhaben „Brücke“, siehe "
            "wissen/plan_bruecke.md). #ADMIN# ist über die Brücke immer "
            "gesperrt. Auch über die Kachel „Brücke“ und Umschalt+F8 "
            "schaltbar; Not-Aus (F8) schaltet die Brücke zusätzlich aus. "
            "Ab Werk aus.",
            bool(werte.get("bruecke_aktiv", False)),
        )
        self.dubletten_pruefung = self._schalter(
            gruppe,
            "dubletten_pruefung",
            "Doppelte Aufträge nachfragen",
            "Steht dieser Schalter an, wird ein Auftrag abgewiesen, der "
            "innerhalb von zehn Minuten schon einmal genauso ankam. Steht "
            "er aus, läuft jeder Auftrag durch, auch wenn er einem "
            "vorherigen aufs Wort gleicht.",
            bool(werte.get("dubletten_pruefung", False)),
        )
        self.gedaechtnis_vor_jedem_auftrag = self._schalter(
            gruppe,
            "gedaechtnis_vor_jedem_auftrag",
            "Gedächtnis vor jedem Auftrag",
            "CWB sucht vor jedem Auftrag selbst im Memory Hub und im Code-Index "
            "nach passenden Stichworten und stellt Treffer voran, statt darauf "
            "zu warten, dass Claude Code memory_search/code_suchen selbst aufruft.",
            bool(werte.get("gedaechtnis_vor_jedem_auftrag", True)),
        )
        self.installieren_ohne_rueckfrage = self._schalter(
            gruppe,
            "installieren_ohne_rueckfrage",
            "Installieren ohne Rückfrage erlauben",
            "Pip, npm und ähnliche Installationen laufen ohne Rückfrage, "
            "auch außerhalb des Projekts. Löschen außerhalb des Projekts, "
            "fremde Programme starten und Git-Push wird weiter gefragt. "
            "In der Kopfzeile erscheint dafür ein Zeichen.",
            bool(werte.get("installieren_ohne_rueckfrage", False)),
        )
        self.internet_ohne_rueckfrage = self._schalter(
            gruppe,
            "internet_ohne_rueckfrage",
            "Internetzugriff ohne Rückfrage erlauben",
            "Befehle und Werkzeuge, die ins Internet gehen (etwa curl, wget, "
            "Websuche), laufen ohne Rückfrage. In der Kopfzeile erscheint "
            "dafür ein Zeichen.",
            bool(werte.get("internet_ohne_rueckfrage", False)),
        )
        self.loeschen_ohne_rueckfrage = self._schalter(
            gruppe,
            "loeschen_ohne_rueckfrage",
            "Löschen ohne Rückfrage erlauben",
            "Gilt nur für Löschbefehle innerhalb des Projektordners. "
            "Außerhalb, bei Installationen, fremden Programmen und Git-Push "
            "wird weiter gefragt. In der Kopfzeile erscheint dafür ein Zeichen.",
            bool(werte.get("loeschen_ohne_rueckfrage", False)),
        )
        self.pause_screenshot = self._schalter(
            gruppe,
            "pause_screenshot",
            "Pause-Taste holt Screenshot",
            ("Drückst du irgendwo in Windows " if sys.platform == "win32" else
             "Drückst du im CWB-Fenster ")
            + "die Pause-Taste oder Strg+Umschalt+B, "
            "holt CWB denselben Android-Screenshot wie ein #BILD#-Auftrag — ohne "
            "Umweg über den Chat. Standard aus, seit das eigenständige Werkzeug "
            "„Pausetaste“ die Taste übernimmt.",
            bool(werte.get("pause_screenshot", False)),
        )
        gruppe.feld(self._pausetaste_status_zeile(bool(werte.get("pause_screenshot", False))))
        self.rueckfrage_bei_befehl = self._schalter(
            gruppe,
            "rueckfrage_bei_befehl",
            "Sicherheitsrückfrage bei Befehlen",
            "Steht dieser Schalter an, fragt CWB vor jedem Befehl nach, der "
            "nicht auf der kurzen Liste harmloser Befehle steht (ls, cat im "
            "Projekt, git status und ähnliche). Git-Push, scp, rsync und ssh "
            "werden immer gefragt. Steht er aus, laufen solche Befehle ohne "
            "Rückfrage durch - verbotene Befehle bleiben immer gesperrt. "
            "Ab Werk an.",
            bool(werte.get("rueckfrage_bei_befehl", True)),
        )
        self.auto_push_bei_sicherung = self._schalter(
            gruppe,
            "auto_push_bei_sicherung",
            "Sicherungspunkt automatisch nach GitHub schieben",
            "Steht dieser Schalter an, schiebt CWB nach jedem Sicherungspunkt "
            "den Stand ins Netz, wenn das Projekt eine Fernadresse hat. Steht "
            "er aus, bleibt der Sicherungspunkt lokal, es geht nichts ins "
            "Netz. Ab Werk aus.",
            bool(werte.get("auto_push_bei_sicherung", False)),
        )
        self.suchpflicht_vor_aenderungen = self._schalter(
            gruppe,
            "suchpflicht_vor_aenderungen",
            "Suchpflicht vor Änderungen",
            "Solange Claude Code in einem Auftrag weder memory_search noch "
            "code_suchen aufgerufen hat, wird der erste Schreibversuch "
            "abgelehnt (nur im Auftragsprotokoll vermerkt, nicht gesprochen). "
            "Gilt nur, wenn diese Werkzeuge in der Sitzung verbunden sind. Ob "
            "Claude Code selbst gesucht hat, steht im Auftragsprotokoll auch "
            "bei ausgeschaltetem Schalter (Block C7: Messung, ob das "
            "Mitliefern des Gedächtnisses allein reicht).",
            bool(werte.get("suchpflicht_vor_aenderungen", False)),
        )
        self.ordnergrenze_streng = self._schalter(
            gruppe,
            "ordnergrenze_streng",
            "Vor Zugriff außerhalb des Projekts fragen",
            "Steht dieser Schalter an, fragt CWB vor jedem Zugriff auf einen "
            "Ordner außerhalb des Projekts und der Freigaben nach. Steht er "
            "aus, ist so ein Zugriff nur für den laufenden Auftrag erlaubt "
            "und wird einmal angesagt. Ab Werk an.",
            bool(werte.get("ordnergrenze_streng", True)),
        )
        self.sperrliste_auch_bei_befehlen = self._schalter(
            gruppe,
            "sperrliste_auch_bei_befehlen",
            "Zugangsdaten auch in Terminalbefehlen sperren",
            "Steht dieser Schalter an, sind Dateien mit Zugangsdaten (etwa "
            ".env, SSH-Schlüssel, Tokens, Zertifikate) auch in "
            "Terminalbefehlen gesperrt, ebenso bei #RUN#. Steht er aus, "
            "gilt die Sperre nur für Dateizugriffe der KI. Ab Werk an.",
            bool(werte.get("sperrliste_auch_bei_befehlen", True)),
        )
        self._verbrauchsliste_anlegen(gruppe)
        self.ablage_waechter = self._schalter(
            gruppe,
            "ablage_waechter",
            "Zwischenablage überwachen",
            "Schickt kopierten Text automatisch ab, wenn seine erste Zeile die "
            "Code-Markierung ist. Alles andere bleibt unberührt.",
            bool(werte.get("ablage_waechter", True)),
        )

        return gruppe

    # -- Bereich Leitstand ----------------------------------------------------

    def _gruppe_leitstand(self) -> Gruppe:
        """Block 72/73 (siehe wissen/plan_leitstand.md, core/leitstand.py):
        nachts oder wenn niemand da ist, fragt Leitstand nach jedem
        abgeschlossenen #CODE#-Auftrag eines Projekts mit wissen/nachtplan.md
        einen waehlbaren Anbieter (Gemini oder Anthropic) um die naechste
        Entscheidung. Ab Werk aus, Anbieter ab Werk Gemini."""
        gruppe = Gruppe(
            "Leitstand",
            "Übernimmt nachts die Rolle der KI im Chat für Projekte mit "
            "wissen/nachtplan.md. Chat und Claude Code bleiben unverändert im "
            "Max-Abo; Leitstand fragt nur den gewählten Anbieter, ob und wie "
            "es weitergeht.",
        )
        werte = self._werte_lesen()

        self.leitstand_aktiv = self._schalter(
            gruppe,
            "leitstand_aktiv",
            "Leitstand",
            "Fragt nach jedem abgeschlossenen #CODE#-Auftrag eines Projekts "
            "mit wissen/nachtplan.md den unten gewählten Anbieter um die "
            "nächste Entscheidung und legt bei „weiter“ oder „wiederholen“ "
            "selbst den nächsten #CODE#-Block ab. Ohne passenden Schlüssel in "
            f"{LEITSTAND_ZUGANG_DATEI.name} bleibt er wirkungslos. Auch über "
            "die Kachel „Leitstand“ und Umschalt+F9 schaltbar; Not-Aus (F8) "
            "schaltet Leitstand zusätzlich aus. Ab Werk aus.",
            bool(werte.get("leitstand_aktiv", False)),
        )

        self._leitstand_anbieter_gruppe_anlegen(gruppe, werte)

        self.leitstand_max_auftraege = self._grenze_zahl(
            gruppe,
            "leitstand_max_auftraege",
            "Aufträge pro Nacht",
            "Höchstzahl der Aufträge, die Leitstand in einer Nacht selbst "
            "auslöst, bevor er anhält.",
            1, 50, "",
            int(werte.get("leitstand_max_auftraege", leitstand.STANDARD_MAX_AUFTRAEGE_PRO_NACHT)),
        )
        self.leitstand_max_wiederholungen = self._grenze_zahl(
            gruppe,
            "leitstand_max_wiederholungen",
            "Wiederholungen je Schritt",
            "Wie oft Leitstand denselben Schritt des Nachtplans erneut "
            "versuchen lässt, bevor er anhält.",
            1, 10, "",
            int(werte.get("leitstand_max_wiederholungen",
                          leitstand.STANDARD_MAX_WIEDERHOLUNGEN_JE_SCHRITT)),
        )
        self.leitstand_zeitlimit = self._grenze_zahl(
            gruppe,
            "leitstand_zeitlimit_sekunden",
            "Zeitlimit je Aufruf",
            "Wie lange Leitstand auf die Antwort des gewählten Anbieters "
            "wartet, bevor er den Aufruf als gescheitert wertet und anhält.",
            5, 120, " s",
            int(werte.get("leitstand_zeitlimit_sekunden", leitstand.STANDARD_ZEITLIMIT_SEKUNDEN)),
        )

        schluessel_hinweis = QLabel(
            f"Gemini-Schlüssel: {'hinterlegt' if leitstand.api_schluessel_lesen() else 'fehlt'}. "
            "Anthropic-Schlüssel: "
            f"{'hinterlegt' if leitstand.anthropic_api_schluessel_lesen() else 'fehlt'} "
            f"({LEITSTAND_ZUGANG_DATEI}). Nur bei „fehlt“ eintragen, nie hier "
            "anzeigen oder bearbeiten."
        )
        schluessel_hinweis.setObjectName("gruppenhinweis")
        schluessel_hinweis.setWordWrap(True)
        gruppe.feld(schluessel_hinweis)
        return gruppe

    def _leitstand_anbieter_gruppe_anlegen(self, gruppe: Gruppe, werte: dict) -> None:
        """Zwei sich ausschliessende Auswahlfelder (Vorgabe Gemini) - wie
        `_gruppe_stufe` bei der Sprachausgabe: jede Wahl trägt ihre Erklärung
        direkt im Text, damit ein Screenreader sie beim Durchgehen vorliest."""
        aktueller = leitstand.anbieter()
        angaben = (
            (leitstand.ANBIETER_GEMINI, "Gemini",
             "gemini-3.5-flash-lite. Ab Werk."),
            (leitstand.ANBIETER_ANTHROPIC, "Anthropic",
             "Claude Haiku 4.5. Ohne Schlüssel in "
             f"{LEITSTAND_ZUGANG_DATEI.name} fällt Leitstand auf Gemini zurück."),
        )
        self.leitstand_anbieter_schalter: dict[str, QRadioButton] = {}
        for wert, titel, erklaerung in sorted(angaben, key=lambda a: _sortschluessel(a[1])):
            schalter = UmbruchWahlknopf(f"{titel} — {erklaerung}")
            schalter.setObjectName("leitstandanbieter")
            schalter.setAccessibleName(titel)
            schalter.setAccessibleDescription(erklaerung)
            schalter.setToolTip(erklaerung)
            schalter.setChecked(wert == aktueller)
            schalter.toggled.connect(partial(self._leitstand_anbieter_gewaehlt, wert, titel))
            gruppe.feld(schalter)
            self.leitstand_anbieter_schalter[wert] = schalter

    def _leitstand_anbieter_gewaehlt(self, wert: str, titel: str, an: bool) -> None:
        if not an:
            return
        werte = self._werte_lesen()
        werte["leitstand_anbieter"] = wert
        self._sichern(werte)
        kurzname = "Anthropic Haiku" if wert == leitstand.ANBIETER_ANTHROPIC else "Gemini"
        log.info("Leitstand-Anbieter gewählt: %s", wert)
        self.sprecher.sprich(f"Leitstand nutzt {kurzname}.", art="immer")

    def _grenze_zahl(self, gruppe: Gruppe, schluessel: str, titel: str, erklaerung: str,
                      minimum: int, maximum: int, einheit: str, wert: int) -> QSpinBox:
        feld = QSpinBox()
        feld.setObjectName("grenzenzahl")
        feld.setAccessibleName(titel)
        feld.setAccessibleDescription(erklaerung)
        feld.setToolTip(erklaerung)
        feld.setRange(minimum, maximum)
        if einheit:
            feld.setSuffix(einheit)
        feld.setValue(wert)
        feld.valueChanged.connect(partial(self._grenze_geaendert, schluessel, titel))
        gruppe.zeile(titel, feld)
        return feld

    def _grenze_geaendert(self, schluessel: str, titel: str, wert: int) -> None:
        werte = self._werte_lesen()
        werte[schluessel] = int(wert)
        self._sichern(werte)
        self.sprecher.sprich(f"{titel}: {wert}.")

    def _verbrauchsliste_anlegen(self, gruppe: Gruppe) -> None:
        """Zeigt den Tokenverbrauch der letzten dreissig Tage als einfache
        Liste: ein Tag, eine Zahl. Reine Anzeige, hier wird nichts geschaltet.
        Die Werte stehen in einstellungen.json unter 'tokenverbrauch'."""
        beschriftung = QLabel(
            f"Tokenverbrauch je Tag (letzte {TAGE_AUFBEWAHRT} Tage, ohne Cache)"
        )
        beschriftung.setObjectName("feldname")
        beschriftung.setWordWrap(True)
        gruppe.feld(beschriftung)

        self.verbrauchsliste = QListWidget()
        self.verbrauchsliste.setObjectName("verbrauchsliste")
        self.verbrauchsliste.setAccessibleName("Tokenverbrauch je Tag")
        self.verbrauchsliste.setAccessibleDescription(
            "Mit Pfeiltasten durchgehen; jeder Eintrag nennt Datum und Zahl"
        )
        try:
            tage = tagesverbrauch_lesen()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Tagesverbrauch nicht anzuzeigen: %s", fehler)
            tage = {}

        self._verbrauchstage = [
            (tag, tage[tag]) for tag in sorted(tage, reverse=True)
        ]
        if not self._verbrauchstage:
            eintrag = QListWidgetItem("Noch nichts verbraucht")
            eintrag.setFlags(Qt.ItemIsEnabled)
            self.verbrauchsliste.addItem(eintrag)
        heute = heutiger_tag()
        for tag, anzahl in self._verbrauchstage:
            zusatz = "  (heute)" if tag == heute else ""
            self.verbrauchsliste.addItem(
                QListWidgetItem(f"{_tag_lesbar(tag)}{zusatz} — {zahl_lang(anzahl)}")
            )
        self.verbrauchsliste.currentRowChanged.connect(self._verbrauchstag_ansagen)
        gruppe.feld(self.verbrauchsliste)

    def _verbrauchstag_ansagen(self, zeile: int) -> None:
        if 0 <= zeile < len(self._verbrauchstage):
            tag, anzahl = self._verbrauchstage[zeile]
            self.sprecher.sprich(f"{_tag_lesbar(tag)}: {zahl_lang(anzahl)} Token.")

    def _schalter(self, gruppe: Gruppe, schluessel: str, titel: str,
                  erklaerung: str, an: bool) -> QCheckBox:
        schalter = UmbruchSchalter(titel)
        schalter.setObjectName("verhaltensschalter")
        schalter.setAccessibleName(titel)
        schalter.setAccessibleDescription(erklaerung)
        schalter.setToolTip(erklaerung)
        schalter.setChecked(an)
        schalter.toggled.connect(partial(self._verhalten_geschaltet, schluessel, titel))
        gruppe.feld(schalter)
        return schalter

    def _verhalten_geschaltet(self, schluessel: str, titel: str, an: bool) -> None:
        werte = self._werte_lesen()
        werte[schluessel] = bool(an)
        self._sichern(werte)
        self.sprecher.sprich(f"{titel}: {'an' if an else 'aus'}.")

    def _pausetaste_status_zeile(self, pause_screenshot_an: bool) -> QLabel:
        """Reine Anzeige, welche der beiden Screenshot-Tasten dieser
        laufende CWB-Prozess tatsaechlich bekommen hat (core/pausetaste.py) -
        haelt eine Taste schon ein anderes Programm oder ein vergessenes
        altes CWB-Fenster, steht das hier, statt dass man es erst beim
        erfolglosen Druecken merkt. Ist der Schalter aus, wird gar nicht
        erst angemeldet (core/fenster.py, `_pausetaste_zustand_anwenden`) -
        das hier als "belegt" zu melden waere irrefuehrend."""
        if not pause_screenshot_an:
            text = "Aus, das eigenständige Werkzeug „Pausetaste“ übernimmt."
        elif not self._pausetaste_status:
            text = "Tastenbelegung unbekannt."
        else:
            teile = [
                f"{name}: {'aktiv' if an else 'belegt, wirkt hier nicht'}"
                for name, an in self._pausetaste_status.items()
            ]
            text = " · ".join(teile)
        zeile = QLabel(text)
        zeile.setObjectName("gruppenhinweis")
        zeile.setWordWrap(True)
        zeile.setAccessibleName("Tastenbelegung für den Screenshot")
        zeile.setAccessibleDescription(text)
        return zeile

    # -- Bereich Kacheln ------------------------------------------------------

    def _gruppe_kacheln(self) -> Gruppe:
        """Je eine Checkbox fuer jede abschaltbare Kachel der Kachelreihe
        unter dem Balken (core/tastenleiste.py, `KACHELN_SCHALTBAR`). Not-Aus
        und die Zugriffsplakette (Nur lesen / Lesen und Schreiben) stehen
        nicht darin: beide bleiben immer sichtbar. Tastenkuerzel wirken
        unabhaengig von der Sichtbarkeit immer weiter."""
        gruppe = Gruppe(
            "Kacheln",
            "Welche Befehle als Kachel unter dem Balken erscheinen. Not-Aus "
            "und die Zugriffsplakette bleiben immer sichtbar. Tastenkürzel "
            "wirken immer, auch bei ausgeblendeter Kachel.",
        )
        sichtbare = self._kacheln_lesen()
        self.kachel_schalter: dict[str, QCheckBox] = {}
        for name in sorted(KACHELN_SCHALTBAR, key=_sortschluessel):
            schalter = UmbruchSchalter(name)
            schalter.setObjectName("verhaltensschalter")
            schalter.setAccessibleName(f"Kachel {name}")
            schalter.setAccessibleDescription(
                f"Zeigt die Kachel {name} unter dem Balken, wenn angehakt"
            )
            schalter.setChecked(name in sichtbare)
            schalter.toggled.connect(partial(self._kachel_geschaltet, name))
            gruppe.feld(schalter)
            self.kachel_schalter[name] = schalter
        return gruppe

    def _kacheln_lesen(self) -> list:
        werte = self._werte_lesen().get("sichtbare_kacheln")
        return werte if isinstance(werte, list) else list(KACHELN_VOREINSTELLUNG)

    def _kachel_geschaltet(self, name: str, an: bool) -> None:
        werte = self._werte_lesen()
        sichtbare = werte.get("sichtbare_kacheln")
        if not isinstance(sichtbare, list):
            sichtbare = list(KACHELN_VOREINSTELLUNG)
        if an and name not in sichtbare:
            sichtbare.append(name)
        elif not an and name in sichtbare:
            sichtbare.remove(name)
        werte["sichtbare_kacheln"] = sichtbare
        self._sichern(werte)
        self.sprecher.sprich(f"Kachel {name}: {'an' if an else 'aus'}.")

    # -- Bereich Skills -----------------------------------------------------

    def _gruppe_skills(self) -> Gruppe:
        gruppe = Gruppe(
            "Skills",
            "Nur zur Ansicht. Skills werden im Ordner abgelegt, nicht hier hochgeladen.",
        )

        self._skills = skills_lesen(skill_ordner(), "Nutzerordner")
        if self._projekt_pfad is not None:
            self._skills += skills_lesen(
                self._projekt_pfad / SKILLS_IM_PROJEKT, "Projektordner"
            )

        self.skill_liste = QListWidget()
        self.skill_liste.setObjectName("skillliste")
        self.skill_liste.setAccessibleName("Geladene Skills")
        self.skill_liste.setAccessibleDescription(
            "Mit Pfeiltasten durchgehen; jeder Eintrag nennt Name, Beschreibung "
            "und Herkunft"
        )
        self.skill_liste.setWordWrap(True)

        if not self._skills:
            eintrag = QListWidgetItem("Kein Skill gefunden")
            eintrag.setFlags(Qt.ItemIsEnabled)
            self.skill_liste.addItem(eintrag)
        for skill in self._skills:
            text = f"{skill['name']} — {skill['beschreibung']}  ({skill['herkunft']})"
            eintrag = QListWidgetItem(text)
            eintrag.setToolTip(str(skill["ordner"]))
            self.skill_liste.addItem(eintrag)
        self.skill_liste.currentRowChanged.connect(self._skill_ansagen)
        gruppe.feld(self.skill_liste)

        oeffnen = QPushButton("Skill-Ordner öffnen")
        oeffnen.setObjectName("probe")
        oeffnen.setAccessibleName("Skill-Ordner öffnen")
        oeffnen.setAccessibleDescription(
            "Öffnet in der Dateiverwaltung den Ordner des gewählten Skills, sonst den "
            "Skill-Ordner im Benutzerverzeichnis"
        )
        oeffnen.clicked.connect(self._skill_ordner_oeffnen)
        gruppe.feld(oeffnen)
        return gruppe

    def _skill_ansagen(self, zeile: int) -> None:
        if 0 <= zeile < len(self._skills):
            skill = self._skills[zeile]
            self.sprecher.sprich(
                f"{skill['name']}. {skill['beschreibung']}. Aus dem {skill['herkunft']}."
            )

    def _skill_ordner_oeffnen(self) -> None:
        zeile = self.skill_liste.currentRow()
        try:
            wert = (self._skills[zeile]["ordner"]
                    if 0 <= zeile < len(self._skills) else skill_ordner())
            if wert is None or not str(wert).strip():
                log.warning("Kein Skill-Ordner angegeben")
                self.sprecher.sprich("Diesen Ordner gibt es nicht.")
                return
            ordner = Path(wert)
            if not ordner.is_dir():
                log.warning("Skill-Ordner fehlt: %s", ordner)
                self.sprecher.sprich("Diesen Ordner gibt es nicht.")
                return
            if sys.platform == "win32":
                os.startfile(str(ordner))  # noqa: S606
            elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(ordner))):
                log.error("Dateiverwaltung nicht zu öffnen: %s", ordner)
                self.sprecher.sprich("Der Ordner ließ sich nicht öffnen.")
                return
        except (OSError, TypeError, ValueError) as fehler:
            log.exception("Skill-Ordner nicht zu öffnen: %s", fehler)
            self.sprecher.sprich("Der Ordner ließ sich nicht öffnen.")
            return
        log.info("Skill-Ordner geöffnet: %s", ordner)
        self.sprecher.sprich(f"Ordner {ordner.name} geöffnet.")

    # -- Bereich Pfade ------------------------------------------------------

    def _gruppe_pfade(self) -> Gruppe:
        """Dieselben drei Angaben wie bei der Ersteinrichtung. Jede Änderung
        wirkt beim nächsten Öffnen der Projektwahl; die Skill-Liste liest den
        Ordner bei jedem Öffnen dieser Seite neu."""
        gruppe = Gruppe(
            "Pfade",
            "Wo CWB sucht. Nur der Projektordner muss stimmen; die beiden "
            "anderen dürfen leer bleiben.",
        )

        self.pfad_wurzel = Pfadzeile(
            "Projektordner",
            "Der Ordner, in dem die Projekte nebeneinander liegen. "
            f"Vorschlag: {projektwurzel_vorschlag()}",
            str(projektwurzel() or ""),
            sprecher=self.sprecher,
        )
        self.pfad_wurzel.geaendert.connect(self._wurzel_gemerkt)
        gruppe.feld(self.pfad_wurzel)

        self.pfad_skills = Pfadzeile(
            "Skill-Ordner",
            "Enthält je Skill einen Unterordner mit SKILL.md.",
            str(skill_ordner()),
            sprecher=self.sprecher,
        )
        self.pfad_skills.geaendert.connect(self._skillordner_gemerkt)
        gruppe.feld(self.pfad_skills)
        return gruppe

    def _wurzel_gemerkt(self, wert: str) -> None:
        if not wert:
            self.sprecher.sprich("Der Projektordner darf nicht leer bleiben.")
            return
        projektwurzel_merken(wert)
        if not Path(wert).is_dir():
            log.warning("Eingestellter Projektordner gibt es nicht: %s", wert)
            self.sprecher.sprich("Gemerkt, aber diesen Ordner gibt es nicht.")
            return
        self.sprecher.sprich("Projektordner gemerkt. Er gilt ab dem nächsten Projektwechsel.")

    def _skillordner_gemerkt(self, wert: str) -> None:
        skill_ordner_merken(wert if wert else None)
        self.sprecher.sprich("Skill-Ordner gemerkt.")

    # -- Bereich Projekte -----------------------------------------------------

    def _gruppe_projekte(self) -> Gruppe:
        """Gepflegte Zusatzliste: Projekte, die nicht unter dem Projektordner
        liegen und deshalb dort nicht von selbst auftauchen (core/sicherheit.py,
        `projekte_finden`). Jeder Eintrag hat Ordner und frei waehlbaren
        Anzeigenamen und erscheint ab dem naechsten Projektwechsel (F9)."""
        gruppe = Gruppe(
            "Projekte",
            "Zusätzliche Projekte, die irgendwo liegen dürfen, nicht nur unter "
            "dem Projektordner. Ordner wählen, Anzeigename eintragen, "
            "hinzufügen — sichtbar ab dem nächsten Projektwechsel.",
        )

        self._zusatzprojekte = zusatzprojekte_lesen()

        self.projekt_liste = QListWidget()
        self.projekt_liste.setObjectName("projekteliste")
        self.projekt_liste.setAccessibleName("Zusätzliche Projekte")
        self.projekt_liste.setAccessibleDescription(
            "Mit Pfeiltasten durchgehen; jeder Eintrag nennt Namen und Pfad"
        )
        self._projektliste_fuellen()
        self.projekt_liste.currentRowChanged.connect(self._projekt_ansagen)
        gruppe.feld(self.projekt_liste)

        self.projekt_pfad_feld = QLineEdit()
        self.projekt_pfad_feld.setObjectName("pfadfeld")
        self.projekt_pfad_feld.setAccessibleName("Ordner des neuen Projekts")
        self.projekt_pfad_feld.setAccessibleDescription(
            "Wird über die Schaltfläche Ordner wählen gefüllt"
        )
        self.projekt_pfad_feld.setReadOnly(True)
        gruppe.zeile("Ordner", self.projekt_pfad_feld)

        ordner_waehlen = QPushButton("Ordner wählen …")
        ordner_waehlen.setObjectName("probe")
        ordner_waehlen.setAccessibleName("Ordner wählen")
        ordner_waehlen.setAccessibleDescription(
            "Öffnet die Ordnerauswahl für das neue Projekt"
        )
        ordner_waehlen.clicked.connect(self._projektordner_waehlen)
        gruppe.feld(ordner_waehlen)

        self.projekt_name_feld = QLineEdit()
        self.projekt_name_feld.setObjectName("pfadfeld")
        self.projekt_name_feld.setAccessibleName("Anzeigename")
        self.projekt_name_feld.setAccessibleDescription(
            "Name, unter dem das Projekt in der Projektwahl erscheint"
        )
        gruppe.zeile("Anzeigename", self.projekt_name_feld)

        hinzufuegen = QPushButton("Hinzufügen")
        hinzufuegen.setObjectName("probe")
        hinzufuegen.setAccessibleName("Projekt hinzufügen")
        hinzufuegen.setAccessibleDescription(
            "Nimmt Ordner und Anzeigename in die Projektliste auf"
        )
        hinzufuegen.clicked.connect(self._projekt_hinzufuegen)
        gruppe.feld(hinzufuegen)

        entfernen = QPushButton("Entfernen")
        entfernen.setObjectName("probe")
        entfernen.setAccessibleName("Projekt entfernen")
        entfernen.setAccessibleDescription(
            "Entfernt das in der Liste gewählte Projekt"
        )
        entfernen.clicked.connect(self._projekt_entfernen)
        gruppe.feld(entfernen)
        return gruppe

    def _projektliste_fuellen(self) -> None:
        self.projekt_liste.clear()
        if not self._zusatzprojekte:
            eintrag = QListWidgetItem("Keine Zusatzprojekte eingetragen")
            eintrag.setFlags(Qt.ItemIsEnabled)
            self.projekt_liste.addItem(eintrag)
            return
        for projekt in self._zusatzprojekte:
            self.projekt_liste.addItem(
                QListWidgetItem(f"{projekt['name']} — {projekt['pfad']}")
            )

    def _projekt_ansagen(self, zeile: int) -> None:
        if 0 <= zeile < len(self._zusatzprojekte):
            projekt = self._zusatzprojekte[zeile]
            self.sprecher.sprich(f"{projekt['name']}, {projekt['pfad']}.")

    def _projektordner_waehlen(self) -> None:
        start = self.projekt_pfad_feld.text().strip() or str(Path.home())
        try:
            gewaehlt = QFileDialog.getExistingDirectory(self, "Projektordner wählen", start)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Ordnerauswahl gescheitert: %s", fehler)
            self.sprecher.sprich("Die Auswahl ließ sich nicht öffnen.")
            return
        if not gewaehlt:
            self.sprecher.sprich("Nichts gewählt.")
            return
        self.projekt_pfad_feld.setText(str(Path(gewaehlt)))
        if not self.projekt_name_feld.text().strip():
            self.projekt_name_feld.setText(Path(gewaehlt).name)
        self.sprecher.sprich(f"Ordner {Path(gewaehlt).name} gewählt.")

    def _projekt_hinzufuegen(self) -> None:
        pfad = self.projekt_pfad_feld.text().strip()
        name = self.projekt_name_feld.text().strip()
        if not pfad:
            self.sprecher.sprich("Erst einen Ordner wählen.")
            return
        if not name:
            self.sprecher.sprich("Der Anzeigename darf nicht leer bleiben.")
            return
        if not Path(pfad).is_dir():
            log.warning("Zu übernehmender Projektordner gibt es nicht: %s", pfad)
            self.sprecher.sprich("Diesen Ordner gibt es nicht.")
            return
        try:
            zusatzprojekt_hinzufuegen(name, pfad)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Zusatzprojekt nicht zu merken: %s", fehler)
            self.sprecher.sprich("Das Projekt ließ sich nicht speichern.")
            return
        self._zusatzprojekte = zusatzprojekte_lesen()
        self._projektliste_fuellen()
        self.projekt_pfad_feld.clear()
        self.projekt_name_feld.clear()
        log.info("Zusatzprojekt hinzugefügt: %s (%s)", name, pfad)
        self.sprecher.sprich(f"{name} hinzugefügt. Erscheint ab dem nächsten Projektwechsel.")

    def _projekt_entfernen(self) -> None:
        zeile = self.projekt_liste.currentRow()
        if not (0 <= zeile < len(self._zusatzprojekte)):
            self.sprecher.sprich("Kein Projekt gewählt.")
            return
        projekt = self._zusatzprojekte[zeile]
        try:
            zusatzprojekt_entfernen(projekt["name"])
        except Exception as fehler:  # noqa: BLE001
            log.exception("Zusatzprojekt nicht zu entfernen: %s", fehler)
            self.sprecher.sprich("Das Projekt ließ sich nicht entfernen.")
            return
        self._zusatzprojekte = zusatzprojekte_lesen()
        self._projektliste_fuellen()
        log.info("Zusatzprojekt entfernt: %s", projekt["name"])
        self.sprecher.sprich(f"{projekt['name']} entfernt.")

    # -- Bereich Freigaben ----------------------------------------------------

    def _gruppe_freigaben(self) -> Gruppe:
        """Gepflegte Liste von Ordnern ausserhalb des Projekts, in denen
        core/sicherheit.py (Ordnergrenze) ohne Rueckfrage liest und schreibt.
        Skill-Ordner, Claude-Temp-Ordner und cwb-werkzeuge stehen als
        Voreintraege darin (core/pfade.py, `freigaben_vorgaben`) und lassen
        sich wie jeder andere Eintrag entfernen. Die Sperrliste fuer
        Zugangsdaten und die verbotenen Befehle gelten in jeder Freigabe
        unveraendert weiter."""
        gruppe = Gruppe(
            "Freigaben",
            "Ordner außerhalb des Projekts, in denen Claude Code ohne "
            "Rückfrage lesen und schreiben darf. Ordner wählen, hinzufügen — "
            "die Sperrliste für Zugangsdaten und die verbotenen Befehle "
            "gelten dort unverändert weiter.",
        )

        self._freigaben = freigaben_lesen()

        self.freigaben_liste = QListWidget()
        self.freigaben_liste.setObjectName("freigabenliste")
        self.freigaben_liste.setAccessibleName("Freigegebene Ordner")
        self.freigaben_liste.setAccessibleDescription(
            "Mit Pfeiltasten durchgehen; jeder Eintrag nennt Namen und Pfad"
        )
        self._freigabenliste_fuellen()
        self.freigaben_liste.currentRowChanged.connect(self._freigabe_ansagen)
        gruppe.feld(self.freigaben_liste)

        self.freigabe_pfad_feld = QLineEdit()
        self.freigabe_pfad_feld.setObjectName("pfadfeld")
        self.freigabe_pfad_feld.setAccessibleName("Ordner der neuen Freigabe")
        self.freigabe_pfad_feld.setAccessibleDescription(
            "Wird über die Schaltfläche Ordner wählen gefüllt"
        )
        self.freigabe_pfad_feld.setReadOnly(True)
        gruppe.zeile("Ordner", self.freigabe_pfad_feld)

        ordner_waehlen = QPushButton("Ordner wählen …")
        ordner_waehlen.setObjectName("probe")
        ordner_waehlen.setAccessibleName("Ordner der Freigabe wählen")
        ordner_waehlen.setAccessibleDescription(
            "Öffnet die Ordnerauswahl für die neue Freigabe"
        )
        ordner_waehlen.clicked.connect(self._freigabeordner_waehlen)
        gruppe.feld(ordner_waehlen)

        hinzufuegen = QPushButton("Hinzufügen")
        hinzufuegen.setObjectName("probe")
        hinzufuegen.setAccessibleName("Freigabe hinzufügen")
        hinzufuegen.setAccessibleDescription(
            "Nimmt den gewählten Ordner in die Freigabenliste auf"
        )
        hinzufuegen.clicked.connect(self._freigabe_hinzufuegen)
        gruppe.feld(hinzufuegen)

        entfernen = QPushButton("Entfernen")
        entfernen.setObjectName("probe")
        entfernen.setAccessibleName("Freigabe entfernen")
        entfernen.setAccessibleDescription(
            "Entfernt die in der Liste gewählte Freigabe"
        )
        entfernen.clicked.connect(self._freigabe_entfernen)
        gruppe.feld(entfernen)
        return gruppe

    def _freigabenliste_fuellen(self) -> None:
        self.freigaben_liste.clear()
        if not self._freigaben:
            eintrag = QListWidgetItem("Keine Freigaben eingetragen")
            eintrag.setFlags(Qt.ItemIsEnabled)
            self.freigaben_liste.addItem(eintrag)
            return
        for freigabe in self._freigaben:
            self.freigaben_liste.addItem(
                QListWidgetItem(f"{freigabe['name']} — {freigabe['pfad']}")
            )

    def _freigabe_ansagen(self, zeile: int) -> None:
        if 0 <= zeile < len(self._freigaben):
            freigabe = self._freigaben[zeile]
            self.sprecher.sprich(f"{freigabe['name']}, {freigabe['pfad']}.")

    def _freigabeordner_waehlen(self) -> None:
        start = self.freigabe_pfad_feld.text().strip() or str(Path.home())
        try:
            gewaehlt = QFileDialog.getExistingDirectory(self, "Ordner für Freigabe wählen", start)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Ordnerauswahl gescheitert: %s", fehler)
            self.sprecher.sprich("Die Auswahl ließ sich nicht öffnen.")
            return
        if not gewaehlt:
            self.sprecher.sprich("Nichts gewählt.")
            return
        self.freigabe_pfad_feld.setText(str(Path(gewaehlt)))
        self.sprecher.sprich(f"Ordner {Path(gewaehlt).name} gewählt.")

    def _freigabe_hinzufuegen(self) -> None:
        pfad = self.freigabe_pfad_feld.text().strip()
        if not pfad:
            self.sprecher.sprich("Erst einen Ordner wählen.")
            return
        if not Path(pfad).is_dir():
            log.warning("Zu übernehmender Freigabeordner gibt es nicht: %s", pfad)
            self.sprecher.sprich("Diesen Ordner gibt es nicht.")
            return
        try:
            freigabe_hinzufuegen(pfad)
        except Exception as fehler:  # noqa: BLE001
            log.exception("Freigabe nicht zu merken: %s", fehler)
            self.sprecher.sprich("Die Freigabe ließ sich nicht speichern.")
            return
        self._freigaben = freigaben_lesen()
        self._freigabenliste_fuellen()
        self.freigabe_pfad_feld.clear()
        log.info("Freigabe hinzugefügt: %s", pfad)
        self.sprecher.sprich(f"{Path(pfad).name} als Freigabe hinzugefügt.")

    def _freigabe_entfernen(self) -> None:
        zeile = self.freigaben_liste.currentRow()
        if not (0 <= zeile < len(self._freigaben)):
            self.sprecher.sprich("Keine Freigabe gewählt.")
            return
        freigabe = self._freigaben[zeile]
        try:
            freigabe_entfernen(freigabe["pfad"])
        except Exception as fehler:  # noqa: BLE001
            log.exception("Freigabe nicht zu entfernen: %s", fehler)
            self.sprecher.sprich("Die Freigabe ließ sich nicht entfernen.")
            return
        self._freigaben = freigaben_lesen()
        self._freigabenliste_fuellen()
        log.info("Freigabe entfernt: %s", freigabe["pfad"])
        self.sprecher.sprich(f"{freigabe['name']} entfernt.")

    # -- Einstellungen lesen und schreiben ----------------------------------

    def _werte_lesen(self) -> dict:
        try:
            werte = self._lesen()
        except Exception as fehler:  # noqa: BLE001
            log.exception("Einstellungen nicht lesbar: %s", fehler)
            return {}
        return werte if isinstance(werte, dict) else {}

    def _sichern(self, werte: dict) -> bool:
        try:
            return self._schreiben(werte) is not False
        except Exception as fehler:  # noqa: BLE001
            log.exception("Einstellungen nicht schreibbar: %s", fehler)
            return False

    # -- Ansage beim Anspringen ---------------------------------------------

    def _fokusansage_anmelden(self) -> None:
        """Sagt jedes Bedienelement an, sobald der Fokus darauf springt.

        CWB spricht selbst, damit die Seite auch ohne laufenden Screenreader
        bedienbar bleibt. Die Verbindung haengt an der Anwendung und wird
        beim Schliessen wieder geloest."""
        anwendung = QApplication.instance()
        if anwendung is None:
            return
        anwendung.focusChanged.connect(self._fokus_gewechselt)
        self.finished.connect(self._fokusansage_abmelden)

    def _fokusansage_abmelden(self, _ergebnis: int = 0) -> None:
        anwendung = QApplication.instance()
        if anwendung is None:
            return
        try:
            anwendung.focusChanged.disconnect(self._fokus_gewechselt)
        except (RuntimeError, TypeError):
            pass

    def _fokus_gewechselt(self, _alt, neu) -> None:
        if neu is None or not self.isAncestorOf(neu):
            return
        try:
            self.sprecher.sprich(self._ansage_fuer(neu))
        except Exception as fehler:  # noqa: BLE001
            log.exception("Fokusansage gescheitert: %s", fehler)

    @staticmethod
    def _ansage_fuer(widget: QWidget) -> str:
        """Setzt zusammen, was unter dem Fokus liegt: Name, Zustand,
        Erklaerung. Ohne Zustand wuesste niemand, ob ein Schalter an ist."""
        teile = [str(widget.accessibleName()) or widget.__class__.__name__]
        if isinstance(widget, QRadioButton):
            teile.append("gewählt" if widget.isChecked() else "nicht gewählt")
        elif isinstance(widget, QCheckBox):
            teile.append("an" if widget.isChecked() else "aus")
        elif isinstance(widget, QComboBox):
            teile.append(widget.currentText())
        elif isinstance(widget, QSpinBox):
            teile.append(str(widget.value()))
        elif isinstance(widget, Reiterleiste):
            teile.append(widget.text(widget.stelle()))
        elif isinstance(widget, QListWidget):
            eintrag = widget.currentItem()
            teile.append(eintrag.text() if eintrag else "leer")
        elif isinstance(widget, QLineEdit):
            if widget.echoMode() == QLineEdit.Password:
                # Geheimnisfeld: nie den Inhalt vorlesen, nur ob etwas drinsteht.
                teile.append("gefüllt" if widget.text() else "leer")
            else:
                teile.append(widget.text() or "leer")
        elif isinstance(widget, QPushButton):
            teile.append("Schaltfläche")
        erklaerung = str(widget.accessibleDescription())
        if erklaerung:
            teile.append(erklaerung)
        return ". ".join(teil for teil in teile if teil) + "."

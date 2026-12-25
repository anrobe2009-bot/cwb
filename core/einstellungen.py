"""
CWB - Code Workbench
Einstellungsseite (F12, Kachel "Einstellungen").

Sechs Reiter mit Karten: Allgemein, Vorlesen, KI-Dienste, Projekte,
Sicherheit, Erweitert. Aussehen in einstellungen.qss, skaliert mit dem Fenster.
Die folgenden Gruppen sind die Karten darin.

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

Pfeiltasten wählen einen Bereich, Enter öffnet ihn.

Jede Aenderung wirkt sofort auf den laufenden Sprecher und wird in
einstellungen.json gesichert. Nichts muss bestaetigt werden.

Alles ist mit der Tastatur erreichbar. Beim Anspringen sagt CWB selbst an,
was unter dem Fokus liegt - unabhaengig davon, ob ein Screenreader laeuft.
Escape führt zur Liste zurück und schließt dort das Fenster.

Aussehen kommt vollstaendig aus stil.qss. Hier steht keine Farbe und keine
Groesse, nur Objektnamen, ueber die das Stilblatt zugreift.
"""

import logging
import os
import sys
import threading
from queue import Empty, SimpleQueue
from datetime import date, datetime
from functools import partial
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import (QAccessible, QAccessibleEvent, QDesktopServices, QFontMetrics, QIcon,
                           QKeySequence, QShortcut)
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

try:
    from . import vorlesen
    from . import hilfe
    from .barrierefrei import bereich_wechseln
    from .dialog import RollDialog
    from .ersteinrichtung import Pfadzeile
    from .grundlagen import (
        KONTRAST_SCHLUESSEL,
        TAGE_AUFBEWAHRT,
        heutiger_tag,
        _stil_skaliert,
        kontrast_anwenden,
        farbe_sichtbar,
        system_kontrast_vorhanden,
        tagesverbrauch_lesen,
    )
    from .kopfzeile import zahl_lang
    from .hintergrund import BEHALTEN, EGAL, hintergrundmuster
    from . import auftragswerkzeuge as aw, leitstand
    from . import claude_zugang, claude_limits, claude_openrouter
    from . import schluessel as schluesselmodul
    from .bauer_extern import (
        CODEX_IMMER_VOLL_SCHLUESSEL, OPENROUTER_MODELL, VOLLE_RECHTE_SCHLUESSEL, openrouter_modell,
    )
    from .revolver import (NUR_AUSDRUECKLICH, REIHENFOLGE_VERSION, SCHLUESSEL_AUS,
                           SCHLUESSEL_REIHENFOLGE, SCHLUESSEL_REIHENFOLGE_VERSION,
                           bauer_aus_grund, reihenfolge_aus_werten)
    from .pfade import (
        AUSFALLWECHSEL_SCHLUESSEL,
        LEITSTAND_ZUGANG_DATEI,
        VERSION,
        ausfallwechsel_lesen,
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
    from .sprache import (
        TON_GRUPPEN_PROBE,
        TON_GRUPPEN_STANDARD,
        TON_GRUPPEN_TITEL,
        Sprecher,
    )
except ImportError:
    import vorlesen
    import hilfe
    from barrierefrei import bereich_wechseln
    from dialog import RollDialog
    from ersteinrichtung import Pfadzeile
    from grundlagen import (
        KONTRAST_SCHLUESSEL,
        TAGE_AUFBEWAHRT,
        heutiger_tag,
        _stil_skaliert,
        kontrast_anwenden,
        farbe_sichtbar,
        system_kontrast_vorhanden,
        tagesverbrauch_lesen,
    )
    from kopfzeile import zahl_lang
    from hintergrund import BEHALTEN, EGAL, hintergrundmuster
    import schluessel as schluesselmodul
    from bauer_extern import (
        CODEX_IMMER_VOLL_SCHLUESSEL, OPENROUTER_MODELL, VOLLE_RECHTE_SCHLUESSEL, openrouter_modell,
    )
    import claude_zugang
    import claude_limits
    import claude_openrouter
    from revolver import (NUR_AUSDRUECKLICH, REIHENFOLGE_VERSION, SCHLUESSEL_AUS,
                          SCHLUESSEL_REIHENFOLGE, SCHLUESSEL_REIHENFOLGE_VERSION,
                          bauer_aus_grund, reihenfolge_aus_werten)
    import auftragswerkzeuge as aw
    import leitstand
    from pfade import (
        AUSFALLWECHSEL_SCHLUESSEL,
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
        ausfallwechsel_lesen,
        zusatzprojekte_lesen,
    )
    from tastenleiste import KACHELN_SCHALTBAR, KACHELN_VOREINSTELLUNG
    from sprache import (
        TON_GRUPPEN_PROBE,
        TON_GRUPPEN_STANDARD,
        TON_GRUPPEN_TITEL,
        Sprecher,
    )

log_einrichten()
log = logging.getLogger("cwb.einstellungen")

# Skills liegen im eingestellten Skill-Ordner (Bereich "Pfade", Vorschlag
# `.claude/skills` im Benutzerordner) und, projektbezogen, im Projekt selbst.
SKILLS_IM_PROJEKT = Path(".claude") / "skills"

# Nur der Kopf einer SKILL.md wird gebraucht; der Rest kann lang sein.
SKILL_KOPF_ZEICHEN = 4000
SKILL_BESCHREIBUNG_ZEICHEN = 160

STIL_DATEI = Path(__file__).resolve().parent.parent / "einstellungen.qss"
BILDER_ORDNER = Path(__file__).resolve().parent.parent / "bilder"
BASIS_GROESSE = (820, 640)
SKALA_KLEIN, SKALA_GROSS = 0.85, 1.7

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
# so breit wie der laengste Satz - die Bereichsseite bekaeme eine waagerechte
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
        self.setObjectName("kartenzeile")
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
        self.setObjectName("karte")
        self.setAccessibleName(titel)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        self.aufbau = QVBoxLayout(self)

        ueberschrift = QLabel(titel)
        ueberschrift.setObjectName("kartentitel")
        ueberschrift.setWordWrap(True)
        self.aufbau.addWidget(ueberschrift)

        if hinweis:
            zusatz = QLabel(hinweis)
            zusatz.setObjectName("kartenhinweis")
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

class ClaudeFormular(QWidget):
    fertig = Signal()

    def __init__(self, sprecher, schreiben, lesen=None):
        super().__init__()
        self.sprecher = sprecher
        self.schreiben = schreiben
        self.lesen = lesen
        self.nummer = 0
        self.uhr = QTimer(self)
        self.uhr.setSingleShot(True)
        self.uhr.timeout.connect(self._abfragen)
        self._abbruch = threading.Event()
        self._antworten = SimpleQueue()
        self._abholung = QTimer(self)
        self._abholung.timeout.connect(self._antwort_abholen)
        layout = QVBoxLayout(self)

        def knopf(text, aktion):
            taste = QPushButton(text)
            taste.setAccessibleName(text)
            taste.clicked.connect(aktion)
            layout.addWidget(taste)
            return taste

        if sys.platform == "win32":
            hinweis = QLabel("Für Claudes Bash-Werkzeug benötigen Sie Git Bash. "
                             "Git für Windows herunterladen: https://git-scm.com/download/win")
            hinweis.setWordWrap(True)
            hinweis.setAccessibleName(hinweis.text())
            hinweis.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            layout.addWidget(hinweis)
        self.abo = knopf("Mit Claude-Abo anmelden", self._abo)
        self.api = knopf("Mit API-Schlüssel anmelden", self._api)
        for taste in (self.abo, self.api):
            taste.setMinimumHeight(2 * taste.sizeHint().height())
        self.feld = QLineEdit()
        self.feld.setEchoMode(QLineEdit.Password)
        self.feld.setAccessibleName("Anthropic-API-Schlüssel")
        self.feld.setPlaceholderText("Anthropic-API-Schlüssel einfügen")
        self.feld.installEventFilter(self)
        layout.addWidget(self.feld)
        self.speichern = knopf("Prüfen und speichern", self._pruefen)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setFocusPolicy(Qt.StrongFocus)
        layout.addWidget(self.status)
        if lesen is not None:
            knopf("Status neu prüfen", self.status_pruefen)
        self._stoppen()

    def _stoppen(self):
        self.nummer += 1
        self._abbruch.set()
        self._abbruch = threading.Event()
        self._abholung.stop()
        self.uhr.stop()
        self.feld.clear()
        self.feld.hide()
        self.speichern.hide()
        self.feld.setEnabled(True)
        self.speichern.setEnabled(True)

    def hideEvent(self, event):
        self._stoppen()
        super().hideEvent(event)

    def _melden(self, text):
        self.status.setText(text)
        self.status.setAccessibleName(text)
        if self.isVisible():
            QAccessible.updateAccessibility(QAccessibleEvent(self.status, QAccessible.Event.Alert))
            self.sprecher.sprich(text)

    def fehlt(self):
        self._melden("Claude Code wurde nicht gefunden. Installiere Claude Code über "
                     "https://code.claude.com/docs/de/setup. Wähle danach erneut das Abo.")
        self.abo.setAccessibleDescription(self.status.text())
        self.status.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        self.status.setFocusPolicy(Qt.StrongFocus)

    def _api(self):
        self._stoppen()
        self.abo.setAccessibleDescription("")
        self.feld.show()
        self.speichern.show()
        self.feld.setFocus()
        self._melden("Füge deinen Schlüssel ein. Drücke Eingabe.")

    def eventFilter(self, objekt, ereignis):
        # Eingabe im Schlüsselfeld darf keinen weiteren Dialogknopf auslösen.
        if (objekt is self.feld and ereignis.type() == QEvent.KeyPress
                and ereignis.key() in (Qt.Key_Return, Qt.Key_Enter)):
            self._pruefen()
            return True
        return super().eventFilter(objekt, ereignis)

    def _pruefen(self):
        if not self.speichern.isEnabled() or self.feld.isHidden():
            return
        wert = self.feld.text().strip()
        if not wert:
            self._melden("Gib deinen API-Schlüssel ein.")
            self.feld.setFocus()
            return
        self.feld.setEnabled(False)
        self.speichern.setEnabled(False)
        self.modus = "api"
        self._melden("Schlüssel wird geprüft.")
        self._starten(claude_zugang.api_pruefen, wert)

    def _abo(self):
        self.status_pruefen(anmelden=True)

    def status_pruefen(self, anmelden=False):
        self._stoppen()
        if not anmelden and self.lesen and claude_zugang.api_umgebung(self.lesen()):
            self._melden("API-Schlüssel ist gespeichert.")
            return
        self.pfad = claude_zugang.programm()
        if not self.pfad:
            self.fehlt()
            return
        self.abo.setAccessibleDescription("")
        self.modus = "abo" if anmelden else "status"
        self._melden("Anmeldung wird geprüft.")
        self._abfragen()

    def _abfragen(self):
        self._starten(claude_zugang.status_pruefen, self.pfad, self._abbruch)

    def _starten(self, funktion, *argumente):
        # Der Arbeitsfaden darf kein QWidget festhalten oder nach dessen
        # Löschung noch ein Qt-Signal senden.
        nummer = self.nummer
        antworten = self._antworten
        abbruch = self._abbruch

        def arbeit():
            if not abbruch.is_set():
                antworten.put((nummer, funktion(*argumente)))

        threading.Thread(target=arbeit, daemon=True).start()
        self._abholung.start(50)

    def _antwort_abholen(self):
        try:
            nummer, antwort = self._antworten.get_nowait()
        except Empty:
            return
        if nummer == self.nummer:
            self._abholung.stop()
            self._auswerten(nummer, antwort)

    def _auswerten(self, nummer, antwort):
        if nummer != self.nummer:
            return
        if self.modus == "status":
            self._melden("Claude Code gefunden. Angemeldet: " + antwort)
            return
        if self.modus == "api":
            if not antwort:
                try:
                    claude_zugang.api_speichern(leitstand.LEITSTAND_ZUGANG_DATEI,
                                                self.feld.text().strip())
                except (OSError, ValueError):
                    antwort = "Schlüssel konnte nicht gespeichert werden."
            if antwort:
                self.feld.setEnabled(True)
                self.speichern.setEnabled(True)
                self.feld.setFocus()
                self.feld.selectAll()
                self._melden(antwort)
                return
        elif antwort != "ja":
            if self.modus == "abo":
                self.modus = "warten"
                try:
                    claude_zugang.terminal_starten(self.pfad)
                except OSError:
                    self._melden("Öffne ein Terminal. Starte dort „claude auth login“.")
                else:
                    self._melden("Melde dich im Terminal an. Danach geht es automatisch weiter.")
            self.uhr.start(3000)
            return
        werte = {"claude_anmeldung": "api" if self.modus == "api" else "abo",
                 "ersteinrichtung_fertig": True}
        self._stoppen()
        if self.schreiben(werte) is False:
            self._melden("Anmeldung konnte nicht gespeichert werden.")
            return
        self._melden("Claude ist angemeldet.")
        self.fertig.emit()


class ClaudeAnmeldung(RollDialog):
    def __init__(self, sprecher, schreiben, fehlt):
        super().__init__()
        self.setWindowTitle("Claude anmelden")
        self.setAccessibleName(self.windowTitle())
        self.form = ClaudeFormular(sprecher, schreiben)
        self.aufbau.addWidget(self.form)
        self.form.fertig.connect(self.accept)
        spaeter = QPushButton("Später, überspringen")
        spaeter.setAccessibleName(spaeter.text())
        spaeter.clicked.connect(self.reject)
        self.aufbau.addWidget(spaeter)
        if fehlt:
            self.form.fehlt()
        self.form.abo.setFocus()
        self.resize(490, 400)

    def done(self, ergebnis):
        self.form._stoppen()
        super().done(ergebnis)


class EinstellungenFenster(RollDialog):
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

        self.setObjectName("einstellungsfenster")
        self.setWindowTitle(f"CWB {VERSION} — Einstellungen")
        self.setAccessibleName("Einstellungen")
        self.setAccessibleDescription(
            "Strg und Tab wechseln den Bereich, Tab geht durch die Einstellungen, "
            "Escape schließt. Änderungen gelten sofort."
        )

        self._faktor = 0.0
        self._stil_uhr = QTimer(self)
        self._stil_uhr.setSingleShot(True)
        self._stil_uhr.setInterval(60)
        self._stil_uhr.timeout.connect(self._skalieren)
        self._aufbauen()
        self.resize(QSize(*BASIS_GROESSE).boundedTo(self.maximumSize()))
        self._skalieren()


    # -- Aufbau -------------------------------------------------------------

    def resizeEvent(self, ereignis) -> None:
        super().resizeEvent(ereignis)
        self._stil_uhr.start()

    def showEvent(self, ereignis) -> None:
        super().showEvent(ereignis)
        self._skalieren()

    def _skalieren(self) -> None:
        """Schrift, Knöpfe, Schalter, Symbole und Abstände wachsen gemeinsam
        mit dem Fenster."""
        faktor = min(self.width() / BASIS_GROESSE[0], self.height() / BASIS_GROESSE[1])
        faktor = max(SKALA_KLEIN, min(SKALA_GROSS, faktor))
        if abs(faktor - self._faktor) < 0.03:
            return
        self._faktor = faktor
        try:
            roh = STIL_DATEI.read_text(encoding="utf-8")
        except OSError as fehler:
            log.error("einstellungen.qss nicht lesbar: %s", fehler)
            return
        self.setStyleSheet(_stil_skaliert(
            roh.replace("@bilder@", BILDER_ORDNER.as_posix()), faktor, hell=True))
        zeile = QFontMetrics(self.titel.font()).height()
        rand = round(10 * faktor)
        self.aufbau.setContentsMargins(rand, rand, rand, rand)
        self.aufbau.setSpacing(round(8 * faktor))
        for aufbau in self._seitenaufbauten:
            aufbau.setContentsMargins(0, round(4 * faktor), round(6 * faktor), round(4 * faktor))
            aufbau.setSpacing(round(10 * faktor))
        for karte in self.findChildren(Gruppe):
            karte.aufbau.setContentsMargins(*([round(12 * faktor)] * 4))
            karte.aufbau.setSpacing(round(5 * faktor))
        log.debug("Einstellungen skaliert: %.2f, Zeile %d", faktor, zeile)

    def _aufbauen(self) -> None:
        self._seitenaufbauten: list[QVBoxLayout] = []
        self.titel = QLabel("Einstellungen")
        self.titel.setObjectName("fenstertitel")
        self.aufbau.addWidget(self.titel)

        verhalten = self._gruppe_verhalten()
        dienste = self._gruppe_revolver()
        zugriff = self._gruppe_freigaben()
        seiten = (
            ("Allgemein", "allgemein", (verhalten["arbeiten"], verhalten["berichte"],
                                        self._gruppe_kacheln(), self._gruppe_darstellung())),
            ("Vorlesen", "vorlesen", (verhalten["vorlesen"], self._gruppe_toene())),
            ("KI-Dienste", "ki", (self._gruppe_claude_zugang(), self._gruppe_kontingent(),
                                  dienste["sparen"],
                                  dienste["reihenfolge"], zugriff["ausfall"], dienste["schluessel"])),
            ("Projekte", "projekte", (self._gruppe_projekte(), self._gruppe_pfade())),
            ("Sicherheit", "sicherheit", (verhalten["rueckfragen"], zugriff["freigaben"])),
            ("Erweitert", "erweitert", (verhalten["gedaechtnis"], verhalten["bruecke"],
                                        zugriff["rechte"], self._gruppe_leitstand(), dienste["modelle"],
                                        verhalten["hintergrund"], verhalten["bedienung"],
                                        verhalten["verbrauch"], self._gruppe_skills())),
        )
        self.reiter = QTabWidget()
        self.reiter.setDocumentMode(False)
        leiste = self.reiter.tabBar()
        leiste.setExpanding(False)
        leiste.setUsesScrollButtons(False)
        leiste.setElideMode(Qt.ElideNone)
        leiste.setFocusPolicy(Qt.StrongFocus)
        leiste.setAccessibleName("Bereiche der Einstellungen")
        leiste.setAccessibleDescription("Pfeiltasten oder Strg und Tab wechseln den Bereich")
        for titel, symbol, karten in seiten:
            seite = self._bereichsseite(*karten)
            seite.setAccessibleName(titel)
            self._seitenaufbauten.append(seite.widget().layout())
            stelle = self.reiter.addTab(seite, QIcon(str(BILDER_ORDNER / f"reiter_{symbol}.svg")), titel)
            leiste.setAccessibleTabName(stelle, titel)
        self.aufbau.addWidget(self.reiter, 1)

        self.fusszeile = QLabel("Änderungen gelten sofort. Strg+Tab wechselt den Bereich.")
        self.fusszeile.setObjectName("fusshinweis")
        self.fusszeile.setWordWrap(True)
        self.schliessen = QPushButton("Schließen")
        self.schliessen.setObjectName("fertigknopf")
        self.schliessen.setAccessibleName("Schließen")
        self.schliessen.setAutoDefault(False)
        self.schliessen.clicked.connect(self.reject)
        self.aufbau.addWidget(Umbruchzeile([(self.fusszeile, 4), (self.schliessen, 1)], zeichen=44))

        # Eingabetaste in einem Feld darf keinen beliebigen Knopf auslösen.
        for knopf in self.findChildren(QPushButton):
            knopf.setAutoDefault(False)
        self._tab_reihenfolge()
        for wahl in self.findChildren(QRadioButton):
            wahl.toggled.connect(lambda an: an and self._tab_reihenfolge())
        self.reiter.currentChanged.connect(self._reiter_gewechselt)
        for folge, schritt in (("Ctrl+Tab", 1), ("Ctrl+Shift+Tab", -1), ("Ctrl+Shift+Backtab", -1)):
            kuerzel = QShortcut(QKeySequence(folge), self)
            kuerzel.activated.connect(partial(self.bereich_weiter, schritt))
        for stelle, taste in enumerate("AVKPSE"):
            QShortcut(QKeySequence(f"Alt+{taste}"), self).activated.connect(
                partial(self._reiter_waehlen, stelle))
            leiste.setTabToolTip(stelle, f"{leiste.tabText(stelle)} (Alt+{taste})")
        QShortcut(QKeySequence("Alt+F"), self).activated.connect(self._kontrast_kuerzel)
        QShortcut(QKeySequence("F1"), self).activated.connect(self._hilfe)
        QShortcut(QKeySequence("F6"), self).activated.connect(self._naechster_bereich)
        leiste.setFocus()

    def _reiter_waehlen(self, stelle: int) -> None:
        self.reiter.setCurrentIndex(stelle)
        self.reiter.tabBar().setFocus(Qt.ShortcutFocusReason)

    def _naechster_bereich(self) -> None:
        seite = self.reiter.currentWidget().widget()
        # Von oben nach unten, wie sichtbar.
        teile = sorted(seite.findChildren(QWidget),
                       key=lambda w: w.mapTo(seite, w.rect().topLeft()).toTuple()[::-1])
        bereich_wechseln(self, [[self.reiter.tabBar()], teile,
                                [self.schliessen]])

    def _hilfe(self) -> None:
        zeilen = getattr(self.parent(), "hilfe_zeilen", None)
        dialog = hilfe.HilfeFenster(
            zeilen() if callable(zeilen) else
            hilfe.ALLGEMEIN + hilfe.EINSTELLUNGEN + hilfe.DIALOGE, self)
        dialog.exec()
        dialog.deleteLater()

    def _tab_reihenfolge(self) -> None:
        """Tab folgt der sichtbaren Anordnung, nicht der Reihenfolge des Anlegens."""
        def sammeln(ding):
            if isinstance(ding, QWidget):
                if ding.focusPolicy() & Qt.TabFocus:
                    yield ding
                    return
                ding = ding.layout()
            if ding is None:
                return
            for stelle in range(ding.count()):
                eintrag = ding.itemAt(stelle)
                unter = eintrag.widget() or eintrag.layout()
                if unter is not None:
                    yield from sammeln(unter)

        kette = [self.reiter.tabBar()]
        for stelle in range(self.reiter.count()):
            seite = list(sammeln(self.reiter.widget(stelle).widget()))
            # In einer Auswahlgruppe führt Tab zuerst auf die gewählte.
            wahl = [w for w in seite if isinstance(w, QRadioButton)]
            if wahl:
                anfang = seite.index(wahl[0])
                seite[anfang:anfang + len(wahl)] = sorted(wahl, key=lambda w: not w.isChecked())
            kette += seite
        kette.append(self.schliessen)
        for davor, danach in zip(kette, kette[1:]):
            QWidget.setTabOrder(davor, danach)

    def bereich_weiter(self, schritt: int) -> None:
        self.reiter.setCurrentIndex((self.reiter.currentIndex() + schritt) % self.reiter.count())
        self.reiter.tabBar().setFocus(Qt.ShortcutFocusReason)

    def _reiter_gewechselt(self, stelle: int) -> None:
        if self.reiter.widget(stelle).isAncestorOf(self.anmeldung):
            self.anmeldung.status_pruefen()

    # -- Seiten -------------------------------------------------------------

    @staticmethod
    def _bereichsseite(*gruppen: "Gruppe") -> QScrollArea:
        """Karten untereinander in einem Rollbereich: reicht die Höhe nicht,
        wird gerollt statt abgeschnitten."""
        seite = QWidget()
        seite.setObjectName("seitenflaeche")
        seitenaufbau = QVBoxLayout(seite)
        for gruppe in gruppen:
            seitenaufbau.addWidget(gruppe)
        seitenaufbau.addStretch(1)

        rollbereich = QScrollArea()
        rollbereich.setFrameShape(QFrame.NoFrame)
        rollbereich.setWidgetResizable(True)
        rollbereich.setFocusPolicy(Qt.NoFocus)
        rollbereich.setWidget(seite)
        return rollbereich

    def _gruppe_claude_zugang(self) -> Gruppe:
        gruppe = Gruppe("Claude-Zugang")
        self.anmeldung = ClaudeFormular(self.sprecher, self._schreiben, self._lesen)
        gruppe.feld(self.anmeldung)
        return gruppe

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
            probe.setObjectName("nebenknopf")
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

    def _gruppe_kontingent(self) -> Gruppe:
        gruppe = Gruppe(
            "Claude-Kontingent",
            "Ab diesem Verbrauch pausieren neue Claude-Aufträge. Das ist eine Vorwarnung, keine Garantie.")
        werte = self._werte_lesen()
        for _typ, name, schluessel, standard in claude_limits.RESERVE_FENSTER:
            self._grenze_zahl(
                gruppe, schluessel, f"Grenze {name}",
                "Ab diesem gemessenen Verbrauch pausieren neue Claude-Aufträge.",
                50, 100, " %", claude_limits.reserve_grenze(werte, schluessel, standard),
            )
        return gruppe

    def _gruppe_revolver(self) -> "dict[str, Gruppe]":
        """Reihenfolge der Patronen
        mit An/Aus je Patrone. Leertaste schaltet die Patrone, Strg+Pfeil
        hoch/runter verschiebt sie; die Knoepfe tun dasselbe. Jede Aenderung
        wird sofort gesichert und angesagt."""
        gruppe = Gruppe(
            "Reihenfolge der KI-Dienste",
            "Der oberste eingeschaltete Dienst bekommt den Auftrag zuerst. "
            "Leertaste schaltet an oder aus, Strg und Pfeiltaste verschiebt.",
        )
        modelle = Gruppe("Modelle und Messung", "Feineinstellungen für Claude und OpenRouter.")
        schluessel = Gruppe("OpenRouter-Schlüssel", "Nur nötig für Dienste über OpenRouter.")
        sparen = Gruppe("Sparmodus")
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
            if name == "Ergo":
                beschreibung = "Bauer über OpenRouter für kleine Aufträge mit bis zu zwei Dateien."
                eintrag.setToolTip(beschreibung)
                eintrag.setData(Qt.AccessibleDescriptionRole, beschreibung)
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
            "Bei leerem Claude-Kontingent auf andere Dienste ausweichen",
            "Ist Claude leer, geht der Auftrag an die nächste eingeschaltete "
            "Patrone, statt zu warten. Dabei geht der Quelltext an den "
            "jeweiligen Anbieter (OpenAI, OpenRouter). Aus: CWB wartet.",
            bool(werte.get("kontingent_ausweichen_extern", True)),
        )
        self.claude_woche_manuell = self._grenze_zahl(
            modelle,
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
            modelle,
            "kontingent_leser_an",
            "Kontingent von Claude und Codex jede Minute prüfen",
            "Claude: aus dem Ratenlimit-Ereignis des Claude-Programms, ohne Browser. "
            "Ohne Messwert wird die Woche nach der Uhr geschätzt (Donnerstag 10 Uhr "
            "bis Donnerstag 10 Uhr). Codex: aus den Codex-Sitzungsdateien. Danach "
            "plant CWB Wechsel und Rückkehr. Aus: Claude wartet nach Meldungstext "
            "oder 30 Minuten.",
            bool(werte.get("kontingent_leser_an", False)),
        )
        self._schluesselfeld_anlegen(modelle, schluessel)
        self.sparmodus_wochenkontingent = self._schalter(
            sparen,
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
            sparen,
            "sparmodus_schwelle_prozent",
            "Schwelle für Sparmodus",
            "Ab dieser Wochenauslastung (siehe Kontingent-Anzeige in der "
            "Kopfzeile) hält der Sparmodus neue, nicht dringende Aufträge "
            "zurück - wirkt nur, wenn der Schalter oben an ist. Ab Werk "
            "95 %.",
            50, 99, " %",
            int(werte.get("sparmodus_schwelle_prozent", 95)),
        )
        return {"reihenfolge": gruppe, "modelle": modelle, "schluessel": schluessel,
                "sparen": sparen}

    # -- OpenRouter-Schluessel (nie angezeigt, nie geloggt) ----------------------

    def _schluesselfeld_anlegen(self, modelle: Gruppe, gruppe: Gruppe) -> None:
        """Maskiertes Eingabefeld, Speichern-Knopf, Statuszeile und
        Verbindungstest. Der Schluessel verlaesst das Feld nur Richtung
        Schluesseldatei (Rechte 600) und wird danach sofort geleert."""
        modell_titel = QLabel("OpenRouter-Modell")
        modell_titel.setObjectName("feldname")
        self.openrouter_modell_feld = QLineEdit(openrouter_modell(self._werte_lesen()))
        self.openrouter_modell_feld.setAccessibleName("OpenRouter-Modell")
        self.openrouter_modell_feld.setAccessibleDescription(
            "Modell-ID aus OpenRouter. Wird beim Verlassen des Felds gespeichert.")
        modell_titel.setBuddy(self.openrouter_modell_feld)
        self.openrouter_modell_feld.editingFinished.connect(self._openrouter_modell_speichern)
        modelle.feld(modell_titel)
        modelle.feld(self.openrouter_modell_feld)

        werte = self._werte_lesen()
        startmodell = QComboBox()
        startmodell.addItems(list(claude_openrouter.MODELLFELDER))
        startmodell.setCurrentText(claude_openrouter.startmodell(werte))
        startmodell.setAccessibleName("Startmodell für Claude über OpenRouter")
        startmodell.setAccessibleDescription(
            "Für Bau, Installation und Dienstneustart. Bei Fehlersuche startet Sonnet.")
        startmodell.currentTextChanged.connect(self._claude_openrouter_startmodell_speichern)
        modelle.zeile("Startmodell für Claude über OpenRouter", startmodell)
        for familie, (schluessel, standard) in claude_openrouter.MODELLFELDER.items():
            titel = f"{familie}-Modell für Claude über OpenRouter"
            feld = QLineEdit(str(werte.get(schluessel) or standard))
            feld.setAccessibleName(titel)
            feld.editingFinished.connect(partial(self._claude_openrouter_modell_speichern, feld, familie))
            modelle.zeile(titel, feld)
        betriebsart = QComboBox()
        betriebsart.addItems([claude_openrouter.NORMALBETRIEB, claude_openrouter.EILMODUS])
        betriebsart.setCurrentText(claude_openrouter.betriebsart(werte))
        betriebsart.setAccessibleName("Claude-Betriebsart")
        betriebsart.currentTextChanged.connect(self._claude_betriebsart_speichern)
        modelle.zeile("Claude-Betriebsart", betriebsart)
        self._grenze_zahl(
            modelle, claude_openrouter.TAG_USD, "OpenRouter-Tageslimit für alle Bauer",
            "Gemeinsamer Schlüsselverbrauch in USD, Tageswechsel um 00 Uhr UTC.",
            1, 100000, " USD",
            int(claude_openrouter.tageslimit(werte)),
        )

        titel = QLabel("OpenRouter-Schlüssel (auch für Claude über OpenRouter)")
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
        self.schluessel_status.setObjectName("kartenhinweis")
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

    def _claude_betriebsart_speichern(self, betriebsart: str) -> None:
        werte = self._werte_lesen()
        werte[claude_openrouter.BETRIEBSART] = betriebsart
        self._sichern(werte)

    def _claude_openrouter_startmodell_speichern(self, familie: str) -> None:
        werte = self._werte_lesen()
        werte[claude_openrouter.STARTMODELL] = familie
        self._sichern(werte)

    def _claude_openrouter_modell_speichern(self, feld: QLineEdit, familie: str) -> None:
        werte = self._werte_lesen()
        schluessel, standard = claude_openrouter.MODELLFELDER[familie]
        vorher = str(werte.get(schluessel) or standard)
        werte[schluessel] = feld.text().strip()
        try:
            modell = claude_openrouter.modell(werte, familie)
        except ValueError as fehler:
            feld.setText(vorher)
            self.sprecher.sprich(str(fehler))
            return
        feld.setText(modell if self._sichern(werte) else vorher)

    def _openrouter_modell_speichern(self) -> None:
        werte = self._werte_lesen()
        modell = self.openrouter_modell_feld.text().strip()
        if modell == openrouter_modell(werte):
            return
        werte[OPENROUTER_MODELL] = modell
        if not self._sichern(werte):
            self.sprecher.sprich("OpenRouter-Modell konnte nicht gespeichert werden.")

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

    def _schluessel_speichern(self, *_ignoriert) -> bool:
        eingabe = self.schluessel_feld.text()
        ok, meldung = schluesselmodul.speichern(eingabe, self._schluessel_datei)
        self.schluessel_feld.clear()
        del eingabe
        self._schluessel_melden(meldung if ok else f"{meldung} {schluesselmodul.status(self._schluessel_datei)}")
        return ok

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
        werte[SCHLUESSEL_REIHENFOLGE_VERSION] = REIHENFOLGE_VERSION
        werte[SCHLUESSEL_AUS] = aus + [
            name for name in NUR_AUSDRUECKLICH if bauer_aus_grund(name, werte)]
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

    def _gruppe_verhalten(self) -> "dict[str, Gruppe]":
        """Die Verhaltensschalter, verteilt auf die Karten der Bereiche."""
        karten = {
            "arbeiten": Gruppe("Arbeiten"),
            "berichte": Gruppe("Berichte"),
            "vorlesen": Gruppe("Vorlesen", "Screenreader wie Orca lesen ohne weiteres Zutun."),
            "rueckfragen": Gruppe("Wann CWB fragt", "Ab Werk fragt CWB vor allem Riskanten."),
            "gedaechtnis": Gruppe("Gedächtnis und Suche"),
            "bruecke": Gruppe("Brücke zum Browser"),
            "hintergrund": Gruppe("Hintergrundprozesse", "Eine Zeile je Programmname oder Muster."),
            "bedienung": Gruppe("Zusätzliche Bedienung"),
            "verbrauch": Gruppe("Verbrauch"),
        }
        werte = self._werte_lesen()

        self.eigenes_vorlesen = self._schalter(
            karten["vorlesen"],
            vorlesen.SCHLUESSEL,
            "Eigenes Vorlesen",
            "Ein: CWB liest das Element vor, auf dem du gerade bist. Läuft NVDA "
            "oder Orca, bleibt CWB stumm. Ab Werk aus.",
            bool(werte.get(vorlesen.SCHLUESSEL, False)),
        )
        self.eigenes_vorlesen.toggled.connect(vorlesen.schalten)

        for schluessel, titel in (
            (BEHALTEN, "Hintergrundprozesse behalten"),
            (EGAL, "Hintergrundprozesse ohne Meldung beenden"),
        ):
            feld = QPlainTextEdit("\n".join(hintergrundmuster(werte.get(schluessel))))
            feld.setObjectName(schluessel)
            feld.setAccessibleName(titel)
            feld.setAccessibleDescription("Eine Zeile je Muster. Groß- und Kleinschreibung ist egal.")
            feld.setPlaceholderText("Eine Zeile je Muster")
            feld.setTabChangesFocus(True)
            feld.textChanged.connect(partial(self._hintergrundmuster_sichern, schluessel, feld))
            karten["hintergrund"].zeile(titel, feld)

        self.mauszeiger_ansage = self._schalter(
            karten["bedienung"],
            "mauszeiger_ansage",
            "Ansage bei Mauszeiger",
            "Sagt jedes Bedien- und Anzeigefeld an, sobald der Mauszeiger kurz "
            "darauf ruht — im ganzen Fenster und auf dieser Seite.",
            bool(werte.get("mauszeiger_ansage", False)),
        )
        self.auto_projektwechsel = self._schalter(
            karten["arbeiten"],
            "auto_projektwechsel",
            "Automatisch Projekt wechseln",
            "Wartet in einem anderen Projekt ein Auftrag, wechselt CWB im "
            "Leerlauf dorthin. Ab Werk an.",
            bool(werte.get("auto_projektwechsel", True)),
        )
        self.bericht_als_zip = self._schalter(
            karten["berichte"],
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
            karten["berichte"],
            "bericht_kopieren",
            "Bericht nach jedem Auftrag kopieren",
            "Legt Auftrag, Antwort, geänderte Dateien und Tokenverbrauch in die "
            "Zwischenablage.",
            bool(werte.get("bericht_kopieren", True)),
        )
        self.bruecke_aktiv = self._schalter(
            karten["bruecke"],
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
            karten["arbeiten"],
            "dubletten_pruefung",
            "Doppelte Aufträge nachfragen",
            "Steht dieser Schalter an, wird ein Auftrag abgewiesen, der "
            "innerhalb von zehn Minuten schon einmal genauso ankam. Steht "
            "er aus, läuft jeder Auftrag durch, auch wenn er einem "
            "vorherigen aufs Wort gleicht.",
            bool(werte.get("dubletten_pruefung", False)),
        )
        self.gedaechtnis_vor_jedem_auftrag = self._schalter(
            karten["gedaechtnis"],
            "gedaechtnis_vor_jedem_auftrag",
            "Gedächtnis vor jedem Auftrag",
            "CWB sucht vor jedem Auftrag selbst im Memory Hub und im Code-Index "
            "nach passenden Stichworten und stellt Treffer voran, statt darauf "
            "zu warten, dass Claude Code memory_search/code_suchen selbst aufruft.",
            bool(werte.get("gedaechtnis_vor_jedem_auftrag", True)),
        )
        self.installieren_ohne_rueckfrage = self._schalter(
            karten["rueckfragen"],
            "installieren_ohne_rueckfrage",
            "Installieren ohne Rückfrage erlauben",
            "Pip, npm und ähnliche Installationen laufen ohne Rückfrage, "
            "auch außerhalb des Projekts. Löschen außerhalb des Projekts, "
            "fremde Programme starten und Git-Push wird weiter gefragt. "
            "In der Kopfzeile erscheint dafür ein Zeichen.",
            bool(werte.get("installieren_ohne_rueckfrage", False)),
        )
        self.internet_ohne_rueckfrage = self._schalter(
            karten["rueckfragen"],
            "internet_ohne_rueckfrage",
            "Internetzugriff ohne Rückfrage erlauben",
            "Befehle und Werkzeuge, die ins Internet gehen (etwa curl, wget, "
            "Websuche), laufen ohne Rückfrage. In der Kopfzeile erscheint "
            "dafür ein Zeichen.",
            bool(werte.get("internet_ohne_rueckfrage", False)),
        )
        self.loeschen_ohne_rueckfrage = self._schalter(
            karten["rueckfragen"],
            "loeschen_ohne_rueckfrage",
            "Löschen ohne Rückfrage erlauben",
            "Gilt nur für Löschbefehle innerhalb des Projektordners. "
            "Außerhalb, bei Installationen, fremden Programmen und Git-Push "
            "wird weiter gefragt. In der Kopfzeile erscheint dafür ein Zeichen.",
            bool(werte.get("loeschen_ohne_rueckfrage", False)),
        )
        self.pause_screenshot = self._schalter(
            karten["bedienung"],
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
        karten["bedienung"].feld(self._pausetaste_status_zeile(bool(werte.get("pause_screenshot", False))))
        self.rueckfrage_bei_befehl = self._schalter(
            karten["rueckfragen"],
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
            karten["rueckfragen"],
            "auto_push_bei_sicherung",
            "Sicherungspunkt automatisch nach GitHub schieben",
            "Steht dieser Schalter an, schiebt CWB nach jedem Sicherungspunkt "
            "den Stand ins Netz, wenn das Projekt eine Fernadresse hat. Steht "
            "er aus, bleibt der Sicherungspunkt lokal, es geht nichts ins "
            "Netz. Ab Werk aus.",
            bool(werte.get("auto_push_bei_sicherung", False)),
        )
        self.suchpflicht_vor_aenderungen = self._schalter(
            karten["gedaechtnis"],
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
            karten["rueckfragen"],
            "ordnergrenze_streng",
            "Vor Zugriff außerhalb des Projekts fragen",
            "Steht dieser Schalter an, fragt CWB vor jedem Zugriff auf einen "
            "Ordner außerhalb des Projekts und der Freigaben nach. Steht er "
            "aus, ist so ein Zugriff nur für den laufenden Auftrag erlaubt "
            "und wird einmal angesagt. Ab Werk an.",
            bool(werte.get("ordnergrenze_streng", True)),
        )
        self.sperrliste_auch_bei_befehlen = self._schalter(
            karten["rueckfragen"],
            "sperrliste_auch_bei_befehlen",
            "Zugangsdaten auch in Terminalbefehlen sperren",
            "Steht dieser Schalter an, sind Dateien mit Zugangsdaten (etwa "
            ".env, SSH-Schlüssel, Tokens, Zertifikate) auch in "
            "Terminalbefehlen gesperrt, ebenso bei #RUN#. Steht er aus, "
            "gilt die Sperre nur für Dateizugriffe der KI. Ab Werk an.",
            bool(werte.get("sperrliste_auch_bei_befehlen", True)),
        )
        self._verbrauchsliste_anlegen(karten["verbrauch"])
        self.ablage_waechter = self._schalter(
            karten["arbeiten"],
            "ablage_waechter",
            "Zwischenablage überwachen",
            "Schickt kopierten Text automatisch ab, wenn seine erste Zeile die "
            "Code-Markierung ist. Alles andere bleibt unberührt.",
            bool(werte.get("ablage_waechter", True)),
        )

        return karten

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
        schluessel_hinweis.setObjectName("kartenhinweis")
        schluessel_hinweis.setWordWrap(True)
        gruppe.feld(schluessel_hinweis)
        return gruppe

    def _leitstand_anbieter_gruppe_anlegen(self, gruppe: Gruppe, werte: dict) -> None:
        """Zwei sich ausschliessende Auswahlfelder (Vorgabe Gemini) - wie
        bei den anderen Wahlgruppen: jede Wahl trägt ihre Erklärung
        direkt im Text, damit ein Screenreader sie beim Durchgehen vorliest."""
        aktueller = leitstand.anbieter()
        angaben = (
            (leitstand.ANBIETER_GEMINI, "Gemini",
             "gemini-3.5-flash-lite. Ab Werk."),
            (leitstand.ANBIETER_ANTHROPIC, "Anthropic",
             "Claude Haiku 4.5. Ohne Schlüssel in "
             f"{LEITSTAND_ZUGANG_DATEI.name} fällt Leitstand auf Gemini zurück."),
            (leitstand.ANBIETER_OLLAMA, "Lokal (gpt-oss)",
             "gpt-oss:20b auf diesem Rechner über Ollama. Ohne Schlüssel und "
             "ohne Kosten, Zeitlimit 300 Sekunden. Läuft der Dienst nicht, hält "
             "Leitstand an, ohne auf einen anderen Anbieter auszuweichen."),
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
        kurzname = {leitstand.ANBIETER_ANTHROPIC: "Anthropic Haiku",
                    leitstand.ANBIETER_OLLAMA: "das lokale Modell"}.get(wert, "Gemini")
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

    def _hintergrundmuster_sichern(self, schluessel: str, feld: QPlainTextEdit) -> None:
        werte = self._werte_lesen()
        werte[schluessel] = hintergrundmuster(feld.toPlainText().splitlines())
        self._sichern(werte)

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
        zeile.setObjectName("kartenhinweis")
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

    # -- Bereich Darstellung ------------------------------------------------

    def _gruppe_darstellung(self) -> Gruppe:
        gruppe = Gruppe("Darstellung")
        titel = "Farbe"
        erklaerung = (
            "An: CWB zeigt seine eigenen Farben. Aus: CWB ist schwarz-weiß "
            "wie der hohe Kontrast des Systems. Ohne hohen Kontrast im System "
            "bleibt die Farbe an. Ab Werk folgt CWB dem System. Die "
            "Schriftgröße des Systems gilt immer. Alt+F.")
        an = farbe_sichtbar()
        schalter = UmbruchSchalter(f"{titel}: {'An' if an else 'Aus'}")
        schalter.setObjectName("verhaltensschalter")
        schalter.setAccessibleName(titel)
        schalter.setAccessibleDescription(erklaerung)
        schalter.setToolTip(erklaerung)
        schalter.setChecked(an)
        schalter.toggled.connect(self._kontrast_geschaltet)
        # Qt schaltet Kaestchen von sich aus nur mit der Leertaste.
        for taste in (Qt.Key_Return, Qt.Key_Enter):
            QShortcut(QKeySequence(taste), schalter, context=Qt.WidgetShortcut
                      ).activated.connect(schalter.click)
        gruppe.feld(schalter)
        self.kontrast_schalter = schalter
        return gruppe

    def _kontrast_kuerzel(self) -> None:
        self.reiter.setCurrentIndex(0)
        self.kontrast_schalter.setFocus(Qt.ShortcutFocusReason)
        self.kontrast_schalter.click()

    def _kontrast_geschaltet(self, an: bool) -> None:
        if not system_kontrast_vorhanden():
            # Nichts zu schalten: Anzeige zuruecknehmen, gespeicherte Wahl behalten.
            self.kontrast_schalter.blockSignals(True)
            self.kontrast_schalter.setChecked(True)
            self.kontrast_schalter.blockSignals(False)
            self.sprecher.sprich("Farbe: An. Nicht umschaltbar, im System ist "
                                 "kein hoher Kontrast eingeschaltet.")
            return
        stand = "An" if an else "Aus"
        self.kontrast_schalter.setText(f"Farbe: {stand}")
        werte = self._werte_lesen()
        werte[KONTRAST_SCHLUESSEL] = not an
        gespeichert = self._sichern(werte)
        kontrast_anwenden(not an)
        self._faktor = 0.0
        self._skalieren()
        satz = f"Farbe: {stand}."
        if not gespeichert:
            satz += " Nicht gespeichert."
        self.sprecher.sprich(
            f"{satz} Schon angezeigter Verlaufstext ändert seine Farben erst "
            "nach einem Neustart.")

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
        oeffnen.setObjectName("nebenknopf")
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
        ordner_waehlen.setObjectName("nebenknopf")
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
        hinzufuegen.setObjectName("nebenknopf")
        hinzufuegen.setAccessibleName("Projekt hinzufügen")
        hinzufuegen.setAccessibleDescription(
            "Nimmt Ordner und Anzeigename in die Projektliste auf"
        )
        hinzufuegen.clicked.connect(self._projekt_hinzufuegen)
        gruppe.feld(hinzufuegen)

        entfernen = QPushButton("Entfernen")
        entfernen.setObjectName("nebenknopf")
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

    def _gruppe_freigaben(self) -> "dict[str, Gruppe]":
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

        rechte = Gruppe("Rechte der KI-Dienste",
                        "Wie viel die einzelnen Dienste dürfen. Ab Werk: eng.")
        ausfall = Gruppe("Bei Ausfall")
        self.ausfallwechsel = self._schalter(
            ausfall, AUSFALLWECHSEL_SCHLUESSEL, "Bei Ausfall automatisch anderen Ausführer nehmen",
            "Wechselt bei Kontingentsperre, Anmeldefehler oder Startausfall zum nächsten "
            "geeigneten Ausführer. Werkzeugzettel und ursprüngliche Vertrauensgrenze bleiben.",
            ausfallwechsel_lesen(self._werte_lesen()),
        )
        self._schalter(
            rechte, VOLLE_RECHTE_SCHLUESSEL, "Rechte=voll für externe Ausführer erlauben",
            "Setzt die technische Obergrenze für Rechte=voll. "
            "Werkzeugzettel und Vertrauensstufe begrenzen den Auftrag.",
            self._werte_lesen().get(VOLLE_RECHTE_SCHLUESSEL) is True,
        )
        self._schalter(
            rechte, CODEX_IMMER_VOLL_SCHLUESSEL, "Codex immer mit voller Stufe starten",
            "Verwendet die volle Stufe als Standard für Codex und externe Ausführer, "
            "die über Codex laufen. Voraussetzung ist die Freigabe für Rechte=voll.",
            self._werte_lesen().get(CODEX_IMMER_VOLL_SCHLUESSEL) is True,
        )
        werte = self._werte_lesen()
        beschreibung = ("Eng erlaubt Projektarbeit. Mittel ermöglicht Netzwerk, "
                        "weit zusätzlich Zugriff außerhalb des Projekts. "
                        "Dafür gelten auch Werkzeugzettel und technische Rechte.")
        fest_titel = "Stufe festhalten (nicht automatisch senken)"
        fest_hinweis = ("Ist der Schalter an, bleibt die eingestellte Vertrauensstufe "
                        "dieses Modells bei einem Verstoß bestehen.")
        hinweis = QLabel(fest_hinweis)
        hinweis.setObjectName("kartenhinweis")
        hinweis.setWordWrap(True)
        rechte.feld(hinweis)
        feste_modelle = aw.feste_modelle(werte)
        for modell in aw.MODELLE:
            auswahl = QComboBox()
            titel = f"Vertrauensstufe {modell}"
            auswahl.setObjectName(aw.schluessel(modell))
            auswahl.setAccessibleName(titel)
            auswahl.setAccessibleDescription(beschreibung)
            auswahl.setToolTip(beschreibung)
            auswahl.addItems(aw.STUFEN)
            auswahl.setCurrentText(aw.stufe(werte, modell))
            auswahl.activated.connect(partial(self._vertrauen_gesetzt, modell, auswahl))
            rechte.zeile(titel, auswahl)
            schalter = UmbruchSchalter(fest_titel)
            schalter.setObjectName(f"{aw.schluessel(modell)}_fest")
            schalter.setAccessibleName(f"{modell}: {fest_titel}")
            schalter.setAccessibleDescription(fest_hinweis)
            schalter.setToolTip(fest_hinweis)
            schalter.setFocusPolicy(Qt.StrongFocus)
            schalter.setChecked(modell.casefold() in feste_modelle)
            schalter.clicked.connect(partial(self._vertrauen_fest_gesetzt, modell, schalter))
            rechte.feld(schalter)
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
        ordner_waehlen.setObjectName("nebenknopf")
        ordner_waehlen.setAccessibleName("Ordner der Freigabe wählen")
        ordner_waehlen.setAccessibleDescription(
            "Öffnet die Ordnerauswahl für die neue Freigabe"
        )
        ordner_waehlen.clicked.connect(self._freigabeordner_waehlen)
        gruppe.feld(ordner_waehlen)

        hinzufuegen = QPushButton("Hinzufügen")
        hinzufuegen.setObjectName("nebenknopf")
        hinzufuegen.setAccessibleName("Freigabe hinzufügen")
        hinzufuegen.setAccessibleDescription(
            "Nimmt den gewählten Ordner in die Freigabenliste auf"
        )
        hinzufuegen.clicked.connect(self._freigabe_hinzufuegen)
        gruppe.feld(hinzufuegen)

        entfernen = QPushButton("Entfernen")
        entfernen.setObjectName("nebenknopf")
        entfernen.setAccessibleName("Freigabe entfernen")
        entfernen.setAccessibleDescription(
            "Entfernt die in der Liste gewählte Freigabe"
        )
        entfernen.clicked.connect(self._freigabe_entfernen)
        gruppe.feld(entfernen)
        return {"freigaben": gruppe, "rechte": rechte, "ausfall": ausfall}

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

    def _vertrauen_gesetzt(self, modell: str, auswahl: QComboBox, index: int) -> None:
        neu = aw.STUFEN[index]
        if aw.stufe_setzen(modell, neu, self._werte_lesen, self._sichern):
            self.sprecher.sprich(f"Vertrauensstufe {modell}: {neu}.")
        else:
            auswahl.setCurrentText(aw.stufe(self._werte_lesen(), modell))

    def _vertrauen_fest_gesetzt(self, modell: str, schalter: QCheckBox, *_) -> None:
        # Zustand direkt vom Schalter lesen: PySide reicht das Signalargument
        # an partial() nicht zuverlaessig durch.
        an = schalter.isChecked()
        if aw.fest_setzen(modell, an, self._werte_lesen, self._sichern):
            self.sprecher.sprich(f"{schalter.accessibleName()}: {'an' if an else 'aus'}.")
        else:
            schalter.setChecked(modell.casefold() in aw.feste_modelle(self._werte_lesen()))
            self.sprecher.sprich("Die Einstellung ließ sich nicht speichern.")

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


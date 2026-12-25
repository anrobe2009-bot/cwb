"""
CWB - Code Workbench
Projektwahl: erste Ansicht beim Start und beim Wechsel mit F9.

Die Liste wird mit den Pfeiltasten bedient, jede Zeile wird beim Anwaehlen
angesagt; Eingabe oder Doppelklick oeffnet das Projekt.

Die Werkbank selbst kennt dieses Modul nicht: welche Klasse geoeffnet wird,
reicht der Aufrufer als `werkbank_klasse` herein. So bleibt die Projektwahl
unabhaengig von fenster.py, das beim Start als Hauptmodul laeuft.

Aussehen kommt vollstaendig aus stil.qss. Im Python steht keine Gestaltung.
"""

import logging
from pathlib import Path, PureWindowsPath

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QLabel, QLineEdit, QPushButton, QMessageBox,
    QFileDialog, QStackedWidget, QListWidget,
    QListWidgetItem,
    QMainWindow,
    QVBoxLayout,
    QWidget,
)

try:
    from .barrierefrei import nach_vorn
    from .dialog import rollbereich_fuer
    from .barrierefrei import AnsageBruecke
    from .vorlesen import einrichten as vorlesen_einrichten
    from .einzelstart import PROGRAMM
    from .grundlagen import (
        OFFENE_FENSTER,
        einstellungen_lesen,
        einstellungen_schreiben,
        fenster_geometrie_anwenden,
        stil_verzoegert,
    )
    from .pfade import LOG_DATEI, projektwurzel, projektwurzel_merken
    from .einstellungen import ClaudeAnmeldung, EinstellungenFenster
    from .sicherheit import ORDNER_AUSSCHLUSS, Projekt, projekte_finden
    from .sprache import Sprecher
except ImportError:
    from barrierefrei import nach_vorn
    from dialog import rollbereich_fuer
    from barrierefrei import AnsageBruecke
    from vorlesen import einrichten as vorlesen_einrichten
    from einzelstart import PROGRAMM
    from grundlagen import (
        OFFENE_FENSTER,
        einstellungen_lesen,
        einstellungen_schreiben,
        fenster_geometrie_anwenden,
        stil_verzoegert,
    )
    from pfade import LOG_DATEI, projektwurzel, projektwurzel_merken
    from einstellungen import ClaudeAnmeldung, EinstellungenFenster
    from sicherheit import ORDNER_AUSSCHLUSS, Projekt, projekte_finden
    from sprache import Sprecher

log = logging.getLogger("cwb.projektwahl")


def _bekannte_projekte():
    projekte = list(projekte_finden())
    bekannt = {p.pfad for p in projekte}
    standard = Path.home() / "CWB-Projekte"
    if standard != projektwurzel() and standard.is_dir():
        try:
            for ort in sorted(standard.iterdir(), key=lambda p: p.name.casefold()):
                if (ort.is_dir() and not ort.name.startswith(".")
                        and ort.name not in ORDNER_AUSSCHLUSS and ort.resolve() not in bekannt):
                    projekte.append(Projekt(ort.name, ort.resolve(), (ort / ".git").is_dir()))
                    bekannt.add(ort.resolve())
        except OSError:
            log.exception("CWB-Projekte nicht lesbar")
    for ort in _zuletzt(einstellungen_lesen()):
        if ort not in bekannt and ort.is_dir():
            projekte.append(Projekt(ort.name or str(ort), ort, (ort / ".git").is_dir()))
            bekannt.add(ort)
    return projekte


def _zuletzt(werte):
    liste = werte.get("zuletzt_geoeffnete_projekte")
    if not isinstance(liste, list):
        return []
    return [Path(p) for p in liste if isinstance(p, str) and Path(p).is_absolute()]


class ProjektListe(QListWidget):
    """Erste Ansicht: Projekt wählen. Jede Zeile wird beim Anwählen gesagt."""

    gewaehlt = Signal(object)

    def __init__(self, projekte: list[Projekt], sprecher: Sprecher):
        super().__init__()
        self.projekte = projekte
        self.sprecher = sprecher
        self.setObjectName("projektliste")
        self.setAccessibleName("Projektwahl")
        for projekt in projekte:
            eintrag = QListWidgetItem(f"{projekt.name} — {projekt.pfad}")
            eintrag.setData(Qt.UserRole, projekt)
            self.addItem(eintrag)
        self.itemDoubleClicked.connect(
            lambda eintrag: self.gewaehlt.emit(eintrag.data(Qt.UserRole))
        )
        if projekte:
            self.setCurrentRow(0)
        self.currentRowChanged.connect(self._angesagt)

    def _angesagt(self, zeile: int) -> None:
        if 0 <= zeile < len(self.projekte):
            self.sprecher.sprich(self.projekte[zeile].ansage())

    def keyPressEvent(self, ereignis) -> None:
        if ereignis.key() in (Qt.Key_Return, Qt.Key_Enter):
            eintrag = self.currentItem()
            if eintrag:
                self.gewaehlt.emit(eintrag.data(Qt.UserRole))
            return
        super().keyPressEvent(ereignis)


def programmstart(sprecher, werkbank_klasse, claude_fehlt: bool):
    sprecher.ansage_hook = AnsageBruecke(QApplication.instance()).senden
    vorlesen_einrichten()
    erststart = _ersteinrichtung_zeigen(sprecher, claude_fehlt)
    fenster = Start(sprecher, werkbank_klasse, automatisch=False)
    if not erststart and not claude_fehlt:
        _letztes_oeffnen(fenster)
    return fenster, erststart


def _letztes_oeffnen(fenster) -> None:
    """Beim Programmstart gleich das zuletzt benutzte Projekt öffnen (F9 zeigt die Liste)."""
    zuletzt = _zuletzt(einstellungen_lesen())
    if fenster.werkbank is not None or not zuletzt or not zuletzt[0].is_dir():
        return
    ziel = zuletzt[0].resolve()
    for projekt in fenster.projekte:
        if projekt.pfad.resolve() == ziel:
            fenster.projekt_oeffnen(projekt)
            return


def _ersteinrichtung_zeigen(sprecher, claude_fehlt: bool) -> bool:
    werte = einstellungen_lesen()
    if werte.get("ersteinrichtung_fertig", bool(werte)):
        return False
    dialog = ClaudeAnmeldung(sprecher, einstellungen_schreiben, claude_fehlt)
    try:
        QTimer.singleShot(0, lambda: nach_vorn(dialog))
        angemeldet = dialog.exec()
    finally:
        dialog.deleteLater()
    if not angemeldet and not einstellungen_schreiben(
            {"ersteinrichtung_fertig": False, "claude_anmeldung": "keine"}):
        sprecher.sprich("Die Ersteinrichtung konnte nicht gespeichert werden.")
    return True


class Start(QMainWindow):
    """Projektwahl, danach öffnet die Werkbank."""

    def __init__(self, sprecher: Sprecher, werkbank_klasse,
                 automatisch: bool = True):
        super().__init__()
        self.sprecher = sprecher
        self.werkbank_klasse = werkbank_klasse
        self.werkbank = None
        self.setWindowTitle(f"{PROGRAMM} — Projekt wählen")

        # Läuft schon eine Werkbank, wird sie nach vorn geholt und dieses
        # Startfenster verschwindet wieder.
        offen = [f for f in OFFENE_FENSTER if isinstance(f, werkbank_klasse)]
        if offen:
            vorhanden = offen[-1]
            vorhanden.raise_()
            vorhanden.activateWindow()
            QTimer.singleShot(0, self.close)
            return

        self._auswahl(_bekannte_projekte())
        self.setMinimumSize(320, 240)
        fenster_geometrie_anwenden(self)

    def _auswahl(self, projekte):
        self.projekte = projekte
        self.seiten = QStackedWidget()
        self.setCentralWidget(rollbereich_fuer(self.seiten))

        def seite():
            feld = QWidget()
            self.seiten.addWidget(feld)
            return QVBoxLayout(feld)

        def knopf(layout, text, aktion):
            taste = QPushButton(text)
            taste.setAccessibleName(text)
            taste.clicked.connect(aktion)
            layout.addWidget(taste)
            return taste

        auswahl = seite()
        self.vorhanden = knopf(auswahl, "Vorhandenes Projekt öffnen", self._liste_zeigen)
        self.neu = knopf(auswahl, "Neues Projekt anlegen", self._eingabe_zeigen)
        knopf(auswahl, "Überspringen / Einstellungen öffnen", self.einstellungen_oeffnen)

        oeffnen = seite()
        oeffnen.addWidget(QLabel("Mit Pfeiltasten wählen und Eingabe drücken."
                                  if projekte else "Keine Projekte bekannt."))
        self.liste = ProjektListe(projekte, self.sprecher)
        self.liste.gewaehlt.connect(self._oeffnen)
        oeffnen.addWidget(self.liste)
        self.liste.setVisible(bool(projekte))
        self.anderer = knopf(oeffnen, "Anderen Ordner wählen...", self._ordner_waehlen)
        knopf(oeffnen, "Zurück", self._zurueck)

        neu = seite()
        titel = "Name für dein erstes Projekt" if not projekte else "Name für dein neues Projekt"
        beschriftung = QLabel(titel)
        self.name = QLineEdit()
        self.name.setAccessibleName(titel)
        self.name.setAccessibleDescription("Eingabe legt das Projekt an. Escape führt zur Projektwahl.")
        beschriftung.setBuddy(self.name)
        self.name.returnPressed.connect(self._anlegen)
        neu.addWidget(beschriftung)
        neu.addWidget(self.name)
        self.ort = QLineEdit(str(Path.home() / "CWB-Projekte"))
        self.ort.setReadOnly(True)
        self.ort.setAccessibleName("Ort")
        neu.addWidget(QLabel("Ort"))
        neu.addWidget(self.ort)
        knopf(neu, "Ort wählen...", self._ort_waehlen)
        self.anlegen = knopf(neu, "Anlegen", self._anlegen)
        knopf(neu, "Zurück", self._zurueck)
        self.vorhanden.setFocus()

    def _liste_zeigen(self):
        self.seiten.setCurrentIndex(1)
        werte = einstellungen_lesen()
        zuletzt = _zuletzt(werte)
        for zeile, projekt in enumerate(self.projekte):
            if (projekt.pfad == zuletzt[0] if zuletzt else
                    projekt.name == werte.get("letztes_projekt")):
                self.liste.setCurrentRow(zeile)
                break
        (self.liste if self.projekte else self.anderer).setFocus()

    def _eingabe_zeigen(self):
        self.seiten.setCurrentIndex(2)
        self.name.setFocus()

    def _zurueck(self):
        taste = self.neu if self.seiten.currentIndex() == 2 else self.vorhanden
        self.seiten.setCurrentIndex(0)
        taste.setFocus()

    def _ordner_waehlen(self):
        pfad = QFileDialog.getExistingDirectory(self, "Vorhandenes Projekt öffnen", str(Path.home()))
        if pfad:
            ziel = Path(pfad).resolve()
            self._oeffnen(Projekt(ziel.name or str(ziel), ziel, (ziel / ".git").is_dir()))

    def _ort_waehlen(self):
        pfad = QFileDialog.getExistingDirectory(self, "Ort wählen", self.ort.text())
        if pfad:
            self.ort.setText(pfad)
            self.name.setFocus()

    def keyPressEvent(self, ereignis):
        if ereignis.key() == Qt.Key_Escape:
            if self.seiten.currentIndex():
                self._zurueck()
            else:
                self.einstellungen_oeffnen()
        else:
            super().keyPressEvent(ereignis)

    def einstellungen_oeffnen(self):
        EinstellungenFenster(self, self.sprecher, einstellungen_lesen,
                             einstellungen_schreiben).exec()
        projekte = _bekannte_projekte()
        if projekte != self.projekte:
            self._auswahl(projekte)
        else:
            self.vorhanden.setFocus()

    def _anlegen(self):
        name = self.name.text()
        try:
            if (not name or name != name.strip() or name.startswith(".") or name.endswith(".")
                    or name in ORDNER_AUSSCHLUSS or PureWindowsPath(name).is_reserved()
                    or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in name)):
                raise ValueError("Bitte gib einen gültigen Ordnernamen ohne Pfad an.")
            ziel = Path(self.ort.text()) / name
            try:
                ziel.mkdir(parents=True, exist_ok=False)
            except FileExistsError:
                if not ziel.is_dir():
                    raise ValueError("Eine Datei dieses Namens ist bereits vorhanden.")
                antwort = QMessageBox.question(
                    self, "Ordner bereits vorhanden",
                    f"Der Ordner {ziel} existiert bereits. Als vorhandenes Projekt öffnen?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if antwort == QMessageBox.Yes:
                    self._oeffnen(Projekt(name, ziel.resolve(), (ziel / ".git").is_dir()))
                else:
                    self.name.setFocus()
                    self.name.selectAll()
                return
            for ordner in ("wissen", ".cwb/bericht", ".cwb/protokoll", ".cwb/bilder"):
                (ziel / ordner).mkdir(parents=True)
            if projektwurzel() is None and ziel.parent == Path.home() / "CWB-Projekte":
                projektwurzel_merken(ziel.parent)
        except (OSError, ValueError) as fehler:
            QMessageBox.warning(self, "Projekt konnte nicht angelegt werden", str(fehler))
            self.name.setFocus()
            return
        self._oeffnen(Projekt(name, ziel.resolve()))

    def resizeEvent(self, ereignis) -> None:
        super().resizeEvent(ereignis)
        stil_verzoegert(self.width(), self.height())

    def projekt_oeffnen(self, projekt: Projekt) -> None:
        """Oeffnet `projekt` direkt, ohne die Liste zu zeigen - fuer den
        automatischen Projektwechsel im Leerlauf (core/fenster.py, Block 70,
        Teil C, `_auto_projekt_wechseln`)."""
        self._oeffnen(projekt)

    def _oeffnen(self, projekt: Projekt) -> None:
        if self.werkbank is not None:
            return
        try:
            self._werkbank_starten(projekt)
        except Exception as fehler:
            log.exception("Projekt konnte nicht geöffnet werden")
            self.werkbank = None
            self._auswahl(_bekannte_projekte())
            QMessageBox.critical(self, "Projekt konnte nicht geöffnet werden",
                                 f"{fehler}\nFehlerprotokoll: {LOG_DATEI}")

    def _werkbank_starten(self, projekt):
        self.sprecher.sprich(f"Öffne {projekt.name}.")
        werkbank = self.werkbank_klasse(projekt, self.sprecher)
        fenster_geometrie_anwenden(werkbank)
        werkbank.show()
        zuletzt = _zuletzt(einstellungen_lesen())
        pfade = [str(projekt.pfad)] + [str(p) for p in zuletzt if p != projekt.pfad]
        if not einstellungen_schreiben({"letztes_projekt": projekt.name,
                                       "zuletzt_geoeffnete_projekte": pfade[:30]}):
            QMessageBox.warning(self, "Projekt geöffnet", "Die Projektliste konnte nicht gespeichert werden.")
        self.werkbank = werkbank
        OFFENE_FENSTER.append(werkbank)
        self.hide()
        QTimer.singleShot(0, self.close)

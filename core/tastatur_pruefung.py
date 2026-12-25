"""
CWB - Code Workbench
Tastatur-Durchlauf: ist alles ohne Maus bedienbar?

Das Skript oeffnet Hauptfenster, Einstellungen (alle Bereiche), Ersteinrichtung,
Projektwahl und die Dialoge der Werkbank offscreen, mit leeren Testdaten in
einem temporaeren Ordner (HOME und XDG_* zeigen dorthin, es gibt keine
Zugangsdaten, kein Netz, keine Claude-Sitzung), und prueft:

  a) jedes bedienbare Widget ist mit Tab erreichbar, die Tab-Kette schliesst
     sich, nirgends haengt Tab fest (echte Tastendruecke);
  b) jede Mausfunktion hat einen Tastaturweg (statische Suche im Quelltext);
  c) Escape schliesst jeden Dialog, der Fokus kehrt zurueck, Pfeiltasten
     bewegen die Einstellungsliste, Kuerzel kollidieren nicht;
  d) jedes bedienbare Widget hat einen accessibleName und im Stylesheet
     einen Fokusrahmen.

Aufruf:  QT_QPA_PLATFORM=offscreen python core/tastatur_pruefung.py [--json]
Ausgabe: lesbarer Bericht, mit --json ein JSON-Objekt (fuer core/test_tastatur.py).
Rueckgabecode 0, wenn keine Luecke gefunden wurde, sonst 1.
"""

import ast
import json
import logging
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest import mock

WURZEL = Path(__file__).resolve().parent.parent
CORE = WURZEL / "core"

log = logging.getLogger("cwb.tastatur_pruefung")

# Eingabeelemente, die Tab immer erreichen muss.
SCHRITTE_GRENZE = 400

# Bare Tasten, die ein Fensterkuerzel dem fokussierten Element wegnimmt.
EMPFINDLICHE_TASTEN = {"Return", "Enter", "Space", "Esc", "Tab", "Backtab", "Backspace", "Del"}

# ---------------------------------------------------------------------------
# Umgebung
# ---------------------------------------------------------------------------

def _isolieren() -> Path:
    """Leitet alle Datenordner in ein temporaeres Verzeichnis um, BEVOR ein
    CWB-Modul geladen wird. So liest und schreibt der Durchlauf nie echte
    Einstellungen, Schluessel oder Datenbanken."""
    ordner = Path(tempfile.mkdtemp(prefix="cwb_tastatur_"))
    for name in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
                 "LOCALAPPDATA", "APPDATA", "USERPROFILE"):
        os.environ[name] = str(ordner)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    for name in list(os.environ):
        if "KEY" in name or "TOKEN" in name or "SECRET" in name:
            os.environ.pop(name, None)
    # Schlank hat auch projektlokale Daten. Nur Quelltext und Stile in die
    # Testkopie übernehmen, bevor das erste Anwendungsmodul importiert wird.
    global WURZEL, CORE
    ziel = ordner / "programm"
    for teil in ("core", "index", ""):
        (ziel / teil).mkdir(parents=True, exist_ok=True)
        for muster in (("*.py", "*.qss") if teil else ("*.qss", "*.css")):
            for datei in (WURZEL / teil).glob(muster):
                (ziel / teil / datei.name).write_bytes(datei.read_bytes())
    WURZEL, CORE = ziel, ziel / "core"
    return ordner


# ---------------------------------------------------------------------------
# Statische Pruefung (kein Qt noetig)
# ---------------------------------------------------------------------------

MAUS_METHODEN = {
    "mousePressEvent", "mouseReleaseEvent", "mouseDoubleClickEvent",
    "dragEnterEvent", "dragMoveEvent", "dropEvent", "contextMenuEvent",
}


def _quelldateien() -> list[Path]:
    return sorted(
        p for p in CORE.glob("*.py")
        if not p.name.startswith("test_") and p.name != Path(__file__).name
    )


def statische_pruefung() -> dict:
    """Sucht im Quelltext nach Funktionen, die nur mit der Maus erreichbar sein
    koennten, und prueft heuristisch, ob die Klasse auch Tasten behandelt.
    Gibt {"stellen": [...], "ohne_tastaturweg": [...]} zurueck."""
    stellen, ohne = [], []
    for datei in _quelldateien():
        try:
            text = datei.read_text(encoding="utf-8-sig")
            baum = ast.parse(text)
        except (OSError, SyntaxError) as fehler:
            log.error("Quelltext nicht lesbar %s: %s", datei, fehler)
            continue
        for knoten in ast.walk(baum):
            if not isinstance(knoten, ast.ClassDef):
                continue
            methoden = {m.name for m in knoten.body if isinstance(m, ast.FunctionDef)}
            maus = sorted(methoden & MAUS_METHODEN)
            if not maus:
                continue
            tasten = "keyPressEvent" in methoden
            eintrag = {"datei": datei.name, "klasse": knoten.name, "methoden": maus,
                       "tastaturweg": tasten}
            stellen.append(eintrag)
            if not tasten:
                ohne.append(eintrag)
        zeilen = text.splitlines()
        for nummer, zeile in enumerate(zeilen, start=1):
            if "MouseButton" in zeile and "def " not in zeile:
                stellen.append({"datei": datei.name, "zeile": nummer,
                                "art": "Mausknopf-Abfrage", "tastaturweg": None})
            if "customContextMenuRequested" in zeile and "connect" in zeile:
                # Tastaturweg: Menue-Taste oder Umschalt+F10 liefert Qt selbst
                # als Kontextmenue-Ereignis; der Handler muss dann ohne Klick
                # auf einen Eintrag zurechtkommen (siehe dynamische Pruefung).
                stellen.append({"datei": datei.name, "zeile": nummer,
                                "art": "Kontextmenue", "tastaturweg": None})
            if "itemDoubleClicked" in zeile and "connect" in zeile:
                hat = "keyPressEvent" in text or "itemActivated" in text
                eintrag = {"datei": datei.name, "zeile": nummer,
                           "art": "Doppelklick auf Listeneintrag", "tastaturweg": hat}
                stellen.append(eintrag)
                if not hat:
                    ohne.append(eintrag)
    return {"stellen": stellen, "ohne_tastaturweg": ohne}


def unumhuellte_dialoge() -> list[str]:
    """Jeder modale Dialog der Werkbank muss in `with fokus_zurueck():` laufen,
    damit der Fokus danach zum ausloesenden Element zurueckkehrt."""
    text = (CORE / "fenster.py").read_text(encoding="utf-8-sig").splitlines()
    ausnahmen = ("anwendung.exec()", "Ersteinrichtung(sprecher).exec()")
    offen = []
    for nummer, zeile in enumerate(text, start=1):
        s = zeile.strip()
        if ".exec()" not in s or s.startswith("#") or any(a in s for a in ausnahmen):
            continue
        if "menue.exec" in s or "QMenu" in s:
            continue
        davor = "\n".join(text[max(0, nummer - 4):nummer - 1])
        if "fokus_zurueck()" not in davor:
            offen.append(f"fenster.py:{nummer}: {s}")
    return offen


# ---------------------------------------------------------------------------
# Dynamische Pruefung (Qt)
# ---------------------------------------------------------------------------

class _Qt:
    """Haelt die Qt-Namen, die erst nach _isolieren() importiert werden."""


def _importe() -> None:
    sys.path[:0] = [str(WURZEL), str(CORE), str(WURZEL / "index")]
    from PySide6 import QtCore, QtGui, QtTest, QtWidgets
    _Qt.QtCore, _Qt.QtGui, _Qt.QtTest, _Qt.QtWidgets = QtCore, QtGui, QtTest, QtWidgets
    W = QtWidgets
    _Qt.BEDIENKLASSEN = (
        W.QAbstractButton, W.QComboBox, W.QLineEdit, W.QAbstractSpinBox, W.QSlider,
        W.QAbstractItemView, W.QTextEdit, W.QPlainTextEdit, W.QTabBar,
    )


def _intern(w) -> bool:
    """Innere Hilfswidgets von Qt (Drehfeld-Eingabe, Auswahlliste eines
    Auswahlfelds, Rollleisten) und Elemente mit Stellvertreter."""
    W = _Qt.QtWidgets
    if w.objectName().startswith("qt_"):
        return True
    eltern = w.parent()
    while eltern is not None:
        if type(eltern).__name__.startswith("QComboBoxPrivate"):
            return True
        eltern = eltern.parent()
    if isinstance(w, W.QLineEdit) and isinstance(w.parent(), (W.QAbstractSpinBox, W.QComboBox)):
        return True
    return False


def _eigen_klickbar(w) -> bool:
    for klasse in type(w).__mro__:
        if klasse is object or klasse.__module__.split(".")[0] in ("PySide6", "shiboken6"):
            continue
        if {"mousePressEvent", "mouseReleaseEvent", "mouseDoubleClickEvent"} & set(vars(klasse)):
            return True
    return hasattr(w, "geklickt")


def bedienbare(fenster) -> list:
    """Alle bedienbaren, sichtbaren, aktiven Widgets unterhalb von `fenster`."""
    W = _Qt.QtWidgets
    gefunden = []
    for w in fenster.findChildren(W.QWidget):
        if _intern(w) or not w.isVisibleTo(fenster) or not w.isEnabled():
            continue
        if isinstance(w, _Qt.BEDIENKLASSEN) or _eigen_klickbar(w):
            gefunden.append(w)
    if isinstance(fenster, _Qt.BEDIENKLASSEN):
        gefunden.append(fenster)
    return gefunden


def _kennung(w) -> str:
    return f"{type(w).__name__}#{w.objectName() or '-'} „{w.accessibleName()}“"


def _fokussieren(app, fenster, ziel=None) -> None:
    fenster.show()
    fenster.activateWindow()
    app.processEvents()
    if ziel is not None:
        ziel.setFocus()
        app.processEvents()


def tab_lauf(app, fenster, start) -> dict:
    """Druckt wiederholt Tab (echte Tastendruecke) und sammelt die Stationen.
    Gibt besucht, geschlossen (Kette kehrt zum Start zurueck) und falle zurueck."""
    QApplication, QTest, Qt = _Qt.QtWidgets.QApplication, _Qt.QtTest.QTest, _Qt.QtCore.Qt
    _fokussieren(app, fenster, start)
    besucht, geschlossen, falle = [start], False, None
    for _ in range(SCHRITTE_GRENZE):
        aktuell = QApplication.focusWidget()
        if aktuell is None:
            falle = "Fokus verloren"
            break
        QTest.keyClick(aktuell, Qt.Key_Tab)
        app.processEvents()
        neu = QApplication.focusWidget()
        if neu is aktuell:
            falle = f"Tab kommt in {_kennung(aktuell)} nicht weiter"
            break
        if neu is start:
            geschlossen = True
            break
        besucht.append(neu)
    else:
        falle = f"Tab-Kette schliesst sich nicht nach {SCHRITTE_GRENZE} Schritten"
    if geschlossen:
        for erwartet in reversed(besucht):
            QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab, Qt.ShiftModifier)
            app.processEvents()
            if QApplication.focusWidget() is not erwartet:
                falle = f"Umschalt+Tab erreicht {_kennung(erwartet)} nicht"
                break
    return {"besucht": besucht, "geschlossen": geschlossen, "falle": falle}


# Fokusrahmen und grosse Bedienelemente brauchen mindestens 3:1, Text 4,5:1
# (WCAG 2.1, Erfolgskriterien 1.4.3 und 1.4.11).
KONTRAST_TEXT = 4.5
KONTRAST_BEDIENELEMENT = 3.0


def kontrast(vordergrund: str, hintergrund: str) -> float:
    """WCAG-Kontrast zweier sRGB-Farben im Format #rrggbb."""
    def helligkeit(farbe):
        def kanal(wert):
            x = wert / 255
            return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
        r, g, b = map(kanal, bytes.fromhex(farbe.removeprefix("#")))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    dunkel, hell = sorted((helligkeit(vordergrund), helligkeit(hintergrund)))
    return (hell + 0.05) / (dunkel + 0.05)


def _fokus_regeln(app_text: str) -> list[tuple[str, str]]:
    """(Klasse, Objektname) aller Selektoren mit :focus aus dem Stylesheet."""
    regeln = []
    for treffer in re.finditer(r"([^{}]+)\{", re.sub(r"/\*.*?\*/", "", app_text, flags=re.S)):
        for selektor in treffer.group(1).split(","):
            if ":focus" not in selektor:
                continue
            letzter = re.split(r"[\s>]+", selektor.strip())[-1]
            letzter = re.sub(r"\[[^\]]*\]", "", letzter)
            letzter = re.sub(r":[\w-]+", "", letzter)
            klasse, _, name = letzter.partition("#")
            regeln.append((klasse, name))
    return regeln


def hat_fokusrahmen(w, regeln) -> bool:
    namen = {k.__name__ for k in type(w).__mro__}
    eigene = _fokus_regeln((w.styleSheet() or "") + (w.window().styleSheet() or ""))
    for klasse, name in list(regeln) + eigene:
        if name and name != w.objectName():
            continue
        if klasse and klasse not in namen:
            continue
        if not klasse and not name:
            continue
        return True
    return False


def _radio_in_gruppe(w) -> bool:
    """Zu einer exklusiven Gruppe gehoerende Radioknoepfe haben nur einen
    Tab-Stopp (den gewaehlten); die uebrigen erreichen Pfeiltasten."""
    W = _Qt.QtWidgets
    if not (isinstance(w, W.QRadioButton) and w.autoExclusive()):
        return False
    geschwister = [k for k in w.parentWidget().findChildren(W.QRadioButton)
                   if k is not w and k.autoExclusive()]
    return any(k.focusPolicy() & _Qt.QtCore.Qt.TabFocus for k in geschwister)


def kuerzel_sammeln(fenster) -> list[dict]:
    QtGui = _Qt.QtGui
    liste = []
    for k in fenster.findChildren(QtGui.QShortcut):
        liste.append({"taste": k.key().toString(), "kontext": int(k.context().value),
                      "quelle": k.parent().objectName() or type(k.parent()).__name__,
                      "aktiv": k.isEnabled()})
    for a in fenster.findChildren(QtGui.QAction):
        for folge in a.shortcuts():
            liste.append({"taste": folge.toString(), "kontext": int(a.shortcutContext().value),
                          "quelle": a.text() or a.objectName(), "aktiv": a.isEnabled()})
    return liste


def kuerzel_pruefen(fenster) -> dict:
    liste = [k for k in kuerzel_sammeln(fenster) if k["aktiv"]]
    gruppen: dict[tuple, list] = {}
    for k in liste:
        schluessel = (k["taste"], k["kontext"] if k["kontext"] != 0 else k["quelle"])
        gruppen.setdefault(schluessel, []).append(k["quelle"])
    doppelt = [f"{t}: {', '.join(q)}" for (t, _), q in gruppen.items() if len(q) > 1]
    empfindlich = sorted({k["taste"] for k in liste if k["taste"] in EMPFINDLICHE_TASTEN})
    return {"anzahl": len(liste), "doppelt": doppelt, "empfindlich": empfindlich}


def fenster_pruefen(app, name: str, fenster, start, regeln, *, reiter=None) -> dict:
    """Die Pruefungen a) und d) fuer ein Fenster. `reiter` ist eine Liste von
    Funktionen, die nacheinander eine andere Seite einblenden."""
    seiten = reiter or [lambda: None]
    bericht = {"fenster": name, "ohne_tab": [], "unerreichbar": [], "falle": [],
               "offene_kette": [], "ohne_name": [], "ohne_fokusrahmen": [],
               "bedienbar": 0, "kuerzel": None}
    gesehen: set[int] = set()
    for seite in seiten:
        seite()
        _fokussieren(_Qt.app, fenster)
        elemente = bedienbare(fenster)
        lauf = tab_lauf(app, fenster, start() if callable(start) else start)
        erreicht = {id(w) for w in lauf["besucht"]}
        if lauf["falle"]:
            bericht["falle"].append(lauf["falle"])
        if not lauf["geschlossen"] and not lauf["falle"]:
            bericht["offene_kette"].append(name)
        mit_tab = [w for w in elemente if w.focusPolicy() & _Qt.QtCore.Qt.TabFocus]
        if lauf["falle"] and len(mit_tab) < 2 and lauf["falle"].startswith("Tab kommt"):
            # Nur ein einziges Element hat Tab-Fokus: dass Tab nicht weiterkommt,
            # ist dann keine Falle (Escape oder die Fensterschliessung bleiben).
            bericht["falle"].remove(lauf["falle"])
        for w in elemente:
            if id(w) in gesehen:
                continue
            gesehen.add(id(w))
            bericht["bedienbar"] += 1
            if not (w.focusPolicy() & _Qt.QtCore.Qt.TabFocus):
                if _radio_in_gruppe(w):
                    continue  # Auswahlgruppe: ein Tab-Stopp, Pfeiltasten wechseln
                bericht["ohne_tab"].append(_kennung(w))
            elif id(w) not in erreicht:
                bericht["unerreichbar"].append(_kennung(w))
            if not w.accessibleName().strip():
                bericht["ohne_name"].append(_kennung(w))
            if not hat_fokusrahmen(w, regeln):
                bericht["ohne_fokusrahmen"].append(_kennung(w))
    bericht["kuerzel"] = kuerzel_pruefen(fenster)
    for schluessel in ("ohne_tab", "unerreichbar", "ohne_name", "ohne_fokusrahmen"):
        bericht[schluessel] = sorted(set(bericht[schluessel]))
    return bericht


def knoepfe_pruefen(app, bank) -> dict:
    """Jeder sichtbare Knopf im Hauptfenster: per Tab erreichbar, in der
    Reihenfolge von oben links, mit Eingabe- und Leertaste ausloesbar."""
    W, QTest, Qt = _Qt.QtWidgets, _Qt.QtTest.QTest, _Qt.QtCore.Qt
    knoepfe = [w for w in bank.findChildren(W.QWidget)
               if (isinstance(w, W.QAbstractButton) or getattr(w, "ist_schalter", False))
               and w.isVisibleTo(bank) and w.isEnabledTo(bank)]
    besucht = tab_lauf(app, bank, bank.pauseknopf)["besucht"]
    fehler, davor = [], None
    for w in besucht:
        oben = w.mapTo(bank, _Qt.QtCore.QPoint(0, 0))
        jetzt = (oben.y(), oben.y() + w.height(), oben.x(), _kennung(w))
        if davor and not (jetzt[0] >= (davor[0] + davor[1]) / 2 or
                          (jetzt[1] > davor[0] and jetzt[2] > davor[2])):
            fehler.append(f"Reihenfolge: {jetzt[3]} folgt auf {davor[3]}")
        davor = jetzt
    fehler += [f"Per Tab nicht erreicht: {_kennung(w)}" for w in knoepfe if w not in besucht]
    for w in knoepfe:
        signal = w.geklickt if getattr(w, "ist_schalter", False) else w.clicked
        try:
            signal.disconnect()  # keine echte Wirkung ausloesen
        except (RuntimeError, TypeError):
            pass
        treffer = []
        signal.connect(lambda *_: treffer.append(1))
        for name, taste in (("Eingabe", Qt.Key_Return), ("Leertaste", Qt.Key_Space)):
            vorher = len(treffer)
            w.setFocus()
            QTest.keyClick(w, taste)
            app.processEvents()
            if len(treffer) != vorher + 1:
                fehler.append(f"{name} loest nicht aus: {_kennung(w)}")
    return {"anzahl": len(knoepfe), "fehler": fehler}


def escape_schliesst(app, name: str, dialog) -> str | None:
    """Gibt einen Fehlertext zurueck, wenn Escape den Dialog nicht schliesst."""
    QTest, Qt = _Qt.QtTest.QTest, _Qt.QtCore.Qt
    dialog.show()
    dialog.activateWindow()
    app.processEvents()
    QTest.keyClick(dialog, Qt.Key_Escape)
    app.processEvents()
    return None if not dialog.isVisible() else f"{name}: Escape schliesst nicht"


def fokus_rueckkehr(app, bank, name: str, bauen) -> str | None:
    """Oeffnet den Dialog modal aus dem Hauptfenster, drueckt Escape und
    prueft, dass der Fokus am ausloesenden Element ankommt."""
    from core import fenster as fenstermodul
    QTimer, QTest, Qt, QApplication = (_Qt.QtCore.QTimer, _Qt.QtTest.QTest, _Qt.QtCore.Qt,
                                       _Qt.QtWidgets.QApplication)
    ausloeser = bank.senden
    _fokussieren(app, bank, ausloeser)
    dialog = bauen()

    def schliessen():
        aktiv = QApplication.activeModalWidget() or dialog
        QTest.keyClick(aktiv, Qt.Key_Escape)

    QTimer.singleShot(150, schliessen)
    QTimer.singleShot(2500, dialog.reject)  # Notausgang gegen Haengen
    with fenstermodul.fokus_zurueck():
        dialog.exec()
    app.processEvents()
    bank.activateWindow()
    app.processEvents()
    if bank.focusWidget() is not ausloeser:
        return f"{name}: Fokus kehrt nicht zum ausloesenden Element zurueck"
    return None


def pfeiltasten_reiter(app, dialog) -> str | None:
    QTest, Qt = _Qt.QtTest.QTest, _Qt.QtCore.Qt
    leiste = dialog.reiter.tabBar()
    dialog.reiter.setCurrentIndex(0)
    _fokussieren(app, dialog, leiste)
    QTest.keyClick(leiste, Qt.Key_Right)
    weiter = dialog.reiter.currentIndex()
    QTest.keyClick(leiste, Qt.Key_Left)
    if weiter != 1 or dialog.reiter.currentIndex() != 0:
        return "Reiter der Einstellungen reagieren nicht auf Pfeiltasten"
    return None


def kontextmenue_per_tastatur(app, liste) -> list[str]:
    """Menue-Taste und Umschalt+F10 muessen das Kontextmenue oeffnen."""
    QTest, Qt = _Qt.QtTest.QTest, _Qt.QtCore.Qt
    from core import fenster as fenstermodul
    fehler = []
    liste.parentWidget().show()
    liste.setFocus()
    app.processEvents()
    # QMenu wird ersetzt: ein echtes Menue wuerde den Durchlauf anhalten.
    with mock.patch.object(fenstermodul, "QMenu") as menue_klasse:
        menue = menue_klasse.return_value
        for taste, mod, name in ((Qt.Key_Menu, Qt.NoModifier, "Menütaste"),
                                 (Qt.Key_F10, Qt.ShiftModifier, "Umschalt+F10")):
            davor = menue.exec.call_count
            QTest.keyClick(liste, taste, mod)
            app.processEvents()
            if menue.exec.call_count == davor:
                fehler.append(f"Kontextmenü der Warteschlange: {name} öffnet es nicht")
    return fehler


def _sprecher_attrappe():
    s = mock.MagicMock()
    s.stufe, s.weg, s.stimme, s.tempo, s.modus = 1, "edge", "de-DE-KatjaNeural", 0, "automatisch"
    s.screenreader_stand.return_value = (False, False)
    return s


def dynamische_pruefung() -> dict:
    """Baut alle Fenster, laeuft sie durch und sammelt den Bericht."""
    _importe()
    W, QtCore = _Qt.QtWidgets, _Qt.QtCore
    from core import ersteinrichtung, fenster, grundlagen, projektwahl
    from core.einstellungen import EinstellungenFenster
    from core.sicherheit import Projekt
    from core import eingabetaste

    app = W.QApplication.instance() or W.QApplication([])
    eingabetaste.einrichten(app)
    _Qt.app = app
    stil_text = grundlagen.STIL_DATEI.read_text(encoding="utf-8") \
        if grundlagen.STIL_DATEI.exists() else ""
    regeln = _fokus_regeln(stil_text)

    berichte, probleme = [], []
    projektordner = Path(os.environ["HOME"]) / "projekte" / "testprojekt"
    projektordner.mkdir(parents=True, exist_ok=True)

    # Alles Modale und alles mit Wirkung nach aussen ist ausgeschaltet.
    with mock.patch.object(fenster, "einstellungen_lesen", return_value={}), \
            mock.patch.object(fenster.Werkbank, "_hintergrund_aktualisieren"), \
            mock.patch.object(fenster, "stil_verzoegert", mock.Mock()), \
            mock.patch.object(W.QFileDialog, "getExistingDirectory", return_value=""), \
            mock.patch.object(W.QFileDialog, "getOpenFileName", return_value=("", "")), \
            mock.patch.object(W.QFileDialog, "getOpenFileNames", return_value=([], "")), \
            mock.patch.object(ersteinrichtung, "projektwurzel_merken", mock.Mock()), \
            mock.patch.object(ersteinrichtung, "skill_ordner_merken", mock.Mock()):

        # -- Hauptfenster ---------------------------------------------------
        bank = fenster.Werkbank.__new__(fenster.Werkbank)
        W.QMainWindow.__init__(bank)
        bank._schrift_ausgang = []
        bank.sprecher = _sprecher_attrappe()
        bank._bericht_nachlegen = mock.Mock()
        bank._verlauf_waechst = False
        bank.frage_offen = False
        bank._warteschlange_pausiert = False
        bank._aufbauen()
        bank._sanduhr_uhr.stop()
        bank._hintergrund_uhr.stop()
        bank._tasten()
        bank._pauseknopf_anzeigen()
        bank.resize(1100, 800)
        for name in list(fenster.KACHELN_SCHALTBAR):
            bank.kacheln.kachel_zeigen(name, True)
        bank._vormerkung_zeigen(True)
        berichte.append(fenster_pruefen(app, "Hauptfenster", bank, lambda: bank.eingabe, regeln))
        oben_nach_unten = knoepfe_pruefen(app, bank)

        # -- Dialoge der Werkbank ------------------------------------------
        warteschlange = [("Test", [], None, None, None, None, None, "tastatur",
                          fenster.datetime.now(), False, None)]
        wsf = fenster.WarteschlangenFenster(list(warteschlange), bank)
        berichte.append(fenster_pruefen(app, "Warteschlange verwalten", wsf,
                                        lambda: wsf.liste, regeln))
        probleme += kontextmenue_per_tastatur(app, wsf.liste)
        details = {"grundwert": 5, "schnitt": 3.5, "auftraege": 6, "gespart_zugriffe": 4,
                   "gespart_tokens": 100, "text_kurz": "Effizienz 63 %", "hinweis": "Test"}
        sef = fenster.SuchEffizienzFenster(details, bank)
        berichte.append(fenster_pruefen(app, "Such-Effizienz", sef, lambda: sef.findChild(
            W.QPushButton), regeln))
        bruecke = fenster.BrueckeAusFrage(bank)
        berichte.append(fenster_pruefen(app, "Brücke ausschalten", bruecke,
                                        lambda: bruecke.nein, regeln))

        # -- Einstellungen, alle Bereiche ------------------------------------
        speicher: dict = {}
        einst = EinstellungenFenster(bank, _sprecher_attrappe(), lambda: dict(speicher),
                                     lambda werte: speicher.update(werte) or True,
                                     projektordner, pausetaste_status={})
        einst.resize(1100, 800)
        seiten = [lambda i=i: einst.reiter.setCurrentIndex(i)
                  for i in range(einst.reiter.count())]
        berichte.append(fenster_pruefen(app, "Einstellungen (alle Bereiche)", einst,
                                        einst.focusWidget, regeln, reiter=seiten))
        fehler = pfeiltasten_reiter(app, einst)
        if fehler:
            probleme.append(fehler)

        # -- Ersteinrichtung ------------------------------------------------
        ersteinr = ersteinrichtung.Ersteinrichtung(_sprecher_attrappe())
        berichte.append(fenster_pruefen(app, "Ersteinrichtung", ersteinr,
                                        lambda: ersteinr.wurzel.feld, regeln))

        # -- Projektwahl ----------------------------------------------------
        projekte = [Projekt("alpha", projektordner), Projekt("beta", projektordner)]
        with mock.patch.object(projektwahl, "projekte_finden", return_value=projekte):
            start = projektwahl.Start(_sprecher_attrappe(), fenster.Werkbank, automatisch=False)
        berichte.append(fenster_pruefen(
            app, "Projektwahl", start,
            lambda: (start.vorhanden, start.liste, start.name)[start.seiten.currentIndex()],
            regeln, reiter=[lambda: None, start._liste_zeigen, start._eingabe_zeigen]))

        # -- Escape und Fokus-Rueckkehr ------------------------------------
        for name, dialog in (
            ("Warteschlange verwalten", fenster.WarteschlangenFenster(list(warteschlange), bank)),
            ("Such-Effizienz", fenster.SuchEffizienzFenster(details, bank)),
            ("Brücke ausschalten", fenster.BrueckeAusFrage(bank)),
            ("Einstellungen", EinstellungenFenster(bank, _sprecher_attrappe(), lambda: {},
                                                   lambda werte: True, projektordner)),
            ("Ersteinrichtung", ersteinrichtung.Ersteinrichtung(_sprecher_attrappe())),
        ):
            fehler = escape_schliesst(app, name, dialog)
            if fehler:
                probleme.append(fehler)
        for name, bauen in (
            ("Warteschlange verwalten", lambda: fenster.WarteschlangenFenster(
                list(warteschlange), bank)),
            ("Such-Effizienz", lambda: fenster.SuchEffizienzFenster(details, bank)),
            ("Brücke ausschalten", lambda: fenster.BrueckeAusFrage(bank)),
            ("Einstellungen", lambda: EinstellungenFenster(
                bank, _sprecher_attrappe(), lambda: {}, lambda werte: True, projektordner)),
        ):
            fehler = fokus_rueckkehr(app, bank, name, bauen)
            if fehler:
                probleme.append(fehler)

        # -- Eingabetaste/Leertaste auf Kacheln und Statusfeldern -----------
        probleme += tasten_auf_eigenen_elementen(app, bank)

        bank.hide()

    return {"berichte": berichte, "probleme": probleme, "knoepfe": oben_nach_unten,
            "unumhuellte_dialoge": unumhuellte_dialoge()}


def tasten_auf_eigenen_elementen(app, bank) -> list[str]:
    """Eingabe- und Leertaste muessen jede Kachel und jedes klickbare Feld
    ausloesen - auch ueber das Fensterkuerzel "Return" hinweg."""
    QTest, Qt = _Qt.QtTest.QTest, _Qt.QtCore.Qt
    fehler = []
    ziele = list(bank.kacheln.kacheln) + [
        bank.ausgabekopf.bruecke_anzeige, bank.ausgabekopf.leitstand_anzeige,
        bank.ausgabekopf.warteanzeige, bank.ausgabekopf.such_effizienz, bank.kopieren,
        bank.senden, bank.pauseknopf, bank.hintergrundanzeige, bank.kontingent_entsperren,
    ]
    _fokussieren(app, bank)
    for w in ziele:
        if not w.isVisibleTo(bank):
            continue
        signal = w.clicked if hasattr(w, "clicked") else w.geklickt
        # Die echten Ziele (Neustart, Not-Aus, Dialoge ...) duerfen hier nie
        # laufen: alle bisherigen Verbindungen werden gekappt, gezaehlt wird
        # nur noch das Signal selbst. Die Werkbank wird danach verworfen.
        try:
            signal.disconnect()
        except (RuntimeError, TypeError) as fehler_beim_trennen:
            raise RuntimeError(f"Signal von {_kennung(w)} nicht getrennt") from fehler_beim_trennen
        zaehler = []
        signal.connect(lambda *_: zaehler.append(1))
        for taste in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            davor = len(zaehler)
            w.setFocus()
            app.processEvents()
            QTest.keyClick(w, taste)
            app.processEvents()
            if len(zaehler) != davor + 1:
                fehler.append(f"{_kennung(w)}: Taste {taste.name} löst nicht genau einmal aus")
    return fehler


# ---------------------------------------------------------------------------
# Bericht
# ---------------------------------------------------------------------------

def gesamt_bericht() -> dict:
    ergebnis = {"statisch": statische_pruefung()}
    ergebnis["dynamisch"] = dynamische_pruefung()
    luecken = []
    for b in ergebnis["dynamisch"]["berichte"]:
        for schluessel, text in (("ohne_tab", "ohne Tab-Fokus"), ("unerreichbar", "per Tab unerreichbar"),
                                 ("falle", "Tastaturfalle"), ("offene_kette", "Tab-Kette offen"),
                                 ("ohne_name", "ohne accessibleName"),
                                 ("ohne_fokusrahmen", "ohne Fokusrahmen im Stylesheet")):
            luecken += [f"{b['fenster']}: {text}: {eintrag}" for eintrag in b[schluessel]]
        luecken += [f"{b['fenster']}: doppeltes Kürzel {d}" for d in b["kuerzel"]["doppelt"]]
    luecken += ergebnis["dynamisch"]["probleme"]
    luecken += [f"Dialog ohne Fokusrückgabe: {z}" for z in ergebnis["dynamisch"]["unumhuellte_dialoge"]]
    luecken += [f"Mausfunktion ohne Tastaturweg: {e}" for e in ergebnis["statisch"]["ohne_tastaturweg"]]
    ergebnis["luecken"] = luecken
    return ergebnis


def main(argv: list[str]) -> int:
    ordner = _isolieren()
    logging.basicConfig(level=logging.ERROR)
    if "--haengt" in argv:
        # Zeigt bei einem Haenger, wo der Durchlauf steht, und beendet ihn.
        import faulthandler
        faulthandler.dump_traceback_later(60, exit=True)
    try:
        ergebnis = gesamt_bericht()
    except Exception:
        log.exception("Tastatur-Durchlauf abgebrochen")
        raise
    finally:
        import shutil
        shutil.rmtree(ordner, ignore_errors=True)
    if "--json" in argv:
        print("JSON-ANFANG")
        print(json.dumps(ergebnis, ensure_ascii=False, default=str))
        return 0 if not ergebnis["luecken"] else 1
    for b in ergebnis["dynamisch"]["berichte"]:
        k = b["kuerzel"]
        print(f"{b['fenster']}: {b['bedienbar']} bedienbare Elemente, {k['anzahl']} Kürzel")
        if k["empfindlich"]:
            print(f"   Hinweis: Fensterkürzel auf Tasten, die Elemente brauchen: {k['empfindlich']}")
    print(f"Mausfunktionen im Quelltext: {len(ergebnis['statisch']['stellen'])}")
    for s in ergebnis["statisch"]["stellen"]:
        print("   ", s)
    print(f"Lücken: {len(ergebnis['luecken'])}")
    for eintrag in ergebnis["luecken"]:
        print(" -", eintrag)
    return 0 if not ergebnis["luecken"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

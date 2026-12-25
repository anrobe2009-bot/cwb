"""
CWB - Code Workbench
Hilfen fuer Screenreader (NVDA unter Windows, Orca unter Linux) und reine
Tastaturbedienung: Barrierefreiheits-Ereignisse, Tab-Reihenfolge.

Nichts hier darf den Start oder die Bedienung gefaehrden: jede Funktion faengt
ihre Fehler selbst, schreibt sie ins Log und tut dann nichts.
"""

import logging
import sys

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAccessible, QAccessibleActionInterface, QAccessibleEvent
from PySide6.QtWidgets import QAccessibleWidget, QApplication, QWidget
from shiboken6 import isValid

log = logging.getLogger("cwb.barrierefrei")


def _melden(widget, ereignis) -> None:
    try:
        if widget is None:
            return
        QAccessible.updateAccessibility(QAccessibleEvent(widget, ereignis))
    except Exception as fehler:  # noqa: BLE001
        log.warning("Barrierefreiheits-Ereignis nicht gesendet: %s", fehler)


def name_setzen(widget, text: str) -> None:
    """Setzt den Namen und meldet die Aenderung, wenn sie echt ist."""
    try:
        if widget.accessibleName() == text:
            return
        widget.setAccessibleName(text)
        _melden(widget, QAccessible.Event.NameChanged)
    except Exception as fehler:  # noqa: BLE001
        log.warning("Name nicht gesetzt: %s", fehler)


def beschreibung_setzen(widget, text: str) -> None:
    """Setzt die Beschreibung und meldet die Aenderung, wenn sie echt ist.
    Fuer die Statusfelder, deren Zustand sich zur Laufzeit aendert."""
    try:
        if widget.accessibleDescription() == text:
            return
        widget.setAccessibleDescription(text)
        _melden(widget, QAccessible.Event.DescriptionChanged)
    except Exception as fehler:  # noqa: BLE001
        log.warning("Beschreibung nicht gesetzt: %s", fehler)


def ansage_senden(widget, text: str) -> bool:
    """Schickt eine Ansage an den Screenreader (Orca, NVDA lesen sie als
    Hinweis vor). Gibt an, ob das Ereignis gebaut werden konnte; ob ein
    Screenreader es auch vorliest, ist damit nicht gesagt."""
    try:
        from PySide6.QtGui import QAccessibleAnnouncementEvent
    except ImportError:
        return False
    try:
        if widget is None or not text:
            return False
        ereignis = QAccessibleAnnouncementEvent(widget, text)
        ereignis.setPoliteness(QAccessible.AnnouncementPoliteness.Assertive)
        QAccessible.updateAccessibility(ereignis)
        return True
    except Exception as fehler:  # noqa: BLE001
        log.warning("Ansage nicht gesendet: %s", fehler)
        return False


class AnsageBruecke(QObject):
    """Bringt Meldungen aus jedem Faden in den Oberflächenfaden und sendet sie
    über das gerade aktive Fenster an den Screenreader."""

    ansage_da = Signal(str)

    def __init__(self, eltern=None):
        super().__init__(eltern)
        self.ansage_da.connect(self._senden)

    def senden(self, text: str) -> None:
        self.ansage_da.emit(text)

    def _senden(self, text: str) -> None:
        ziel = QApplication.activeWindow() or next(
            (w for w in QApplication.topLevelWidgets() if w.isVisible()), None)
        if not ansage_senden(ziel, text):
            log.warning("Ansage an den Screenreader nicht möglich")


def ist_fokussierbar(widget: QWidget) -> bool:
    """Kommt das Widget per Tabulator dran? Innere Hilfswidgets von Qt (zum
    Beispiel das Eingabefeld eines Drehfelds) zaehlen nicht."""
    if widget.focusPolicy() not in (Qt.StrongFocus, Qt.TabFocus):
        return False
    if widget.objectName().startswith("qt_"):
        return False
    return widget.isEnabledTo(widget.window())


def nach_vorn(fenster) -> None:
    """Holt das eigene Fenster in den Vordergrund und setzt den Fokus auf ein
    Bedienelement. Windows laesst ein frisch gestartetes Programm sonst oft im
    Hintergrund: die Maus geht, Tastatur und Screenreader bleiben draussen."""
    try:
        if fenster is None or not isValid(fenster) or not fenster.isVisible():
            return
        fenster.raise_()
        fenster.activateWindow()
        if sys.platform == "win32":
            try:
                from .zielfenster import eigenes_fenster_nach_vorn
            except ImportError:
                from zielfenster import eigenes_fenster_nach_vorn
            if not eigenes_fenster_nach_vorn(int(fenster.winId())):
                log.warning("Windows hat das CWB-Fenster nicht nach vorn gelassen")
        ziel = fenster.focusWidget()
        if ziel is None:
            kandidat = fenster.nextInFocusChain()
            while kandidat is not None and kandidat is not fenster:
                if kandidat.isVisibleTo(fenster) and ist_fokussierbar(kandidat):
                    ziel = kandidat
                    break
                kandidat = kandidat.nextInFocusChain()
        if ziel is not None:
            ziel.setFocus(Qt.ActiveWindowFocusReason)
    except Exception as fehler:  # noqa: BLE001
        log.warning("Fenster nicht aktiviert: %s", fehler)


class _SchalterSchnittstelle(QAccessibleWidget):
    """Anklickbares Textfeld: fuer den Screenreader ein Schalter."""

    def __init__(self, widget):
        super().__init__(widget, QAccessible.Role.Button)

    def text(self, art):
        inhalt = super().text(art)
        if not inhalt and art == QAccessible.Text.Name:
            return self.widget().text()
        return inhalt

    def actionNames(self):
        return [QAccessibleActionInterface.pressAction()]

    def doAction(self, name):
        if name == QAccessibleActionInterface.pressAction():
            self.widget().geklickt.emit()


_schnittstellen: list = []


def _schalter_fabrik(_klasse, objekt):
    if isinstance(objekt, QWidget) and getattr(objekt, "ist_schalter", False):
        schnittstelle = _SchalterSchnittstelle(objekt)
        _schnittstellen.append(schnittstelle)
        return schnittstelle
    return None


def schalter_rolle_anmelden() -> None:
    """Vor dem Anlegen der Fenster aufrufen. Mehrfach ist unschaedlich."""
    try:
        QAccessible.installFactory(_schalter_fabrik)
    except Exception as fehler:  # noqa: BLE001
        log.warning("Schalter-Rolle nicht angemeldet: %s", fehler)


def tab_reihenfolge_setzen(widgets: list) -> list:
    """Legt die Tab-Reihenfolge lueckenlos in der gegebenen Reihenfolge fest.
    Eintraege, die es nicht gibt (None), werden uebergangen. Gibt die Liste
    der tatsaechlich verketteten Widgets zurueck."""
    kette = [w for w in widgets if w is not None]
    try:
        for davor, danach in zip(kette, kette[1:]):
            QWidget.setTabOrder(davor, danach)
    except Exception as fehler:  # noqa: BLE001
        log.warning("Tab-Reihenfolge nicht gesetzt: %s", fehler)
    return kette


def erstes_fokussieren(fenster, widgets: list) -> bool:
    """Setzt den Fokus auf das erste erreichbare Element der Liste."""
    for widget in widgets:
        # Die Reiterleiste heisst bei Qt "qt_...", zaehlt hier aber mit.
        if (widget.focusPolicy() & Qt.TabFocus and widget.isVisibleTo(fenster)
                and widget.isEnabledTo(fenster) and widget.focusProxy() is None):
            widget.setFocus(Qt.ShortcutFocusReason)
            return True
    return False


def bereich_wechseln(fenster, bereiche: list) -> None:
    """F6: Fokus in den naechsten Bereich, der etwas Erreichbares enthaelt."""
    fokus = fenster.focusWidget()
    jetzt = next((i for i, teile in enumerate(bereiche) if fokus in teile), -1)
    for schritt in range(1, len(bereiche) + 1):
        if erstes_fokussieren(fenster, bereiche[(jetzt + schritt) % len(bereiche)]):
            return

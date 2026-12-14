"""
CWB - Code Workbench
Hilfen fuer Screenreader (NVDA unter Windows, Orca unter Linux) und reine
Tastaturbedienung: Barrierefreiheits-Ereignisse, Tab-Reihenfolge, Kontrast.

Nichts hier darf den Start oder die Bedienung gefaehrden: jede Funktion faengt
ihre Fehler selbst, schreibt sie ins Log und tut dann nichts.
"""

import logging

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QAccessibleEvent, QColor
from PySide6.QtWidgets import QWidget

try:
    from .pfade import log_einrichten
except ImportError:
    from pfade import log_einrichten

log_einrichten()
log = logging.getLogger("cwb.barrierefrei")

# Fokusrahmen und grosse Bedienelemente brauchen mindestens 3:1, Text 4,5:1
# (WCAG 2.1, Erfolgskriterien 1.4.3 und 1.4.11).
KONTRAST_TEXT = 4.5
KONTRAST_BEDIENELEMENT = 3.0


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


def wert_gewechselt(widget) -> None:
    """Meldet, dass sich der angezeigte Wert eines Felds geaendert hat."""
    _melden(widget, QAccessible.Event.ValueChanged)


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


def ist_fokussierbar(widget: QWidget) -> bool:
    """Kommt das Widget per Tabulator dran? Innere Hilfswidgets von Qt (zum
    Beispiel das Eingabefeld eines Drehfelds) zaehlen nicht."""
    if widget.focusPolicy() not in (Qt.StrongFocus, Qt.TabFocus):
        return False
    if widget.objectName().startswith("qt_"):
        return False
    return widget.isEnabledTo(widget.window())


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


def _helligkeit(farbe: QColor) -> float:
    def kanal(wert: float) -> float:
        return wert / 12.92 if wert <= 0.03928 else ((wert + 0.055) / 1.055) ** 2.4
    return (0.2126 * kanal(farbe.redF()) + 0.7152 * kanal(farbe.greenF())
            + 0.0722 * kanal(farbe.blueF()))


def kontrast(vordergrund: str, hintergrund: str) -> float:
    """Kontrastverhaeltnis nach WCAG, etwa '#ffffff' gegen '#000000' = 21."""
    hell_1 = _helligkeit(QColor(vordergrund))
    hell_2 = _helligkeit(QColor(hintergrund))
    oben, unten = max(hell_1, hell_2), min(hell_1, hell_2)
    return (oben + 0.05) / (unten + 0.05)

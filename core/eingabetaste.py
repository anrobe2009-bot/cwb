"""Zentrale Stelle: die Eingabetaste löst das fokussierte Bedienelement aus.

Qt tut das von sich aus nur bei Knöpfen in Dialogen; Häkchen, Auswahlfelder
und Knöpfe im Hauptfenster reagieren sonst nur auf die Leertaste.
"""

import logging

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox,
                               QApplication, QComboBox, QLineEdit, QPlainTextEdit,
                               QPushButton, QTextEdit, QToolButton, QWidget)

log = logging.getLogger(__name__)

_TASTEN = (Qt.Key_Return, Qt.Key_Enter)


class EingabetasteFilter(QObject):
    def __init__(self, eltern=None):
        super().__init__(eltern)
        # Wahr, solange der letzte echte Tastendruck außerhalb eines Textfelds lag:
        # dessen Wiederholungen dürfen auch in einem neu geöffneten Fenster nichts tun.
        self._wiederholung_sperren = False

    def eventFilter(self, ziel, ereignis) -> bool:
        art = ereignis.type()
        if art not in (QEvent.KeyPress, QEvent.ShortcutOverride) or ereignis.key() not in _TASTEN:
            return False
        if not isinstance(ziel, QWidget) or ereignis.modifiers() & ~Qt.KeypadModifier:
            return False
        bedienbar = isinstance(ziel, (QAbstractButton, QComboBox))
        # Sonst nur das Fokuselement beachten, nicht das Weiterreichen an die Eltern.
        if not bedienbar and ziel is not QApplication.focusWidget():
            return False
        if art == QEvent.ShortcutOverride:
            # Fensterkürzel auf der Eingabetaste treten hinter das Fokuselement zurück.
            if ziel is QApplication.focusWidget() and (bedienbar or hasattr(ziel, "geklickt")):
                ereignis.accept()
                return True
            return False
        if ereignis.isAutoRepeat():
            mehrzeilig = isinstance(ziel, (QTextEdit, QPlainTextEdit))
            return bedienbar or (self._wiederholung_sperren and not mehrzeilig)
        self._wiederholung_sperren = not _text_oder_liste(ziel)
        if not bedienbar or (isinstance(ziel, QComboBox) and ziel.isEditable()):
            return False
        try:
            _ausloesen(ziel)
        except Exception:  # noqa: BLE001
            log.exception("Eingabetaste konnte %s nicht auslösen", ziel.objectName())
        return True


def _text_oder_liste(ziel) -> bool:
    return isinstance(ziel, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox,
                             QAbstractItemView))


def _ausloesen(ziel) -> None:
    if isinstance(ziel, QComboBox):
        ziel.showPopup()
    elif isinstance(ziel, QPushButton) and ziel.menu() is not None:
        ziel.showMenu()
    elif (isinstance(ziel, QToolButton) and ziel.menu() is not None
          and ziel.popupMode() == QToolButton.InstantPopup):
        ziel.showMenu()
    else:
        ziel.click()


def einrichten(anwendung: QApplication) -> None:
    """Hängt den Filter einmal je Anwendung ein."""
    if anwendung.findChild(QObject, "eingabetaste_filter") is not None:
        return
    filter_ = EingabetasteFilter(anwendung)
    filter_.setObjectName("eingabetaste_filter")
    anwendung.installEventFilter(filter_)

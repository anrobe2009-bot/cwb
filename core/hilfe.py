"""Hilfefenster mit allen Tastenkuerzeln (F1)."""

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QPushButton

try:
    from .dialog import RollDialog
except ImportError:
    from dialog import RollDialog

log = logging.getLogger("cwb.hilfe")

# Tasten, die nicht in der Befehlsliste des Hauptfensters stehen.
ALLGEMEIN = [
    "Tab und Umschalt+Tab: nächstes oder voriges Element.",
    "Eingabetaste oder Leertaste: Knopf oder Kachel auslösen.",
    "Pause oder Strg+Umschalt+B: Screenshot vom Telefon, systemweit.",
]
EINSTELLUNGEN = [
    "In den Einstellungen: Strg+Tab nächster Reiter, Strg+Umschalt+Tab voriger.",
    "In den Einstellungen: F6 nächster Bereich.",
    "Reiter direkt: Alt+A Allgemein, Alt+V Vorlesen, Alt+K KI-Dienste, "
    "Alt+P Projekte, Alt+S Sicherheit, Alt+E Erweitert.",
    "Revolverliste: Strg+Pfeil hoch oder runter verschiebt.",
    "In den Einstellungen: Alt+F Farbe: An / Aus.",
]
DIALOGE = [
    "In jedem Fenster: Escape zurück.",
    "Rückfrage mit Ja und Nein: Alt+J Ja, Alt+N Nein.",
    "Warteschlange: Entf entfernt, Menütaste oder Umschalt+F10 öffnet das Menü.",
]


class HilfeFenster(RollDialog):
    def __init__(self, zeilen: list[str], eltern=None):
        super().__init__(eltern)
        self.setObjectName("hilfefenster")
        self.setWindowTitle("Hilfe: Tastenkürzel")
        self.setAccessibleName("Hilfe: Tastenkürzel")
        titel = QLabel("Tastenkürzel")
        titel.setObjectName("hilfetitel")
        self.aufbau.addWidget(titel)
        self.text = QPlainTextEdit("\n".join(zeilen))
        self.text.setObjectName("hilfetext")
        self.text.setAccessibleName("Alle Tastenkürzel")
        self.text.setReadOnly(True)
        self.text.setTextInteractionFlags(
            Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        self.text.setTabChangesFocus(True)
        self.aufbau.addWidget(self.text, 1)
        self.schliessen = QPushButton("Schließen")
        self.schliessen.setObjectName("fertigknopf")
        self.schliessen.setAccessibleName("Schließen")
        self.schliessen.clicked.connect(self.reject)
        self.aufbau.addWidget(self.schliessen)
        self.resize(720, 620)
        self.text.setFocus()

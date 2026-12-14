"""Offscreen-Tests für Auftragsnummer und Such-Effizienz."""

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow, QPushButton

from core import fenster


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


@pytest.fixture
def details():
    return {
        "text_kurz": "Such-Effizienz: gespart ca. 9 Zugriffe",
        "auftraege": 6,
        "grundwert": 5,
        "schnitt": 3.5,
        "gespart_zugriffe": 9,
        "gespart_tokens": 900,
        "hinweis": "Hinweis aus den Details.",
    }


def test_band_mit_und_ohne_auftragsnummer(app):
    band = fenster.Aktivitaetsbalken()
    band.zustand_setzen("liest")
    band.taetigkeit_zeigen("liest", "core/fenster.py")
    assert band.text.text() == "liest  —  fenster.py"

    band.auftrag_begonnen("code", 42, 51)
    assert band.text.text() == "liest · Auftrag 42"
    assert band.text.property("zustand") == "liest"
    assert band.text.toolTip() == "core/fenster.py"
    assert "Auftrag 42" in band.text.accessibleDescription()

    band.auftrag_beendet("code", "fertig")
    assert band.text.text() == "fertig · Auftrag 42"
    band.auftrag_begonnen("code", None, None)
    band.taetigkeit_zeigen("schreibt", "core/fenster.py")
    assert band.text.text() == "schreibt  —  fenster.py"
    band.auftrag_beendet("code", "fertig")
    assert band.text.text() == "schreibt  —  fenster.py"

    band.auftrag_begonnen("code", None, 51)
    assert band.text.text() == "schreibt · Auftrag 51"


def test_overlay_zeigt_details_und_schliessen(app, details):
    dialog = fenster.SuchEffizienzFenster(details)
    zeilen = dialog.findChildren(QLabel)
    assert zeilen[0].text() == details["text_kurz"]
    text = "\n".join(zeile.text() for zeile in zeilen)
    for erwartet in (
        "Gezählte Aufträge: 6", "Grundwert pro Auftrag: 5", "Aktueller Schnitt: 3,5",
        "geschätzt", "9 Zugriffe", "900 Tokens", "21.09.2026",
        "Chroma-Code-Index und Memory Hub", details["hinweis"],
    ):
        assert erwartet in text
    assert all(zeile.accessibleName() == zeile.text() for zeile in zeilen)

    dialog.show()
    knopf = dialog.findChild(QPushButton)
    assert knopf.accessibleName() == "Schließen"
    QTest.mouseClick(knopf, Qt.LeftButton)
    assert not dialog.isVisible()


def test_antippen_oeffnet_overlay_und_escape_schliesst(app, details, monkeypatch):
    class TestWerkbank(fenster.Werkbank):
        def __init__(self):
            QMainWindow.__init__(self)
            self._schrift_ausgang = []
            self._aufbauen()

        def _kachel_eintraege(self):
            return []

        def _kacheln_sichtbarkeit_anwenden(self):
            pass

        def eventFilter(self, gegenstand, ereignis):
            return False

    monkeypatch.setattr(fenster, "such_effizienz_details", lambda: details)
    bank = TestWerkbank()
    gesehen = []

    def overlay_pruefen():
        dialog = app.activeModalWidget()
        if isinstance(dialog, fenster.SuchEffizienzFenster):
            gesehen.append(dialog.isVisible())
            QTest.keyClick(dialog, Qt.Key_Escape)
            gesehen.append(not dialog.isVisible())

    def zeitlimit():
        dialog = app.activeModalWidget()
        if dialog is not None:
            dialog.reject()

    pruefung = QTimer(bank)
    pruefung.setSingleShot(True)
    pruefung.timeout.connect(overlay_pruefen)
    notaus = QTimer(bank)
    notaus.setSingleShot(True)
    notaus.timeout.connect(zeitlimit)
    pruefung.start(0)
    notaus.start(1500)
    QTest.mouseClick(bank.ausgabekopf.such_effizienz, Qt.LeftButton)
    pruefung.stop()
    notaus.stop()
    bank.deleteLater()

    assert gesehen == [True, True]

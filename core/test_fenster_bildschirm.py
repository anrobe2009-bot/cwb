"""Echte Qt-Rahmen und Layouts mit simulierten Arbeitsflächen."""

from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QScrollArea

from core import grundlagen, projektwahl
from core.einstellungen import ClaudeAnmeldung
from core.test_fenster_schalter import werkbank


@pytest.mark.parametrize("breite,hoehe", [(1280, 720), (1024, 768), (800, 600), (533, 360)])
def test_fenster_auf_kleinem_monitor(werkbank, monkeypatch, breite, hoehe):
    bank, app = werkbank
    flaeche = QRect(0, 0, breite, hoehe)
    schirm = Mock()
    schirm.availableGeometry.return_value = flaeche
    anwendung = Mock()
    anwendung.screens.return_value = [schirm]
    monkeypatch.setattr(grundlagen, "QApplication", anwendung)
    monkeypatch.setattr(grundlagen, "einstellungen_lesen", lambda: {
        "fenster": {"x": 4000, "y": -80, "breite": 2000, "hoehe": 1300}})
    monkeypatch.setattr(projektwahl, "_bekannte_projekte", lambda: [])
    monkeypatch.setattr(projektwahl, "stil_verzoegert", Mock())
    start = projektwahl.Start(Mock(), type(bank))
    dialog = ClaudeAnmeldung(Mock(), Mock(), True)
    try:
        grundlagen.fenster_geometrie_anwenden(bank)
        for fenster in (bank, start):
            monkeypatch.setattr(fenster, "screen", lambda: schirm)
            fenster.show()
            app.processEvents()
            assert isinstance(fenster.centralWidget(), QScrollArea)
            assert fenster.minimumWidth() <= breite * 0.9
            assert fenster.minimumHeight() <= hoehe * 0.9
            rahmen = fenster.frameGeometry()
            assert flaeche.contains(rahmen)
            assert rahmen.width() <= breite * 0.9 and rahmen.height() <= hoehe * 0.9
        dialog.show()
        dialog._begrenzen(schirm)
        app.processEvents()
        rahmen = dialog.frameGeometry()
        assert flaeche.contains(rahmen)
        assert rahmen.width() <= breite * 0.85 and rahmen.height() <= hoehe * 0.85
    finally:
        for fenster in (start, dialog):
            fenster.hide()
            fenster.deleteLater()


def test_lange_meldung_bleibt_lesbar(werkbank, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from core.dialog import StandarddialogFilter

    bank, app = werkbank
    schirm = Mock()
    flaeche = QRect(0, 0, 533, 360)
    schirm.availableGeometry.return_value = flaeche
    dialog = QMessageBox(bank)
    dialog.setText("Lange Meldung mit mehreren Zeilen.\n" * 40)
    monkeypatch.setattr(dialog, "screen", lambda: schirm)
    begrenzung = StandarddialogFilter(dialog)
    dialog.installEventFilter(begrenzung)
    dialog.show()
    try:
        app.processEvents()
        app.processEvents()
        assert flaeche.contains(dialog.frameGeometry())
        assert dialog.frameGeometry().height() <= 360 * 0.85
        assert dialog.findChild(QScrollArea).verticalScrollBar().maximum() > 0
    finally:
        dialog.hide()
        dialog.deleteLater()


@pytest.mark.parametrize("breite,hoehe", [(1280, 720), (1024, 768), (800, 600)])
@pytest.mark.parametrize("faktor", [1.0, 1.25, 1.5])
def test_kacheln_vollstaendig(werkbank, breite, hoehe, faktor):
    bank, app = werkbank
    stil = grundlagen.STIL_DATEI.read_text(encoding="utf-8")
    bank.resize(round(breite * 0.9), round(hoehe * 0.9))
    bank.show()
    app.processEvents()
    # Wie beim Start kommt der skalierte Stil erst nach dem Fensteraufbau.
    bank.setStyleSheet(grundlagen._stil_skaliert(stil, faktor))
    for _ in range(3):
        app.processEvents()

    reihe = bank.kacheln
    sichtbar = [k for k in reihe.kacheln if k.isVisible()]
    assert len(sichtbar) == 6
    if breite == 800 and faktor == 1.5:
        assert len({k.y() for k in sichtbar}) > 1
    for kachel in sichtbar:
        symbol, text = kachel.symbol_feld, kachel.text_feld
        rand = kachel.layout().contentsMargins()
        abstand = rand.top() + rand.bottom() + kachel.layout().spacing()
        assert reihe.rect().contains(kachel.geometry())
        assert kachel.height() >= symbol.sizeHint().height() + text.fontMetrics().height() + abstand
        assert text.text() == kachel.voller_text
        assert symbol.geometry().bottom() < text.geometry().top()
        for feld in (symbol, text):
            assert kachel.rect().contains(feld.geometry())
            assert feld.width() >= feld.sizeHint().width()
            assert feld.height() >= max(feld.sizeHint().height(), feld.fontMetrics().height())

"""Einstellungsfenster: Reiter, Tastatur, Namen, Skalierung, Kontrast."""
import logging
import os
import re
from pathlib import Path
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QLineEdit, QListWidget,
                               QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QWidget)

from core import einstellungen, tastatur_pruefung

log = logging.getLogger(__name__)
REITER = ["Allgemein", "Vorlesen", "KI-Dienste", "Projekte", "Sicherheit", "Erweitert"]
BEDIENBAR = (QCheckBox, QRadioButton, QComboBox, QSpinBox, QLineEdit, QPlainTextEdit,
             QListWidget, QPushButton)


@pytest.fixture
def fenster(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(einstellungen.EinstellungenFenster, "_begrenzen", lambda *a: None)
    monkeypatch.setattr(einstellungen.ClaudeFormular, "status_pruefen", lambda *a: None)
    gespeichert = {}
    d = einstellungen.EinstellungenFenster(
        None, mock.Mock(), lambda: dict(gespeichert),
        lambda werte: gespeichert.update(werte) or True)
    d.setMaximumSize(3000, 2000)
    d.show()
    d.activateWindow()
    app.processEvents()
    yield app, d, gespeichert
    d.close()
    d.deleteLater()


def _bedienbare(d):
    for w in d.findChildren(QWidget):
        if (isinstance(w, BEDIENBAR) and not w.objectName().startswith("qt_")
                and not isinstance(w.parentWidget(), (QSpinBox, QComboBox))):
            yield w


def test_reiter_und_strg_tab(fenster):
    app, d, _ = fenster
    assert [d.reiter.tabText(i) for i in range(d.reiter.count())] == REITER
    for erwartet in (1, 2):
        QTest.keyClick(d.focusWidget(), Qt.Key_Tab, Qt.ControlModifier)
        app.processEvents()
        assert d.reiter.currentIndex() == erwartet
    QTest.keyClick(d.focusWidget(), Qt.Key_Backtab, Qt.ControlModifier | Qt.ShiftModifier)
    app.processEvents()
    assert d.reiter.currentIndex() == 1
    assert d.focusWidget() is d.reiter.tabBar()


def test_alles_benannt_und_per_tab_erreichbar(fenster):
    app, d, _ = fenster
    assert all(w.accessibleName() or w.text() for w in _bedienbare(d))
    for stelle in range(d.reiter.count()):
        d.reiter.setCurrentIndex(stelle)
        d.reiter.tabBar().setFocus()
        app.processEvents()
        seite = d.reiter.widget(stelle)
        soll = {w for w in _bedienbare(d)
                if seite.isAncestorOf(w) and w.isEnabled() and w.isVisibleTo(seite)
                and w.focusPolicy() & Qt.TabFocus
                # Eine Auswahlgruppe hat einen Tab-Halt, weiter geht es mit Pfeiltasten.
                and not (isinstance(w, QRadioButton) and not w.isChecked())}
        erreicht = set()
        for _ in range(200):
            QTest.keyClick(d.focusWidget(), Qt.Key_Tab)
            erreicht.add(d.focusWidget())
            if d.focusWidget() is d.reiter.tabBar():
                break
        assert d.focusWidget() is d.reiter.tabBar(), REITER[stelle]
        assert soll <= erreicht, [w.accessibleName() for w in soll - erreicht]


def test_escape_schliesst(fenster):
    _app, d, _ = fenster
    QTest.keyClick(d.focusWidget(), Qt.Key_Escape)
    assert not d.isVisible()


def test_schalter_speichert(fenster):
    _app, d, gespeichert = fenster
    QTest.keyClick(d.eigenes_vorlesen, Qt.Key_Space)
    assert gespeichert["eigenes_vorlesen"] is True


@pytest.mark.parametrize("groesse", [(620, 500), (900, 700), (1400, 1040)])
def test_nichts_quer_abgeschnitten(fenster, groesse):
    app, d, _ = fenster
    d.resize(*groesse)
    app.processEvents()
    d._skalieren()
    for stelle in range(d.reiter.count()):
        d.reiter.setCurrentIndex(stelle)
        app.processEvents()
        assert d.reiter.widget(stelle).horizontalScrollBar().maximum() == 0, REITER[stelle]
    assert d.rollbereich.horizontalScrollBar().maximum() == 0


def test_alles_waechst_mit(fenster):
    app, d, _ = fenster
    masse = []
    for groesse in ((620, 500), (1400, 1040)):
        d.resize(*groesse)
        app.processEvents()
        d._skalieren()
        app.processEvents()
        masse.append((d.titel.fontMetrics().height(), d.eigenes_vorlesen.sizeHint().height(),
                      d.schliessen.sizeHint().height(), d.reiter.tabBar().iconSize().width(),
                      d.aufbau.contentsMargins().left()))
    assert all(gross > klein for klein, gross in zip(*masse)), masse


@pytest.mark.parametrize(("vorne", "hinten", "mindestens"), [
    ("#17213a", "#ffffff", 4.5), ("#4a5570", "#ffffff", 4.5), ("#4a5570", "#f3f5fa", 4.5),
    ("#2f3eb0", "#ffffff", 4.5), ("#ffffff", "#3b4cca", 4.5), ("#5b6580", "#ffffff", 4.5),
    ("#c2410c", "#ffffff", 3.0), ("#c2410c", "#f3f5fa", 3.0), ("#6b7590", "#ffffff", 3.0),
])
def test_kontrast(vorne, hinten, mindestens):
    assert vorne in einstellungen.STIL_DATEI.read_text(encoding="utf-8")
    assert tastatur_pruefung.kontrast(vorne, hinten) >= mindestens


def test_stile_nur_aus_der_datei():
    quelle = Path(einstellungen.__file__).read_text(encoding="utf-8")
    assert not re.search(r"setStyleSheet\(\s*f?[\"']", quelle)
    for bild in re.findall(r"@bilder@/([\w.]+)", einstellungen.STIL_DATEI.read_text(encoding="utf-8")):
        assert (einstellungen.BILDER_ORDNER / bild).is_file(), bild

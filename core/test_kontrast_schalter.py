"""Tests fuer den Schalter "Farbe".

Aufruf: python -m pytest core/test_kontrast_schalter.py
"""

import os
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core import einstellungen, grundlagen, hilfe, pfade

SCHLUESSEL = grundlagen.KONTRAST_SCHLUESSEL
STIL = "QWidget { color: #3b4cca; }"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def system_kontrast(app, monkeypatch):
    monkeypatch.setattr(grundlagen, "_system_kontrast", True)
    monkeypatch.setattr(grundlagen, "_hochkontrast", True)
    monkeypatch.setattr(grundlagen, "_roh_stil", STIL)
    monkeypatch.setattr(grundlagen, "_letzter_faktor", None)
    alt = app.styleSheet()
    app.setStyleSheet(grundlagen._stil_skaliert(STIL, 1.0))
    yield
    app.setStyleSheet(alt)


def _dialog(app, speicher):
    dialog = einstellungen.EinstellungenFenster(
        None, mock.MagicMock(screenreader_stand=mock.Mock(return_value=(False, False)),
                             stufe=1, weg="edge", stimme="", tempo=0, modus="automatisch"),
        lambda: dict(speicher), lambda werte: speicher.update(werte) or True)
    dialog.show()
    dialog.activateWindow()
    app.processEvents()
    return dialog


def _weg(dialog):
    dialog.hide()
    dialog.deleteLater()
    QApplication.sendPostedEvents(dialog, QEvent.Type.DeferredDelete)


def test_ab_werk_aus_mit_name_und_zustand(app, system_kontrast):
    dialog = _dialog(app, {})
    schalter = dialog.kontrast_schalter
    assert not schalter.isChecked()
    assert schalter.text() == "Farbe: Aus"
    assert schalter.accessibleName() == "Farbe"
    assert schalter.focusPolicy() & Qt.TabFocus
    assert dialog.reiter.widget(0).isAncestorOf(schalter)
    _weg(dialog)


@pytest.mark.parametrize("taste", [Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter])
def test_an_und_aus_wirken_sofort_und_werden_gespeichert(app, system_kontrast, taste):
    speicher = {}
    dialog = _dialog(app, speicher)
    schalter = dialog.kontrast_schalter
    schalter.setFocus()
    QTest.keyClick(schalter, taste)
    assert schalter.isChecked() and speicher[SCHLUESSEL] is False
    assert schalter.text() == "Farbe: An"
    assert "#3b4cca" in app.styleSheet()
    assert "#17213a" in dialog.styleSheet()
    assert "Farbe: An." in dialog.sprecher.sprich.call_args.args[0]
    QTest.keyClick(schalter, taste)
    assert not schalter.isChecked() and speicher[SCHLUESSEL] is True
    assert schalter.text() == "Farbe: Aus"
    assert "#3b4cca" not in app.styleSheet()
    assert "#17213a" not in dialog.styleSheet()
    _weg(dialog)


def test_alt_f_schaltet_auch_aus_anderem_reiter(app, system_kontrast):
    speicher = {}
    dialog = _dialog(app, speicher)
    dialog.reiter.setCurrentIndex(3)
    QTest.keyClick(dialog.reiter.tabBar(), Qt.Key_F, Qt.AltModifier)
    assert dialog.reiter.currentIndex() == 0
    assert speicher[SCHLUESSEL] is False
    assert any("Alt+F Farbe: An / Aus" in zeile for zeile in hilfe.EINSTELLUNGEN)
    _weg(dialog)


@pytest.mark.parametrize("gespeichert, text", [({}, "Farbe: Aus"),
                                              ({SCHLUESSEL: True}, "Farbe: Aus"),
                                              ({SCHLUESSEL: False}, "Farbe: An")])
def test_gespeicherte_wahl_kippt_nicht(app, system_kontrast, monkeypatch, gespeichert, text):
    monkeypatch.setattr(grundlagen, "_hochkontrast", gespeichert.get(SCHLUESSEL, True))
    speicher = dict(gespeichert)
    dialog = _dialog(app, speicher)
    assert dialog.kontrast_schalter.text() == text
    assert dialog.kontrast_schalter.isChecked() is (text == "Farbe: An")
    assert speicher == gespeichert
    _weg(dialog)


@pytest.mark.parametrize("gespeichert, kontrast", [({}, True), ({SCHLUESSEL: True}, True),
                                                   ({SCHLUESSEL: False}, False)])
def test_start_beachtet_gespeicherten_wert(app, monkeypatch, gespeichert, kontrast):
    for name in ("_system_kontrast", "_hochkontrast", "_roh_stil", "_system_faktor"):
        monkeypatch.setattr(grundlagen, name, getattr(grundlagen, name))
    monkeypatch.setattr(grundlagen.systemdarstellung, "hoher_kontrast", lambda: True)
    monkeypatch.setattr(grundlagen.systemdarstellung, "schriftfaktor", lambda a: 1.5)
    monkeypatch.setattr(grundlagen, "einstellungen_lesen", lambda: gespeichert)
    anwendung = mock.Mock()
    grundlagen.stil_laden(anwendung)
    assert grundlagen._hochkontrast is kontrast
    assert grundlagen.systemfaktor() == 1.5


@pytest.mark.parametrize("system", [True, False])
@pytest.mark.parametrize("gespeichert", [{}, {SCHLUESSEL: True}, {SCHLUESSEL: False}])
def test_schalter_zeigt_nach_dem_start_das_sichtbare(app, monkeypatch, system, gespeichert):
    for name in ("_system_kontrast", "_hochkontrast", "_roh_stil", "_system_faktor"):
        monkeypatch.setattr(grundlagen, name, getattr(grundlagen, name))
    monkeypatch.setattr(grundlagen.systemdarstellung, "hoher_kontrast", lambda: system)
    monkeypatch.setattr(grundlagen.systemdarstellung, "schriftfaktor", lambda a: 1.0)
    monkeypatch.setattr(grundlagen, "einstellungen_lesen", lambda: gespeichert)
    grundlagen.stil_laden(mock.Mock())
    farbig = not (system and gespeichert.get(SCHLUESSEL, True))
    speicher = dict(gespeichert)
    dialog = _dialog(app, speicher)
    schalter = dialog.kontrast_schalter
    assert schalter.isChecked() is farbig
    assert schalter.text() == f"Farbe: {'An' if farbig else 'Aus'}"
    assert speicher == gespeichert
    _weg(dialog)


@pytest.mark.parametrize("gespeichert", [{}, {SCHLUESSEL: True}, {SCHLUESSEL: False}])
@pytest.mark.parametrize("taste", [Qt.Key_Space, Qt.Key_Return, Qt.Key_F])
def test_ohne_system_kontrast_bleibt_farbe_an(app, monkeypatch, gespeichert, taste):
    monkeypatch.setattr(grundlagen, "_system_kontrast", False)
    monkeypatch.setattr(grundlagen, "_hochkontrast", False)
    speicher = dict(gespeichert)
    dialog = _dialog(app, speicher)
    schalter = dialog.kontrast_schalter
    schalter.setFocus()
    mod = Qt.AltModifier if taste == Qt.Key_F else Qt.NoModifier
    QTest.keyClick(schalter, taste, mod)
    assert schalter.isChecked() and schalter.text() == "Farbe: An"
    assert speicher == gespeichert
    satz = dialog.sprecher.sprich.call_args.args[0]
    assert satz.startswith("Farbe: An.") and "kein hoher Kontrast" in satz
    assert schalter.focusPolicy() & Qt.TabFocus and schalter.isEnabled()
    _weg(dialog)


def test_wert_bleibt_in_der_datei(tmp_path, monkeypatch):
    datei = tmp_path / "einstellungen.json"
    datei.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", datei)
    werte = pfade.einstellungen_lesen()
    werte[SCHLUESSEL] = False
    assert pfade.einstellungen_schreiben(werte)
    assert pfade.einstellungen_lesen()[SCHLUESSEL] is False

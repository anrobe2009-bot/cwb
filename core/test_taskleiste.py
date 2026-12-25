"""Tests fuer die Symbole in der Taskleiste.

Aufruf: python -m pytest core/test_taskleiste.py
"""

import os
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QWidget

from core import taskleiste


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _werkbank(arbeitet=False, anzahl=0):
    return SimpleNamespace(_auftrag_aktiv=lambda: arbeitet,
                           _hintergrund_stand=SimpleNamespace(anzahl=anzahl))


@pytest.mark.parametrize("fenster, erwartet", [
    ([], (False, 0)),
    ([_werkbank()], (False, 0)),
    ([_werkbank(True, 2)], (True, 2)),
    ([_werkbank(False, 3), _werkbank(True, 3)], (True, 3)),
])
def test_zustand_und_zahl(fenster, erwartet):
    assert taskleiste.lage(fenster) == erwartet


@pytest.mark.parametrize("anzahl, text", [(0, "0"), (1, "1"), (9, "9"), (10, "9+"), (40, "9+")])
def test_zahl_im_symbol(anzahl, text):
    assert taskleiste.zahltext(anzahl) == text


@pytest.mark.parametrize("arbeitet, anzahl, text", [
    (True, 2, "CWB arbeitet, 2 Hintergrundprozesse"),
    (True, 1, "CWB arbeitet, 1 Hintergrundprozess"),
    (False, 0, "CWB läuft nicht, 0 Hintergrundprozesse"),
    (False, 12, "CWB läuft nicht, 12 Hintergrundprozesse"),
])
def test_klartext(arbeitet, anzahl, text):
    assert taskleiste.klartext(arbeitet, anzahl) == text


@pytest.mark.parametrize("groesse", taskleiste.GROESSEN)
def test_zustand_nur_farbe_und_form_ohne_rand(app, groesse):
    an = taskleiste._zustandsbild(True, groesse).toImage()
    aus = taskleiste._zustandsbild(False, groesse).toImage()
    mitte = groesse // 2
    assert an.pixelColor(mitte, mitte).name() == "#00ff00"
    assert aus.pixelColor(mitte, mitte).name() == "#ff0000"
    assert an.pixelColor(0, 0).alpha() < 128                  # Kreis
    assert an.pixelColor(0, mitte).alpha() > 128              # bis an den Rand
    for x, y in ((0, 0), (groesse - 1, groesse - 1)):
        assert aus.pixelColor(x, y).name() == "#ff0000"       # Quadrat ohne Rand


@pytest.mark.parametrize("groesse", taskleiste.GROESSEN)
def test_zahl_weiss_auf_schwarz_mit_hellem_rand(app, groesse):
    bild = taskleiste._zahlbild(1, groesse).toImage()
    assert bild.pixelColor(0, groesse // 2).lightness() > 180
    farben = [bild.pixelColor(x, y) for x in range(groesse) for y in range(groesse)]
    assert any(f.name() == "#000000" for f in farben)
    assert bild != taskleiste._zahlbild(2, groesse).toImage()


def test_aktualisiert_sich_und_zeigt_text(app):
    fenster = [_werkbank()]
    leiste = taskleiste.Taskleiste(app, lambda: fenster, lambda: None)
    symbole = (leiste.zustand, leiste.zahl)
    assert leiste._uhr.isActive()
    assert [s.toolTip() for s in symbole] == ["CWB läuft nicht, 0 Hintergrundprozesse"] * 2
    alt = [s.icon().cacheKey() for s in symbole]
    fenster[0] = _werkbank(True, 2)
    leiste.aktualisieren()
    assert [s.toolTip() for s in symbole] == ["CWB arbeitet, 2 Hintergrundprozesse"] * 2
    for menue, eintrag in zip(leiste.menues, leiste.eintraege):
        assert eintrag.text() == ("CWB arbeitet, 2 Hintergrundprozesse. "
                                  "Fenster nach vorn holen")
        assert [a.text() for a in menue.actions()] == [eintrag.text()]
    assert all(s.icon().cacheKey() != a for s, a in zip(symbole, alt))
    for symbol in symbole:
        symbol.hide()


def test_zahl_wird_vor_dem_zustand_angemeldet(app, monkeypatch):
    monkeypatch.setattr(taskleiste, "VERSATZ_MS", 0)
    folge = []
    monkeypatch.setattr(QSystemTrayIcon, "show", lambda symbol: folge.append(symbol))
    leiste = taskleiste.Taskleiste(app, lambda: [], lambda: None)
    app.processEvents()
    assert folge == [leiste.zahl, leiste.zustand]


def test_klick_holt_minimiertes_fenster(app, monkeypatch):
    fenster = QWidget()
    fenster.showMinimized()
    vorn = mock.Mock()
    monkeypatch.setattr(taskleiste, "nach_vorn", vorn)
    monkeypatch.setattr(taskleiste, "eigenes_fenster_nach_vorn", mock.Mock())
    leiste = taskleiste.Taskleiste(app, lambda: [], lambda: fenster)
    for symbol, eintrag in zip((leiste.zustand, leiste.zahl), leiste.eintraege):
        vorn.reset_mock()
        fenster.showMinimized()
        symbol.activated.emit(QSystemTrayIcon.ActivationReason.Context)
        vorn.assert_not_called()
        symbol.activated.emit(QSystemTrayIcon.ActivationReason.DoubleClick)
        vorn.assert_called_once_with(fenster)
        assert fenster.isVisible() and not fenster.windowState() & Qt.WindowMinimized
        eintrag.trigger()
        assert vorn.call_count == 2
        symbol.hide()
    fenster.close()


def test_fehler_bleiben_im_log(app, caplog):
    def kaputt():
        raise RuntimeError("Probe")

    leiste = taskleiste.Taskleiste(app, kaputt, kaputt)
    leiste.fenster_holen()
    assert "nicht aktualisiert" in caplog.text and "nicht nach vorn" in caplog.text
    leiste.zahl.hide()

"""Schalter "Eigenes Vorlesen": ab Werk aus, nur Fokus, abbrechbar, neben
Screenreader stumm, beim Verlassen und Schließen still."""
import logging
import os
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from core import vorlesen

log = logging.getLogger(__name__)


@pytest.fixture
def aufbau(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(vorlesen, "einstellungen_lesen", lambda: {})
    monkeypatch.setattr(vorlesen, "screenreader_laeuft", lambda: False)
    leser = vorlesen.einrichten()
    leser.stimme = mock.Mock()
    fenster = QWidget()
    kasten = QVBoxLayout(fenster)
    eins, zwei = QPushButton("Eins"), QPushButton("Zwei")
    kasten.addWidget(eins)
    kasten.addWidget(zwei)
    fenster.show()
    fenster.activateWindow()
    app.processEvents()
    yield app, leser, fenster, eins, zwei
    fenster.close()
    leser.deleteLater()
    app.sendPostedEvents(None, 0)
    leser.setParent(None)


def test_ab_werk_aus_und_stumm(aufbau):
    app, leser, _fenster, eins, zwei = aufbau
    assert not leser.an
    eins.setFocus()
    zwei.setFocus()
    app.processEvents()
    leser.stimme.sprich.assert_not_called()


def test_ein_liest_nur_das_element_unter_dem_fokus(aufbau):
    app, leser, _fenster, eins, zwei = aufbau
    eins.setFocus()
    leser.schalten(True)
    leser.stimme.reset_mock()
    QTest.keyClick(eins, Qt.Key_Tab)
    app.processEvents()
    leser.stimme.sprich.assert_called_once_with("Zwei. Schaltfläche.")


def test_neben_screenreader_stumm(aufbau, monkeypatch):
    app, leser, _fenster, eins, zwei = aufbau
    monkeypatch.setattr(vorlesen, "screenreader_laeuft", lambda: True)
    leser.schalten(True)
    eins.setFocus()
    zwei.setFocus()
    app.processEvents()
    leser.stimme.sprich.assert_not_called()


def test_verlassen_schliessen_und_ausschalten_geben_ruhe(aufbau):
    _app, leser, fenster, _eins, _zwei = aufbau
    leser.schalten(True)
    for ausloeser in (lambda: leser._fokus(None, None),
                      lambda: leser._zustand(Qt.ApplicationInactive),
                      fenster.close,
                      lambda: leser.schalten(False)):
        leser.stimme.reset_mock()
        ausloeser()
        leser.stimme.stopp.assert_called()


def test_tooltip_schneidet_die_ansage_nicht_ab(aufbau):
    app, leser, fenster, *_ = aufbau
    tipp = QWidget(fenster, Qt.ToolTip)
    tipp.show()
    app.processEvents()
    leser.stimme.reset_mock()
    tipp.hide()
    leser.stimme.stopp.assert_not_called()


def test_neue_ansage_beendet_die_alte(monkeypatch):
    alt, neu = mock.Mock(), mock.Mock()
    alt.poll.return_value = None
    monkeypatch.setattr(vorlesen.sys, "platform", "linux")
    monkeypatch.setattr(vorlesen.shutil, "which", lambda _: "espeak-ng")
    with mock.patch.object(vorlesen.subprocess, "Popen", side_effect=[alt, neu]):
        stimme = vorlesen.Stimme()
        stimme.sprich("eins")
        stimme.sprich("zwei")
    alt.terminate.assert_called_once()
    neu.terminate.assert_not_called()


def test_schalter_wird_benannt_und_gespeichert(monkeypatch):
    from core import einstellungen

    app = QApplication.instance() or QApplication([])
    gespeichert = {}
    dialog = einstellungen.EinstellungenFenster(
        None, mock.Mock(), lambda: dict(gespeichert),
        lambda werte: gespeichert.update(werte) or True)
    schalter = dialog.eigenes_vorlesen
    assert schalter.accessibleName() == "Eigenes Vorlesen"
    assert schalter.focusPolicy() != Qt.NoFocus
    assert not schalter.isChecked()
    QTest.keyClick(schalter, Qt.Key_Space)
    assert gespeichert["eigenes_vorlesen"] is True
    dialog.close()
    app.processEvents()

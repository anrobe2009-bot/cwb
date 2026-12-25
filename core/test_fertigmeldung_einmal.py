"""Die Fertig-Meldung geht je (Projekt, Nummer, Zustand) nur einmal in den Chat."""

import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from core import fenster


@pytest.fixture(autouse=True)
def app(monkeypatch, tmp_path):
    monkeypatch.setattr(fenster, "_gemeldet_datei", lambda: tmp_path / "gemeldet.json")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    yield app
    app.clipboard().clear()


def _bank():
    bank = Mock()
    bank.projekt = SimpleNamespace(name="Einmal")
    return bank


def _warten(app, bedingung):
    ende = time.monotonic() + 3
    while not bedingung():
        assert time.monotonic() < ende, "Zustellung fehlt"
        app.processEvents()
        time.sleep(0.005)


def _senden(app, chat, nummer, zustand, erwartet_aufrufe, bank):
    fenster._fertigmeldung_starten(bank, nummer, None, zustand, None)
    _warten(app, lambda: chat.call_count >= erwartet_aufrufe)
    for _ in range(10):
        app.processEvents()
        time.sleep(0.01)


def test_gleiche_nummer_und_zustand_nur_einmal(app, monkeypatch):
    bank = _bank()
    chat = Mock(return_value=True)
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat)
    _senden(app, chat, 7001, "fertig", 1, bank)
    fenster._fertigmeldung_starten(bank, 7001, None, "fertig", None)
    for _ in range(10):
        app.processEvents()
        time.sleep(0.01)
    assert chat.call_count == 1


def test_neuer_zustand_wird_erneut_gesendet(app, monkeypatch):
    bank = _bank()
    chat = Mock(return_value=True)
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat)
    _senden(app, chat, 7002, "abgebrochen", 1, bank)
    _senden(app, chat, 7002, "fertig", 2, bank)
    assert chat.call_count == 2


def test_fehlgeschlagener_versuch_blockiert_nicht(app, monkeypatch):
    bank = _bank()
    chat = Mock(return_value=False)
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat)
    _senden(app, chat, 7003, "fertig", 1, bank)
    _warten(app, lambda: not fenster._gemeldet[bank])
    _senden(app, chat, 7003, "fertig", 2, bank)
    assert chat.call_count == 2


def test_ohne_nummer_wird_nicht_dedupliziert(app, monkeypatch):
    bank = _bank()
    chat = Mock(return_value=True)
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat)
    _senden(app, chat, None, "fertig", 1, bank)
    _senden(app, chat, None, "fertig", 2, bank)
    assert chat.call_count == 2


def test_merkliste_bleibt_klein():
    bank = _bank()
    for i in range(fenster._GEMELDET_MAX + 50):
        fenster._meldung_vormerken(bank, ("p", i, "fertig"))
    assert len(fenster._gemeldet[bank]) == fenster._GEMELDET_MAX


def test_neustart_meldet_nicht_erneut(monkeypatch):
    """Eine neue Werkbank (Neustart) kennt die Meldung von der Platte."""
    alt, neu = _bank(), _bank()
    assert fenster._meldung_vormerken(alt, ("p", 5673, "fertig")) is True
    assert fenster._meldung_vormerken(neu, ("p", 5673, "fertig")) is False
    fenster._meldung_freigeben(neu, ("p", 5673, "fertig"))
    assert fenster._meldung_vormerken(_bank(), ("p", 5673, "fertig")) is True


def test_alter_eintrag_verfaellt(tmp_path):
    fenster._gemeldet_schreiben({"p|1|fertig": time.time() - fenster._GEMELDET_ALTER_S - 5})
    assert fenster._meldung_vormerken(_bank(), ("p", 1, "fertig")) is True


@pytest.fixture(autouse=True)
def _chat_zustellung_einschalten(monkeypatch):
    from core import fenster

    monkeypatch.setattr(fenster, "_chat_zustellung_aktiv", lambda: True)

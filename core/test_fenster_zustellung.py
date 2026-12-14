"""Abschlussmeldungen über die Chat-Schnittstelle und den Clipboard-Rückfall."""

import logging
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from core import fenster


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    yield app
    app.clipboard().clear()


def _warten(app, bedingung):
    ende = time.monotonic() + 3
    while not bedingung():
        assert time.monotonic() < ende, "Abschluss der Zustellung fehlt"
        app.processEvents()
        time.sleep(0.005)


def _werkbank():
    bank = Mock()
    bank.projekt = SimpleNamespace(name="Beispielprojekt")
    bank._bauer_faden = None
    bank._bericht_datei_speichern.return_value = None
    bank._bericht_bauen.return_value = "Vollständiger Bericht"
    bank._bruecke_code_nummer = 100
    bank._aktueller_block_nummer = 3692
    bank._eingang_code_datei = None
    bank._laufender_modell_hinweis = ""
    return bank


@pytest.mark.parametrize(("bilanz", "erwartet"), [
    ({}, "fertig (Beispielprojekt)"),
    ({"fehler": "Ausführung gescheitert"}, "FEHLER (Beispielprojekt)"),
    ({"abgebrochen": True}, "abgebrochen (Beispielprojekt)"),
    ({"protokoll_nummer": 6654}, "fertig (Beispielprojekt), Protokoll 6654"),
])
def test_claude_meldet_nur_eine_zeile_aus_eigenem_faden(
        app, monkeypatch, caplog, bilanz, erwartet):
    aufrufe = []
    hauptfaden = threading.get_ident()

    def chat_einfuegen(text, mit_enter=True):
        aufrufe.append((text, mit_enter, threading.get_ident()))
        return True

    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat_einfuegen)
    bank = _werkbank()
    app.clipboard().setText("Vorheriger Inhalt")
    zeile = f"CWB: Auftrag 3692 {erwartet}"
    with caplog.at_level(logging.INFO):
        fenster.Werkbank._fertig(bank, bilanz)
        _warten(app, lambda: f"{zeile} zugestellt" in caplog.messages)

    assert len(aufrufe) == 1
    text, mit_enter, faden = aufrufe[0]
    assert (text, mit_enter) == (zeile, True)
    assert faden != hauptfaden
    assert app.clipboard().text() == "Vorheriger Inhalt"


def test_bauer_not_aus_meldet_abbruch(app, monkeypatch, caplog):
    bank = _werkbank()
    bank._bauer_kontext = {"bauer": "codex", "block_nummer": 3692}
    chat = Mock(return_value=True)
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", chat)
    monkeypatch.setattr(fenster, "bauer_lauf", Mock(return_value={
        "ok": False, "grund": "Abgebrochen.", "bericht": "Bericht",
    }))
    faden = fenster.BauerFaden("codex", None, "Auftrag", False)
    faden.fertig_da.connect(lambda ergebnis: fenster.Werkbank._bauer_fertig(bank, ergebnis))
    faden.not_aus()

    with caplog.at_level(logging.INFO):
        faden.run()
        _warten(app, lambda: "CWB: Auftrag 3692 abgebrochen (Beispielprojekt) zugestellt" in caplog.messages)

    chat.assert_called_once_with("CWB: Auftrag 3692 abgebrochen (Beispielprojekt)")


def test_terminal_fehlschlag_hinterlaesst_ergebnis_und_sagt_einmal_an(
        app, monkeypatch, caplog):
    bank = _werkbank()
    bank._terminal_faden = None
    bank._terminal_block_nummer = 3692
    bank._terminal_bruecke_nummer = None
    bank._terminal_eingang_datei = None
    aufrufe = []

    def kein_chat(text, mit_enter=True):
        aufrufe.append((text, mit_enter))
        fenster.zielfenster.log.debug("Chat-Einfuegen: kein Chat-Fenster gefunden")
        return False

    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", kein_chat)
    alter_weg = Mock()
    monkeypatch.setattr(fenster.zielfenster, "einfuegen", alter_weg)
    ergebnis = SimpleNamespace(ausgabe="Terminalausgabe", fehler="", erfolg=True,
                              code=0, abgebrochen=False)
    app.clipboard().setText("Vorheriger Inhalt")
    with caplog.at_level(logging.INFO):
        fenster.Werkbank._terminal_fertig(bank, ergebnis)
        _warten(app, lambda: app.clipboard().text() == ergebnis.ausgabe)

    assert aufrufe == [("CWB: Auftrag 3692 fertig (Beispielprojekt)", True)]
    alter_weg.assert_not_called()
    grund = [meldung for meldung in caplog.messages if "nicht zugestellt" in meldung]
    assert grund == [
        "CWB: Auftrag 3692 fertig (Beispielprojekt) nicht zugestellt: "
        "Chat-Einfuegen: kein Chat-Fenster gefunden",
    ]
    meldungen = [aufruf.args[0] for aufruf in bank.sprecher.sprich.call_args_list]
    assert meldungen.count("Meldung nicht zugestellt") == 1


@pytest.mark.parametrize(("bericht_kopieren", "erwartet"), [
    (True, "Vollständiger Bericht"),
    (False, "Antwort"),
])
def test_claude_rueckfall_haelt_ergebnis_des_abgeschlossenen_auftrags_fest(
        app, monkeypatch, bericht_kopieren, erwartet):
    bank = _werkbank()
    monkeypatch.setattr(fenster, "einstellungen_lesen",
                        lambda: {"bericht_kopieren": bericht_kopieren})
    monkeypatch.setattr(fenster.zielfenster, "chat_einfuegen", Mock(return_value=False))
    bank._naechsten_starten.side_effect = lambda: setattr(
        bank, "_letzter_bericht", "Bericht eines anderen Auftrags"
    )

    fenster.Werkbank._fertig(bank, {"antwort": "Antwort"})
    _warten(app, lambda: app.clipboard().text() == erwartet)


@pytest.fixture(autouse=True)
def _chat_zustellung_einschalten(monkeypatch):
    from core import fenster

    monkeypatch.setattr(fenster, "_chat_zustellung_aktiv", lambda: True)

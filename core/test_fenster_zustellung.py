"""Abschlussmeldungen über die Chat-Schnittstelle und den Clipboard-Rückfall."""

import json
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
    ({"werkzeughinweise": ("Bash ohne wirksame Freigabe",)}, "fertig mit Hinweis (Beispielprojekt)"),
    ({"werkzeughinweise": ("Befehl nicht ausgeführt",), "fehler": "Ausführung gescheitert"},
     "FEHLER (Beispielprojekt)"),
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
    if erwartet.startswith("fertig mit Hinweis"):
        bank.sprecher.sprich.assert_called_once_with("Fertig mit Hinweis.", art="fertig")


@pytest.mark.parametrize("ok, zustand, ansage", [
    (True, "fertig mit Hinweis", "Codex fertig mit Hinweis."),
    (False, "FEHLER", "Fehler: Ausführer ohne Ergebnis."),
])
def test_bauer_werkzeughinweis_steht_einmal_im_bericht(monkeypatch, ok, zustand, ansage):
    bank = _werkbank()
    bank._bauer_kontext = {"bauer": "codex", "block_nummer": 5636}
    monkeypatch.setattr(fenster._leser, "jetzt_lesen", Mock())
    meldung = Mock()
    monkeypatch.setattr(fenster, "_fertigmeldung_starten", meldung)
    hinweis = "Befehl nicht ausgeführt"

    fenster.Werkbank._bauer_fertig.__wrapped__(bank, {
        "ok": ok, "grund": "" if ok else "Ausführer ohne Ergebnis",
        "bericht": "Bericht", "werkzeughinweise": (hinweis, hinweis),
        "bilanz": {"gesamt": 1, "wichtig": 1, "behoben": 0, "harmlos": 0,
                   "wichtig_texte": (hinweis,)},
    })

    assert meldung.call_args.args[3] == zustand
    assert meldung.call_args.args[4].count(hinweis) == 1  # im Schlussblock, nicht doppelt
    status = bank._status_zeigen.call_args.args[0]
    assert ("Fehler" in status) == (not ok)
    bank._status_zeigen.assert_called_once_with(ansage)
    assert any(aufruf.args[1] == "fehler"
               for aufruf in bank._verlauf_anhaengen.call_args_list) is (not ok)


@pytest.mark.parametrize("text, art", [
    ("Bash ohne wirksame Freigabe", None),
    ("Befehl nicht ausgeführt", None),
    ("Ausführer abgebrochen", "fehler"),
])
def test_bauer_live_anzeige_ueberlaesst_abwehr_dem_abschlussbericht(text, art):
    faden = Mock(bauer="codex")
    zeile = json.dumps({"type": "turn.failed", "error": {"message": text}})

    fenster.BauerFaden._anzeige_melden(faden, zeile)

    faden.lebenszeichen_da.emit.assert_called_once_with("Codex")
    if art is None:
        faden.anzeige_da.emit.assert_not_called()
    else:
        assert faden.anzeige_da.emit.call_args.args[:2] == ("Codex", art)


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


@pytest.mark.parametrize("code, zustand", [(0, "fertig mit Hinweis"), (1, "FEHLER")])
def test_terminal_messung_bleibt_massgeblich_trotz_hintergrundhinweis(monkeypatch, code, zustand):
    bank = _werkbank()
    bank._terminal_faden = SimpleNamespace(befehl=".venv/bin/python -m pytest")
    bank._terminal_block_nummer = 5636
    bank._terminal_bruecke_nummer = None
    bank._terminal_eingang_datei = None
    meldung = Mock()
    monkeypatch.setattr(fenster, "_fertigmeldung_starten", meldung)
    hinweis = ("CWB hat 1 Hintergrundprozess(e) am Auftragsende beendet.\n"
               "- bash (/bin/bash test.sh)")
    ergebnis = SimpleNamespace(
        erfolg=code == 0, abgebrochen=False, fehler="", code=code,
        ausgabe="1 failed" if code else "1 passed", hintergrund_beendet=hinweis,
    )

    fenster.Werkbank._terminal_fertig(bank, ergebnis)

    assert meldung.call_args.args[3] == zustand
    assert meldung.call_args.args[4].count(hinweis) == 1  # im Schlussblock, nicht doppelt


def test_bauer_nur_stille_meldungen_ist_fertig_ohne_zusatz(monkeypatch):
    """Klasse STILL: "fertig" ohne Hinweis, Sammelzeile ganz unten im Bericht."""
    bank = _werkbank()
    bank._bauer_kontext = {"bauer": "codex", "block_nummer": 5700}
    monkeypatch.setattr(fenster._leser, "jetzt_lesen", Mock())
    meldung = Mock()
    monkeypatch.setattr(fenster, "_fertigmeldung_starten", meldung)

    fenster.Werkbank._bauer_fertig.__wrapped__(bank, {
        "ok": True, "grund": "", "bericht": "Bericht", "werkzeughinweise": (),
        "bilanz": {"gesamt": 3, "wichtig": 0, "behoben": 0, "harmlos": 3, "wichtig_texte": ()},
    })

    assert meldung.call_args.args[3] == "fertig"
    bank._status_zeigen.assert_called_once_with("Codex fertig.")
    assert bank._letzter_bericht.rstrip().endswith("Meldungen: 3. Wichtig: 0. Im Lauf behoben: 0. Harmlos: 3.")
    assert "Hinweis" not in bank._letzter_bericht


@pytest.fixture(autouse=True)
def _chat_zustellung_einschalten(monkeypatch):
    from core import fenster

    monkeypatch.setattr(fenster, "_chat_zustellung_aktiv", lambda: True)

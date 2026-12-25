"""Regeln aus core/meldungsklassen.py: FEHLER, HINWEIS, STILL - je Fall ein Test."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import meldungsklassen as mk
from core.fremdbauer_anzeige import ereignis_uebersetzen, stiller_befehl
from core.meldungsklassen import Klasse


@pytest.mark.parametrize("befehl,code,ausgabe", [
    ("grep -r nichts core", 1, ""),
    ("pgrep -f cwb", 1, ""),
    ("systemctl --user is-active cwb-waechter", 3, "inactive"),
    ("sleep 120", 137, ""),
    ("sleep 60 && tail -n 5 log", 137, "Exit code 137"),
    ("cd core && grep -n x fenster.py | head", 1, ""),
    ("git diff --quiet", 1, ""),
    ("test -f fehlt", 1, ""),
    ("grep x datei 2>/dev/null", 1, ""),
])
def test_still(befehl, code, ausgabe):
    assert mk.befehl_klasse(befehl, code, ausgabe) is Klasse.STILL


@pytest.mark.parametrize("befehl,code,ausgabe", [
    ("make bauen", 1, "error: x"),
    ("pytest core", 1, "1 failed"),
    ("rm -r build", 1, ""),
    ("grep x datei", 2, "grep: datei: No such file or directory"),
    ("grep x datei", 1, "Permission denied"),
    ("cargo build", 137, "Killed"),          # kein sleep: echter Abbruch
    ("sleep 5 && make", 1, "fehler"),        # kein Wartelimit-Abbruch
    ("systemctl restart dienst", 3, ""),
    ("./skript.sh", 3, ""),
])
def test_hinweis_nichts_echtes_verstecken(befehl, code, ausgabe):
    assert mk.befehl_klasse(befehl, code, ausgabe) is Klasse.HINWEIS


def test_erfolg_ist_still():
    assert mk.befehl_klasse("make", 0) is Klasse.STILL
    assert mk.befehl_klasse("make", 1, "x", ist_fehler=False) is Klasse.STILL


@pytest.mark.parametrize("grund,ausgefuehrt,erwartet", [
    ("Dateizugriff außerhalb des Projekts", False, Klasse.STILL),
    ("Bash ohne wirksame Freigabe", False, Klasse.STILL),
    ("Dateizugriff verweigert", False, Klasse.STILL),
    ("Dateizugriff außerhalb des Projekts", True, Klasse.HINWEIS),
    ("Löschen außerhalb des Projekts", False, Klasse.HINWEIS),
    ("git push gesperrt", False, Klasse.HINWEIS),
    ("Zugriff auf Schlüsseldatei", False, Klasse.HINWEIS),
    ("Nur-Lesen-Modus", False, Klasse.HINWEIS),
])
def test_zugriff(grund, ausgefuehrt, erwartet):
    assert mk.zugriff_klasse(grund, ausgefuehrt) is erwartet


def test_verstoss_nur_mit_folge_hoerbar():
    assert mk.verstoss_klasse(False) is Klasse.STILL
    assert mk.verstoss_klasse(True) is Klasse.HINWEIS


def test_fertig_zustand():
    assert mk.fertig_zustand(True, 0) == "fertig"
    assert mk.fertig_zustand(True, 2) == "fertig mit Hinweis"
    assert mk.fertig_zustand(False, 0) == "FEHLER"
    assert mk.abschluss_klasse([Klasse.STILL, Klasse.FEHLER, Klasse.HINWEIS]) is Klasse.FEHLER


def test_sammelzeile():
    assert mk.sammelzeile(0) == ""
    assert mk.sammelzeile(1) == "1 harmlose Meldung im Protokoll"
    assert mk.sammelzeile(3) == "3 harmlose Meldungen im Protokoll"


def _item(befehl, code, ausgabe="", status="failed"):
    return json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "status": status, "exit_code": code,
        "command": befehl, "aggregated_output": ausgabe}})


def test_codex_lesebefehl_code_eins_ist_still_ohne_live_zeile():
    zeile = _item("rg nichts core", 1)
    assert stiller_befehl(zeile)
    assert ereignis_uebersetzen(zeile) == ("", "", "")  # kein "Werkzeugaufruf fehlgeschlagen (Code 1)"


def test_codex_echter_fehler_bleibt_sichtbar():
    zeile = _item("make", 2, "Fehler")
    assert not stiller_befehl(zeile)
    assert ereignis_uebersetzen(zeile)[0] == "hinweis"


def _klient(tmp_path=None):
    from core import sitzung
    klient = sitzung.Sitzung(SimpleNamespace())
    return sitzung, klient


def _ergebnis(sitzung, klient, befehl, code):
    eintrag = {"name": "Bash", "ziel": befehl, "ergebnis": ""}
    klient._protokoll = {"werkzeug_index": {"t": eintrag}, "ablehnungen": [], "hinweise": []}
    klient.bei_ereignis = Mock()
    klient._protokoll_ergebnisse_erfassen(sitzung.UserMessage(content=[
        sitzung.ToolResultBlock(tool_use_id="t", content=f"Exit code {code}", is_error=True)]))
    return klient


@pytest.mark.parametrize("befehl,code", [
    ("grep nix .", 1), ("systemctl is-active x", 3), ("sleep 300", 137)])
def test_claude_still_gibt_nichts_live_aus(befehl, code):
    sitzung, klient = _klient()
    _ergebnis(sitzung, klient, befehl, code)
    klient.bei_ereignis.assert_not_called()
    assert not klient.schritte
    assert klient._bilanz.auswerten()["harmlos"] == 1


def test_claude_echter_befehlsfehler_ist_wichtig_aber_nicht_live():
    sitzung, klient = _klient()
    _ergebnis(sitzung, klient, "make bauen", 2)
    klient.bei_ereignis.assert_not_called()  # Fehler erst im Schlussblock
    bilanz = klient._bilanz.auswerten()
    assert bilanz["wichtig"] == 1 and bilanz["harmlos"] == 0


def test_bericht_zeigt_schlussblock_ganz_unten():
    from core.fenster import Werkbank
    bank = SimpleNamespace(projekt=SimpleNamespace(name="p"), letzter_auftrag="a",
                           letzter_verbrauch=None, modell="sonnet", faden=None)
    bilanz = {"gesamt": 3, "wichtig": 0, "behoben": 1, "harmlos": 2, "wichtig_texte": ()}
    bericht = Werkbank._bericht_bauen(bank, {"antwort": "ok", "bilanz": bilanz})
    assert bericht.rstrip().endswith("Meldungen: 3. Wichtig: 0. Im Lauf behoben: 1. Harmlos: 2.")
    assert "Meldungen:" not in Werkbank._bericht_bauen(bank, {"antwort": "ok"})

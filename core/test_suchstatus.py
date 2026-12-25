"""Anzeige für Rückgabecodes von Suchbefehlen und Dienststatusabfragen."""

import json

import pytest

from core.fremdbauer_anzeige import ereignis_uebersetzen
from core.suchstatus import suchstatus


@pytest.mark.parametrize("befehl,ausgabe,erwartet", [
    ("pgrep unauffindbar", "", "keine Treffer"),
    ("rg 'a b' .", "", "keine Treffer"),
    ("/bin/bash -lc 'grep fehlt datei'", "", "keine Treffer"),
    ("find . -name fehlt", "", "keine Treffer"),
    ("ls fehlt", "ls: fehlt: No such file or directory", "nicht vorhanden"),
    ("test -f fehlt", "", "nicht vorhanden"),
    ("[ -d fehlt ]", "", "nicht vorhanden"),
    ("systemctl status angehalten", "Active: inactive", "nicht vorhanden"),
])
def test_suche_zeigt_code_eins_neutral(befehl, ausgabe, erwartet):
    assert suchstatus(befehl, 1, ausgabe) == erwartet
    zeile = json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "status": "failed", "exit_code": 1,
        "command": befehl, "aggregated_output": ausgabe,
    }})
    assert ereignis_uebersetzen(zeile) == ("", "", "")  # STILL: keine Live-Zeile


@pytest.mark.parametrize("statusabfrage", ["status", "is-active", "is-enabled"])
@pytest.mark.parametrize("option", ["", "--user "])
def test_dienststatus_zeigt_code_drei_neutral(statusabfrage, option):
    befehl = f"systemctl {option}{statusabfrage} angehalten.service"
    ausgabe = "Active: inactive"
    assert suchstatus(befehl, 3, ausgabe) == "Dienst läuft nicht"
    zeile = json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "status": "failed", "exit_code": 3,
        "command": befehl, "aggregated_output": ausgabe,
    }})
    assert ereignis_uebersetzen(zeile) == ("", "", "")  # STILL: keine Live-Zeile


@pytest.mark.parametrize("befehl,code,ausgabe", [
    ("rg fehlt .", 3, ""), ("systemctl --user restart fehlt", 3, ""),
    ("systemctl status fehlt", 2, ""), ("systemctl --user status fehlt", 4, ""),
    ("rg fehlt .", 2, ""), ("pgrep fehlt", -9, ""), ("find .", 1, "find: Permission denied"),
    ("grep fehlt .", 1, "Timeout"), ("ls fehlt", 2, "No such file or directory"),
    ("build", 1, ""), ("grep fehlt a && build", 1, ""), ("systemctl restart fehlt", 1, ""),
    ("systemctl status fehlt", 1, "Failed to connect to bus"),
    ("ls .", 1, "Permission denied"),
])
def test_echte_fehler_bleiben_rot(befehl, code, ausgabe):
    zeile = json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "status": "failed", "exit_code": code,
        "command": befehl, "aggregated_output": ausgabe,
    }})
    # Echte Fehlschläge bleiben sichtbar (mindestens Hinweis), nie still.
    assert ereignis_uebersetzen(zeile)[:2] == ("hinweis", "werkzeug")


def test_claude_ergebnis_verwendet_neutralen_hinweis():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from core import sitzung

    klient = sitzung.Sitzung(SimpleNamespace())
    klient._melde = Mock()
    eintrag = {"name": "Bash", "ziel": "pgrep fehlt", "ergebnis": ""}
    klient._protokoll = {"werkzeug_index": {"suche": eintrag}}
    nachricht = sitzung.UserMessage(content=[
        sitzung.ToolResultBlock(tool_use_id="suche", content="Exit code 1", is_error=True)
    ])
    klient._protokoll_ergebnisse_erfassen(nachricht)
    assert eintrag["ergebnis"] == "keine Treffer"
    klient._melde.assert_called_once_with(sitzung.Zustand.SUCHT, "keine Treffer", "keine Treffer",
                                            still=True, befehl="pgrep fehlt", code=1)

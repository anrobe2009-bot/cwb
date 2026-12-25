"""Zählung und Einstufung der Fehlerbilanz (core/fehlerbilanz.py)."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import fehlerbilanz as fb
from core import meldungsklassen as mk
from core.meldungsklassen import Klasse


def _protokoll():
    return fb.Protokoll()


def test_grep_ohne_treffer_ist_harmlos():
    p = _protokoll()
    p.ereignis("befehl", mk.befehl_klasse("grep x datei", 1), "Code 1", "grep x datei", 1)
    b = p.auswerten()
    assert (b["gesamt"], b["wichtig"], b["behoben"], b["harmlos"]) == (1, 0, 0, 1)


def test_sleep_abgebrochen_137_ist_harmlos():
    p = _protokoll()
    p.ereignis("befehl", mk.befehl_klasse("sleep 300", 137), "abgebrochen", "sleep 300", 137)
    assert p.auswerten()["harmlos"] == 1


def test_verweigerter_zugriff_ist_harmlos():
    p = _protokoll()
    p.ereignis("zugriff", mk.zugriff_klasse("Dateizugriff außerhalb des Projekts", False), "x")
    assert p.auswerten()["harmlos"] == 1


def test_bau_rot_ist_wichtig_mit_ursache():
    p = _protokoll()
    p.ereignis("befehl", mk.befehl_klasse("make bauen", 2, "error"), "Befehl endete mit Code 2: make bauen",
               "make bauen", 2)
    b = p.auswerten()
    assert b["wichtig"] == 1
    assert b["wichtig_texte"] == ("Befehl endete mit Code 2: make bauen",)
    assert "Wichtig: Befehl endete mit Code 2: make bauen" in fb.block(b)


def test_erfolgreiche_wiederholung_ist_behoben():
    p = _protokoll()
    p.ereignis("befehl", Klasse.HINWEIS, "Code 1", "pytest core", 1)
    p.erfolg("pytest   core")  # Leerzeichen werden normiert
    b = p.auswerten()
    assert (b["wichtig"], b["behoben"]) == (0, 1)


def test_erfolg_vor_dem_fehlschlag_behebt_nichts():
    p = _protokoll()
    p.erfolg("make")
    p.ereignis("befehl", Klasse.HINWEIS, "Code 2", "make", 2)
    assert p.auswerten()["wichtig"] == 1


def test_schlussblock_wie_im_auftrag():
    p = _protokoll()
    for i in range(10):
        p.ereignis("befehl", Klasse.STILL, "still", f"grep {i} x", 1)
    p.ereignis("befehl", Klasse.HINWEIS, "a", "make a", 1)
    p.ereignis("befehl", Klasse.HINWEIS, "b", "make b", 1)
    p.erfolg("make a")
    p.erfolg("make b")
    assert fb.block(p.auswerten()) == "Meldungen: 12. Wichtig: 0. Im Lauf behoben: 2. Harmlos: 10."


def test_ohne_meldungen_kein_block():
    assert fb.block(_protokoll().auswerten()) == ""
    assert fb.block(None) == ""


def test_zusammenfuehren():
    a = {"gesamt": 2, "wichtig": 1, "behoben": 0, "harmlos": 1, "wichtig_texte": ("x",)}
    b = {"gesamt": 1, "wichtig": 0, "behoben": 1, "harmlos": 0, "wichtig_texte": ()}
    z = fb.zusammenfuehren(a, b, None)
    assert (z["gesamt"], z["wichtig"], z["behoben"], z["harmlos"]) == (3, 1, 1, 1)


# -- Claude: nichts live, alles im Protokoll ---------------------------------

def _claude(befehle):
    from core import sitzung
    klient = sitzung.Sitzung(SimpleNamespace())
    klient.bei_ereignis = Mock()
    ids = {str(i): {"name": "Bash", "ziel": b, "ergebnis": ""} for i, (b, _) in enumerate(befehle)}
    klient._protokoll = {"werkzeug_index": ids, "ablehnungen": [], "hinweise": []}
    for i, (_, code) in enumerate(befehle):
        inhalt = f"Exit code {code}" if code else "ok"
        klient._protokoll_ergebnisse_erfassen(sitzung.UserMessage(content=[
            sitzung.ToolResultBlock(tool_use_id=str(i), content=inhalt, is_error=bool(code))]))
    return klient


def test_claude_live_bleibt_still_und_bilanz_zaehlt():
    klient = _claude([("grep a .", 1), ("sleep 300", 137), ("make bauen", 2),
                      ("pytest x", 1), ("pytest x", 0)])
    klient.bei_ereignis.assert_not_called()
    assert not klient.schritte
    b = klient._bilanz.auswerten()
    assert (b["gesamt"], b["wichtig"], b["behoben"], b["harmlos"]) == (4, 1, 1, 2)
    assert b["wichtig_texte"] == ("Befehl endete mit Code 2: make bauen",)


def test_claude_ablehnung_wird_nicht_gemeldet():
    from core import sitzung
    klient = sitzung.Sitzung(SimpleNamespace())
    klient.bei_ereignis = Mock()
    klient._melde(sitzung.Zustand.FUEHRT_AUS, "Dateizugriff außerhalb des Projekts",
                  ablehnung=True, still=True)
    klient.bei_ereignis.assert_not_called()
    assert klient._bilanz.auswerten()["harmlos"] == 1


def test_echter_abbruch_wird_weiter_sofort_gemeldet():
    from core import sitzung
    klient = sitzung.Sitzung(SimpleNamespace())
    klient.bei_ereignis = Mock()
    klient._melde(sitzung.Zustand.FEHLER, "Fehler", "Ausführer abgestürzt")
    klient.bei_ereignis.assert_called_once()


# -- Codex: Befehle aus der JSON-Zeile ---------------------------------------

def _zeile(befehl, code, ausgabe=""):
    return json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "status": "failed" if code else "completed",
        "exit_code": code, "command": befehl, "aggregated_output": ausgabe}})


def test_codex_bilanz_und_live_unterdrueckung():
    from core import bauer_extern
    from core.fenster import bauer_anzeigezeile
    p = _protokoll()
    for z in (_zeile("rg x core", 1), _zeile("make", 2, "Fehler"), _zeile("make", 0),
              _zeile("cargo build", 2, "Fehler")):
        bauer_extern._befehl_erfassen(z, p)
    b = p.auswerten()
    assert (b["gesamt"], b["wichtig"], b["behoben"], b["harmlos"]) == (3, 1, 1, 1)
    # Live-Zeile für fehlgeschlagene Befehle entfällt
    assert bauer_anzeigezeile(_zeile("make", 2, "Fehler")) == ("", "")
    assert bauer_anzeigezeile(_zeile("rg x core", 1)) == ("", "")


# --- Version 1.15.1: weitere harmlose Fälle (echte Berichte vom 08.12.) ---------------

def _bilanz(befehl, code, ausgabe="", gescheitert=False):
    p = _protokoll()
    p.ereignis("befehl", mk.befehl_klasse(befehl, code, ausgabe), f"Code {code}", befehl, code)
    return p.auswerten(gescheitert)


def test_code_none_bei_sleep_ist_harmlos():
    b = _bilanz("cd /x && sleep 45; tail -c 300 /x/lauf.log", None)
    assert (b["wichtig"], b["harmlos"]) == (0, 1)


def test_code_144_bei_selbstabbruch_ist_harmlos():
    b = _bilanz("systemctl --user status a; for p in $(pgrep -f foo); do kill $p; done", 144)
    assert (b["wichtig"], b["harmlos"]) == (0, 1)


def test_code_1_mit_grep_am_kettenende_ist_harmlos():
    b = _bilanz("cd /x; env | grep -E 'PFAD|HOME'", 1)
    assert (b["wichtig"], b["harmlos"]) == (0, 1)


def test_python_heredoc_code_2_ist_lesend_harmlos():
    befehl = "cd /x; python3 - <<'EOF'\nimport json\nprint(json.load(open('a.json')))\nEOF"
    b = _bilanz(befehl, 2, "SyntaxError")
    assert (b["wichtig"], b["harmlos"]) == (0, 1)


def test_lesebefehl_mit_fehler_bei_gescheitertem_auftrag_bleibt_wichtig():
    b = _bilanz("cat /x/fehlt.txt", 1, "cat: /x/fehlt.txt: No such file", gescheitert=True)
    assert b["wichtig"] == 1


def test_befehl_gleicher_art_spaeter_erfolgreich_ist_behoben():
    p = _protokoll()
    befehl = "cd /x && .venv/bin/python -m pytest core/test_a.py"
    p.ereignis("befehl", Klasse.HINWEIS, "Code 2", befehl, 2)
    p.erfolg("cd /x && .venv/bin/python -m pytest core/test_a.py -q")
    b = p.auswerten()
    assert (b["wichtig"], b["behoben"]) == (0, 1)


def test_python_schreibzugriff_ist_nicht_lesend():
    b = _bilanz("python3 -c \"open('a','w').write('x')\"", 2)
    assert b["wichtig"] == 1


def test_gradle_exit_1_bleibt_wichtig():
    b = _bilanz("cd /x && ./gradlew assembleDebug", 1, "FAILURE: Build failed")
    assert b["wichtig"] == 1


def test_pytest_rot_bleibt_wichtig():
    assert _bilanz(".venv/bin/python -m pytest core/test_x.py", 1, "1 failed")["wichtig"] == 1


def test_push_fehlgeschlagen_bleibt_wichtig():
    assert _bilanz("git push origin main", 1, "rejected")["wichtig"] == 1


def test_anderer_befehl_spaeter_behebt_nichts():
    p = _protokoll()
    p.ereignis("befehl", Klasse.HINWEIS, "Code 1", "git push origin main", 1)
    p.erfolg("git status")
    assert p.auswerten()["wichtig"] == 1


# --- Version 1.16.1: Code 4 bei systemctl, Code 130 bei abgebrochenen Wartebefehlen ---
def test_systemctl_is_active_code_3_und_4_still():
    from core.meldungsklassen import Klasse, befehl_klasse
    assert befehl_klasse("systemctl is-active cwb-waechter", 3) is Klasse.STILL
    assert befehl_klasse("systemctl --user is-active gibtsnicht", 4) is Klasse.STILL
    assert befehl_klasse("systemctl restart x", 4) is Klasse.HINWEIS


def test_grep_ohne_treffer_und_abbruchcodes_still():
    from core.meldungsklassen import Klasse, befehl_klasse
    assert befehl_klasse("rg foo core", 1) is Klasse.STILL
    assert befehl_klasse("sleep 60; tail log", 130) is Klasse.STILL
    assert befehl_klasse("tail -f /tmp/x.log", 137) is Klasse.STILL
    assert befehl_klasse("python3 tool.py", 130) is Klasse.HINWEIS

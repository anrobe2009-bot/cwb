"""Reine Logik fuer automatische Ausführerwechsel bei Startausfällen."""

from pathlib import Path

import pytest

from core import auftragswerkzeuge as aw, bauer_extern, pfade, revolver


BAU_AUFTRAG = "Werkzeuge: Lesen im Projekt, Ändern im Projekt, Bauen und Testen\nBaue test.py"


def test_schalter_ist_lokal_an_und_explizit_aus_schaltbar():
    assert pfade.ausfallwechsel_lesen({}) is True
    assert pfade.ausfallwechsel_lesen({pfade.AUSFALLWECHSEL_SCHLUESSEL: False}) is False


def test_export_setzt_schalter_und_vorlage_aus():
    skript = (Path(__file__).resolve().parents[1] / "tools" / "export_oeffentlich.sh").read_text()
    assert 'replace("core/pfade.py", "AUSFALLWECHSEL_STANDARD = True", "AUSFALLWECHSEL_STANDARD = False")' in skript
    assert '"ausfallwechsel_automatisch": false' in skript


@pytest.mark.parametrize("laufzeit, erwartet", [(1, "Ausfall Code 1"), (14.9, "Ausfall Code 1"), (15.1, "")])
def test_code_eins_ohne_antwort_nur_in_startphase(laufzeit, erwartet):
    assert revolver.startphase_ausfall("Ausfall Code 1", laufzeit, "") == erwartet


def test_code_eins_mit_antwort_wechselt_nicht():
    assert revolver.startphase_ausfall("Ausfall Code 1", 2, "Ich habe schon Dateien geändert") == ""


@pytest.mark.parametrize("ausfall", ["Ausfall Anmeldefehler", "Ausfall Dienst nicht erreichbar", "Ausfall Zeitgrenze"])
def test_weitere_startausfaelle_werden_uebernommen(ausfall):
    assert revolver.startphase_ausfall(ausfall, 3, "") == ausfall


def test_start_zeitueberschreitung_ist_auch_nach_startfenster_ein_startausfall():
    ausfall = "Ausfall Start-Zeitüberschreitung"
    assert revolver.startphase_ausfall(ausfall, 16, "") == ausfall
    assert revolver.startphase_ausfall(ausfall, 16, "Teilantwort") == ""


def test_claude_sonnet_ohne_bash_ist_fuer_bauen_ungeeignet():
    grund = revolver.geeignetheit_grund("Claude", BAU_AUFTRAG, {}, claude_modell="claude-sonnet-5")
    assert "Bash" in grund and "Sandbox" in grund


def test_claude_sonnet_darf_ohne_bauen_und_kimi_darf_bauen():
    lesen = "Werkzeuge: Lesen im Projekt, Ändern im Projekt\nÄndere fenster.py"
    assert revolver.geeignetheit_grund("Claude", lesen, {}, claude_modell="claude-sonnet-5") == ""
    assert revolver.geeignetheit_grund("Kimi", BAU_AUFTRAG, {}, claude_modell="claude-sonnet-5") == ""


def test_ergo_bleibt_auf_ein_bis_zwei_dateien_begrenzt():
    assert revolver.geeignetheit_grund("Ergo", "Ändere a.py und b.py", {}) == ""
    assert "ein bis zwei" in revolver.geeignetheit_grund("Ergo", "Ändere a.py, b.py und c.py", {})


def test_netz_und_außerhalb_brauchen_ausreichendes_ersatzvertrauen():
    netz = "Werkzeuge: Lesen im Projekt, Veröffentlichen mit Netz\nVeröffentliche"
    ausserhalb = "Werkzeuge: Lesen im Projekt, Außerhalb des Projekts\nLies /tmp/x"
    assert "Netz" in revolver.geeignetheit_grund("Kimi", netz, {"vertrauen_kimi": "eng"})
    assert "Außerhalb" in revolver.geeignetheit_grund("Kimi", ausserhalb, {"vertrauen_kimi": "mittel"})
    assert revolver.geeignetheit_grund("Kimi", netz, {"vertrauen_kimi": "mittel"}) == ""


def test_ersatzvertrauen_wird_auf_original_gedeckelt():
    werte = {"vertrauen_kimi": "weit", "vertrauen_codex": "eng"}
    assert aw.vertrauen_gedeckelt(werte, "Kimi", "eng") == "eng"
    assert aw.vertrauen_gedeckelt(werte, "Kimi", "weit") == "weit"
    assert aw.vertrauen_gedeckelt(werte, "Codex", "weit") == "eng"


@pytest.mark.parametrize("text, erwartet", [
    ("Oberfläche in fenster.py barrierefrei umbauen", True),
    ("UI-Dialog und stil.qss anpassen", True),
    ("Nur Berechnung in zaehler.py ändern", False),
])
def test_oberflaechenarbeit_wird_erkannt(text, erwartet):
    assert revolver.oberflaechen_arbeit(text) is erwartet


def test_claude_wird_bei_hoeherem_vertrauen_als_original_uebersprungen():
    grund = revolver.geeignetheit_grund(
        "Claude", "Werkzeuge: Lesen im Projekt\nLies",
        {"vertrauen_claude": "weit"}, vertrauen_hoechstens="eng")
    assert "höher" in grund


def test_externes_prozessprofil_erhaelt_den_vertrauensdeckel(tmp_path, monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", lambda: {"vertrauen_codex": "weit"})
    gesehen = []
    original = bauer_extern.befehl_bauen

    def pruefen(*args):
        gesehen.append(args[4].vertrauen)
        return original(*args)

    monkeypatch.setattr(bauer_extern, "befehl_bauen", pruefen)
    bauer_extern.bauer_ausfuehren(
        "codex", tmp_path, "x", starter=Mock(side_effect=OSError("Start fehlgeschlagen")),
        vertrauen_hoechstens="eng")
    assert gesehen == ["eng"]

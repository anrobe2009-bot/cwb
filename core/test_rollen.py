"""Verwendet ausschließlich Attrappen für Connector, Messungen und Modellaufrufe."""

import hashlib
import hmac
import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from core import bruecke, rollen
from core.fehlerbilanz import Protokoll


@pytest.fixture
def projekt(tmp_path):
    return tmp_path / "projekt"


def test_matrix_ist_projektspezifisch_und_fehlende_rollen_sind_gesperrt(projekt):
    rollen.verwalten(projekt, {"aktion": "setzen", "rollen": {"bauen": ["Codex"],
                                                            "pruefen": ["claude-sonnet-5"]}})
    assert not rollen.auftragsgrund(projekt, "Baue", "Codex")
    assert rollen.auftragsgrund(projekt, "Baue", "Claude")
    assert not rollen.auftragsgrund(projekt, "# Rolle: prüfen", "Claude", "claude-sonnet-5")
    assert rollen.auftragsgrund(projekt, "Rolle: testen", "Codex")
    assert rollen.auftragsgrund(projekt, "Rolle: bauen\nRolle: testen", "Codex")


def test_auftrag_ohne_matrix_laeuft_und_beachtet_eingerichtete_matrix(projekt, monkeypatch):
    from core import fenster

    projekt.mkdir()
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {})
    ausfuehren = Mock(return_value=fenster.bauer_extern.Ergebnis("Fertig", 0))

    def lauf():
        return fenster.bauer_lauf("codex", projekt, "Rolle: installieren", Event(),
                                 ausfuehren=ausfuehren, verfuegbar=lambda: {"codex"},
                                 netz_klasse=Mock())

    assert lauf()["ok"]
    assert "Standardmatrix" in rollen.verwalten(projekt, {"aktion": "status"})
    assert "Standardmatrix" not in rollen.verwalten(projekt, {
        "aktion": "setzen", "rollen": {"installieren": ["Claude"]}})
    assert lauf()["rollenablehnung"] == "Codex ist für die Rolle installieren nicht eingetragen."
    ausfuehren.assert_called_once()


@pytest.mark.parametrize("ergebnisse", [[False] * 3, [False, True, False, True, True]])
def test_sperrschwellen_pro_modell_und_rolle_mit_manuellem_neustart(projekt, monkeypatch, ergebnisse):
    monkeypatch.setattr(rollen.pfade, "einstellungen_lesen", lambda: {})
    rollen.verwalten(projekt, {"aktion": "setzen", "rollen": {"bauen": ["Claude"], "testen": ["Claude"]}})
    for i, ok in enumerate(ergebnisse):
        auftrag = f"bruecke:{i}"
        rollen.erfassen(projekt, "Rolle: testen", "Claude", "claude-sonnet-5", {"tests": ok}, auftrag)
        rollen.erfassen(projekt, "Rolle: testen", "Claude", "claude-sonnet-5", {"tests": not ok}, auftrag)
        assert bool(rollen.grund(projekt, "testen", "Claude", "claude-sonnet-5")) == (
            i == len(ergebnisse) - 1)
    assert not rollen.grund(projekt, "bauen", "Claude", "claude-sonnet-5")
    assert not rollen.grund(projekt, "testen", "Claude", "claude-opus-5")
    assert "GESPERRT" in rollen.verwalten(projekt, {"aktion": "status"})
    rollen.verwalten(projekt, {"aktion": "entsperren", "rolle": "testen", "modell": "claude-sonnet-5"})
    assert not rollen.grund(projekt, "testen", "Claude", "claude-sonnet-5")


def test_gemessene_signale_zaehlen_einmal_pro_auftrag_und_verwenden_einstellungen(projekt, monkeypatch):
    monkeypatch.setattr(rollen.pfade, "einstellungen_lesen", lambda: {"qualitaet_fehlschlaege": 2})
    for nr, signal, wert in [(1, "app_abgestuerzt", True), (2, "pruefer", False)]:
        auftrag, meldung = rollen.erfassen(projekt, "", "Codex", "", {"tests": True}, str(nr))
        assert not meldung
        befehl = {"aktion": "messen", "auftrag": auftrag, "modell": "Codex",
                  "rolle": "bauen", "signal": signal, "wert": wert}
        stand = rollen.verwalten(projekt, befehl)
        assert stand == rollen.verwalten(projekt, befehl)
    assert "0/2 erfolgreich" in stand
    assert "GESPERRT" in stand
    assert "Qualitätskonto sperrt" in rollen.auftragsgrund(projekt, "Baue", "Codex")


def test_brueckenbefehl_prueft_signatur_und_wiederholung(projekt):
    schluessel = b"x" * 32
    datei = rollen.ordner(projekt).parent / "bruecke.hmac"
    datei.parent.mkdir(parents=True)
    datei.write_text(schluessel.hex())
    nachricht = {"projekt": "test", "nonce": "0" * 32,
                 "befehl": {"aktion": "setzen", "rollen": {"bauen": ["Codex"]}}}
    roh = json.dumps(nachricht, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    nachricht["signatur"] = hmac.new(schluessel, roh.encode(), hashlib.sha256).hexdigest()
    text = "#ROLLEN# " + json.dumps(nachricht)
    faden = bruecke.BrueckenFaden(Mock(), rollenprojekt=SimpleNamespace(name="test", pfad=projekt))
    auftrag = {"nummer": 3, "text": text, "projekt": "test"}
    with patch.object(bruecke, "zugangsdaten_lesen", return_value=object()), \
         patch.object(bruecke, "abholen", return_value=auftrag), \
         patch.object(bruecke, "bericht_hochladen") as bericht, \
         patch.object(bruecke, "quittieren") as quittieren, \
         patch.object(bruecke.eingangsordner, "ablegen") as ablegen:
        faden._einen_durchlauf()
        assert "bauen — Codex" in bericht.call_args.args[2]
        quittieren.assert_called_once()
        ablegen.assert_not_called()
    rollen.verwalten(projekt, {"aktion": "setzen", "rollen": {"bauen": ["Claude"]}})
    assert "bauen — Codex" in rollen.brueckenbefehl(projekt, "test", json.dumps(nachricht))
    assert not rollen.grund(projekt, "bauen", "Claude")
    nachricht["befehl"]["rollen"]["bauen"] = ["DeepSeek"]
    assert "Signatur" in rollen.brueckenbefehl(projekt, "test", json.dumps(nachricht))
    assert rollen.grund(projekt, "bauen", "DeepSeek")


def test_testmessung_erfasst_exitstatus_und_wiederholten_lauf():
    pro = Protokoll()
    pro.test_ergebnis("python -m pytest core", False)
    assert pro.auswerten()["tests"] is False
    pro.test_ergebnis("python -m pytest core", True)
    pro.test_ergebnis("echo pytest", False)
    assert pro.auswerten()["tests"] is True

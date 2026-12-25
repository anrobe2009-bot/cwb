"""OpenRouter-Prüfungen mit Attrappen und ohne QApplication."""

from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import bauer_extern, einstellungen, fenster, grundlagen
from core.revolver import Revolver
from core.test_bauer_extern import aufruf, projekt, schluessel, stub  # noqa: F401


MODELL = "anbieter/testmodell"
AUFTRAG = "Ausführer: OpenRouter\nProbe"


@pytest.fixture
def konfiguration(monkeypatch, tmp_path):
    werte = {"openrouter_modell": MODELL}
    datei = tmp_path / "openrouter.key"
    monkeypatch.setattr(bauer_extern, "SCHLUESSELDATEI", datei)
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", lambda: werte)
    monkeypatch.setattr(bauer_extern.shutil, "which", lambda _: "/attrappe/codex")
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: werte)
    monkeypatch.setattr(fenster, "_revolver", Revolver())
    return werte, datei


@pytest.mark.parametrize("kopfmodell", ["", "anbieter/kopfmodell"])
def test_ausfuehrer_und_modellvorrang(konfiguration, aufruf, projekt, schluessel, kopfmodell):
    assert fenster.ausfuehrer_erkennen(AUFTRAG) == "openrouter"
    text = f"Modell: {kopfmodell}\n{AUFTRAG}" if kopfmodell else AUFTRAG
    ergebnis = bauer_extern.bauer_ausfuehren(
        "openrouter", projekt, text,
        schluesseldatei=schluessel, starter=aufruf["starter"])
    assert not ergebnis.grund
    befehl = aufruf["befehl"]
    assert befehl[befehl.index("-m") + 1] == (kopfmodell or MODELL)
    assert 'default_permissions="cwb_auftrag"' in befehl
    assert "permissions.cwb_auftrag.network.enabled=false" in befehl


@pytest.mark.parametrize("fehlt", ["Modell", "Schlüssel"])
def test_fehlende_konfiguration(konfiguration, projekt, fehlt, caplog):
    werte, datei = konfiguration
    if fehlt == "Modell":
        werte.pop("openrouter_modell")
        datei.write_text("attrappe", encoding="utf-8")
    netz = Mock()
    ergebnis = fenster.bauer_lauf("openrouter", projekt, AUFTRAG, Event(),
                                  netz_klasse=netz, fest=True)
    netz.assert_not_called()
    assert not ergebnis["ok"]
    assert fehlt in ergebnis["bericht"] and fehlt in caplog.text


def test_fester_fehler_ohne_wechsel(konfiguration, aufruf, projekt, schluessel, monkeypatch):
    monkeypatch.setenv("STUB_MODUS", "fehler")
    ergebnis = bauer_extern.bauer_ausfuehren(
        "openrouter", projekt, AUFTRAG, schluesseldatei=schluessel, starter=aufruf["starter"])
    assert ergebnis.exitcode == 3 and ergebnis.grund
    assert len(aufruf["prozesse"]) == 1
    bank = Mock()
    kontext = {"bauer": "openrouter", "wechsel": []}
    bank._bauer_kontext = {**kontext, "fest": True}
    bank._bauer_faden = None
    bank._schliesst = False
    bank._fester_grund = fenster.Werkbank._fester_grund
    fenster.Werkbank._bauer_fertig.__wrapped__(
        bank, {"grund": ergebnis.grund, "ausfall": ergebnis.grund})
    bank._revolver_auswahl.assert_not_called()
    bank._patrone_wechseln.assert_not_called()
    meldung = fenster.Werkbank._fester_grund("OpenRouter", ergebnis.grund)
    bank._revolver_protokoll_schreiben.assert_called_once_with(
        kontext, "OpenRouter", "fehler", meldung)
    bank._verlauf_anhaengen.assert_called_once_with(meldung, "fehler")


@pytest.mark.parametrize("hat_modell,schluesselinhalt", [
    (True, "attrappe"), (False, "attrappe"), (True, ""), (True, None),
    (True, " \n"), (False, None),
])
def test_openrouter_nur_ausdruecklich_und_mit_modell_und_schluessel(
        konfiguration, hat_modell, schluesselinhalt):
    werte, datei = konfiguration
    if not hat_modell:
        werte.pop("openrouter_modell")
    if schluesselinhalt is not None:
        datei.write_text(schluesselinhalt, encoding="utf-8")
    werte["revolver_reihenfolge"] = ["OpenRouter"]
    bank = SimpleNamespace(nur_lesen=False, _claude_freigabe=lambda _: True)
    reihe, moeglich, _ = fenster.Werkbank._revolver_auswahl(
        bank, {"original": "Ausführer: Auto\nModell: anbieter/kopfmodell"})
    assert "OpenRouter" not in reihe and "OpenRouter" not in moeglich
    assert (not bauer_extern.openrouter_startgrund(werte, "")) == bool(
        hat_modell and (schluesselinhalt or "").strip())


def test_auto_wechsel_wird_angezeigt_und_protokolliert(konfiguration):
    werte, datei = konfiguration
    datei.write_text("attrappe", encoding="utf-8")
    werte["revolver_reihenfolge"] = ["Codex", "Ergo"]
    bank = Mock(nur_lesen=False)
    bank._revolver_gewaehlt.side_effect = lambda *a, **k: fenster.Werkbank._revolver_gewaehlt(
        bank, *a, **k)
    kontext = {"original": "Ausführer: Auto\nÄndere test.py", "wechsel": [],
               "versucht": {"Codex": "Limit"}}
    reihe, _, _ = fenster.Werkbank._revolver_auswahl(bank, kontext, nach="Codex")
    fenster.Werkbank._patrone_wechseln(bank, "Codex", reihe[0], "Limit", kontext)
    bank._verlauf_anhaengen.assert_called_once_with(kontext["wechsel"][0], "hinweis")
    assert "Codex -> Ergo" in kontext["wechsel"][0]
    bank._revolver_protokoll_schreiben.assert_called_once()
    assert bank._revolver_protokoll_schreiben.call_args.args[1:4] == (
        "Ergo", "wechsel", "Codex: Limit")


def test_modell_einstellung_speichern():
    dialog = Mock()
    dialog._werte_lesen.return_value = {}
    dialog.openrouter_modell_feld.text.return_value = f" {MODELL} "
    einstellungen.EinstellungenFenster._openrouter_modell_speichern(dialog)
    dialog._sichern.assert_called_once_with({"openrouter_modell": MODELL})


def test_ausgaberahmenfarbe_und_kontrast():
    farbe = grundlagen.farbe_fuer_ausfuehrer("OpenRouter")
    assert farbe not in {grundlagen.farbe_fuer_ausfuehrer(name) for name in
                         ("Claude", "Codex", "Kimi", "MiniMax", "DeepSeek", "unbekannt")}
    stil = grundlagen._ausgaberahmen_stil(
        (Path(__file__).resolve().parents[1] / "stil.qss").read_text(encoding="utf-8"))
    assert f'[ausfuehrerfarbe="{farbe}"]' in stil

    def leuchtdichte(hexfarbe):
        rgb = [int(hexfarbe[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * gewicht for v, gewicht in zip(linear, (0.2126, 0.7152, 0.0722)))

    for hintergrund in ("#0b0d10", "#101216", "#333a47"):
        assert (leuchtdichte(farbe) + 0.05) / (leuchtdichte(hintergrund) + 0.05) >= 4.5


@pytest.mark.parametrize("meldung", ["HTTP 401 Unauthorized", "invalid_api_key"])
def test_abgelehnter_schluessel(konfiguration, aufruf, projekt, schluessel, stub, meldung):
    _, datei = konfiguration
    datei.write_text("attrappe", encoding="utf-8")
    stub.write_text(
        "import sys\nsys.stdin.read()\n"
        f"print({('ERROR: ' + meldung)!r})\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    ergebnis = bauer_extern.bauer_ausfuehren(
        "openrouter", projekt, AUFTRAG, schluesseldatei=schluessel, starter=aufruf["starter"])
    assert "OpenRouter" in ergebnis.grund
    assert "Schlüssel abgelehnt" in ergebnis.grund
    assert not ergebnis.limit
    assert len(aufruf["prozesse"]) == 1
    netz = Mock()
    lauf = fenster.bauer_lauf(
        "openrouter", projekt, "Ausführer: Auto", Event(), auto=True,
        netz_klasse=lambda _: netz, ausfuehren=lambda *_: ergebnis)
    assert "Schlüssel abgelehnt" in lauf["ausfall"]
    netz.auftrag_zurueckbauen.assert_called_once_with(lauf["punkt"])

"""Werkzeug-Brücke mit lokalen Modell- und systemd-Attrappen."""

import asyncio
import json
from threading import Event
from unittest.mock import AsyncMock, Mock, patch

import pytest

from core import auftragswerkzeuge as aw, werkzeugbruecke as wb


@pytest.fixture
def projekt(tmp_path, monkeypatch):
    pfad = tmp_path / "projekt"
    pfad.mkdir()
    konfig = tmp_path / "einstellungen.json"
    monkeypatch.setattr(wb.pfade, "EINSTELLUNGEN_DATEI", konfig)
    konfig.with_name("werkzeugbruecke.json").write_text(json.dumps({str(pfad): {
        "bauen": {"befehl": ["/usr/bin/true"], "art": "bauen",
                  "modelle": {"DeepSeek": "mittel"}},
        "apk_installieren": {"befehl": ["/usr/bin/false"], "art": "geraet"},
    }}), encoding="utf-8")
    monkeypatch.setattr(wb.aw, "protokollieren", Mock())
    return pfad


@pytest.mark.parametrize("text", [
    "AKTION: bauen; id", "AKTION: /usr/bin/true", "AKTION: bauen\nWeiter",
    "```\nAKTION: bauen\n```", "AKTION: bauen\nAKTION: testen",
])
def test_marker_erlaubt_keine_befehle_oder_mehrdeutigkeit(text):
    assert wb.anforderung(text) is None


def test_projekt_werkzeuge_und_modellstufe(projekt, tmp_path):
    aktionen = wb.laden(projekt)
    assert wb.laden(tmp_path / "anderes-projekt") == {}
    assert wb.anforderung("Der Build steht an.\nAKTION: bauen") == "bauen"
    assert aktionen["apk_installieren"].freigabepflichtig
    eng = aw.Werkzeugzettel(aw.STANDARD, "eng")
    assert wb.ablehnung(aktionen["bauen"], eng, "Codex", False) == ""
    assert "mittel" in wb.ablehnung(aktionen["bauen"], eng, "DeepSeek", False)
    assert wb.ablehnung(aktionen["bauen"], eng, "Codex", True)
    assert wb.ablehnung(None, eng, "Codex", False)
    lesen = aw.Werkzeugzettel(frozenset({aw.LESEN}), "weit")
    assert wb.ablehnung(aktionen["bauen"], lesen, "Codex", False)


def test_systemd_fester_befehl_echte_exitnummer_und_geschwaerztes_log(projekt, monkeypatch):
    geheim = "kurzer-Testwert"
    monkeypatch.setenv("CWB_TEST_TOKEN", geheim)
    monkeypatch.setattr(wb.bauer_extern, "_schluessel_lesen", Mock(return_value="Datei-Testwert"))
    prozess = Mock(returncode=7)
    prozess.communicate.return_value = (f"Build fehlgeschlagen\n{geheim}\nDatei-Testwert", None)
    starter = Mock()
    starter.return_value.__enter__ = Mock(return_value=prozess)
    starter.return_value.__exit__ = Mock(return_value=False)
    code, ende = wb.starten(projekt, wb.laden(projekt)["bauen"], lambda: False, starter=starter)
    befehl = starter.call_args.args[0]
    assert befehl[0] == "/usr/bin/systemd-run"
    assert befehl[-1] == "/usr/bin/true"
    assert f"--working-directory={projekt}" in befehl
    assert "CWB_TEST_TOKEN" not in starter.call_args.kwargs["env"]
    assert code == "7"
    assert "Build fehlgeschlagen" in ende
    assert geheim not in ende and "Datei-Testwert" not in ende


@pytest.mark.parametrize("modell", ["codex", "kimi", "ergo", "deepseek"])
def test_externer_ausfuehrer_bekommt_log_zurueck(projekt, monkeypatch, modell):
    from core import fenster

    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {"vertrauen_deepseek": "mittel"})
    starten = Mock(return_value=("7", "| Test fehlgeschlagen"))
    monkeypatch.setattr(wb, "starten", starten)
    laufen = Mock(side_effect=[
        wb.bauer_extern.Ergebnis("AKTION: bauen", 0),
        wb.bauer_extern.Ergebnis("Ich habe den Fehler eingegrenzt.", 0),
    ])
    bericht = fenster.bauer_lauf(modell, projekt, "Auftrag", Event(),
                               ausfuehren=laufen, verfuegbar=lambda: {modell}, netz_klasse=Mock())
    assert bericht["ok"]
    assert "Ich habe den Fehler eingegrenzt." == bericht["antwort"]
    assert "EXIT=7" in laufen.call_args.args[2]
    assert "Test fehlgeschlagen" in laufen.call_args.args[2]
    assert "EXIT=7" in bericht["aktionsberichte"][0]
    assert starten.call_count == 1


@pytest.mark.parametrize("freigegeben", [True, False])
def test_geraet_erst_nach_freigabe(projekt, monkeypatch, freigegeben):
    from core import fenster

    aufrufe = []
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {})
    monkeypatch.setattr(wb, "starten", lambda *_: (aufrufe.append("ausgeführt") or "0", ""))

    def freigabe(name, modell):
        assert (name, modell) == ("apk_installieren", "Codex")
        assert aufrufe == []
        aufrufe.append("gefragt")
        return freigegeben

    laufen = Mock(side_effect=[wb.bauer_extern.Ergebnis("AKTION: apk_installieren", 0),
                               wb.bauer_extern.Ergebnis("Bericht", 0)])
    bericht = fenster.bauer_lauf("codex", projekt, "Auftrag", Event(),
                               ausfuehren=laufen, verfuegbar=lambda: {"codex"}, netz_klasse=Mock(),
                               bei_aktionsfreigabe=freigabe)
    assert aufrufe == (["gefragt", "ausgeführt"] if freigegeben else ["gefragt"])
    assert ("EXIT=0" if freigegeben else "nicht freigegeben") in bericht["aktionsberichte"][0]


def test_claude_setzt_dieselbe_sitzung_mit_log_fort(projekt, monkeypatch):
    from core import sitzung
    from core.test_sitzung_zwischenstand import assistent, ergebnis, sitzung_bauen

    class Klient:
        def __init__(self):
            self.anfragen = []

        async def query(self, text):
            self.anfragen.append(text)

        async def receive_response(self):
            if self.anfragen:
                antwort = ("Fertig nach Auswertung." if "EXIT=0" in self.anfragen[-1]
                           else "AKTION: bauen")
                yield assistent(antwort)
                yield ergebnis()

    klient = Klient()
    s = sitzung_bauen(klient)
    s.wache.projekt.pfad = projekt
    s._verbrauch_erfassen = Mock()
    s._nachtrag_stellen = AsyncMock()
    monkeypatch.setattr(sitzung, "einstellungen_lesen", lambda: {})
    monkeypatch.setattr(wb, "starten", Mock(return_value=("0", "| Build OK")))

    async def direkt(funktion, *argumente):
        return funktion(*argumente)

    monkeypatch.setattr(sitzung.asyncio, "to_thread", direkt)
    with patch.object(sitzung.claude_limits, "reserve_freigabe", return_value=(True, "", ())):
        bilanz = asyncio.run(asyncio.wait_for(s.auftrag("Bauen"), 5))
    assert bilanz["antwort"] == "Fertig nach Auswertung."
    assert len(klient.anfragen) == 2
    assert "Build OK" in klient.anfragen[1]
    assert "Claude Opus · EXIT=0" in bilanz["aktionsberichte"][0]


def test_rollenmatrix_ersetzt_keine_geraetefreigabe(projekt, monkeypatch):
    from core import fenster, rollen

    rollen.verwalten(projekt, {"aktion": "setzen", "rollen": {
        "bauen": ["Codex"], "installieren": ["Codex"]}})
    starten = Mock()
    monkeypatch.setattr(wb, "starten", starten)
    laufen = Mock(side_effect=[
        wb.bauer_extern.Ergebnis("AKTION: apk_installieren", 0),
        wb.bauer_extern.Ergebnis("Abgeschlossen", 0),
    ])
    freigabe = Mock(return_value=False)
    fenster.bauer_lauf("codex", projekt, "bauen", Event(), ausfuehren=laufen,
                       verfuegbar=lambda: ["codex"], netz_klasse=lambda _: Mock(),
                       bei_aktionsfreigabe=freigabe)
    freigabe.assert_called_once()
    starten.assert_not_called()


def test_gemessener_test_exitcode_der_werkzeugbruecke(projekt, monkeypatch):
    from core import fenster, rollen

    rollen.verwalten(projekt, {"aktion": "setzen", "rollen": {
        "bauen": ["Codex"], "testen": ["Codex"]}})
    aktion = wb.Aktion("tests", ("/usr/bin/false",), "testen", "eng", {})
    monkeypatch.setattr(wb, "laden", lambda _: {"tests": aktion})
    monkeypatch.setattr(wb, "starten", Mock(return_value=("1", "fehlgeschlagen")))
    laufen = Mock(side_effect=[
        wb.bauer_extern.Ergebnis("AKTION: tests", 0),
        wb.bauer_extern.Ergebnis("Abgeschlossen", 0),
    ])
    ergebnis = fenster.bauer_lauf("codex", projekt, "bauen", Event(), ausfuehren=laufen,
                                  verfuegbar=lambda: ["codex"], netz_klasse=lambda _: Mock())
    assert ergebnis["qualitaet"] == {"tests": False}

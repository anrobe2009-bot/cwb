"""Tests für DeepSeek und das Limit-Kennzeichen ohne Netzwerk."""

from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from core import bauer_extern


def test_deepseek_verfuegbar_wie_kimi(tmp_path, monkeypatch):
    assert bauer_extern.BAUER["deepseek"] == "deepseek/deepseek-v4-pro-0813"
    assert bauer_extern.BAUER_NAMEN["deepseek"] == "DeepSeek"

    datei = tmp_path / "test.key"
    vorhanden = Mock(return_value=False)
    groesse = Mock(return_value=SimpleNamespace(st_size=0))
    attrappe = SimpleNamespace(is_file=vorhanden, stat=groesse)
    attrappe.expanduser = lambda: attrappe
    monkeypatch.setattr(bauer_extern, "Path", lambda pfad: attrappe)
    assert bauer_extern.verfuegbare_bauer(datei, "/test/codex") == ["codex"]
    vorhanden.return_value = True
    assert bauer_extern.verfuegbare_bauer(datei, "/test/codex") == ["codex"]
    groesse.return_value.st_size = 10
    assert bauer_extern.verfuegbare_bauer(datei, "/test/codex") == [
        "codex", "kimi", "minimax", "ergo", "deepseek",
    ]
    assert bauer_extern.verfuegbare_bauer(datei, "") == []


@pytest.mark.parametrize(
    "text, exitcode, grund, limit",
    [
        ("Error: usage limit reached", 1, "deepseek endete mit Code 1.", True),
        ("Die Aufgabe wurde abgeschlossen.", 0, "", False),
    ],
)
def test_deepseek_ergebnis(tmp_path, monkeypatch, text, exitcode, grund, limit):
    monkeypatch.setattr(bauer_extern.openrouter_kosten, "verbrauch", lambda _: (0, 0))
    monkeypatch.setattr(bauer_extern, "_schluessel_lesen", lambda datei: "Platzhalter")

    def starter(befehl, **kwargs):
        assert befehl[befehl.index("-m") + 1] == "deepseek/deepseek-v4-pro-0813"
        ausgabedatei = Path(befehl[befehl.index("-o") + 1])
        ausgabedatei.write_text(text, encoding="utf-8")
        return SimpleNamespace(stdin=StringIO(), stdout=StringIO(),
                               poll=lambda: exitcode, returncode=exitcode)

    ergebnis = bauer_extern.bauer_ausfuehren(
        "deepseek", tmp_path, "Testauftrag",
        schluesseldatei=tmp_path / "test.key", starter=starter,
    )
    assert ergebnis.text == text
    assert ergebnis.exitcode == exitcode
    assert ergebnis.laufzeit_s > 0
    assert ergebnis.grund == grund
    assert ergebnis.limit is limit


def test_ergebnis_mit_bisherigen_positionsargumenten():
    assert bauer_extern.Ergebnis("Bericht", 0, 1.0, "").limit is False


@pytest.mark.parametrize("bauer", ["minimax", "deepseek"])
def test_ausgeschaltet_blockiert_vor_schluesselzugriff(tmp_path, monkeypatch, bauer):
    name = bauer_extern.BAUER_NAMEN[bauer]
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", lambda: {"revolver_aus": [name]})
    umgebung = Mock()
    starter = Mock()
    bei_start = Mock()
    monkeypatch.setattr(bauer_extern, "_kind_umgebung", umgebung)
    ergebnis = bauer_extern.bauer_ausfuehren(
        bauer, tmp_path, "Testauftrag", starter=starter, bei_start=bei_start)
    assert ergebnis.grund == f"Bauer ausgeschaltet: {name}"
    umgebung.assert_not_called()
    starter.assert_not_called()
    bei_start.assert_not_called()


def test_schalter_wird_unmittelbar_vor_prozessstart_neu_gelesen(tmp_path, monkeypatch):
    einstellungen = Mock(side_effect=[{}, {"revolver_aus": ["Codex"]}])
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", einstellungen)
    starter = Mock()
    ergebnis = bauer_extern.bauer_ausfuehren("codex", tmp_path, "Testauftrag", starter=starter)
    assert ergebnis.grund == "Bauer ausgeschaltet: Codex"
    starter.assert_not_called()



def test_startfehler_meldet_keinen_arbeitenden_bauer(tmp_path):
    starter = Mock(side_effect=FileNotFoundError)
    bei_start = Mock()
    ergebnis = bauer_extern.bauer_ausfuehren(
        "codex", tmp_path, "Testauftrag", starter=starter, bei_start=bei_start)
    assert ergebnis.grund == "Codex ist nicht installiert."
    starter.assert_called_once()
    bei_start.assert_not_called()


def test_konfigurierte_zeitgrenze_ohne_kindprozess(tmp_path, monkeypatch):
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen",
                        lambda: {"revolver_zeitgrenze_minuten": 0.5})
    monkeypatch.setattr(bauer_extern, "time", SimpleNamespace(monotonic=Mock(side_effect=[0, 31, 31])))
    prozess = SimpleNamespace(stdin=StringIO(), stdout=StringIO(), returncode=None)
    prozess.poll = lambda: prozess.returncode

    def beenden(kind):
        kind.returncode = -15

    stop = Mock(side_effect=beenden)
    monkeypatch.setattr(bauer_extern, "_beenden", stop)
    ergebnis = bauer_extern.bauer_ausfuehren("codex", tmp_path, "Test", starter=Mock(return_value=prozess))
    stop.assert_called_once_with(prozess)
    assert ergebnis.grund == "Zeitgrenze überschritten."
    assert ergebnis.laufzeit_s == 31
    assert ergebnis.limit is False
    assert bauer_extern._zeitgrenze({}) == 1200


def test_start_zeitgrenze_ohne_jede_cli_meldung(tmp_path, monkeypatch):
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", dict)
    monkeypatch.setattr(
        bauer_extern, "time",
        SimpleNamespace(monotonic=Mock(side_effect=[0, 0, 16, 16, 61, 61]),
                        sleep=lambda _sekunden: None))
    prozess = SimpleNamespace(stdin=StringIO(), stdout=StringIO(), returncode=None)
    prozess.poll = lambda: prozess.returncode

    def beenden(kind):
        kind.returncode = -15

    stop = Mock(side_effect=beenden)
    monkeypatch.setattr(bauer_extern, "_beenden", stop)
    ergebnis = bauer_extern.bauer_ausfuehren(
        "codex", tmp_path, "Test", zeitgrenze_s=60,
        starter=Mock(return_value=prozess))
    stop.assert_called_once_with(prozess)
    assert ergebnis.grund == "Start-Zeitüberschreitung."
    assert ergebnis.laufzeit_s == 16
    assert ergebnis.limit is False


def test_leere_antwort_cli_429_ohne_rohtext(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", dict)
    stdout = StringIO('{"type":"error","message":"HTTP 429: INTERNER_PLATZHALTER"}\n')
    prozess = SimpleNamespace(stdin=StringIO(), stdout=stdout, poll=lambda: 1, returncode=1)
    ergebnis = bauer_extern.bauer_ausfuehren("codex", tmp_path, "Test", starter=Mock(return_value=prozess))
    assert ergebnis.limit
    assert ergebnis.nur_drosselung
    assert ergebnis.text == ""
    assert "HTTP-/Kontingentlimit" in caplog.text
    assert "INTERNER_PLATZHALTER" not in caplog.text


@pytest.mark.parametrize("zeile", [
    '2026-11-26T09:15:10Z ERROR codex: Usage limit reached. Resets 3pm.',
    '{"type":"turn.failed","error":{"code":"usage_limit_reached","message":"Resets 3pm."}}',
    "You've hit your limit. Resets 3pm.",
])
def test_codex_limit_benutzt_reset_aus_meldung(tmp_path, monkeypatch, zeile):
    from datetime import datetime

    jetzt = datetime(2026, 11, 26, 9, 15)
    monkeypatch.setattr(bauer_extern, "datetime", SimpleNamespace(now=lambda: jetzt))
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", dict)
    prozess = SimpleNamespace(stdin=StringIO(), stdout=StringIO(zeile),
                              poll=lambda: 1, returncode=1)
    ergebnis = bauer_extern.bauer_ausfuehren(
        "codex", tmp_path, "Test", starter=Mock(return_value=prozess))
    assert ergebnis.limit
    assert ergebnis.freigabe == jetzt.replace(hour=15, minute=0)


@pytest.mark.parametrize("bauer", ["kimi", "minimax", "ergo", "deepseek", "openrouter"])
def test_tageslimit_stoppt_auch_explizite_wahl_vor_start(tmp_path, monkeypatch, bauer):
    kosten = bauer_extern.openrouter_kosten
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", lambda: {"openrouter_modell": "a/b"})
    monkeypatch.setattr(bauer_extern, "_schluessel_lesen", lambda _: "Attrappe")
    monkeypatch.setattr(kosten, "verbrauch", lambda _: (21, 2))
    starter = Mock()
    ergebnis = bauer_extern.bauer_ausfuehren(
        bauer, tmp_path, f"Ausführer: {bauer}\nÄndere a.py", starter=starter)
    assert ergebnis.grund == kosten.LIMIT
    assert not ergebnis.limit
    starter.assert_not_called()


def test_kostenpruefung_stoppt_laufenden_bauer(tmp_path, monkeypatch):
    kosten = bauer_extern.openrouter_kosten
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", lambda: {kosten.TAG_USD: 4})
    monkeypatch.setattr(bauer_extern, "_schluessel_lesen", lambda _: "Attrappe")
    monkeypatch.setattr(kosten, "ABSTAND", 0)
    monkeypatch.setattr(kosten, "verbrauch", Mock(side_effect=[(21, 3), (22, 4)]))
    prozess = SimpleNamespace(stdin=StringIO(), stdout=StringIO(), returncode=None)
    prozess.poll = lambda: prozess.returncode
    stop = Mock(side_effect=lambda kind: setattr(kind, "returncode", -15))
    monkeypatch.setattr(bauer_extern, "_beenden", stop)
    ergebnis = bauer_extern.bauer_ausfuehren(
        "kimi", tmp_path, "Ändere a.py", starter=Mock(return_value=prozess))
    stop.assert_called_once_with(prozess)
    assert ergebnis.grund == kosten.LIMIT
    assert not ergebnis.limit


def test_tageswechsel_und_unbekannter_verbrauch(monkeypatch):
    kosten = bauer_extern.openrouter_kosten
    monkeypatch.setattr(kosten, "verbrauch", Mock(side_effect=[(10, 2), (10, 0), ValueError()]))
    assert kosten.pruefen("", 2) == kosten.LIMIT
    assert kosten.pruefen("", 2) == ""
    assert kosten.pruefen("", 2) == kosten.FEHLER
    assert kosten.tageslimit({kosten.TAG_USD: "NaN"}) == 2

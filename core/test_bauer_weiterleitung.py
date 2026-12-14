"""
Tests fuer die Bauerwahl in core/fenster.py (Schritt 2): Erkennung der
Zeile "Ausführer: X", Weiterleitung an core/bauer_extern.py statt an Claude,
Sicherungspunkt vor dem Lauf, kein stilles Ausweichen auf Claude.

Keine echte Werkbank, kein echter Codex, kein Netz: bauer_extern und GitNetz
sind nachgebildet.

Aufruf: .venv/bin/python -m pytest core/test_bauer_weiterleitung.py -q
"""

import os
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import fenster  # noqa: E402
from core.bauer_extern import Ergebnis  # noqa: E402


@pytest.mark.parametrize("text,erwartet", [
    ("# Ausführer: Codex\nBaue etwas", "codex"),
    ("Ausführer: Kimi\nBaue etwas", "kimi"),
    ("Text davor\nausführer: MINIMAX\nText danach", "minimax"),
    ("  #  AUSFÜHRER :  codex  \nx", "codex"),
    ("Ausfuehrer: Kimi", "kimi"),
    ("Ausführer: Claude\nx", "claude"),
    ("Ausführer: Unbekannt\nx", None),
    ("Kein Ausführer in diesem Text", None),
    ("Der Ausführer: Kimi macht das", None),  # nur eine eigene Zeile zaehlt
    ("", None),
])
def test_ausfuehrer_erkennen(text, erwartet):
    assert fenster.ausfuehrer_erkennen(text) == erwartet


class _Netz:
    aufrufe: list = []

    def __init__(self, pfad):
        self.pfad = pfad

    def sicherungspunkt(self, auftrag):
        _Netz.aufrufe.append(("punkt", auftrag))
        return SimpleNamespace(kennung="abc")

    def geaenderte_dateien(self, punkt):
        _Netz.aufrufe.append(("geaendert", punkt.kennung))
        return ["a.py", "b/c.py"]


@pytest.fixture(autouse=True)
def _leeren():
    _Netz.aufrufe = []


def test_lauf_ruft_sicherungspunkt_und_bauer(tmp_path):
    ausfuehren = mock.Mock(return_value=Ergebnis("Fertig gebaut.", 0, 12.4))
    ergebnis = fenster.bauer_lauf(
        "kimi", tmp_path, "Auftrag", threading.Event(), ausfuehren=ausfuehren,
        verfuegbar=lambda: ["codex", "kimi"], netz_klasse=_Netz)
    assert _Netz.aufrufe[0] == ("punkt", "Auftrag")  # vor dem Lauf
    ausfuehren.assert_called_once()
    assert ausfuehren.call_args.args[:3] == ("kimi", tmp_path, "Auftrag")
    assert ergebnis["ok"] is True
    zeilen = ergebnis["bericht"].splitlines()
    assert zeilen[0] == "Ausführer: Kimi"
    assert zeilen[1] == "Laufzeit: 12 s"
    assert "Fertig gebaut." in ergebnis["bericht"]
    assert zeilen.index("Fertig gebaut.") < zeilen.index("Geänderte Dateien:")
    assert zeilen[-2:] == ["- a.py", "- b/c.py"]
    assert ergebnis["geaendert"] == ["a.py", "b/c.py"]


def test_nicht_verfuegbar_kein_ausweichen(tmp_path):
    ausfuehren = mock.Mock()
    netz = mock.Mock()
    ergebnis = fenster.bauer_lauf(
        "minimax", tmp_path, "Auftrag", threading.Event(), ausfuehren=ausfuehren,
        verfuegbar=lambda: ["codex"], netz_klasse=netz)
    ausfuehren.assert_not_called()
    netz.assert_not_called()  # gar nichts angefasst, auch kein Sicherungspunkt
    assert ergebnis["ok"] is False
    assert "Bauer MiniMax nicht verfügbar, Auftrag nicht ausgeführt" in ergebnis["bericht"]


def test_nur_lesen_gibt_nichts_weiter(tmp_path):
    ausfuehren = mock.Mock()
    ergebnis = fenster.bauer_lauf(
        "codex", tmp_path, "x", threading.Event(), nur_lesen=True, ausfuehren=ausfuehren,
        verfuegbar=lambda: ["codex"], netz_klasse=_Netz)
    ausfuehren.assert_not_called()
    assert ergebnis["ok"] is False and "Nur-Lesen" in ergebnis["bericht"]


def test_fehler_im_bauer_wird_berichtet(tmp_path):
    ausfuehren = mock.Mock(return_value=Ergebnis("", 3, 2.0, "codex endete mit Code 3 ohne Antwort."))
    ergebnis = fenster.bauer_lauf(
        "codex", tmp_path, "x", threading.Event(), ausfuehren=ausfuehren,
        verfuegbar=lambda: ["codex"], netz_klasse=_Netz)
    assert ergebnis["ok"] is False
    assert "Hinweis: codex endete mit Code 3" in ergebnis["bericht"]


def _traeger():
    """Platzhalter fuer Werkbank: alles ein Mock, die echte Methode laeuft."""
    traeger = mock.MagicMock()
    traeger.faden.sitzung = object()
    return traeger


def _starten(traeger, text):
    fenster.Werkbank._auftrag_starten(traeger, text, [], bruecke_nummer=7, block_nummer=3)


def test_auftrag_mit_zeile_geht_an_bauer_nicht_an_claude():
    traeger = _traeger()
    _starten(traeger, "Ausführer: Codex\nMach was")
    traeger._bauer_starten.assert_called_once_with("codex", "Ausführer: Codex\nMach was",
                                                    7, 3, None,
                                                    auto=traeger._revolver_kontext.return_value)
    traeger.faden.auftrag_geben.assert_not_called()


def test_auftrag_ohne_zeile_oder_mit_claude_bleibt_bei_claude():
    for text in ("Mach was", "Ausführer: Claude\nMach was"):
        traeger = _traeger()
        _starten(traeger, text)
        traeger._bauer_starten.assert_not_called()
        traeger.faden.auftrag_geben.assert_called_once()


def test_bauer_starten_nutzt_eigenen_faden():
    traeger = _traeger()
    traeger.projekt.pfad = Path("/tmp/x")
    traeger.nur_lesen = False
    with mock.patch.object(fenster, "BauerFaden") as faden_klasse:
        fenster.Werkbank._bauer_starten(traeger, "kimi", "Text", None, None, None)
    faden_klasse.assert_called_once_with("kimi", Path("/tmp/x"), "Text", False, traeger)
    faden_klasse.return_value.start.assert_called_once()
    traeger.sprecher.sprich.assert_not_called()
    traeger.faden.auftrag_geben.assert_not_called()


def test_bauer_fertig_sagt_fertig_laedt_hoch_und_macht_weiter():
    traeger = _traeger()
    traeger._bauer_kontext = {"bauer": "codex", "bruecke_nummer": 5, "eingang_datei": None}
    traeger._bauer_faden = None
    traeger._bericht_datei_speichern.return_value = None
    ergebnis = {"ok": True, "bericht": "Ausführer: Codex", "antwort": "ok", "punkt": None,
                "geaendert": [], "grund": ""}
    fenster.Werkbank._bauer_fertig.__wrapped__(traeger, ergebnis) \
        if hasattr(fenster.Werkbank._bauer_fertig, "__wrapped__") \
        else fenster.Werkbank._bauer_fertig(traeger, ergebnis)
    traeger.sprecher.sprich.assert_called_once_with("Codex fertig.", art="fertig")
    traeger._bruecke_bericht_hochladen.assert_called_once_with(5, "Ausführer: Codex")
    traeger._naechsten_starten.assert_called_once()
    assert traeger._auftrag_laeuft is False


def test_bauerfaden_meldet_ergebnis():
    erhalten = []
    with mock.patch.object(fenster, "bauer_lauf", return_value={"ok": True}) as lauf:
        faden = fenster.BauerFaden("codex", Path("/tmp/x"), "T", False)
        faden.fertig_da.connect(erhalten.append)
        faden.run()
    assert erhalten == [{"ok": True}]
    assert lauf.call_args.args[:3] == ("codex", Path("/tmp/x"), "T")

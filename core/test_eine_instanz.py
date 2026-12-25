"""Eine sichtbare CWB, kein Doppelstart, unbekannte Projekte blockieren nicht."""
import json
import logging
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from core import einzelstart, eingangsordner, fenster, waechter_anzeige

log = logging.getLogger("cwb.test_eine_instanz")
WURZEL = Path(__file__).resolve().parent.parent
RUFER = ("import sys; from PySide6.QtCore import QCoreApplication; "
         "from core import einzelstart; a = QCoreApplication([]); "
         "sys.exit(0 if einzelstart.vorn_rufen(sys.argv[1]) else 1)")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["test"])


def test_zweiter_start_holt_das_vorhandene_fenster(app, tmp_path):
    name = str(tmp_path / "r") if sys.platform != "win32" else "cwb_test_ruf"
    geholt = Mock()
    server = einzelstart.rufannahme(app, geholt, name)
    rufer = subprocess.Popen([sys.executable, "-c", RUFER, name], cwd=WURZEL)
    frist = time.monotonic() + 30
    while rufer.poll() is None and time.monotonic() < frist:
        app.processEvents()
        time.sleep(0.01)
    server.close()
    assert rufer.wait(timeout=5) == 0
    geholt.assert_called_once_with()


def test_ruf_ohne_laufende_instanz(app, tmp_path):
    assert not einzelstart.vorn_rufen(str(tmp_path / "leer"), frist_ms=200)


def test_waechter_startet_unsichtbar_und_heisst_nicht_cwb(app, monkeypatch):
    knopf = waechter_anzeige.WaechterKnopf(Mock())
    assert knopf.windowTitle() == "CWB-Wächter"
    assert not knopf.isVisible()


def _werkbank(**werte):
    w = SimpleNamespace(
        _warteschlange_pausiert=False, _auftrag_laeuft=False, _warteschlange=[],
        _kontingent_info=None, frage_offen=False, wechselt=False, _schliesst=False,
        _terminal_faden=None, _bild_faden=None, _bauer_faden=None, sprecher=Mock(),
        faden=Mock(), close=Mock(), projekt=SimpleNamespace(name="CWB"))
    w.__dict__.update(werte)
    w._wechsel_erlaubt = fenster.Werkbank._wechsel_erlaubt.__get__(w)
    return w


def test_doppelt_vorgemerkter_wechsel_oeffnet_nur_einmal(monkeypatch):
    start = Mock()
    monkeypatch.setattr(fenster, "Start", start)
    w = _werkbank()
    for _ in range(2):
        fenster.Werkbank._auto_projekt_wechseln(w, SimpleNamespace(name="spamkiller"))
    assert start.call_count == 1
    start.return_value.projekt_oeffnen.assert_called_once()


def test_kein_wechsel_waehrend_ein_befehl_laeuft(monkeypatch):
    start = Mock()
    monkeypatch.setattr(fenster, "Start", start)
    w = _werkbank(_terminal_faden=Mock(isRunning=Mock(return_value=True)))
    assert not w._wechsel_erlaubt()
    fenster.Werkbank._auto_projekt_wechseln(w, SimpleNamespace(name="spamkiller"))
    start.assert_not_called()


def test_unbekanntes_projekt_wird_beiseitegelegt(monkeypatch, tmp_path):
    monkeypatch.setattr(eingangsordner, "EINGANG_ORDNER", tmp_path)
    for nummer, (datei, projekt) in enumerate(
            [("a.json", "CWB"), ("b.json", "CWB"), ("c.json", "spamkiller")]):
        pfad = tmp_path / datei
        pfad.write_text(json.dumps({"projekt": projekt, "text": "x"}), encoding="utf-8")
        import os
        os.utime(pfad, (1000 + nummer, 1000 + nummer))
    ziel = SimpleNamespace(name="spamkiller")
    monkeypatch.setattr(fenster, "projekte_finden", lambda: [ziel])
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {})
    w = _werkbank(balken=Mock(), _auto_projekt_unbekannt_angesagt=None,
                  _unbekannte_melden=Mock())
    assert fenster.Werkbank._naechstes_fremdes_projekt(w) is ziel
    w._unbekannte_melden.assert_called_once_with("CWB", 2)
    assert sorted(p.name for p in (tmp_path / "abgelehnt").glob("*.json")) == ["a.json", "b.json"]
    assert (tmp_path / "c.json").exists()


def test_leere_projektliste_verschiebt_nichts(monkeypatch, tmp_path):
    monkeypatch.setattr(eingangsordner, "EINGANG_ORDNER", tmp_path)
    (tmp_path / "a.json").write_text(json.dumps({"projekt": "CWB", "text": "x"}))
    monkeypatch.setattr(fenster, "projekte_finden", lambda: [])
    monkeypatch.setattr(fenster, "einstellungen_lesen", lambda: {})
    w = _werkbank(balken=Mock(), _auto_projekt_unbekannt_angesagt=None)
    assert fenster.Werkbank._naechstes_fremdes_projekt(w) is None
    assert (tmp_path / "a.json").exists()

"""Anzeige mit gefälschtem CLI-Prozess und ohne echte Anbieteraufrufe."""

import io
import os
import threading
import time
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication

from core import fenster, kopfzeile
from core.lebenszeichen import dateizeitstempel


@pytest.fixture
def anzeige(monkeypatch):
    app = QApplication.instance() or QApplication([])
    kopf = kopfzeile.Ausgabekopf()
    uhr = Mock(return_value=1000)
    monitor = Mock(letzte_aenderung=None)
    monkeypatch.setattr(kopfzeile, "monotonic", uhr)
    monkeypatch.setattr(kopfzeile, "Projektaktivitaet", Mock(return_value=monitor))
    yield app, kopf, uhr, monitor
    kopf.lebenszeichen_stoppen()
    kopf.deleteLater()
    app.processEvents()


class FalscherProzess:
    def __init__(self, aktiv):
        self.stdin = io.StringIO()
        self.stdout = self
        self.returncode = None
        self.ausgabe_frei = threading.Event()
        self.ende = threading.Event()
        self.lesevorgaenge = 0
        self.aktiv = aktiv

    def __iter__(self):
        self.lesevorgaenge += 1
        if self.aktiv and self.ausgabe_frei.wait(5):
            yield '{"type":"turn.started"}\n'
        self.ende.wait(5)

    def poll(self):
        if self.ende.is_set():
            self.returncode = 0
        return self.returncode


def _warten(app, bedingung):
    ende = time.monotonic() + 3
    while not bedingung():
        assert time.monotonic() < ende, "Erwartetes Anzeigesignal fehlt"
        app.processEvents()
        time.sleep(0.005)


@pytest.mark.parametrize(("bauer", "modus"), [
    ("codex", "aktiv"), ("kimi", "aktiv"), ("minimax", "aktiv"), ("deepseek", "aktiv"),
    ("kimi", "still"), ("kimi", "hängend"),
])
def test_cli_lebenszeichen(anzeige, tmp_path, monkeypatch, bauer, modus):
    app, kopf, uhr, monitor = anzeige
    prozess = FalscherProzess(aktiv=modus == "aktiv")
    starter = Mock(return_value=prozess)
    ausfuehren = fenster.bauer_extern.bauer_ausfuehren
    schluessel = tmp_path / "testschluessel"
    schluessel.write_text("nur-ein-testwert", encoding="utf-8")

    def lauf(bauer, projekt, text, abbruch, nur_lesen, *, bei_start, bei_anzeige, **optionen):
        ausfuehren(bauer, projekt, text, abbruch, schluesseldatei=schluessel,
                   starter=starter, bei_start=bei_start, bei_anzeige=bei_anzeige)
        return {}

    monkeypatch.setattr(fenster, "bauer_lauf", lauf)
    monkeypatch.setattr(fenster.bauer_extern, "einstellungen_lesen", lambda: {})
    faden = fenster.BauerFaden(bauer, tmp_path, "Test", False)
    warnung = Mock()
    kopf.lebenszeichen_rot.connect(warnung)
    faden.gestartet_da.connect(lambda name: kopf.lebenszeichen_starten(name, tmp_path))
    faden.lebenszeichen_da.connect(kopf.lebenszeichen_melden)
    faden.fertig_da.connect(lambda _: kopf.lebenszeichen_stoppen())

    feld = kopf._lebenszeichen
    faden.start()
    try:
        _warten(app, lambda: not feld.isHidden())
        assert feld.text() == "●  Letzte Aktivität vor 0 s"
        assert feld.property("stufe") == "Grün"
        uhr.return_value = 1059
        kopf._lebenszeichen_zeichnen()
        assert feld.text() == "●  Letzte Aktivität vor 59 s"
        uhr.return_value = 1060
        kopf._lebenszeichen_zeichnen()
        assert feld.text() == "▲  Letzte Aktivität vor 60 s"
        assert feld.property("stufe") == "Gelb"
        if modus == "aktiv":
            prozess.ausgabe_frei.set()
            _warten(app, lambda: feld.text() == "●  Letzte Aktivität vor 0 s")
        elif modus == "hängend":
            uhr.return_value = 1299
            kopf._lebenszeichen_zeichnen()
            assert feld.text() == "▲  Letzte Aktivität vor 299 s"
            uhr.return_value = 1300
            kopf._lebenszeichen_zeichnen()
            assert feld.text() == "■  Letzte Aktivität vor 300 s"
            assert feld.property("stufe") == "Rot"
            uhr.return_value = 1301
            kopf._lebenszeichen_zeichnen()
            warnung.assert_called_once_with()
            assert faden.isRunning() and not faden.ist_abgebrochen()
            monitor.letzte_aenderung = 1301
            kopf._lebenszeichen_zeichnen()
            assert feld.text() == "●  Letzte Aktivität vor 0 s"
            uhr.return_value = 1601
            kopf._lebenszeichen_zeichnen()
            assert feld.text() == "■  Letzte Aktivität vor 300 s"
            assert warnung.call_count == 2
            assert faden.isRunning() and not faden.ist_abgebrochen()
        if modus != "hängend":
            warnung.assert_not_called()
    finally:
        prozess.ausgabe_frei.set()
        prozess.ende.set()
        assert faden.wait(3000)
        app.processEvents()
    starter.assert_called_once()
    assert prozess.lesevorgaenge == 1
    assert feld.isHidden()


def test_claude_und_dateiaenderung_setzen_die_anzeige_zurueck(anzeige, tmp_path):
    _app, kopf, uhr, monitor = anzeige
    bank = Mock(ausgabekopf=kopf)
    kopf.lebenszeichen_starten("Claude", tmp_path)
    uhr.return_value = 1060
    fenster.Werkbank._ereignis(bank, "denkt", "Auftrag laeuft", "")
    kopf._lebenszeichen_zeichnen()
    assert kopf._lebenszeichen.text() == "▲  Letzte Aktivität vor 60 s"
    fenster.Werkbank._ereignis(bank, "denkt", "Ueberlegt", "")
    assert kopf._lebenszeichen.text() == "●  Letzte Aktivität vor 0 s"
    uhr.return_value = 1120
    kopf._lebenszeichen_zeichnen()
    fenster.Werkbank._text(bank, "Zwischenstand")
    assert kopf._lebenszeichen.text() == "●  Letzte Aktivität vor 0 s"
    uhr.return_value = 1180
    kopf._lebenszeichen_zeichnen()
    monitor.letzte_aenderung = 1180
    kopf._lebenszeichen_zeichnen()
    assert kopf._lebenszeichen.text() == "●  Letzte Aktivität vor 0 s"


def test_projektvergleich_liest_dateizeitstempel(tmp_path):
    stop = threading.Event()
    unterordner = tmp_path / "unterordner"
    unterordner.mkdir()
    datei = unterordner / "datei.txt"
    datei.touch()
    logdatei = tmp_path / "cwb_fehler.log.1"
    logdatei.touch()
    vorher = dateizeitstempel(tmp_path, stop)
    assert vorher == {str(datei): datei.stat().st_mtime_ns}
    os.utime(datei, ns=(0, vorher[str(datei)] + 1_000_000_000))
    assert dateizeitstempel(tmp_path, stop) != vorher
    datei.unlink()
    assert dateizeitstempel(tmp_path, stop) == {}

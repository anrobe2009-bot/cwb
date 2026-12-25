"""CWB spricht nicht selbst: Meldungen gehen an den Screenreader, Fokus bleibt
ihm überlassen, und beim Schließen läuft kein Tonprozess weiter."""
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core import sprache

log = logging.getLogger(__name__)

SPRECHWEGE = re.compile(
    r"edge_tts|espeak|spd-say|speechd|SpVoice|nvdaController|QTextToSpeech|SpeechSynthesizer")


@pytest.fixture
def sprecher(tmp_path, monkeypatch):
    monkeypatch.setattr(sprache, "TOENE_ORDNER", tmp_path / ".toene")
    monkeypatch.setattr(sprache, "EINSTELLUNGEN", tmp_path / "einstellungen.json")
    s = sprache.Sprecher()
    yield s
    s.beenden()


def test_meldung_geht_nur_an_den_screenreader(sprecher):
    sprecher.ansage_hook = mock.Mock()
    with mock.patch.object(sprache.subprocess, "Popen") as popen, \
            mock.patch.object(sprache.subprocess, "run") as run:
        sprecher.sprich("Auftrag fertig.", art="fertig")
        sprecher.sprich("Eingabe.", art="fokus")
        sprecher.sprich("Zwischenstand.", art="meldung")
    sprecher.ansage_hook.assert_called_once_with("Auftrag fertig.")
    popen.assert_not_called()
    run.assert_not_called()


def test_fokuswechsel_spricht_nichts(sprecher):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QVBoxLayout, QWidget

    app = QApplication.instance() or QApplication([])
    sprecher.ansage_hook = mock.Mock()
    fenster = QWidget()
    aufbau = QVBoxLayout(fenster)
    erster, zweiter = QPushButton("Eins"), QCheckBox("Zwei")
    aufbau.addWidget(erster)
    aufbau.addWidget(zweiter)
    with mock.patch.object(sprache.subprocess, "Popen") as popen:
        fenster.show()
        erster.setFocus()
        app.processEvents()
        QTest.keyClick(erster, Qt.Key_Tab)
        QTest.keyClick(zweiter, Qt.Key_Space)
        app.processEvents()
    fenster.close()
    sprecher.ansage_hook.assert_not_called()
    popen.assert_not_called()


@pytest.mark.skipif(sys.platform == "win32", reason="Tonprozesse gibt es nur unter Linux")
def test_beim_schliessen_bleibt_kein_tonprozess(sprecher):
    assert sprecher._abspieler._linux_befehl(
        [sys.executable, "-c", "import time; time.sleep(60)"], warten=False)
    prozess = sprecher._abspieler._prozess
    sprecher.beenden()
    assert prozess.poll() is not None
    sprecher._ton_faden.join(timeout=3)
    assert not sprecher._ton_faden.is_alive()


def test_kein_sprechweg_im_programm():
    wurzel = Path(__file__).resolve().parent
    funde = [f"{datei.name}:{nummer}"
             for datei in wurzel.glob("*.py")
             # vorlesen.py ist der ausdrücklich eingeschaltete Weg, ab Werk aus.
             if not datei.name.startswith("test_") and datei.name != "vorlesen.py"
             for nummer, zeile in enumerate(
                 datei.read_text(encoding="utf-8-sig").splitlines(), 1)
             if SPRECHWEGE.search(zeile)]
    assert funde == []

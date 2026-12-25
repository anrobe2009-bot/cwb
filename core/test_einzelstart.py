"""Echte Linux-Prozesse testen Sperre und Wechsel ohne CWB-Auftragsabruf."""

import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from core.einzelstart import Einzelstart

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux-flock")

HALTER = """
import sys
from pathlib import Path
from core.einzelstart import Einzelstart
sperre = Einzelstart(Path(sys.argv[1]), "CWB")
assert sperre.sperren()
print("bereit", flush=True)
if sys.stdin.readline().strip() == "wechsel":
    sperre.nach_eigenem_ende_starten(
        [sys.executable, "-c", "from pathlib import Path; Path('gewechselt').touch()"],
        Path(sys.argv[1]).parent,
    )
    print("wechselt", flush=True)
    sys.stdin.readline()
"""


@pytest.fixture
def halter(tmp_path):
    with subprocess.Popen(
        [sys.executable, "-c", HALTER, str(tmp_path / "cwb.flock")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    ) as prozess:
        try:
            assert prozess.stdout.readline().strip() == "bereit"
            yield prozess
        finally:
            if prozess.poll() is None:
                prozess.terminate()
            prozess.wait(timeout=5)


def test_zweite_version_startet_nicht(tmp_path, halter):
    chat = Einzelstart(tmp_path / "cwb.flock", "CWB Chat")
    assert not chat.sperren()
    assert chat.inhaber()["programm"] == "CWB"
    assert chat.inhaber()["pid"] == halter.pid


def test_umsteigen_wartet_nur_auf_gespeicherten_prozess(tmp_path, halter):
    # Der Testprozess gehört zur selben Prozessgruppe und läuft weiter.
    halter.stdin.write("wechsel\n")
    halter.stdin.flush()
    assert halter.stdout.readline().strip() == "wechselt"
    signal = tmp_path / "gewechselt"
    assert not signal.exists()
    halter.stdin.write("ende\n")
    halter.stdin.flush()
    assert halter.wait(timeout=5) == 0
    frist = time.monotonic() + 5
    while not signal.exists() and time.monotonic() < frist:
        time.sleep(0.02)
    assert signal.exists()


def test_veraltete_sperre_wird_uebernommen(tmp_path, halter):
    alte_pid = halter.pid
    halter.terminate()
    halter.wait(timeout=5)
    chat = Einzelstart(tmp_path / "cwb.flock", "CWB Chat")
    assert chat.inhaber()["pid"] == alte_pid
    assert chat.sperren()
    assert chat.inhaber()["programm"] == "CWB Chat"
    chat.datei.close()


def test_umsteigen_mit_veraenderter_prozessgruppe_abgelehnt(tmp_path):
    pfad = tmp_path / "cwb.flock"
    chat = Einzelstart(pfad, "CWB Chat")
    assert chat.sperren()
    werte = chat.inhaber()
    werte["prozessgruppe"] += 1
    pfad.write_text(json.dumps(werte), encoding="utf-8")
    try:
        with pytest.raises(RuntimeError, match="bestätigt"):
            chat.nach_eigenem_ende_starten(["false"], tmp_path)
    finally:
        chat.datei.close()

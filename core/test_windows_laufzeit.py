"""Windows-Regressionen auch auf Linux ohne Qt, Netzwerk und echte Prozesse."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

import pytest

from core import bauer_extern, hintergrund, sicherheit


@pytest.fixture
def windows(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Lokal"))
    return tmp_path / "Lokal" / "CWB"


def test_abschluss_ohne_sigkill(windows, monkeypatch):
    monkeypatch.setattr(hintergrund, "signal", SimpleNamespace())
    register = hintergrund.Hintergrundregister()
    lauf = register.beginnen(42, "hallo")
    assert register.abschluss_hinweis(lauf) == ""
    assert register.abschliessen(lauf) == []
    assert not register._laeufe and not register._monitore and not register._muster
    lauf = register.beginnen(43)
    register.monitor_gestartet(lauf, "1", "Test")
    assert register.abschliessen(lauf) == ["Monitor 1 – Test"]
    register.monitor_beendet(lauf, "1")
    assert not register._monitore


@pytest.mark.parametrize("fehlt", [False, True])
def test_prozessbaum(windows, monkeypatch, fehlt):
    monkeypatch.setattr(bauer_extern, "signal", SimpleNamespace())
    aufruf = Mock(side_effect=FileNotFoundError if fehlt else None)
    monkeypatch.setattr(subprocess, "run", aufruf)
    prozess = Mock(pid=123)
    prozess.poll.return_value = None
    bauer_extern._beenden(prozess)
    assert aufruf.call_args.args[0] == ["taskkill", "/PID", "123", "/T", "/F"]
    assert prozess.terminate.called == fehlt
    prozess.wait.assert_called_once()
    assert bauer_extern._erweiterte_ordner() == []


def test_start_ohne_posix_sitzung(windows, tmp_path, monkeypatch):
    monkeypatch.setattr(bauer_extern, "einstellungen_lesen", dict)
    starter = Mock(side_effect=FileNotFoundError)
    bauer_extern.bauer_ausfuehren("codex", tmp_path, "hallo", starter=starter)
    starter.assert_called_once()
    assert "start_new_session" not in starter.call_args.kwargs
    assert "preexec_fn" not in starter.call_args.kwargs
    befehl = starter.call_args.args[0]
    assert Path(befehl[befehl.index("-o") + 1]).is_relative_to(windows / "temp")


def test_zip_ohne_git(windows, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=AssertionError))
    projekt = tmp_path / "Test Projekt"
    (projekt / "leer").mkdir(parents=True)
    (projekt / "ä.txt").write_bytes(b"hallo")
    for name in (".cwb", ".GIT", "node_modules", ".venv", "__pycache__"):
        ordner = projekt / "src" / name
        ordner.mkdir(parents=True)
        (ordner / "privat").touch()
    netz = sicherheit.GitNetz(projekt)
    with caplog.at_level("INFO"):
        punkt = netz.sicherungspunkt("hallo")
    assert "Git ist nicht installiert" in caplog.text
    assert "sudo apt" not in caplog.text
    assert punkt.archiv.is_relative_to(windows)
    assert not netz.auftrag_zurueckbauen(punkt)
    assert netz.geaenderte_dateien(punkt) == []
    assert punkt.archiv != netz.sicherungspunkt("hallo").archiv
    with zipfile.ZipFile(punkt.archiv) as archiv:
        assert archiv.testzip() is None
        assert not any("privat" in name for name in archiv.namelist())
    ziel = tmp_path / "zurück"
    netz.archiv_wiederherstellen(punkt.archiv, ziel)
    assert (ziel / projekt.name / "ä.txt").read_bytes() == b"hallo"
    assert (ziel / projekt.name / "leer").is_dir()


def test_zip_lesefehler(windows, tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    netz = sicherheit.GitNetz(tmp_path)
    monkeypatch.setattr(zipfile.ZipFile, "write", Mock(side_effect=PermissionError("gesperrt")))
    assert netz.sicherungspunkt("hallo") is None
    assert "gesperrt" in netz.letzter_grund
    assert not list(windows.rglob("*.teil")) and not list(windows.rglob("*.zip"))


def test_programmordner_nur_lesen(tmp_path):
    # Eigener Interpreter für Modulkonstanten, Logger und Windows-Attrappen.
    programm = tmp_path / "Program Files" / "CWB"
    core = programm / "core"
    core.mkdir(parents=True)
    for name in ("pfade.py", "datenordner.py", "sprache.py"):
        shutil.copyfile(Path(__file__).with_name(name), core / name)
    projekt = Path(__file__).resolve().parents[1]
    module = {
        "index": ["indexer", "mcp_server"],
        "memory_hub": ["memory_db", "memory_mcp", "aufraeumen"],
    }
    fehlend = [
        f"{ordner}/{name}.py"
        for ordner, namen in module.items()
        for name in namen
        if not (projekt / ordner / f"{name}.py").is_file()
    ]
    if fehlend:
        pytest.skip(
            "Windows-Laufzeittest benötigt die vollständigen Projektquellen; "
            "fehlend im Test-Projekt: " + ", ".join(fehlend)
        )
    for ordner, namen in module.items():
        (programm / ordner).mkdir()
        for name in namen:
            quelle = projekt / ordner / (name + ".py")
            shutil.copyfile(quelle, programm / ordner / quelle.name)
    alt = programm / "einstellungen.json"
    alt.write_text('{"alt": 1}')
    core.chmod(0o555)
    programm.chmod(0o555)
    try:
        subprocess.run([sys.executable, "-B", "-c", """
import asyncio, ctypes, logging, os, sys, tempfile, types
from pathlib import Path
sys.platform = "win32"
ctypes.WinDLL = object
from core import datenordner, pfade, sprache
basis = Path(os.environ["LOCALAPPDATA"]) / "CWB"
assert pfade.einstellungen_lesen()["alt"] == 1
assert pfade.einstellungen_schreiben({"neu": 2})
assert pfade.EINSTELLUNGEN_DATEI == sprache.EINSTELLUNGEN == basis / "einstellungen.json"
assert pfade.LOG_DATEI.parent == pfade.ABSTURZ_DATEI.parent == basis
logging.warning("hallo")
assert "hallo" in pfade.LOG_DATEI.read_text(encoding="utf-8")
pfade.ABSTURZ_DATEI.touch()
assert datenordner.tempordner().is_dir()
assert datenordner.tempordner().parent == basis
os.environ["CWB_INDEX_ORDNER"] = str(Path.cwd() / "index" / "chroma_db")
from index import mcp_server
from memory_hub import memory_mcp
mcp_server.log("hallo")
memory_mcp.log("hallo")
assert (basis / "index" / "mcp_server.log").is_file()
assert (basis / "memory_hub" / "memory_mcp.log").is_file()
assert mcp_server.indexer._CHROMA_DIR == basis / "index" / "chroma_db"
assert sprache.TOENE_ORDNER.parent == basis
assert sprache._toene_bereitstellen()
"""], cwd=programm, env=dict(os.environ, LOCALAPPDATA=str(tmp_path / "Daten"),
                            PYTHONPATH=str(programm)), check=True)
    finally:
        programm.chmod(0o755)
        core.chmod(0o755)
    assert alt.read_text() == '{"alt": 1}'
    assert set(programm.iterdir()) == {core, alt, programm / "index", programm / "memory_hub"}

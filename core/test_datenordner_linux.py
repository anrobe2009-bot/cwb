"""Datenpfade ohne Zugriff auf den echten Heimordner oder Gegenstellen."""

import logging
from pathlib import Path
import sqlite3
import sys

import pytest

from core import datenordner

log = logging.getLogger("cwb.test_datenordner_linux")


@pytest.fixture(autouse=True)
def abgeschirmte_pfade(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda klasse: tmp_path / "heim"))
    monkeypatch.setattr(datenordner, "CWB_WURZEL", tmp_path / "programm")
    monkeypatch.setattr(datenordner, "ALT_HUB_DATENBANK", tmp_path / "alt" / "memory.db")
    monkeypatch.setattr(datenordner, "ALT_INDEX_ORDNER", tmp_path / "alt" / "index")
    monkeypatch.setattr(datenordner, "_kandidaten_aus_claude_konfig", lambda: [])
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "heim"))


linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux-Datenpfade")
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows-Datenpfade")


@linux
@pytest.mark.parametrize("vorgabe", [None, "", "   ", "relativ"])
def test_linux_standardpfad(tmp_path, monkeypatch, vorgabe):
    if vorgabe is not None:
        monkeypatch.setenv("XDG_DATA_HOME", vorgabe)
    erwartet = tmp_path / "heim" / ".local" / "share" / "cwb-public"
    assert datenordner.datenordner() == erwartet
    assert erwartet.is_dir()


@linux
def test_linux_xdg_und_unterordner(tmp_path, monkeypatch):
    basis = tmp_path / "eigene daten" / "tiefer"
    monkeypatch.setenv("XDG_DATA_HOME", str(basis))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "windows"))
    erwartet = basis / "cwb-public"
    assert datenordner.datenordner() == erwartet
    assert datenordner.datenordner() == erwartet
    assert erwartet.is_dir()
    assert datenordner.hub_datenbank() == erwartet / "memory_hub" / "memory.db"
    assert datenordner.index_datenordner() == erwartet / "index"
    assert not (tmp_path / "windows").exists()


@linux
def test_linux_umzug_ohne_alte_bestaende(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "daten"))
    datenordner.daten_umziehen()
    assert datenordner.datenordner().is_dir()
    assert not datenordner.hub_datenbank().exists()


@linux
def test_linux_roaming_wird_uebersprungen(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    def unerlaubte_pruefung(pfad):
        pytest.fail("Unter Linux darf kein Roaming-Ordner geprueft werden")
    monkeypatch.setattr(Path, "is_dir", unerlaubte_pruefung)
    assert datenordner._uebernahme_kandidaten() == []


@linux
@pytest.mark.parametrize("fehler", [PermissionError("gesperrt"), OSError("Ziel nicht erreichbar")])
def test_linux_anlegen_fehler_wird_geloggt(tmp_path, monkeypatch, caplog, fehler):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "daten"))
    def scheitern(pfad, *args, **kwargs):
        raise fehler
    monkeypatch.setattr(Path, "mkdir", scheitern)
    with caplog.at_level(logging.ERROR, logger="cwb.datenordner"):
        with pytest.raises(type(fehler)):
            datenordner.datenordner()
    assert "Datenordner konnte nicht angelegt werden" in caplog.text
    # Auch dieser Fehler darf den bisherigen Umzugsaufrufer nicht abbrechen.
    datenordner.daten_umziehen()
    assert "Datenumzug fehlgeschlagen" in caplog.text


@linux
def test_linux_datei_statt_basis(tmp_path, monkeypatch, caplog):
    # Diese Testdatei ist vorhanden: kein Schreiben eines kuenstlichen Bestands.
    monkeypatch.setenv("XDG_DATA_HOME", str(Path(__file__).resolve()))
    with caplog.at_level(logging.ERROR, logger="cwb.datenordner"):
        with pytest.raises(OSError):
            datenordner.datenordner()
    assert "Datenordner konnte nicht angelegt werden" in caplog.text


@windows
@pytest.mark.parametrize("vorgabe", [None, "", "   ", "gesetzt"])
def test_windows_datenpfad_unveraendert(tmp_path, monkeypatch, vorgabe):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    if vorgabe is not None:
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lokal") if vorgabe == "gesetzt" else vorgabe)
    basis = tmp_path / "lokal" if vorgabe == "gesetzt" else tmp_path / "heim" / "AppData" / "Local"
    assert datenordner.datenordner() == basis / "CWB"
    assert not (basis / "CWB").exists()


@windows
def test_windows_roaming_unveraendert(tmp_path, monkeypatch):
    roaming = tmp_path / "roaming" / "CWB"
    roaming.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(roaming.parent))
    assert datenordner._uebernahme_kandidaten() == [roaming]


@linux
@pytest.mark.parametrize("vorgabe", [None, "", "   ", "relativ", "gesetzt"])
def test_linux_einstellungsordner(tmp_path, monkeypatch, vorgabe):
    basis = tmp_path / "konfiguration"
    if vorgabe is not None:
        monkeypatch.setenv("XDG_CONFIG_HOME", str(basis) if vorgabe == "gesetzt" else vorgabe)
    erwartet = (basis if vorgabe == "gesetzt" else tmp_path / "heim" / ".config") / "cwb"
    assert datenordner.einstellungsordner() == erwartet
    assert erwartet.is_dir()


@linux
@pytest.mark.parametrize("funktion, meldung", [
    ("datenordner", "Datenordner"),
    ("einstellungsordner", "Einstellungsordner"),
])
@pytest.mark.parametrize("fehler", [PermissionError("gesperrt"), OSError("Gegenstelle nicht erreichbar")])
def test_linux_fehler_ohne_rueckfall(monkeypatch, caplog, funktion, meldung, fehler):
    def scheitern(pfad, *args, **kwargs):
        raise fehler
    monkeypatch.setattr(Path, "mkdir", scheitern)
    with caplog.at_level(logging.ERROR, logger="cwb.datenordner"):
        with pytest.raises(type(fehler)):
            getattr(datenordner, funktion)()
    assert f"{meldung} konnte nicht angelegt werden" in caplog.text


@linux
def test_linux_altbestaende_bleiben_und_werden_gemeldet(tmp_path, caplog):
    programm = datenordner.CWB_WURZEL
    for name in (".toene", ".stimmen", "CWB"):
        ordner = programm / name
        ordner.mkdir(parents=True)
        (ordner / "bestand").write_bytes(b"unveraendert")
    with caplog.at_level(logging.WARNING, logger="cwb.datenordner"):
        datenordner.daten_umziehen()
    for name in (".toene", ".stimmen", "CWB"):
        assert (programm / name / "bestand").read_bytes() == b"unveraendert"
        assert str(programm / name) in caplog.text
    assert not (programm / "CWB" / "uebernahme.json").exists()


@linux
def test_linux_uebernahme_kopiert_ohne_quellen_zu_aendern(tmp_path):
    alt = datenordner.ALT_HUB_DATENBANK
    alt.parent.mkdir(parents=True)
    with sqlite3.connect(alt) as verbindung:
        verbindung.execute("CREATE TABLE memories (content TEXT)")
        verbindung.execute("INSERT INTO memories VALUES ('Bestand')")
    for name in datenordner.INDEX_UNTERORDNER:
        ordner = datenordner.ALT_INDEX_ORDNER / name
        ordner.mkdir(parents=True)
        (ordner / "bestand").write_bytes(b"index")
    programm = datenordner.CWB_WURZEL
    programm.mkdir()
    alt_einstellungen = programm / "einstellungen.json"
    alt_einstellungen.write_text('{"schrift": 1.8}', encoding="utf-8")
    vorher = alt.read_bytes()
    datenordner.daten_umziehen()
    assert alt.read_bytes() == vorher
    assert datenordner._zeilen_zaehlen(datenordner.hub_datenbank()) == 1
    for name in datenordner.INDEX_UNTERORDNER:
        assert (datenordner.ALT_INDEX_ORDNER / name / "bestand").read_bytes() == b"index"
        assert (datenordner.index_datenordner() / name / "bestand").read_bytes() == b"index"
    neu = datenordner.einstellungsordner() / "einstellungen.json"
    assert neu.read_bytes() == alt_einstellungen.read_bytes()
    neu.write_text('{"schrift": 2}', encoding="utf-8")
    datenordner.daten_umziehen()
    assert neu.read_text(encoding="utf-8") == '{"schrift": 2}'
    assert alt_einstellungen.read_text(encoding="utf-8") == '{"schrift": 1.8}'


@linux
def test_linux_erststart_marker_nur_im_datenordner(monkeypatch):
    # Die Rechnersuche darf weder Konfiguration noch Gegenstellen abfragen.
    def verboten():
        pytest.fail("Linux darf die Claude-Zugangskonfiguration nicht lesen")
    monkeypatch.setattr(datenordner, "_kandidaten_aus_claude_konfig", verboten)
    einstellungen = datenordner.einstellungsordner() / "einstellungen.json"
    assert datenordner.erstuebernahme(einstellungen) is None
    assert (datenordner.datenordner() / "uebernahme.json").is_file()
    assert datenordner.erstuebernahme(einstellungen) is None
    assert not datenordner.CWB_WURZEL.exists()


@windows
def test_windows_einstellungsordner(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert datenordner.einstellungsordner() == tmp_path / "CWB"


@pytest.mark.parametrize("plattform", ["win32", "linux"])
def test_frischer_datenordner(tmp_path, monkeypatch, plattform):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(datenordner.sys, "platform", plattform)
    datenordner.datenordner_anlegen()
    datenordner.datenordner_anlegen()
    for name in ("memory_hub", "index/chroma_db", "index/manifeste", "wissen"):
        assert (datenordner.datenordner() / name).is_dir()
    sqlite3.connect(datenordner.hub_datenbank()).close()

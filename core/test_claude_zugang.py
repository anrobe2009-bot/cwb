import subprocess
import threading
from unittest.mock import patch

from core import claude_zugang as zugang


def test_windows_profil_ohne_path(tmp_path, monkeypatch):
    datei = tmp_path / "Mein Profil/.local/bin/claude.exe"
    datei.parent.mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(datei.parents[2]))
    with patch.object(zugang.sys, "platform", "win32"), patch.object(zugang.shutil, "which", return_value=None):
        assert zugang.programm() is None
        datei.touch()
        assert zugang.programm() == str(datei)


def test_windows_terminal(monkeypatch):
    monkeypatch.setattr(subprocess, "CREATE_NEW_CONSOLE", 16, raising=False)
    pfad = r"C:\Mein Profil\.local\bin\claude.exe"
    with patch.object(zugang.sys, "platform", "win32"), patch.object(subprocess, "Popen") as start:
        zugang.terminal_starten(pfad)
    assert start.call_args.kwargs["creationflags"] == 16
    assert start.call_args.kwargs["env"]["CWB_CLAUDE"] == pfad
    assert '/k ""%CWB_CLAUDE%" auth login"' in start.call_args.args[0]


def test_linux_terminal():
    with patch.object(zugang.sys, "platform", "linux"), patch.object(subprocess, "Popen") as start:
        with patch.object(zugang.shutil, "which", return_value="/bin/gnome-terminal"):
            zugang.terminal_starten("/mein pfad/claude")
    start.assert_called_once_with(["/bin/gnome-terminal", "--", "/mein pfad/claude", "auth", "login"], start_new_session=True)


def test_anmeldestatus():
    with patch.object(subprocess, "Popen") as aufruf:
        prozess = aufruf.return_value.__enter__.return_value
        for daten, erwartet in [(b'{"loggedIn":true}', "ja"), (b'{"loggedIn":false}', "nein"),
                                (b'{"loggedIn":"false"}', "unbekannt"), (b"Fehler", "unbekannt")]:
            prozess.communicate.return_value = (daten, None)
            assert zugang.status_pruefen("test.exe") == erwartet
            assert aufruf.call_args.args[0] == ["test.exe", "auth", "status", "--json"]
        prozess.communicate.side_effect = subprocess.TimeoutExpired("test.exe", 8)
        assert zugang.status_pruefen("test.exe") == "unbekannt"
        prozess.kill.assert_called_once()
        prozess.wait.assert_called_once()


def test_statusabbruch_beendet_prozess():
    abbruch = threading.Event()

    def warten(timeout):
        abbruch.set()
        raise subprocess.TimeoutExpired("test.exe", timeout)

    with patch.object(subprocess, "Popen") as aufruf:
        prozess = aufruf.return_value.__enter__.return_value
        prozess.communicate.side_effect = warten
        assert zugang.status_pruefen("test.exe", abbruch) == "unbekannt"
        prozess.kill.assert_called_once()
        prozess.wait.assert_called_once()


def test_api_pruefung_ohne_geheimnis_im_log(caplog):
    wert = "nur-eine-testattrappe"
    with patch("requests.get") as abruf:
        abruf.return_value.status_code = 200
        abruf.return_value.json.return_value = {"data": []}
        assert zugang.api_pruefen(wert) == ""
        assert abruf.call_args.kwargs["allow_redirects"] is False
        assert abruf.call_args.kwargs["headers"]["x-api-key"] == wert
        abruf.return_value.status_code = 401
        assert "abgelehnt" in zugang.api_pruefen(wert)
        abruf.side_effect = ValueError(wert)
        fehler = zugang.api_pruefen(wert)
        assert fehler and wert not in fehler
    assert wert not in caplog.text


def test_api_ablage_erhaelt_andere_felder(tmp_path, caplog):
    import os
    import pytest

    datei = tmp_path / "leitstand_zugang.txt"
    feld = "anthropic_api_key"
    wert = "testwert-privat"
    datei.write_text(f"anderes=bleibt\n{feld}=alt\n{feld}=doppelt\n", encoding="utf-8")
    zugang.api_speichern(datei, wert)
    with pytest.raises(ValueError):
        zugang.api_speichern(datei, wert + "\nanderes=falsch")
    assert datei.read_text(encoding="utf-8") == f"anderes=bleibt\n{feld}={wert}\n"
    if os.name == "posix":
        assert datei.stat().st_mode & 0o077 == 0
    assert wert not in caplog.text

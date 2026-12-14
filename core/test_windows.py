"""Windows-Startpfade auf Linux und Windows mit nachgebildeter Umgebung."""

import os
import subprocess
import sys
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from core import claude_windows, datenordner, windows_prozess


class WindowsTests(unittest.TestCase):
    def setUp(self):
        self.basis = Path(__file__).absolute().parent
        self.addCleanup(patch.stopall)
        patch.object(sys, "platform", "win32").start()
        patch.dict(os.environ, {
            "LOCALAPPDATA": str(self.basis / "lokal"),
            "USERPROFILE": str(self.basis / "profil"),
            "APPDATA": str(self.basis / "roaming"),
            "PATH": f'"{self.basis / "bin mit Leerzeichen"}"',
        }, clear=True).start()

    def test_datenpfade(self):
        erwartet = self.basis / "lokal" / "CWB"
        self.assertEqual(datenordner.datenordner(), erwartet)
        self.assertEqual(datenordner.einstellungsordner(), erwartet)
        self.assertEqual(datenordner.laufzeitordner() / ".ablage", erwartet / ".ablage")
        del os.environ["LOCALAPPDATA"]
        with patch.object(Path, "home", return_value=self.basis / "profil"):
            self.assertEqual(
                datenordner.datenordner(), self.basis / "profil" / "AppData" / "Local" / "CWB"
            )

    def test_migration_aus_schreibgeschuetztem_programmordner(self):
        programm = self.basis / "Program Files" / "CWB"
        ziel = datenordner.datenordner()
        einstellung = Path("einstellungen.json")
        stimme = Path(".stimmen/paket.mp3")
        ton = Path(".toene/paket.wav")
        dateien = {programm / einstellung: b"{}", programm / stimme: b"mp3",
                   programm / ton: b"wav", ziel / ton: b"benutzer"}
        quelle_vorher = dateien.copy()

        def mkdir(pfad, **_):
            self.assertTrue(pfad == ziel or ziel in pfad.parents)

        def oeffnen(pfad, modus):
            self.assertIn(ziel, pfad.parents)
            self.assertEqual(modus, "xb")
            self.assertNotIn(pfad, dateien)
            strom = BytesIO()
            schreiben = strom.write

            def merken(inhalt):
                dateien[pfad] = inhalt
                return schreiben(inhalt)

            strom.write = merken
            return strom

        def glob(pfad, muster):
            return [datei for datei in dateien if datei.parent == pfad and datei.match(muster)]

        with (
            patch.object(datenordner, "CWB_WURZEL", programm),
            patch.object(Path, "mkdir", mkdir),
            patch.object(Path, "exists", lambda pfad: pfad in dateien),
            patch.object(Path, "is_file", lambda pfad: pfad in dateien),
            patch.object(Path, "read_bytes", lambda pfad: dateien[pfad]),
            patch.object(Path, "open", oeffnen),
            patch.object(Path, "glob", glob),
        ):
            datenordner.daten_umziehen()
            datenordner.daten_umziehen()

        self.assertEqual(dateien, {**quelle_vorher, ziel / einstellung: b"{}", ziel / stimme: b"mp3"})

    def test_claude_exe_und_cmd_in_bekannten_ordnern(self):
        for relativ in (
            "bin mit Leerzeichen/claude.exe", "profil/.local/bin/claude.exe",
            "roaming/npm/claude.cmd", "lokal/Programs/Claude Code/bin/claude.exe",
        ):
            pfad = self.basis / relativ
            with self.subTest(pfad=pfad), patch.object(Path, "is_file", lambda p: p == pfad):
                self.assertEqual(claude_windows.cli_pfad(), str(pfad))

    def test_flags_ohne_posix_sitzung(self):
        for plattform, os_name in (("win32", "posix"), ("win32", "nt"), ("linux", "nt")):
            with patch.object(sys, "platform", plattform), patch.object(os, "name", os_name):
                optionen = windows_prozess.eigener_prozessbaum()
            self.assertEqual(optionen, {"creationflags": 0x08000200})

    def test_taskkill_beendet_baum_und_hat_zeitlimit(self):
        prozess = Mock(pid=42)
        with patch.object(subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            windows_prozess.prozess_beenden(prozess)
        befehl = run.call_args.args[0]
        self.assertTrue(befehl[0].endswith("taskkill.exe"))
        self.assertEqual(befehl[1:], ["/PID", "42", "/T", "/F"])
        self.assertEqual(run.call_args.kwargs["creationflags"], 0x08000000)
        self.assertEqual(run.call_args.kwargs["timeout"], 5)
        prozess.kill.assert_not_called()

    def test_taskkill_timeout_faellt_auf_kindprozess_zurueck(self):
        prozess = Mock(pid=42)
        prozess.poll.return_value = None
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("taskkill", 5)):
            with self.assertLogs("cwb.windows_prozess", level="WARNING"):
                windows_prozess.prozess_beenden(prozess)
        prozess.kill.assert_called_once_with()

"""Linux-Terminal: echte Befehle, eigene Prozessgruppen und Fehlerfaelle."""

import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

try:
    from . import terminal
except ImportError:
    import terminal

log = logging.getLogger("cwb.test_terminal_linux")


@unittest.skipIf(sys.platform != "linux", "Bash-Prozessgruppen unter Linux")
class LinuxTerminalTest(unittest.TestCase):
    def setUp(self):
        self.temporaer = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temporaer.cleanup)
        self.ordner = Path(self.temporaer.name)
        # Auch die Terminalskripte bleiben waehrend des Tests im Projekt.
        self.temp_patcher = patch.object(tempfile, "tempdir", str(self.ordner))
        self.temp_patcher.start()
        self.addCleanup(self.temp_patcher.stop)

    def test_import_ohne_windows_api(self):
        self.assertFalse(hasattr(terminal, "_shell32"))
        # Eigener Prozess stellt sicher, dass der Import nicht nur gecacht ist.
        ergebnis = subprocess.run(
            [sys.executable, "-c", "import core.terminal"],
            cwd=Path(__file__).resolve().parent.parent,
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stderr)

    def test_echo_ausgabe_callback_und_startoptionen(self):
        zeilen = []
        with patch.object(terminal.subprocess, "Popen", wraps=subprocess.Popen) as starten:
            ergebnis = terminal.befehl_ausfuehren(
                "echo 'Grüße aus Bash'; echo $BASH_VERSION", self.ordner,
                teil_callback=zeilen.append,
            )
        self.assertTrue(ergebnis.erfolg, ergebnis.fehler)
        self.assertIn("Grüße aus Bash", ergebnis.ausgabe)
        self.assertEqual(ergebnis.ausgabe, "".join(zeilen).strip())
        self.assertEqual(starten.call_args.args[0][0], "/bin/bash")
        self.assertTrue(starten.call_args.kwargs["start_new_session"])
        self.assertNotIn("creationflags", starten.call_args.kwargs)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_leer_none_und_fehlender_ordner(self):
        for befehl in ("", " \n", None):
            with self.subTest(befehl=befehl):
                ergebnis = terminal.befehl_ausfuehren(befehl, self.ordner)
                self.assertFalse(ergebnis.erfolg)
                self.assertTrue(ergebnis.fehler)
        self.assertFalse(terminal.befehl_ausfuehren("echo test", None).erfolg)

    def test_nicht_erreichbarer_ordner(self):
        ergebnis = terminal.befehl_ausfuehren("echo test", self.ordner / "fehlt")
        self.assertFalse(ergebnis.erfolg)
        self.assertEqual(ergebnis.code, -1)
        self.assertTrue(ergebnis.fehler)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_shell_nicht_startbar(self):
        with patch.object(terminal.subprocess, "Popen", side_effect=FileNotFoundError("Bash fehlt")):
            ergebnis = terminal.befehl_ausfuehren("echo test", self.ordner)
        self.assertFalse(ergebnis.erfolg)
        self.assertIn("Bash fehlt", ergebnis.fehler)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_fehlercode_und_standardfehler(self):
        ergebnis = terminal.befehl_ausfuehren("echo Fehler >&2; exit 7", self.ordner)
        self.assertFalse(ergebnis.erfolg)
        self.assertEqual(ergebnis.code, 7)
        self.assertEqual(ergebnis.ausgabe, "Fehler")

    def test_callback_fehler_wird_geloggt(self):
        with self.assertLogs(terminal.log, level="ERROR"):
            ergebnis = terminal.befehl_ausfuehren(
                "echo test", self.ordner,
                teil_callback=lambda zeile: (_ for _ in ()).throw(ValueError("Callback")),
            )
        self.assertTrue(ergebnis.erfolg)
        self.assertEqual(ergebnis.ausgabe, "test")

    def test_admin_ohne_windows_worker_sofort_abgelehnt(self):
        verwaltung = terminal.AdminWorkerVerwaltung()
        with patch.object(verwaltung, "_sicherstellen") as starten:
            ergebnis = verwaltung.auftrag_ausfuehren("echo test", self.ordner)
        starten.assert_not_called()
        self.assertFalse(verwaltung.uac_bevorstehend())
        self.assertFalse(ergebnis.erfolg)
        self.assertIn("Windows", ergebnis.fehler)

    def test_ungueltige_pid_beendet_keine_gruppe(self):
        with patch.object(terminal.os, "killpg") as beenden:
            for pid in (None, 0, -1, True):
                terminal._baum_beenden(pid)
        beenden.assert_not_called()

    def test_bereits_beendete_gruppe(self):
        with patch.object(terminal.os, "killpg", side_effect=ProcessLookupError):
            terminal._baum_beenden(12345)

    def test_fehler_beim_beenden_wird_geloggt(self):
        with patch.object(terminal.os, "killpg", side_effect=PermissionError("gesperrt")):
            with self.assertLogs(terminal.log, level="ERROR"):
                terminal._baum_beenden(12345)

    def _gruppenabbruch_pruefen(self, not_aus):
        abbruch = threading.Event()
        kind_pid = []
        popen_echt = subprocess.Popen
        gruppe = []

        def starten(*args, **kwargs):
            prozess = popen_echt(*args, **kwargs)
            if kwargs.get("start_new_session"):
                gruppe.append(prozess.pid)
            return prozess

        def ausgabe(zeile):
            kind_pid.append(int(zeile.strip()))
            if not_aus:
                abbruch.set()

        with patch.object(terminal.subprocess, "Popen", side_effect=starten):
            with patch.object(terminal.os, "killpg", wraps=os.killpg) as beenden:
                try:
                    # Shell wartet auf ein echtes Kind; beide gehoeren zur
                    # neuen Gruppe. Keine Namenssuche zum Beenden.
                    ergebnis = terminal.befehl_ausfuehren(
                        "sleep 60 & echo $!; wait", self.ordner,
                        zeitlimit=10 if not_aus else 1,
                        teil_callback=ausgabe, abbruch=abbruch,
                    )
                    self.assertTrue(kind_pid, "Kindprozess meldet seine PID")
                    beenden.assert_called_once_with(gruppe[0], signal.SIGKILL)
                    self.assertFalse(ergebnis.erfolg)
                    self.assertEqual(ergebnis.abgebrochen, not_aus)
                    if not not_aus:
                        self.assertIn("Zeitueberschreitung", ergebnis.fehler)
                    # Ein Prozess mit beendeter Gruppe kann kurz als Zombie
                    # bestehen. ps unterscheidet ihn von einem laufenden Kind.
                    pruefung = subprocess.run(
                        ["ps", "-o", "stat=", "-p", str(kind_pid[0])],
                        capture_output=True, text=True, timeout=5,
                    )
                    self.assertTrue(
                        not pruefung.stdout.strip() or pruefung.stdout.strip().startswith("Z"),
                        f"Kind laeuft weiter: {pruefung.stdout}",
                    )
                finally:
                    for pid in gruppe:
                        try:
                            os.killpg(pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass

    def test_not_aus_beendet_echte_prozessgruppe(self):
        self._gruppenabbruch_pruefen(not_aus=True)

    def test_zeitlimit_beendet_echte_prozessgruppe(self):
        self._gruppenabbruch_pruefen(not_aus=False)


if __name__ == "__main__":
    unittest.main()

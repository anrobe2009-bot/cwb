"""Zielfenster mit nachgebildetem X11-Prozess und sicheren Rueckfaellen."""

import importlib.util
import logging
import subprocess
import sys
import unittest
from unittest import mock

from core import zielfenster

log = logging.getLogger("cwb.test_zielfenster_linux")


@unittest.skipIf(sys.platform != "linux", "Linux-X11-Anbindung")
class LinuxZielfensterTest(unittest.TestCase):
    def setUp(self):
        for name, wert in (
            ("_linux_hinweis_gemeldet", False), ("_ziel", None),
            ("_letztes_fremd", None), ("_beobachter_laeuft", False),
        ):
            ersatz = mock.patch.object(zielfenster, name, wert)
            ersatz.start()
            self.addCleanup(ersatz.stop)
        self.werkzeug = mock.patch.object(zielfenster.shutil, "which", return_value="/usr/bin/xdotool")
        self.suche = self.werkzeug.start()
        self.addCleanup(self.werkzeug.stop)
        self.prozess = mock.patch.object(zielfenster.subprocess, "run", side_effect=self._prozess)
        self.lauf = self.prozess.start()
        self.addCleanup(self.prozess.stop)
        self.pid = zielfenster._eigene_pid_holen() + 1

    def _prozess(self, befehl, **optionen):
        antworten = {
            ("getactivewindow",): "42\n",
            ("getwindowpid", "42"): str(self.pid),
            ("getwindowname", "42"): "Editor\n",
            ("search", "--onlyvisible", "--name", "."): "42\n",
            ("windowactivate", "--sync", "42"): "",
            ("key", "--clearmodifiers", "ctrl+v"): "",
        }
        argumente = tuple(befehl[1:])
        return subprocess.CompletedProcess(
            befehl, 0 if argumente in antworten else 1, antworten.get(argumente, ""), "",
        )

    def test_import_ohne_windows_und_schnittstelle(self):
        spezifikation = importlib.util.spec_from_file_location(
            "core._zielfenster_importtest", zielfenster.__file__,
        )
        modul = importlib.util.module_from_spec(spezifikation)
        with mock.patch.dict(sys.modules, {"ctypes": None, "ctypes.wintypes": None}):
            spezifikation.loader.exec_module(modul)
        for name in ("beobachter_starten", "letztes_ziel", "fenster_merken",
                     "datei_in_zwischenablage_legen", "einfuegen"):
            self.assertTrue(callable(getattr(modul, name)))
        self.assertFalse(hasattr(modul, "_u32"))
        self.assertFalse(hasattr(modul, "_k32"))
        self.lauf.assert_not_called()

    def test_fremdes_fenster_merken_und_einfuegen(self):
        with mock.patch.object(zielfenster.threading, "Thread") as faden:
            ziel = zielfenster.fenster_merken()
            zielfenster.beobachter_starten()
        self.assertEqual(ziel, (42, "Editor", self.pid))
        self.assertEqual(zielfenster.letztes_ziel(), ziel)
        self.assertEqual(faden.call_count, 1)
        with mock.patch.object(zielfenster, "_in_zwischenablage_legen", return_value=True), \
                mock.patch.object(zielfenster.time, "sleep"):
            self.assertTrue(zielfenster.einfuegen(ziel, "Ergebnis"))
        self.assertIn(mock.call(
            ["/usr/bin/xdotool", "windowactivate", "--sync", "42"],
            capture_output=True, text=True, timeout=2.0, check=False,
        ), self.lauf.call_args_list)
        self.assertEqual(self.lauf.call_args.args[0],
                         ["/usr/bin/xdotool", "key", "--clearmodifiers", "ctrl+v"])
        self.suche.assert_called_with("xdotool")

    def test_eigenes_fenster_verdrangt_gemerktes_ziel_nicht(self):
        ziel = (42, "Editor", self.pid)
        zielfenster._ziel = ziel
        zielfenster._letztes_fremd = ziel
        with mock.patch.object(zielfenster, "_eigene_pid_holen", return_value=self.pid), \
                mock.patch.object(zielfenster, "beobachter_starten"):
            self.assertEqual(zielfenster.fenster_merken(), ziel)

    def test_ohne_xdotool_nur_ein_hinweis(self):
        self.suche.return_value = None
        with self.assertLogs("cwb.zielfenster", level="INFO") as protokoll:
            zielfenster.beobachter_starten()
            self.assertIsNone(zielfenster._blick())
            self.assertFalse(zielfenster._in_vordergrund(42))
            self.assertFalse(zielfenster._strg_v())
        self.assertEqual(protokoll.output,
                         ["INFO:cwb.zielfenster:Zielfenster unter Linux nicht verfügbar"])
        self.assertFalse(zielfenster._beobachter_laeuft)
        self.lauf.assert_not_called()

    def test_fehler_und_nicht_erreichbarer_x_server(self):
        for fehler in (FileNotFoundError("xdotool entfernt"),
                       ConnectionError("X11 nicht erreichbar"),
                       subprocess.TimeoutExpired("xdotool", 2)):
            with self.subTest(fehler=type(fehler).__name__):
                self.lauf.side_effect = fehler
                self.assertIsNone(zielfenster._blick())
                self.assertFalse(zielfenster._in_vordergrund_mit_zeitlimit(42))
                self.assertIsNone(zielfenster._gueltiges_ziel((42, "Editor", self.pid)))

    def test_ungueltige_und_leere_prozessantwort(self):
        self.lauf.side_effect = None
        for status, ausgabe in ((1, ""), (0, ""), (0, "keine Nummer")):
            with self.subTest(status=status, ausgabe=ausgabe):
                self.lauf.return_value = subprocess.CompletedProcess([], status, ausgabe, "")
                self.assertIsNone(zielfenster._blick())
                self.assertEqual(zielfenster._pid_von(42), 0)

    def test_verschwundenes_fenster_wiederfinden(self):
        self.assertEqual(zielfenster._gueltiges_ziel((99, "Editor", self.pid)),
                         (42, "Editor", self.pid))

    def test_kein_ersatzfenster(self):
        self.assertIsNone(zielfenster._gueltiges_ziel((99, "Anderer Titel", self.pid + 1)))

    def test_leere_eingabe_und_none(self):
        for wert in (None, ""):
            self.assertFalse(zielfenster.einfuegen(None, wert))
            self.assertFalse(zielfenster.datei_in_zwischenablage_legen(wert))
        for ziel in (None, (), (42,), (None, "", None)):
            self.assertIsNone(zielfenster._gueltiges_ziel(ziel))
        self.lauf.assert_not_called()

    def test_ohne_ziel_bleibt_text_in_zwischenablage(self):
        with mock.patch.object(zielfenster, "_in_zwischenablage_legen", return_value=True) as ablage:
            self.assertFalse(zielfenster.einfuegen(None, "Ergebnis"))
        ablage.assert_called_once_with("Ergebnis")
        self.lauf.assert_not_called()

    def test_zwischenablagefehler_verhindert_fokuswechsel(self):
        with mock.patch.object(zielfenster, "_in_zwischenablage_legen", return_value=False):
            self.assertFalse(zielfenster.einfuegen((42, "Editor", self.pid), "Ergebnis"))
        self.lauf.assert_not_called()

    def test_fokusverlust_verhindert_einfuegen(self):
        with mock.patch.object(zielfenster, "_in_zwischenablage_legen", return_value=True), \
                mock.patch.object(zielfenster, "_in_vordergrund_mit_zeitlimit", return_value=True), \
                mock.patch.object(zielfenster, "_vorderes_fenster", return_value=99), \
                mock.patch.object(zielfenster.time, "sleep"):
            self.assertFalse(zielfenster.einfuegen((42, "Editor", self.pid), "Ergebnis"))
        self.assertFalse(any(aufruf.args[0][1] == "key" for aufruf in self.lauf.call_args_list))


@unittest.skipIf(sys.platform != "win32", "Windows-API nur unter Windows")
class WindowsZielfensterTest(unittest.TestCase):
    def test_windows_signaturen_und_strg_v(self):
        self.assertEqual(zielfenster._u32.GetForegroundWindow.argtypes, [])
        with mock.patch.object(zielfenster, "_zusatztasten_loesen") as loesen, \
                mock.patch.object(zielfenster, "_taste", side_effect=lambda vk, los: (vk, los)), \
                mock.patch.object(zielfenster, "_senden", return_value=True) as senden:
            self.assertTrue(zielfenster._strg_v())
        loesen.assert_called_once_with()
        senden.assert_called_once_with([(0x11, False), (0x56, False), (0x56, True), (0x11, True)])


if __name__ == "__main__":
    unittest.main()

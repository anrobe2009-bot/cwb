"""Chat-Zielfenster mit simuliertem X11 und simulierter Zwischenablage."""

import subprocess
import unittest
from unittest import mock

from core import zielfenster


class ChatZielfensterTest(unittest.TestCase):
    def setUp(self):
        self.aktiv = 42
        self.treffer = "17\n"
        self.stapel = "0x11, 0x18, 0x2a"
        self.eigen = set()
        self.aufrufe = []
        self.aktionen = []
        self.fehler = None
        self.ablage = mock.Mock()
        self.ablage.text.return_value = "Meldung"
        self.ablage.setText.side_effect = lambda text: self.aktionen.append(("Text", text))
        self.ablage.clear.side_effect = lambda: self.aktionen.append(("Ablage leeren",))
        mime = self.ablage.mimeData.return_value
        mime.formats.return_value = ["text/html"]
        mime.data.return_value = b"<b>Alt</b>"
        self.ablage.setMimeData.side_effect = self._ablage_wiederhergestellt

        for patch in (
            mock.patch.dict(zielfenster.os.environ, {}, clear=True),
            mock.patch.object(zielfenster.sys, "platform", "linux"),
            mock.patch.object(zielfenster.shutil, "which", side_effect=lambda name: name),
            mock.patch.object(zielfenster, "_letztes_fremd", None),
            mock.patch.object(zielfenster.subprocess, "run", side_effect=self._prozess),
            mock.patch.object(zielfenster.time, "sleep"),
            mock.patch.object(zielfenster, "_chat_zwischenablage",
                              side_effect=lambda aktion: aktion(self.ablage)),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def _ablage_wiederhergestellt(self, mime):
        self.aktionen.append(("Ablage zurueck", bytes(mime.data("text/html"))))

    def _prozess(self, befehl, **optionen):
        self.assertGreater(optionen["timeout"], 0)
        self.assertLessEqual(optionen["timeout"], 3)
        self.aufrufe.append(tuple(befehl))
        werkzeug, aktion, *args = befehl
        if tuple(befehl[1:]) == self.fehler:
            raise subprocess.TimeoutExpired(befehl, optionen["timeout"])
        if werkzeug == "xprop":
            ausgabe = f"_NET_CLIENT_LIST_STACKING(WINDOW): window id # {self.stapel}"
        elif aktion == "search":
            return subprocess.CompletedProcess(befehl, 0 if self.treffer else 1,
                                               self.treffer, "")
        elif aktion == "getwindowpid":
            ausgabe = str(zielfenster._eigene_pid_holen() + (int(args[0]) not in self.eigen))
        elif aktion == "getactivewindow":
            ausgabe = str(self.aktiv)
        elif aktion in ("windowactivate", "key"):
            self.aktionen.append((aktion, args[-1]))
            if aktion == "windowactivate":
                self.aktiv = int(args[-1])
            ausgabe = ""
        else:
            raise AssertionError(befehl)
        return subprocess.CompletedProcess(befehl, 0, ausgabe, "")

    def test_titel_und_umgebungsvariable(self):
        self.assertEqual(zielfenster.chat_fenster_finden(), 17)
        self.assertIn(("xdotool", "search", "--name", "Claude"), self.aufrufe)
        zielfenster.os.environ["CWB_CHAT_FENSTER"] = "^Projekt-Chat$"
        self.assertEqual(zielfenster.chat_fenster_finden(), 17)
        self.assertIn(("xdotool", "search", "--name", "^Projekt-Chat$"), self.aufrufe)

    def test_mehrere_treffer(self):
        self.treffer = "17\n24\n"
        self.assertEqual(zielfenster.chat_fenster_finden(), 24)
        zielfenster._letztes_fremd = (17, "Claude", 1234)
        self.assertEqual(zielfenster.chat_fenster_finden(), 17)
        self.aktiv = 24
        self.assertEqual(zielfenster.chat_fenster_finden(), 24)

    def test_kein_treffer(self):
        self.treffer = ""
        self.assertIsNone(zielfenster.chat_fenster_finden())
        with self.assertLogs(zielfenster.log, "DEBUG") as protokoll:
            self.assertIs(zielfenster.chat_einfuegen("Meldung"), False)
        self.assertIn("kein Chat-Fenster gefunden", protokoll.output[0])
        self.assertEqual(self.aktionen, [])

    def test_eigene_cwb_fenster_ausgeschlossen(self):
        self.treffer = "42\n17\n"
        self.eigen = {42}
        self.assertEqual(zielfenster.chat_fenster_finden(), 17)
        self.eigen.add(17)
        self.assertIsNone(zielfenster.chat_fenster_finden())
        self.assertIs(zielfenster.chat_einfuegen("Meldung"), False)

    def test_einfuegen_und_wiederherstellen_in_reihenfolge(self):
        self.assertIs(zielfenster.chat_einfuegen("Meldung"), True)
        self.assertEqual(self.aktionen, [
            ("windowactivate", "17"), ("Text", "Meldung"),
            ("key", "ctrl+v"), ("key", "Return"),
            ("windowactivate", "42"), ("Ablage zurueck", b"<b>Alt</b>"),
        ])

    def test_ohne_enter(self):
        self.assertIs(zielfenster.chat_einfuegen("Meldung", mit_enter=False), True)
        self.assertNotIn(("key", "Return"), self.aktionen)

    def test_tastenfehler_stellt_fokus_und_ablage_wieder_her(self):
        self.fehler = ("key", "--clearmodifiers", "ctrl+v")
        self.assertIs(zielfenster.chat_einfuegen("Meldung"), False)
        self.assertEqual(self.aktionen, [
            ("windowactivate", "17"), ("Text", "Meldung"),
            ("windowactivate", "42"), ("Ablage zurueck", b"<b>Alt</b>"),
        ])

    def test_fokusfehler_beim_zurueckholen_stellt_ablage_wieder_her(self):
        self.fehler = ("windowactivate", "--sync", "42")
        self.assertIs(zielfenster.chat_einfuegen("Meldung"), False)
        self.assertEqual(self.aktionen[-1], ("Ablage zurueck", b"<b>Alt</b>"))

    def test_wayland_und_fehlendes_xdotool(self):
        with mock.patch.object(zielfenster.shutil, "which", return_value=None):
            self.assertIs(zielfenster.chat_einfuegen("Meldung"), False)
        zielfenster.os.environ["XDG_SESSION_TYPE"] = "wayland"
        self.assertIs(zielfenster.chat_einfuegen("Meldung"), False)
        self.assertEqual(self.aufrufe, [])

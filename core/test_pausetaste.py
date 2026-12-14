"""
CWB - Code Workbench
Unit-Test fuer Werkbank._pausetaste_zustand_anwenden (core/fenster.py, Fehler
1409): ist der Schalter "pause_screenshot" aus (Standard), darf
PausenTaste.registrieren() gar nicht erst aufgerufen werden, sonst haelt CWB
die beiden Hotkeys und das eigenstaendige Werkzeug "Pausetaste"
(~/.cwb-werkzeuge/pausetaste) bekommt sie nicht mehr.

Baut keine echte Werkbank (QMainWindow) und keine echten Win32-Hotkeys auf -
PausenTaste wird durch ein Mock ersetzt, Werkbank._pausetaste_zustand_anwenden
laeuft als ungebundene Methode auf einem leichten Platzhalterobjekt.

Aufruf: python -m unittest core.test_pausetaste -v
        (oder, aus dem Ordner core/: python test_pausetaste.py -v)
"""

import ctypes
import importlib.util
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

try:
    from . import pausetaste
except ImportError:
    import pausetaste

if sys.platform == "win32":
    try:
        from . import fenster
    except ImportError:
        import fenster


class _Traeger:
    """Minimaler Platzhalter fuer Werkbank: traegt nur die echte Methode
    _pausetaste_zustand_anwenden, plus die zwei Attribute, die sie
    anfasst."""

    if sys.platform == "win32":
        _pausetaste_zustand_anwenden = fenster.Werkbank._pausetaste_zustand_anwenden

    def __init__(self, pausetaste):
        self._pausetaste = pausetaste
        self.sprecher = mock.Mock()


def _pausetaste_mock(status: dict) -> mock.Mock:
    objekt = mock.Mock()
    objekt.status.return_value = dict(status)
    return objekt


@unittest.skipUnless(sys.platform == "win32", "Fenster benoetigt Windows")
class SchalterAusTest(unittest.TestCase):
    def test_registrieren_wird_nicht_aufgerufen(self):
        pausetaste = _pausetaste_mock({"Pause": False, "Strg+Umschalt+B": False})
        traeger = _Traeger(pausetaste)
        with mock.patch.object(
            fenster, "einstellungen_lesen",
            return_value={"pause_screenshot": False},
        ):
            traeger._pausetaste_zustand_anwenden()
        pausetaste.registrieren.assert_not_called()
        pausetaste.abmelden.assert_not_called()
        traeger.sprecher.sprich.assert_not_called()

    def test_bereits_registriert_wird_abgemeldet(self):
        pausetaste = _pausetaste_mock({"Pause": True, "Strg+Umschalt+B": False})
        traeger = _Traeger(pausetaste)
        with mock.patch.object(
            fenster, "einstellungen_lesen",
            return_value={"pause_screenshot": False},
        ):
            traeger._pausetaste_zustand_anwenden()
        pausetaste.registrieren.assert_not_called()
        pausetaste.abmelden.assert_called_once()


@unittest.skipUnless(sys.platform == "win32", "Fenster benoetigt Windows")
class SchalterAnTest(unittest.TestCase):
    def test_registrieren_wird_aufgerufen(self):
        pausetaste = _pausetaste_mock({"Pause": False, "Strg+Umschalt+B": False})
        pausetaste.registrieren.return_value = True
        traeger = _Traeger(pausetaste)
        with mock.patch.object(
            fenster, "einstellungen_lesen",
            return_value={"pause_screenshot": True},
        ):
            traeger._pausetaste_zustand_anwenden()
        pausetaste.registrieren.assert_called_once()
        pausetaste.abmelden.assert_not_called()

    def test_fehlschlag_wird_angesagt(self):
        pausetaste = _pausetaste_mock({"Pause": False, "Strg+Umschalt+B": False})
        pausetaste.registrieren.return_value = False
        traeger = _Traeger(pausetaste)
        with mock.patch.object(
            fenster, "einstellungen_lesen",
            return_value={"pause_screenshot": True},
        ):
            traeger._pausetaste_zustand_anwenden()
        pausetaste.registrieren.assert_called_once()
        traeger.sprecher.sprich.assert_called_once()
        self.assertEqual(traeger.sprecher.sprich.call_args.kwargs.get("art"), "fehler")

    def test_bereits_registriert_bleibt_unangetastet(self):
        pausetaste = _pausetaste_mock({"Pause": True, "Strg+Umschalt+B": False})
        traeger = _Traeger(pausetaste)
        with mock.patch.object(
            fenster, "einstellungen_lesen",
            return_value={"pause_screenshot": True},
        ):
            traeger._pausetaste_zustand_anwenden()
        pausetaste.registrieren.assert_not_called()
        pausetaste.abmelden.assert_not_called()


@unittest.skipUnless(sys.platform != "win32", "Inaktive Schnittstelle ohne Windows")
class InaktivePausenTasteTest(unittest.TestCase):
    def test_import_ohne_windows_bibliothek(self):
        name = f"{pausetaste.__package__}._pausetaste_importprobe" if pausetaste.__package__ else "_pausetaste_importprobe"
        beschreibung = importlib.util.spec_from_file_location(name, pausetaste.__file__)
        modul = importlib.util.module_from_spec(beschreibung)
        with mock.patch.object(
            ctypes, "WinDLL", create=True,
            side_effect=AssertionError("Windows-Bibliothek darf nicht geladen werden"),
        ):
            beschreibung.loader.exec_module(modul)
        self.assertIsNone(modul._user32)
        self.assertTrue(callable(modul.PausenTaste))

    def test_registrieren_bleibt_inaktiv_ohne_gegenstelle(self):
        anwendung = mock.Mock()
        rueckruf = mock.Mock(side_effect=RuntimeError("Gegenstelle nicht erreichbar"))
        taste = pausetaste.PausenTaste(anwendung, rueckruf)
        with mock.patch.object(pausetaste, "log") as protokoll:
            self.assertFalse(taste.registrieren())
            self.assertFalse(taste.registrieren())
            taste.abmelden()
            taste.abmelden()
        self.assertEqual(taste.status(), {"Pause": False, "Strg+Umschalt+B": False})
        self.assertEqual(taste._registrierte_ids, set())
        anwendung.installNativeEventFilter.assert_not_called()
        rueckruf.assert_not_called()
        protokoll.error.assert_not_called()
        protokoll.exception.assert_not_called()

    def test_ohne_anwendung_und_rueckruf(self):
        taste = pausetaste.PausenTaste(None, None)
        self.assertFalse(taste.registrieren())
        taste.abmelden()
        self.assertFalse(any(taste.status().values()))

    def test_ereignisse_werden_ohne_zeigerzugriff_ignoriert(self):
        rueckruf = mock.Mock()
        taste = pausetaste.PausenTaste(None, rueckruf)
        for ereignis in (None, b"", b"windows_generic_MSG"):
            for nachricht in (None, 0, b"", object()):
                with self.subTest(ereignis=ereignis, nachricht=nachricht):
                    self.assertEqual(taste.nativeEventFilter(ereignis, nachricht), (False, 0))
        rueckruf.assert_not_called()

    def test_status_ist_unabhaengige_kopie(self):
        taste = pausetaste.PausenTaste(None, None)
        status = taste.status()
        status["Pause"] = True
        status.clear()
        self.assertEqual(taste.status(), {"Pause": False, "Strg+Umschalt+B": False})


@unittest.skipUnless(sys.platform == "win32", "Win32-Hotkeys benoetigen Windows")
class WindowsPausenTasteTest(unittest.TestCase):
    def test_beide_tasten_registrieren_und_abmelden(self):
        anwendung = mock.Mock()
        taste = pausetaste.PausenTaste(anwendung, mock.Mock())
        with mock.patch.object(pausetaste, "_user32") as system:
            system.RegisterHotKey.return_value = True
            self.assertTrue(taste.registrieren())
            self.assertEqual(system.RegisterHotKey.call_count, 2)
            self.assertTrue(all(taste.status().values()))
            anwendung.installNativeEventFilter.assert_called_once_with(taste)
            taste.abmelden()
            self.assertEqual(system.UnregisterHotKey.call_count, 2)
            self.assertEqual(taste._registrierte_ids, set())

    def test_belegte_tasten_melden_fehler_ohne_filter(self):
        anwendung = mock.Mock()
        taste = pausetaste.PausenTaste(anwendung, None)
        with mock.patch.object(pausetaste, "_user32") as system, mock.patch.object(
            ctypes, "get_last_error", return_value=1409,
        ), self.assertLogs("cwb.pausetaste", level="ERROR") as protokoll:
            system.RegisterHotKey.return_value = False
            self.assertFalse(taste.registrieren())
        self.assertEqual(len(protokoll.output), 2)
        self.assertFalse(any(taste.status().values()))
        anwendung.installNativeEventFilter.assert_not_called()

    def test_eine_freie_taste_genuegt(self):
        anwendung = mock.Mock()
        taste = pausetaste.PausenTaste(anwendung, None)
        with mock.patch.object(pausetaste, "_user32") as system, mock.patch.object(
            ctypes, "get_last_error", return_value=1409,
        ), self.assertLogs("cwb.pausetaste", level="ERROR"):
            system.RegisterHotKey.side_effect = (False, True)
            self.assertTrue(taste.registrieren())
            self.assertEqual(taste.status(), {"Pause": False, "Strg+Umschalt+B": True})
            taste.abmelden()
            system.UnregisterHotKey.assert_called_once_with(None, 2)

    def test_hotkey_und_fehler_im_rueckruf(self):
        rueckruf = mock.Mock()
        taste = pausetaste.PausenTaste(None, rueckruf)
        taste._registrierte_ids.add(1)
        nachricht = pausetaste.wintypes.MSG()
        nachricht.message = pausetaste.WM_HOTKEY
        nachricht.wParam = 1
        zeiger = ctypes.addressof(nachricht)
        self.assertEqual(taste.nativeEventFilter(b"windows_generic_MSG", zeiger), (False, 0))
        rueckruf.assert_called_once_with()
        rueckruf.side_effect = RuntimeError("Gegenstelle nicht erreichbar")
        with self.assertLogs("cwb.pausetaste", level="ERROR"):
            self.assertEqual(taste.nativeEventFilter(b"windows_generic_MSG", zeiger), (False, 0))


if __name__ == "__main__":
    unittest.main()

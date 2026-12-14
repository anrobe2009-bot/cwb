"""Lokale Screenshot-Tasten ohne Windows und ohne erreichbare Gegenstelle."""

import logging
import sys
import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

try:
    from . import pausetaste
except ImportError:
    import pausetaste

log = logging.getLogger("cwb.test_pausetaste_linux")


class _Fenster(QWidget):
    def __init__(self):
        super().__init__()
        self.rueckruf = mock.Mock()
        self.eingabe = QLineEdit(self)
        raster = QVBoxLayout(self)
        raster.addWidget(self.eingabe)

    def ausgeloest(self):
        self.rueckruf()


@unittest.skipIf(sys.platform == "win32", "Lokale Linux-Tasten")
class LokalePausenTasteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.anwendung = QApplication.instance() or QApplication([])

    def setUp(self):
        self.fenster = _Fenster()
        self.taste = pausetaste.PausenTaste(self.anwendung, self.fenster.ausgeloest)
        self.addCleanup(self.fenster.close)
        self.addCleanup(self.taste.abmelden)

    def test_schnittstelle_und_keine_windows_aufrufe(self):
        with mock.patch.object(pausetaste, "_user32") as windows:
            self.assertTrue(self.taste.registrieren())
            self.assertEqual(self.taste.status(), {"Pause": True, "Strg+Umschalt+B": True})
            for ereignis in (None, b"", b"windows_generic_MSG"):
                self.assertEqual(self.taste.nativeEventFilter(ereignis, None), (False, 0))
            self.taste.abmelden()
        self.assertEqual(windows.mock_calls, [])

    def test_qt_tasten_und_wiederholte_anmeldung(self):
        self.assertTrue(self.taste.registrieren())
        self.assertTrue(self.taste.registrieren())
        tasten = self.fenster.findChildren(QShortcut)
        self.assertEqual(len(tasten), 2)
        self.assertEqual(tasten[0].key(), QKeySequence(Qt.Key.Key_Pause))
        self.assertEqual(tasten[1].key(), QKeySequence("Ctrl+Shift+B"))
        for taste in tasten:
            self.assertEqual(taste.context(), Qt.ShortcutContext.WindowShortcut)
            self.assertFalse(taste.autoRepeat())

    def test_tastendruck_im_fenster_auch_bei_leerer_eingabe(self):
        self.assertTrue(self.taste.registrieren())
        self.fenster.show()
        self.fenster.activateWindow()
        self.fenster.eingabe.setFocus()
        QTest.qWait(30)
        self.assertEqual(self.fenster.eingabe.text(), "")
        QTest.keyClick(self.fenster.eingabe, Qt.Key.Key_Pause)
        self.fenster.rueckruf.assert_called_once_with()
        QTest.keyClick(
            self.fenster.eingabe, Qt.Key.Key_B,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )
        self.assertEqual(self.fenster.rueckruf.call_count, 2)
        self.taste.abmelden()
        QTest.keyClick(self.fenster.eingabe, Qt.Key.Key_Pause)
        self.assertEqual(self.fenster.rueckruf.call_count, 2)

    def test_fremdes_fenster_loest_nicht_aus(self):
        self.assertTrue(self.taste.registrieren())
        anderes = _Fenster()
        self.addCleanup(anderes.close)
        self.fenster.show()
        anderes.show()
        anderes.activateWindow()
        anderes.eingabe.setFocus()
        QTest.qWait(30)
        QTest.keyClick(anderes.eingabe, Qt.Key.Key_Pause)
        self.fenster.rueckruf.assert_not_called()

    def test_abmelden_und_erneutes_anmelden(self):
        self.assertTrue(self.taste.registrieren())
        vorher = list(self.taste._qt_tasten)
        self.taste.abmelden()
        self.taste.abmelden()
        self.assertFalse(any(self.taste.status().values()))
        for taste in vorher:
            self.assertFalse(taste.isEnabled())
        self.assertTrue(self.taste.registrieren())
        self.taste._qt_tasten[0].activated.emit()
        self.fenster.rueckruf.assert_called_once_with()

    def test_hinweis_nur_einmal_ohne_fenster(self):
        taste = pausetaste.PausenTaste(None, None)
        with self.assertLogs("cwb.pausetaste", level="INFO") as protokoll:
            self.assertFalse(taste.registrieren())
            self.assertFalse(taste.registrieren())
            taste.abmelden()
        self.assertEqual(len(protokoll.output), 1)
        self.assertIn("Pausentaste systemweit unter Linux nicht verfügbar", protokoll.output[0])

    def test_nicht_erreichbare_gegenstelle_wird_protokolliert(self):
        self.fenster.rueckruf.side_effect = ConnectionError("Gegenstelle nicht erreichbar")
        self.assertTrue(self.taste.registrieren())
        with self.assertLogs("cwb.pausetaste", level="ERROR") as protokoll:
            self.taste._qt_tasten[0].activated.emit()
        self.assertIn("Gegenstelle nicht erreichbar", protokoll.output[0])

    def test_fehler_beim_einrichten_raeumt_teilanmeldung_auf(self):
        echter_shortcut = pausetaste.QShortcut
        with mock.patch.object(
            pausetaste, "QShortcut",
            side_effect=[echter_shortcut(QKeySequence(Qt.Key.Key_Pause), self.fenster),
                         RuntimeError("Qt-Taste nicht verfügbar")],
        ), self.assertLogs("cwb.pausetaste", level="ERROR"):
            self.assertFalse(self.taste.registrieren())
        self.assertFalse(any(self.taste.status().values()))
        self.assertEqual(self.taste._qt_tasten, [])


if __name__ == "__main__":
    unittest.main()

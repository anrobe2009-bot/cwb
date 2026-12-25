"""Tastatur und Screenreader unter Windows: Aktivierung, Cursor, Rollen."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMainWindow, QTextEdit, QVBoxLayout, QWidget

from core import barrierefrei, kopfzeile, zielfenster


class AktivierungTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _fenster(self):
        fenster = QMainWindow()
        mitte = QWidget()
        aufbau = QVBoxLayout(mitte)
        feld = QLineEdit()
        aufbau.addWidget(feld)
        fenster.setCentralWidget(mitte)
        fenster.show()
        self.addCleanup(fenster.close)
        return fenster, feld

    def test_nach_vorn_setzt_den_fokus_auf_ein_element(self):
        fenster, feld = self._fenster()
        feld.clearFocus()
        barrierefrei.nach_vorn(fenster)
        self.app.processEvents()
        self.assertIs(self.app.focusWidget(), feld)

    def test_unter_windows_wird_das_fenster_nach_vorn_geholt(self):
        fenster, _ = self._fenster()
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(zielfenster, "eigenes_fenster_nach_vorn",
                                  return_value=True) as vorn:
            barrierefrei.nach_vorn(fenster)
        vorn.assert_called_once_with(int(fenster.winId()))

    def test_anklickbares_feld_ist_fuer_den_screenreader_ein_schalter(self):
        feld = kopfzeile.KlickbaresFeld("Warteschlange 2")
        geklickt = []
        feld.geklickt.connect(lambda: geklickt.append(1))
        schnittstelle = QAccessible.queryAccessibleInterface(feld)
        self.assertEqual(schnittstelle.role(), QAccessible.Role.Button)
        self.assertEqual(schnittstelle.text(QAccessible.Text.Name), "Warteschlange 2")
        aktion = schnittstelle.actionInterface()
        aktion.doAction(aktion.actionNames()[0])
        self.assertEqual(geklickt, [1])

    def test_nur_lese_ausgabe_hat_mit_den_neuen_flags_einen_cursor(self):
        feld = QTextEdit()
        feld.setReadOnly(True)
        feld.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        feld.setPlainText("eins\nzwei")
        feld.show()
        self.addCleanup(feld.close)
        QTest.keyClick(feld, Qt.Key_Down)
        self.assertEqual(feld.textCursor().block().text(), "zwei")


if __name__ == "__main__":
    unittest.main()

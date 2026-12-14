"""Qt-Regressionstests fuer die Kopfzeile ohne Tokenzaehler."""

import os
import unittest

from PySide6.QtWidgets import QApplication, QLabel, QScrollBar, QVBoxLayout, QWidget

from core.grundlagen import STIL_DATEI, _stil_skaliert
from core.kopfzeile import Ausgabekopf


class AusgabekopfOhneZaehlerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.fenster = QWidget()
        layout = QVBoxLayout(self.fenster)
        self.kopf = Ausgabekopf()
        layout.addWidget(self.kopf)
        layout.addStretch()
        self.fenster.resize(700, 600)
        self.addCleanup(self.fenster.close)
        self.fenster.show()
        self.app.processEvents()

    def test_zaehler_fehlen_und_setter_sind_wirkungslos(self):
        def beschriftungen():
            return {feld.objectName(): feld.text() for feld in self.kopf.findChildren(QLabel)}

        vorher = beschriftungen()
        self.kopf.verbrauch_zeigen(verbrauch={"gesamt": 10, "sitzung": 20, "heute": 30})
        self.kopf.tag_zeigen(heute=40)
        self.assertEqual(beschriftungen(), vorher)
        self.assertFalse(vorher.keys() & {"tokenzaehler", "sitzungszaehler", "tageszaehler"})
        for text in vorher.values():
            self.assertFalse(text.startswith(("Auftrag ", "Sitzung ", "Heute ")), text)

    def test_warteschlange_bleibt_in_eigener_zeile_sichtbar(self):
        self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
        stil = STIL_DATEI.read_text(encoding="utf-8")
        kopf = self.kopf
        kopf.sicherheitshinweis_setzen(True, True, True)
        kopf.freigaben_zeigen(["Beispiel"])
        kopf.eingang_fremde_zeigen({"Projekt": 3})
        kopf.modell_zeigen("Fable 5.1", "Fable")
        kopf.such_effizienz_zeigen(150)
        feld = kopf.warteanzeige

        for grad in (1.0, 1.2, 1.4, 1.6, 1.8):
            self.app.setStyleSheet(_stil_skaliert(stil, grad))
            kopf.masse_festlegen()
            for anzahl in (0, 12345, 0):
                with self.subTest(grad=grad, anzahl=anzahl):
                    kopf.warteschlange_zeigen(anzahl)
                    self.app.processEvents()

                    self.assertEqual((self.fenster.width(), self.fenster.height()), (700, 600))
                    self.assertTrue(feld.isVisible())
                    self.assertEqual(feld.text(), f"Warteschlange {anzahl}")
                    self.assertTrue(kopf.rect().contains(feld.geometry()))
                    self.assertGreaterEqual(feld.width(), feld.minimumSizeHint().width())
                    self.assertGreaterEqual(feld.height(), feld.sizeHint().height())
                    self.assertFalse(kopf.findChildren(QScrollBar))
                    for statusfeld in kopf.findChildren(QWidget):
                        if statusfeld is not feld and statusfeld.isVisible():
                            if statusfeld is kopf.such_effizienz:
                                self.assertGreater(statusfeld.geometry().left(), feld.geometry().right())
                                continue
                            self.assertLess(statusfeld.geometry().bottom(), feld.geometry().top())

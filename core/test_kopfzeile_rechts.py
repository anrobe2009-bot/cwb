"""Offscreen-Tests für die hervorgehobenen Felder rechts im Ausgabekopf."""

import os
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

from core.grundlagen import STIL_DATEI, _stil_skaliert
from core.kopfzeile import Ausgabekopf


class KopfzeileRechtsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
        details = {"text_kurz": "Such-Effizienz: gespart ca. 27 Zugriffe",
                   "gespart_zugriffe": 27, "auftraege": 10, "schnitt": 1.0,
                   "grundwert": 3.7,
                   "hinweis": "Die Ersparnis ist eine Schätzung."}
        self.details = self.enterContext(
            patch("core.kopfzeile.such_effizienz_details", return_value=details)
        )
        self.kopf = Ausgabekopf()
        self.addCleanup(self.kopf.close)
        self.kopf.modell_zeigen("Sonnet 5")
        self.kopf.resize(1200, self.kopf.sizeHint().height())
        self.kopf.show()

    def test_beide_felder_sind_gelb_fett_groesser_und_rechtsbuendig(self):
        kopf = self.kopf
        stil = STIL_DATEI.read_text(encoding="utf-8")
        for faktor in (1.0, 1.4, 1.0):
            with self.subTest(faktor=faktor):
                self.app.setStyleSheet(_stil_skaliert(stil, faktor))
                kopf.masse_festlegen()
                kopf.adjustSize()
                kopf.resize(1200, kopf.height())
                self.app.processEvents()
                for feld, vergleich in ((kopf.modellanzeige, kopf.leitstand_anzeige),
                                         (kopf.such_effizienz, kopf.warteanzeige)):
                    self.assertEqual(feld.palette().color(QPalette.WindowText), QColor("#FFD54A"))
                    self.assertTrue(feld.font().bold())
                    self.assertAlmostEqual(feld.font().pointSizeF(),
                                           vergleich.font().pointSizeF() * 1.25, delta=0.5)
                    self.assertTrue(feld.alignment() & Qt.AlignRight)
                    self.assertEqual(feld.geometry().right(), kopf.rect().right())

    def test_such_effizienz_nutzt_details_und_meldet_antippen(self):
        feld = self.kopf.such_effizienz
        self.assertEqual(feld.text(), "Effizienz 73 %")
        self.assertIn("Such-Effizienz 73 Prozent, gespart ca. 27 Zugriffe",
                      feld.toolTip())
        self.assertIn(self.details.return_value["hinweis"], feld.toolTip())
        self.assertEqual(feld.cursor().shape(), Qt.PointingHandCursor)

        self.details.return_value["grundwert"] = None
        self.kopf.such_effizienz_zeigen(150)
        self.assertEqual(feld.text(), "Effizienz –")

        signal = QSignalSpy(self.kopf.such_effizienz_angetippt)
        QTest.mouseClick(feld, Qt.LeftButton)
        self.assertEqual(signal.count(), 1)
        self.assertEqual(signal.at(0), [])

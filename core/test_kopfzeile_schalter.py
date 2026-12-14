"""Qt-Tests fuer die Warteschlange und die Schalter im Ausgabekopf."""

import os
import unittest
from itertools import combinations

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from core.grundlagen import STIL_DATEI, _stil_skaliert
from core.kopfzeile import Ausgabekopf


class AusgabekopfSchalterTest(unittest.TestCase):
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
        self.fenster.show()
        self.app.processEvents()
        self.addCleanup(self.fenster.close)

    def test_warteschlange_bleibt_bei_null_sichtbar_und_klickbar(self):
        feld = self.kopf.warteanzeige
        signal = QSignalSpy(feld.geklickt)
        for anzahl in (0, 123, 0):
            with self.subTest(anzahl=anzahl):
                self.kopf.warteschlange_zeigen(anzahl)
                self.assertTrue(feld.isVisible())
                self.assertEqual(feld.text(), f"Warteschlange {anzahl}")
        QTest.mouseClick(feld, Qt.LeftButton)
        self.assertEqual(signal.count(), 1)

    def test_schalter_zeigen_zustand_und_senden_anforderung(self):
        for name, chip, setzen, signal in (
            ("Brücke", self.kopf.bruecke_anzeige, self.kopf.bruecke_zeigen,
             self.kopf.bruecke_umschalten_angefordert),
            ("Leitstand", self.kopf.leitstand_anzeige, self.kopf.leitstand_zeigen,
             self.kopf.leitstand_umschalten_angefordert),
        ):
            with self.subTest(chip=name):
                self.assertEqual(chip.text(), f"{name}: aus")
                self.assertTrue(chip.isVisible())
                self.assertEqual(chip.accessibleName(), name)
                self.assertEqual(chip.focusPolicy(), Qt.StrongFocus)
                QTest.mouseClick(chip, Qt.LeftButton)
                self.assertEqual(chip.text(), f"{name}: aus")

                beobachter = QSignalSpy(signal)
                setzen(True)
                self.assertEqual(chip.text(), f"{name}: an")
                QTest.mouseClick(chip, Qt.LeftButton)
                chip.setFocus()
                self.assertTrue(chip.hasFocus())
                for taste in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
                    QTest.keyClick(chip, taste)
                self.assertEqual(beobachter.count(), 4)
                self.assertEqual(chip.text(), f"{name}: an")
                setzen(False)
                self.assertEqual(chip.text(), f"{name}: aus")
                self.assertTrue(chip.isVisible())
                self.assertEqual(beobachter.count(), 4)

    def test_layout_bei_700_mal_600_mit_skaliertem_stil(self):
        alter_stil = self.app.styleSheet()
        self.addCleanup(self.app.setStyleSheet, alter_stil)
        stil = STIL_DATEI.read_text(encoding="utf-8")
        kopf = self.kopf
        kopf.sicherheitshinweis_setzen(True, True, True)
        kopf.freigaben_zeigen(["Beispiel"])
        kopf.eingang_fremde_zeigen({"Projekt": 3})
        kopf.modell_zeigen("Fable 5.1", "Fable")
        kopf.such_effizienz_zeigen(150)
        kopf.warteschlange_zeigen(12345)
        felder = (
            kopf.sicherheitshinweis, kopf.freigabenanzeige, kopf.bruecke_anzeige,
            kopf.leitstand_anzeige, kopf.modellanzeige, kopf.such_effizienz,
            kopf.warteanzeige,
        )
        for grad in (1.0, 1.2, 1.4, 1.6, 1.8):
            with self.subTest(grad=grad):
                self.app.setStyleSheet(_stil_skaliert(stil, grad))
                kopf.masse_festlegen()
                self.app.processEvents()
                self.assertEqual((self.fenster.width(), self.fenster.height()), (700, 600))
                rechtecke = []
                for feld in felder:
                    self.assertTrue(feld.isVisible(), feld.objectName())
                    self.assertGreaterEqual(feld.width(), feld.minimumSizeHint().width())
                    self.assertGreaterEqual(feld.height(), feld.sizeHint().height())
                    rechteck = QRect(feld.mapTo(kopf, QPoint()), feld.size())
                    self.assertTrue(kopf.rect().contains(rechteck), feld.objectName())
                    rechtecke.append(rechteck)
                for links, rechts in combinations(rechtecke, 2):
                    self.assertFalse(links.intersects(rechts), (links, rechts))

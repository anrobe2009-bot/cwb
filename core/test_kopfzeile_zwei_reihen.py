"""Qt-Tests für die beiden Reihen im Ausgabekopf."""

import os
import unittest
from itertools import combinations

from PySide6.QtWidgets import QApplication, QPushButton, QScrollBar, QSizePolicy, QVBoxLayout, QWidget

from core.grundlagen import STIL_DATEI, _stil_skaliert
from core.kopfzeile import Ausgabekopf


class AusgabekopfZweiReihenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])
        cls.stil = STIL_DATEI.read_text(encoding="utf-8")

    def setUp(self):
        self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
        self.fenster = QWidget()
        self.addCleanup(self.fenster.close)
        layout = QVBoxLayout(self.fenster)
        self.kopf = Ausgabekopf()
        layout.addWidget(self.kopf)
        layout.addStretch()
        self.fenster.resize(700, 600)
        self.fenster.show()

    def test_eingang_wird_gezaehlt_ohne_chip(self):
        kopf = self.kopf
        for projekte, erwartet in (({"A": 2, "B": 3}, 5), ({}, 0)):
            with self.subTest(projekte=projekte):
                kopf.eingang_fremde_zeigen(projekte)
                kopf.masse_festlegen()
                self.assertEqual(kopf._eingang_anzahl, erwartet)
                self.assertIsNone(kopf.findChild(QWidget, "eingangsanzeige"))
                self.assertEqual(kopf.warteanzeige.text(), "Warteschlange 0")

    def test_warteschlange_links_und_such_effizienz_rechts_ohne_knopf(self):
        self.app.processEvents()
        kopf = self.kopf
        self.assertTrue(kopf.warteanzeige.isVisible())
        self.assertEqual(kopf.warteanzeige.text(), "Warteschlange 0")
        self.assertEqual(kopf.warteanzeige.geometry().left(), 0)
        self.assertEqual(kopf.such_effizienz.geometry().right(), kopf.rect().right())
        self.assertLess(kopf.warteanzeige.geometry().right(), kopf.such_effizienz.x())

    def test_zwei_reihen_mit_kopieren_bei_kleinem_fenster(self):
        kopf = self.kopf
        kopf.sicherheitshinweis_setzen(True, True, True)
        kopf.freigaben_zeigen(["Beispiel"])
        kopf.modell_zeigen("Fable 5.1")
        kopf.warteschlange_zeigen(12345)
        kopf.such_effizienz_zeigen(150)

        kopieren = QPushButton("⧉ Kopieren", self.fenster)
        kopieren.setObjectName("kopieren")
        kopieren.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        kopieren.setStyleSheet("padding-top: 0; padding-bottom: 0;")
        kopf.kopieren_knopf_setzen(kopieren)
        kopf.kopieren_knopf_setzen(kopieren)
        self.assertIs(kopieren.parentWidget(), kopf)

        erste = (kopf.sicherheitshinweis, kopf.freigabenanzeige, kopf.bruecke_anzeige,
                 kopf.leitstand_anzeige, kopf.modellanzeige)
        zweite = (kopf.warteanzeige, kopieren, kopf.such_effizienz)
        for grad in (1.0, 1.2, 1.4, 1.6, 1.8, 1.0):
            self.app.setStyleSheet(_stil_skaliert(self.stil, grad))
            kopf.masse_festlegen()
            for breite in (700, 600, 700):
                with self.subTest(grad=grad, breite=breite):
                    self.fenster.resize(breite, 600)
                    self.app.processEvents()
                    self.assertEqual((self.fenster.width(), self.fenster.height()), (breite, 600))
                    self.assertFalse(kopf.findChildren(QScrollBar))
                    for feld in erste + zweite:
                        self.assertTrue(feld.isVisible(), feld.objectName())
                        self.assertTrue(kopf.rect().contains(feld.geometry()), feld.objectName())
                        self.assertGreaterEqual(feld.width(), feld.sizeHint().width(), feld.objectName())
                        self.assertGreaterEqual(feld.height(), feld.sizeHint().height(), feld.objectName())
                    for reihe in (erste, zweite):
                        for links, rechts in combinations(reihe, 2):
                            self.assertLess(links.geometry().right(), rechts.x())
                            self.assertLessEqual(abs(links.geometry().center().y()
                                                     - rechts.geometry().center().y()), 1)
                    self.assertLess(max(feld.geometry().bottom() for feld in erste),
                                    min(feld.y() for feld in zweite))
                    self.assertEqual(kopf.warteanzeige.x(), 0)
                    self.assertEqual(kopf.such_effizienz.geometry().right(), kopf.rect().right())

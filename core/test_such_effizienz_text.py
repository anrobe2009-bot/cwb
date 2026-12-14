"""
CWB - Code Workbench
Unit-Tests fuer kopfzeile.such_effizienz_feldtext (Prozentanzeige, schmal).

Aufruf: python -m unittest core.test_such_effizienz_text -v
"""
import logging
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

log = logging.getLogger("cwb.test_such_effizienz_text")

try:
    from core.kopfzeile import SUCHE_BREITESTER_TEXT, such_effizienz_feldtext
except Exception:  # noqa: BLE001
    log.exception("core.kopfzeile konnte nicht importiert werden")
    raise


def _daten(gespart, auftraege, schnitt, grundwert=5.0):
    return {"gespart_zugriffe": gespart, "auftraege": auftraege,
            "schnitt": schnitt, "grundwert": grundwert}


class FeldtextTest(unittest.TestCase):
    def test_keine_daten(self):
        text, _ = such_effizienz_feldtext(_daten(0, 0, None, None))
        self.assertEqual(text, "Effizienz –")
        text, _ = such_effizienz_feldtext(_daten(0, 5, 0.0))
        self.assertEqual(text, "Effizienz –")

    def test_22_gespart_bei_13_benoetigt(self):
        # 13 benoetigt = 13 Auftraege x Schnitt 1.0; 22 / 35 = 62,86 -> 63
        text, satz = such_effizienz_feldtext(_daten(22, 13, 1.0))
        self.assertEqual(text, "Effizienz 63 %")
        self.assertIn("63 Prozent", satz)
        self.assertIn("ca. 22 Zugriffe", satz)

    def test_2566_gespart(self):
        text, satz = such_effizienz_feldtext(_daten(2566, 100, 0.5))
        self.assertEqual(text, "Effizienz 98 %")
        self.assertIn("ca. 2566 Zugriffe", satz)

    def test_rundung(self):
        # 1 / 3 = 33,3 -> 33; 2 / 3 = 66,7 -> 67
        self.assertEqual(such_effizienz_feldtext(_daten(5, 10, 1.0))[0], "Effizienz 33 %")
        self.assertEqual(such_effizienz_feldtext(_daten(10, 10, 0.5))[0], "Effizienz 67 %")

    def test_nie_breiter_als_100_prozent(self):
        for gespart, auftraege, schnitt in ((0, 10, 1.0), (999999, 10, 0.1),
                                            (50, 10, 1.0), (10 ** 9, 50, 0.01)):
            text, _ = such_effizienz_feldtext(_daten(gespart, auftraege, schnitt))
            self.assertLessEqual(len(text), len(SUCHE_BREITESTER_TEXT), text)


if __name__ == "__main__":
    unittest.main()

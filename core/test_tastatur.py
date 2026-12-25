"""Regressionsschutz fuer die Tastaturbedienung.

Der eigentliche Durchlauf (core/tastatur_pruefung.py) laeuft in einem eigenen
Prozess mit temporaerem HOME: so beruehrt er keine echten Daten und aendert
keine Umgebung des Testlaufs. Hier wird sein Ergebnis ausgewertet.

Aufruf: python -m unittest core.test_tastatur -v
"""

import json
import logging
import os
import subprocess
import sys
import unittest
from pathlib import Path

from core import tastatur_pruefung

log = logging.getLogger("cwb.test_tastatur")

WURZEL = Path(__file__).resolve().parent.parent
SKRIPT = WURZEL / "core" / "tastatur_pruefung.py"


class TastaturDurchlaufTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        umgebung = dict(os.environ)
        umgebung["QT_QPA_PLATFORM"] = "offscreen"
        umgebung["PYTHONPATH"] = os.pathsep.join(
            [str(WURZEL), str(WURZEL / "core"), str(WURZEL / "index")]
            + [p for p in sys.path if p and "site-packages" in p]
        )
        ergebnis = subprocess.run(
            [sys.executable, str(SKRIPT), "--json", "--haengt"],
            capture_output=True, text=True, timeout=240, env=umgebung, cwd=str(WURZEL),
        )
        cls.stderr = ergebnis.stderr
        if "JSON-ANFANG" not in ergebnis.stdout:
            log.error("Tastatur-Durchlauf ohne Ergebnis: %s", ergebnis.stderr[-2000:])
            raise AssertionError("Tastatur-Durchlauf lieferte kein Ergebnis:\n"
                                 + ergebnis.stderr[-2000:])
        cls.bericht = json.loads(ergebnis.stdout.split("JSON-ANFANG", 1)[1])

    def test_keine_luecken(self):
        self.assertEqual(self.bericht["luecken"], [], "\n".join(self.bericht["luecken"]))

    def test_alle_fenster_wurden_geprueft(self):
        namen = {b["fenster"] for b in self.bericht["dynamisch"]["berichte"]}
        for erwartet in ("Hauptfenster", "Einstellungen (alle Bereiche)", "Ersteinrichtung",
                         "Projektwahl", "Warteschlange verwalten", "Such-Effizienz",
                         "Brücke ausschalten"):
            self.assertIn(erwartet, namen)

    def test_pruefung_zaehlt_wirklich_elemente(self):
        # Schutz gegen eine leere, immer gruene Pruefung.
        for b in self.bericht["dynamisch"]["berichte"]:
            with self.subTest(fenster=b["fenster"]):
                self.assertGreater(b["bedienbar"], 0)
        einstellungen = next(b for b in self.bericht["dynamisch"]["berichte"]
                             if b["fenster"].startswith("Einstellungen"))
        self.assertGreater(einstellungen["bedienbar"], 40)

    def test_knoepfe_im_hauptfenster(self):
        knoepfe = self.bericht["dynamisch"]["knoepfe"]
        self.assertGreater(knoepfe["anzahl"], 15)
        self.assertEqual(knoepfe["fehler"], [], "\n".join(knoepfe["fehler"]))

    def test_keine_doppelten_kuerzel(self):
        for b in self.bericht["dynamisch"]["berichte"]:
            self.assertEqual(b["kuerzel"]["doppelt"], [], b["fenster"])


class StatischePruefungTest(unittest.TestCase):
    def test_mausfunktionen_haben_tastaturweg(self):
        ergebnis = tastatur_pruefung.statische_pruefung()
        self.assertEqual(ergebnis["ohne_tastaturweg"], [])

    def test_dialoge_geben_den_fokus_zurueck(self):
        self.assertEqual(tastatur_pruefung.unumhuellte_dialoge(), [])

    def test_fokusregeln_werden_aus_dem_stylesheet_gelesen(self):
        regeln = tastatur_pruefung._fokus_regeln(
            "QPushButton#senden:focus, #kachel[farbe=\"1\"]:focus { border: 1px; }\n"
            "QDialog QCheckBox:focus { x: y; }")
        self.assertIn(("QPushButton", "senden"), regeln)
        self.assertIn(("", "kachel"), regeln)
        self.assertIn(("QCheckBox", ""), regeln)


class KontrastTest(unittest.TestCase):
    def test_verhaeltnis(self):
        self.assertAlmostEqual(tastatur_pruefung.kontrast("#ffffff", "#000000"), 21.0, places=1)
        self.assertAlmostEqual(tastatur_pruefung.kontrast("#777777", "#777777"), 1.0, places=2)

    def test_fokusrahmen_und_grundtext(self):
        self.assertGreaterEqual(
            tastatur_pruefung.kontrast("#ffcc33", "#101216"), tastatur_pruefung.KONTRAST_BEDIENELEMENT)
        self.assertGreaterEqual(
            tastatur_pruefung.kontrast("#ffcc33", "#0b0d10"), tastatur_pruefung.KONTRAST_BEDIENELEMENT)
        self.assertGreaterEqual(
            tastatur_pruefung.kontrast("#f2f4f8", "#101216"), tastatur_pruefung.KONTRAST_TEXT)
        self.assertGreaterEqual(
            tastatur_pruefung.kontrast("#101216", "#ffcc33"), tastatur_pruefung.KONTRAST_TEXT)


if __name__ == "__main__":
    unittest.main()

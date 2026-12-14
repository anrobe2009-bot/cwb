"""
CWB - Code Workbench
Test zu core/sitzung.py, SYSTEM_ZUSATZ: Regel "Tests abwarten statt Zwischenstand".

Aufruf: python -m unittest core.test_system_zusatz -v
"""

import unittest

try:
    from . import sitzung
except ImportError:
    import sitzung


class SystemZusatzTest(unittest.TestCase):
    def test_neue_regel_ist_enthalten(self):
        z = sitzung.SYSTEM_ZUSATZ
        for baustein in ("beende die Antwort nie", "nohup oder &", "pgrep",
                         "Erst bei Ergebnis berichten", "Hintergrund ist gesperrt",
                         "Arbeite jeden Auftrag vollstaendig selbst ab"):
            self.assertIn(baustein, z)

    def test_alte_regel_ist_weg(self):
        self.assertNotIn("Starte keine Hintergrund-Befehle", sitzung.SYSTEM_ZUSATZ)

    def test_uebrige_regeln_unveraendert(self):
        z = sitzung.SYSTEM_ZUSATZ
        for baustein in ("Antworte kurz.", "Strikte Trennung", "Flexible, responsive Raster",
                         "Fehler-Logging", "Lies eine Datei, bevor du sie aenderst",
                         "sag es in einem Satz", "Unteragenten (Agent)",
                         "Keine simulierten Tastendruecke"):
            self.assertIn(baustein, z)
        # Vorher 20 Zeilenumbrueche, die neue Regel ersetzt 3 Zeilen durch 9.
        self.assertEqual(z.count("\n"), 26)


if __name__ == "__main__":
    unittest.main()

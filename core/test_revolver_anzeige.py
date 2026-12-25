"""Tests für Statuszeile und Protokoll des Revolvers mit gefälschten Wahlen."""

import csv
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.revolver import Revolver
from core.revolver_anzeige import KOPF, RevolverProtokoll, statuszeile

JETZT = datetime(2026, 11, 24, 14, 0)


class StatuszeileTest(unittest.TestCase):
    def test_codex_arbeitet_nichts_gestoert(self):
        self.assertEqual(statuszeile(Revolver(), JETZT, aktiv="Codex"), "Codex arbeitet.")

    def test_claude_leer_codex_arbeitet(self):
        r = Revolver()
        r.sperre_bis("Claude", datetime(2026, 11, 24, 15, 10))
        self.assertEqual(statuszeile(r, JETZT, aktiv="Codex"),
                         "Codex arbeitet. Claude wieder ab 15:10.")

    def test_codex_leer_aus_leser(self):
        r = Revolver()
        text = statuszeile(r, JETZT, aktiv="Claude", codex_bis=datetime(2026, 11, 24, 16, 28))
        self.assertEqual(text, "Claude arbeitet. Codex wieder ab 16:28.")

    def test_stoerung_und_anderer_tag(self):
        r = Revolver()
        r.stoerung_setzen("Kimi", JETZT)
        r.sperre_bis("Claude", datetime(2026, 11, 26, 10, 0))
        text = statuszeile(r, JETZT, aktiv="Codex")
        self.assertIn("Claude wieder ab 26.11. 10:00.", text)
        self.assertIn("Kimi gestört bis 14:30.", text)

    def test_alle_gestoert_keine_patrone(self):
        r = Revolver()
        for name in r.reihenfolge:
            r.sperre_bis(name, JETZT + timedelta(hours=1))
        text = statuszeile(r, JETZT)
        self.assertEqual(text, "Keine Patrone frei. Claude wieder ab 15:00. "
                         "Codex wieder ab 15:00. Ergo wieder ab 15:00. "
                         "Kimi wieder ab 15:00. DeepSeek wieder ab 15:00.")

    def test_rueckkehr_abgelaufen(self):
        r = Revolver()
        r.sperre_bis("Claude", JETZT - timedelta(minutes=1))
        self.assertEqual(statuszeile(r, JETZT, aktiv="Claude"), "Claude arbeitet.")

    def test_ausgeschaltete_fehlen(self):
        r = Revolver(ausgeschaltet=["Kimi"])
        r.sperre_bis("Kimi", JETZT + timedelta(hours=1))
        self.assertNotIn("Kimi", statuszeile(r, JETZT, aktiv="Codex"))


class ProtokollTest(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.protokoll = RevolverProtokoll(self._temp.name, max_zeilen=5)

    def _lesen(self):
        with open(self.protokoll.datei, encoding="utf-8", newline="") as quelle:
            return list(csv.reader(quelle))

    def test_wahl_wechsel_rueckkehr(self):
        zeit = datetime(2026, 11, 24, 14, 0, tzinfo=timezone.utc)
        self.protokoll.schreiben(4731, "Codex", "wahl", "Reihenfolge", jetzt=zeit)
        self.protokoll.schreiben(4731, "Claude", "wechsel", "Codex: Limit erreicht",
                                 rueckkehr=datetime(2026, 11, 24, 16, 28), jetzt=zeit)
        zeilen = self._lesen()
        self.assertEqual(zeilen[0], KOPF)
        self.assertEqual(zeilen[1][1:5], ["4731", "Codex", "wahl", "Reihenfolge"])
        self.assertEqual(zeilen[2][3], "wechsel")
        self.assertTrue(zeilen[2][5].startswith("2026-11-24T16:28"))
        self.assertRegex(zeilen[1][0], r"[+-]\d\d:\d\d$")  # Zeitzone

    def test_alle_leer_und_ohne_geheimnisse(self):
        self.protokoll.schreiben(1, "Claude", "warten",
                                 "Alle leer\nsk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
        zeile = self._lesen()[1]
        self.assertNotIn("ABCDEFGHIJKLMNOP", ",".join(zeile))
        self.assertNotIn("\n", zeile[4])

    def test_begrenzung_behaelt_jüngste(self):
        for nummer in range(8):
            self.protokoll.schreiben(nummer, "Codex", "wahl")
        zeilen = self._lesen()
        self.assertEqual(len(zeilen), 6)
        self.assertEqual([z[1] for z in zeilen[1:]], ["3", "4", "5", "6", "7"])

    def test_fehler_wirft_nicht(self):
        kaputt = RevolverProtokoll(Path(self._temp.name) / "datei.txt" / "unter")
        (Path(self._temp.name) / "datei.txt").write_text("x")
        kaputt.schreiben(1, "Codex", "wahl")  # darf nicht auslösen


if __name__ == "__main__":
    unittest.main()

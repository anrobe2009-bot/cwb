"""Kontingent-Reserve ohne Qt oder pytest."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from core import claude_limits as limits


class KontingentReserveTest(unittest.TestCase):
    def setUp(self):
        basis = Path(__file__).resolve().parents[1]
        ordner = TemporaryDirectory(dir=os.environ.get("TMPDIR") or basis)
        self.addCleanup(ordner.cleanup)
        self.pfad = Path(ordner.name) / "kontingent.json"
        self.jetzt = datetime(2026, 12, 6, 13, tzinfo=timezone.utc)

    def messen(self, typ, auslastung, *, alter=timedelta(), reset=timedelta(hours=1),
               status="allowed"):
        self.assertTrue(limits.festhalten({
            "rate_limit_type": typ,
            "status": status,
            "utilization": auslastung,
            "resets_at": (self.jetzt + reset).timestamp(),
        }, self.jetzt - alter, self.pfad))

    def pruefen(self, werte=None):
        return limits.reserve_freigabe(werte or {}, self.jetzt, self.pfad)

    def test_genau_auf_beiden_grenzen(self):
        self.messen("five_hour", .95)
        self.messen("seven_day", .90)
        erlaubt, grund, fenster = self.pruefen()
        self.assertFalse(erlaubt)
        self.assertIn("5 Stunden bei 95 % (Grenze 95 %)", grund)
        self.assertIn("Woche bei 90 % (Grenze 90 %)", grund)
        self.assertEqual([stand.zustand for stand in fenster], ["gesperrt", "gesperrt"])

    def test_knapp_unter_grenzen_auch_bei_sdk_warnung(self):
        self.messen("five_hour", .94999, status="allowed_warning")
        self.messen("seven_day", .89999, status="allowed_warning")
        erlaubt, grund, fenster = self.pruefen()
        self.assertTrue(erlaubt)
        self.assertEqual(grund, "")
        self.assertEqual([stand.zustand for stand in fenster], ["frei", "frei"])
        self.assertTrue(all(stand.gemessen is not None for stand in fenster))

    def test_unbekannt_bei_fehlender_datei(self):
        erlaubt, _, fenster = self.pruefen()
        self.assertTrue(erlaubt)
        self.assertEqual([stand.zustand for stand in fenster], ["unbekannt", "unbekannt"])

    def test_veraltet_abgelaufen_oder_fehlender_prozentwert(self):
        for auslastung, alter, reset in (
            (1, timedelta(minutes=30, seconds=1), timedelta(hours=1)),
            (1, timedelta(), timedelta()),
            (1, -timedelta(minutes=1), timedelta(hours=1)),
            (None, timedelta(), timedelta(hours=1)),
        ):
            with self.subTest(auslastung=auslastung, alter=alter, reset=reset):
                self.messen("five_hour", auslastung, alter=alter, reset=reset)
                erlaubt, _, fenster = self.pruefen()
                self.assertTrue(erlaubt)
                self.assertEqual(fenster[0].zustand, "unbekannt")

    def test_frische_woche_sperrt_auch_ohne_sitzungsmessung(self):
        self.messen("seven_day", .99)
        erlaubt, grund, fenster = self.pruefen()
        self.assertFalse(erlaubt)
        self.assertIn("Woche bei 99 %", grund)
        self.assertEqual(fenster[0].zustand, "unbekannt")

    def test_konfigurierbare_grenzen(self):
        self.messen("five_hour", .50)
        self.messen("seven_day", .91)
        werte = {"claude_grenze_fuenf_stunden": 50, "claude_grenze_woche": 100}
        _, _, fenster = self.pruefen(werte)
        self.assertEqual([stand.zustand for stand in fenster], ["gesperrt", "frei"])
        self.assertEqual(limits.reserve_grenze({"wert": 49}, "wert", 95), 95)
        self.assertEqual(limits.reserve_grenze({"wert": 101}, "wert", 95), 95)
        self.assertEqual(limits.reserve_grenze({"wert": 95.5}, "wert", 95), 95)

    def test_entsperren_bis_zur_naechsten_messung(self):
        self.messen("five_hour", .95)
        self.messen("seven_day", .92)
        self.assertTrue(limits.sitzung_verwerfen(self.pfad))
        self.assertTrue(self.pruefen()[0])
        self.assertIn("seven_day", limits.laden(self.pfad))
        self.messen("five_hour", .40)
        self.assertFalse(self.pruefen()[0])


if __name__ == "__main__":
    unittest.main()

"""Tests für die Anbieterrotation mit festen Zeitpunkten und Fehlermeldungen."""

import unittest
from datetime import datetime, timedelta, timezone

from core.revolver import REIHENFOLGE, Revolver, claude_darf_arbeiten
from core.revolver import freigabezeit_aus_text, limit_erkannt, reihenfolge_aus_werten
from core.revolver import woche_soll_prozent


class WochenTest(unittest.TestCase):
    """Prüfe den Donnerstagstakt und die Claude-Freigabe."""

    def test_wochenfortschritt(self):
        """Prüfe den Wochenwechsel und das Samstagsbeispiel."""
        faelle = [
            (datetime(2026, 11, 19, 10), 0.0),
            (datetime(2026, 11, 21, 16, 40), 32.53968254),
            (datetime(2026, 11, 25, 9, 59), 85.70436508),
            (datetime(2026, 11, 26, 9, 59), 99.99007937),
            (datetime(2026, 11, 26, 10, tzinfo=timezone(timedelta(hours=1))), 0.0),
        ]
        for jetzt, soll in faelle:
            with self.subTest(jetzt=jetzt):
                self.assertAlmostEqual(woche_soll_prozent(jetzt), soll)

    def test_claude_grenzen(self):
        """Prüfe inklusive Sitzungsgrenze, Wochenpuffer und unbekannte Werte."""
        jetzt = datetime(2026, 11, 19, 10)
        self.assertTrue(claude_darf_arbeiten(5.0, 89.9, jetzt)[0])
        self.assertEqual(
            claude_darf_arbeiten(5.1, None, jetzt), (False, "Woche über Soll")
        )
        self.assertEqual(
            claude_darf_arbeiten(None, 90.0, jetzt), (False, "Sitzung fast voll")
        )
        self.assertTrue(claude_darf_arbeiten(None, None, jetzt)[0])
        self.assertTrue(claude_darf_arbeiten(6, 90, jetzt, 6, 95)[0])


class LimitTest(unittest.TestCase):
    """Prüfe typische Meldungen und Fehlalarme aus Berichten."""

    def test_limitmeldungen(self):
        """Erkenne Kontingent-, Guthaben- und HTTP-Fehler."""
        for meldung in (
            "Usage limit", "Rate limit exceeded", "Limit reached",
            "You've hit your limit", "Quota exceeded", "Insufficient credits",
            "Out of credits", "Limit erreicht", "HTTP 429", "HTTP 402",
            "HTTP/1.1 429 Too Many Requests", "Error code: 402",
        ):
            with self.subTest(meldung=meldung):
                self.assertTrue(limit_erkannt(meldung))
        self.assertTrue(limit_erkannt("", 429))
        self.assertTrue(limit_erkannt("", 402))

    def test_fehlalarme(self):
        """Ignoriere lose Zahlen, Codebezüge und lange Berichte bei Erfolg."""
        for meldung in (
            "429", "402", "429 Tests bestanden", "Variable limit angepasst",
            "Error: 429 Tests wurden übersprungen",
            "Bericht\nDie Dokumentation erwähnt das usage limit.",
        ):
            with self.subTest(meldung=meldung):
                self.assertFalse(limit_erkannt(meldung, 0))
        self.assertFalse(limit_erkannt("Anderer Fehler", 1))

    def test_kurzmeldungsgrenze(self):
        """Akzeptiere bis 120 Zeichen oder einen eigenständigen Fehlerhinweis."""
        meldung = "Rate limit: " + "x" * 108
        self.assertEqual(len(meldung), 120)
        self.assertTrue(limit_erkannt(meldung))
        self.assertFalse(limit_erkannt(meldung + "x"))
        self.assertTrue(limit_erkannt(meldung + "x", 1))
        self.assertTrue(limit_erkannt("Fehler: " + meldung))


class RevolverTest(unittest.TestCase):
    """Prüfe Sperren, Freigaben und die Reihenfolge."""

    def setUp(self):
        """Verwende für jeden Test einen frischen Revolver."""
        self.jetzt = datetime(2026, 11, 21, 16, 40)
        self.revolver = Revolver()

    def test_sperrdauer(self):
        """Prüfe Verdoppelung nach Ablauf, Deckelung und manuellen Reset."""
        jetzt = self.jetzt
        for minuten in (30, 60, 120, 240, 300, 300):
            with self.subTest(minuten=minuten):
                self.revolver.sperre_setzen("Codex", jetzt)
                ende = jetzt + timedelta(minutes=minuten)
                self.assertTrue(self.revolver.ist_gesperrt("Codex", ende - timedelta(seconds=1)))
                self.assertFalse(self.revolver.ist_gesperrt("Codex", ende))
                self.assertFalse(self.revolver.ist_gesperrt("Claude", jetzt))
                jetzt = ende

        self.revolver.sperre_setzen("Codex", jetzt)
        self.revolver.entsperren("Codex")
        self.assertFalse(self.revolver.ist_gesperrt("Codex", jetzt))
        self.revolver.sperre_setzen("Codex", jetzt)
        self.assertFalse(self.revolver.ist_gesperrt("Codex", jetzt + timedelta(minutes=30)))

    def test_reihenfolge(self):
        """Überspringe gesperrte Anbieter und Claude ohne Freigabe."""
        self.assertEqual(REIHENFOLGE, ["Claude", "Codex", "Ergo", "Kimi", "DeepSeek"])
        self.assertEqual(self.revolver.anbieter_reihe(self.jetzt), REIHENFOLGE)
        self.revolver.sperre_setzen("Kimi", self.jetzt)
        self.assertEqual(
            self.revolver.anbieter_reihe(self.jetzt, claude_ok=False),
            ["Codex", "Ergo", "DeepSeek"],
        )
        self.assertEqual(self.revolver.naechster("Claude", self.jetzt), "Codex")
        self.assertEqual(
            self.revolver.naechster("Codex", self.jetzt, claude_ok=False), "Ergo"
        )
        self.assertIsNone(self.revolver.naechster("DeepSeek", self.jetzt))
        self.revolver.sperre_setzen("DeepSeek", self.jetzt)
        self.assertIsNone(self.revolver.naechster("Ergo", self.jetzt))

    def test_unbekannte_anbieter(self):
        """Weise unbekannte Anbieternamen bei allen Namensoperationen zurück."""
        for methode, argumente in (
            (self.revolver.sperre_setzen, (self.jetzt,)),
            (self.revolver.ist_gesperrt, (self.jetzt,)),
            (self.revolver.entsperren, ()),
            (self.revolver.naechster, (self.jetzt,)),
        ):
            with self.subTest(methode=methode.__name__), self.assertRaises(ValueError):
                methode("Unbekannt", *argumente)


class KonfigurationTest(unittest.TestCase):
    """Reihenfolge und An/Aus aus einstellungen.json, Rueckkehrzeit-Sperre."""

    jetzt = datetime(2026, 11, 23, 12)

    def test_standard_ohne_einstellung(self):
        self.assertEqual(reihenfolge_aus_werten({}), (REIHENFOLGE, {"MiniMax", "OpenRouter"}))
        self.assertEqual(reihenfolge_aus_werten(None), (REIHENFOLGE, {"MiniMax", "OpenRouter"}))

    def test_alter_standard_wird_beim_lesen_migriert(self):
        for alt in (["Codex", "Claude", "Kimi", "Ergo", "DeepSeek"],
                    " codex, CLAUDE, Kimi, Ergo, DeepSeek "):
            with self.subTest(alt=alt):
                self.assertEqual(
                    reihenfolge_aus_werten({"revolver_reihenfolge": alt,
                                            "revolver_aus": ["Ergo"]}),
                    (["Claude", "Codex", "Ergo", "Kimi", "DeepSeek"],
                     {"Ergo", "MiniMax", "OpenRouter"}),
                )

    def test_eigene_reihenfolge_ergaenzt_fehlende_hinten(self):
        reihe, aus = reihenfolge_aus_werten(
            {"revolver_reihenfolge": ["claude", "Kimi", "kimi", "Unbekannt"],
             "revolver_aus": ["codex", "Quatsch"]})
        self.assertEqual(reihe, ["Claude", "Kimi", "Codex", "Ergo", "DeepSeek"])
        self.assertEqual(aus, {"Codex", "MiniMax", "OpenRouter"})

    def test_text_statt_liste(self):
        reihe, aus = reihenfolge_aus_werten(
            {"revolver_reihenfolge": "DeepSeek, Claude", "revolver_aus": "Kimi"})
        self.assertEqual(reihe[:2], ["DeepSeek", "Claude"])
        self.assertEqual(aus, {"Kimi", "MiniMax", "OpenRouter"})

    def test_reihe_folgt_konfiguration_und_ueberspringt_aus(self):
        revolver = Revolver()
        revolver.konfigurieren({"revolver_reihenfolge": ["Claude", "DeepSeek"],
                                "revolver_aus": ["Codex"]})
        self.assertEqual(revolver.anbieter_reihe(self.jetzt),
                         ["Claude", "DeepSeek", "Ergo", "Kimi"])
        self.assertEqual(revolver.naechster("Claude", self.jetzt), "DeepSeek")
        self.assertEqual(revolver.naechster("DeepSeek", self.jetzt), "Ergo")

    def test_sperre_bis_rueckkehrzeit(self):
        revolver = Revolver()
        ende = self.jetzt + timedelta(hours=2, minutes=2)
        revolver.sperre_bis("Claude", ende)
        self.assertTrue(revolver.ist_gesperrt("Claude", ende - timedelta(seconds=1)))
        self.assertFalse(revolver.ist_gesperrt("Claude", ende))
        self.assertEqual(revolver.sperre_ende("Claude"), ende)
        self.assertIsNone(revolver.sperre_ende("Kimi"))

    def test_weitere_meldungstexte(self):
        for meldung in ("API Error: 529 overloaded_error", "Overloaded",
                        "insufficient_quota", "RESOURCE_EXHAUSTED",
                        "Your credit balance is too low", "You're out of extra usage",
                        "Das Kontingent war erschöpft", "Guthaben leer", "Limit exceeded"):
            with self.subTest(meldung=meldung):
                self.assertTrue(limit_erkannt(meldung))

    def test_beispiel_21_11_16_40(self):
        jetzt = datetime(2026, 11, 21, 16, 40)
        self.assertAlmostEqual(woche_soll_prozent(jetzt), 32.5397, places=3)
        self.assertEqual(claude_darf_arbeiten(32.0, None, jetzt)[0], True)
        self.assertEqual(claude_darf_arbeiten(37.5, None, jetzt)[0], True)
        self.assertEqual(claude_darf_arbeiten(38.1, None, jetzt)[0], False)
        self.assertEqual(claude_darf_arbeiten(None, None, jetzt)[0], True)
        self.assertEqual(claude_darf_arbeiten(10, 90.0, jetzt)[0], False)


class AltbestandTest(unittest.TestCase):
    """Meldungstexte und Freigabezeiten aus dem Altbestand beispielprojekt
    (core/test_codex_bruecke.py), hier mit festen Zeitpunkten."""

    jetzt = datetime(2026, 11, 23, 12, 0)

    def test_codex_meldung_mit_wartezeit(self):
        text = "ERROR: You've hit your usage limit. Please try again in 2 hours."
        self.assertTrue(limit_erkannt(text, 1))
        self.assertEqual(freigabezeit_aus_text(text, self.jetzt), self.jetzt + timedelta(hours=2))

    def test_modell_nicht_unterstuetzt_ist_kein_limit(self):
        text = "The model is not supported. try again later"
        self.assertFalse(limit_erkannt(text, 1))
        # Abweichung vom Altbestand: beispielprojekt verlangte fuer "usage limit" einen
        # Fehlercode. Hier zaehlt auch eine Kurzmeldung ohne Code, weil der
        # Bauer sie in die Antwortdatei schreiben kann; lange Berichte bleiben
        # ausgenommen (test_fehlalarme).
        self.assertTrue(limit_erkannt("usage limit", 0))

    def test_claude_meldung_mit_unix_zeit(self):
        ziel = datetime(2026, 11, 23, 15, 0)
        text = f"Claude usage limit reached|{int(ziel.timestamp())}"
        self.assertTrue(limit_erkannt(text))
        self.assertEqual(freigabezeit_aus_text(text, self.jetzt), ziel)

    def test_uhrzeiten(self):
        self.assertEqual(freigabezeit_aus_text("You've hit your limit, resets 3pm", self.jetzt),
                         datetime(2026, 11, 23, 15, 0))
        self.assertEqual(freigabezeit_aus_text("resets 11am", self.jetzt),
                         datetime(2026, 11, 24, 11, 0))
        self.assertEqual(freigabezeit_aus_text("Limit erreicht, weiter um 15:30 Uhr", self.jetzt),
                         datetime(2026, 11, 23, 15, 30))
        self.assertEqual(freigabezeit_aus_text("nach 45 Minuten wieder", self.jetzt),
                         self.jetzt + timedelta(minutes=45))
        self.assertEqual(freigabezeit_aus_text("limit bis 2026-11-24 08:00", self.jetzt),
                         datetime(2026, 11, 24, 8, 0))

    def test_keine_oder_unsinnige_zeit(self):
        for text in ("", None, "Limit erreicht", "Limit erreicht|1000000000",
                     "limit in 999 hours", "um 25:99 Uhr"):
            with self.subTest(text=text):
                self.assertIsNone(freigabezeit_aus_text(text, self.jetzt))

    def test_deutsche_meldungen(self):
        for text in ("Du hast dein Limit erreicht", "Dein Kontingent ist aufgebraucht",
                     "Nutzungslimit erreicht"):
            with self.subTest(text=text):
                self.assertTrue(limit_erkannt(text))

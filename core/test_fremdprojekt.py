"""Test der reinen Entscheidung fuer Auftraege fremder Projekte (core/fenster.py)."""
import logging
import unittest

log = logging.getLogger("cwb.test_fremdprojekt")

try:
    from fenster import fremdprojekt_entscheiden
except Exception as fehler:  # noqa: BLE001
    log.exception("fenster nicht importierbar: %s", fehler)
    raise


class FremdprojektTest(unittest.TestCase):
    def test_a_bekannt_leerlauf_wechselt(self):
        u = fremdprojekt_entscheiden("schreiber", True, True, None)
        self.assertEqual(u.aktion, "wechseln")
        self.assertEqual(u.meldung, "")

    def test_b_bekannt_laeuft_wartet_dann_wechselt(self):
        u = fremdprojekt_entscheiden("schreiber", True, False, None, still=True)
        self.assertEqual(u.aktion, "warten")
        u = fremdprojekt_entscheiden("schreiber", True, True, None)
        self.assertEqual(u.aktion, "wechseln")

    def test_c_unbekannt_meldung_und_einmal_ansage(self):
        u1 = fremdprojekt_entscheiden("xyz", False, True, None)
        self.assertEqual(u1.aktion, "fehlt")
        self.assertEqual(u1.meldung, "Projekt xyz fehlt")
        self.assertIn("xyz", u1.ansage)
        u2 = fremdprojekt_entscheiden("xyz", False, True, u1.angesagt)
        self.assertEqual(u2.meldung, "Projekt xyz fehlt")
        self.assertEqual(u2.ansage, "")
        u3 = fremdprojekt_entscheiden("abc", False, True, u2.angesagt)
        self.assertIn("abc", u3.ansage)

    def test_c2_unbekannt_still_holt_ansage_nach(self):
        u = fremdprojekt_entscheiden("xyz", False, False, None, still=True)
        self.assertEqual(u.ansage, "")
        self.assertEqual(u.meldung, "Projekt xyz fehlt")
        u = fremdprojekt_entscheiden("xyz", False, True, u.angesagt)
        self.assertIn("xyz", u.ansage)

    def test_d_projekt_erscheint_meldung_weg(self):
        u = fremdprojekt_entscheiden("xyz", False, True, None)
        u = fremdprojekt_entscheiden("xyz", True, True, u.angesagt)
        self.assertEqual(u.aktion, "wechseln")
        self.assertEqual(u.meldung, "")
        self.assertIsNone(u.angesagt)

    def test_e_nichts_wartet(self):
        u = fremdprojekt_entscheiden(None, False, True, "xyz")
        self.assertEqual((u.aktion, u.meldung, u.angesagt), ("nichts", "", None))


if __name__ == "__main__":
    unittest.main()

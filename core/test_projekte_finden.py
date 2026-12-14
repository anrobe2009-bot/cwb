"""Test: Zusatzprojekte ergaenzen die Projektordner, sie ersetzen sie nicht."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import sicherheit


class ProjekteFindenTest(unittest.TestCase):
    def _lauf(self, zusatz, ordner=("a", "b", "c")):
        with tempfile.TemporaryDirectory() as t:
            wurzel = Path(t) / "wurzel"
            wurzel.mkdir()
            for n in ordner:
                (wurzel / n).mkdir()
            extern = Path(t) / "extern"
            extern.mkdir()
            eintraege = [{"name": n, "pfad": str(extern if p is None else p)}
                         for n, p in zusatz(wurzel, extern)]
            with mock.patch.object(sicherheit, "zusatzprojekte_lesen",
                                   return_value=eintraege):
                ergebnis = sicherheit.projekte_finden(wurzel)
            return [(p.name, p.pfad) for p in ergebnis], extern.resolve()

    def test_ordner_plus_zusatz(self):
        r, _ = self._lauf(lambda w, e: [("beispielprojekt", None)])
        self.assertEqual([n for n, _ in r], ["a", "b", "c", "beispielprojekt"])

    def test_gleicher_name_keine_dublette(self):
        r, extern = self._lauf(lambda w, e: [("b", None)])
        self.assertEqual([n for n, _ in r], ["a", "b", "c"])
        self.assertEqual(dict(r)["b"], extern)

    def test_ohne_zusatz_wie_bisher(self):
        r, _ = self._lauf(lambda w, e: [])
        self.assertEqual([n for n, _ in r], ["a", "b", "c"])

    def test_fehlender_pfad(self):
        r, _ = self._lauf(lambda w, e: [("weg", w / "gibtsnicht")])
        self.assertEqual([n for n, _ in r], ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()

"""
CWB - Code Workbench
Unit-Tests fuer die Ausschlussregeln in index/indexer.py (should_index).

Aufruf: python -m unittest core.test_indexer_ausschluss -v
"""
import logging
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

log = logging.getLogger("cwb.test_indexer_ausschluss")

try:
    from index.indexer import should_index
except Exception:  # noqa: BLE001
    log.exception("index.indexer konnte nicht importiert werden")
    raise


class AusschlussTest(unittest.TestCase):
    wurzel = Path("/p/beispielprojekt")

    def pruefen(self, relativ: str, erwartet: bool) -> None:
        pfad = self.wurzel / relativ
        self.assertEqual(should_index(pfad, self.wurzel), erwartet, relativ)

    def test_sicherungsordner_ausgeschlossen(self):
        self.pruefen(".cwb_sicherung/x/Foo.kt", False)
        self.pruefen("_hoerprobe/Foo.kt", False)
        self.pruefen("Berichte/a.json", False)

    def test_normaler_code_bleibt(self):
        self.pruefen("app/src/Foo.kt", True)

    def test_bak_endungen_ausgeschlossen(self):
        self.pruefen("Foo.kt.bak_20261102_1810", False)
        self.pruefen("app/Foo.bak_alt.kt", False)
        self.pruefen("app/Foo.kt.bak", False)


if __name__ == "__main__":
    unittest.main()

"""Lokale Tests ohne installierte Windows-Laufzeit."""

import io
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

if __package__:
    from . import paket_pruefen
else:
    import paket_pruefen

ERWARTET = paket_pruefen.ERWARTET
pruefe = paket_pruefen.pruefe


class PaketTest(unittest.TestCase):
    def zip_pruefen(self, dateien, weitere=()):
        puffer = io.BytesIO()
        with ZipFile(puffer, "w") as archiv:
            for name in sorted(dateien):
                archiv.writestr(name, b"")
            for name in weitere:
                archiv.writestr(name, b"")
        with patch.object(paket_pruefen, "ZipFile", return_value=ZipFile(puffer)):
            return pruefe(Path("CWB-Test.zip"))

    def test_sollinhalt_und_unbedenkliche_dateien(self):
        zusaetzlich = {
            "python/Lib/site-packages/certifi/cacert.pem",
            "python/Lib/site-packages/cryptography/hazmat/bindings/_rust/test_support.pyi",
            "python/Lib/site-packages/requests/tests/fixture.txt",
            "python/Lib/site-packages/requests/__pycache__/api.cpython-312.pyc",
            "python/Lib/site-packages/requests-2.32.0.dist-info/licenses/LICENSE",
            "python/Lib/testing/helper_test.py",
        }
        self.assertEqual(self.zip_pruefen(ERWARTET | zusaetzlich), [])

    def test_fehlende_datei(self):
        self.assertIn("Fehlt: python/pythonw.exe", self.zip_pruefen(ERWARTET - {"python/pythonw.exe"}))

    def test_fehlende_zeitzonendaten(self):
        zone = "python/Lib/site-packages/tzdata/zoneinfo/Europe/Berlin"
        self.assertIn(f"Fehlt: {zone}", self.zip_pruefen(ERWARTET - {zone}))

    def test_geheimnisse_daten_und_schwere_pakete(self):
        verboten = (
            "schluessel.key", "config.json", ".env", ".env.local",
            "einstellungen.json", "memory.db", "memory.db-wal", "index.sqlite3",
            ".sicherung/x", "core/__pycache__/fenster.pyc", "core/test_x.py",
            "app/testing/helper.py", "index/tests/helper.py", "memory_hub/helper_test.py",
            "test_root.py", "core/alt.pyc", ".venv/Scripts/python.exe",
            "python/Lib/config.json", "python/Lib/site-packages/lib/schluessel.key",
            "python/Lib/site-packages/lib/.env", "python/Lib/site-packages/lib/cache.db",
            "python/Lib/site-packages/lib/tokens.json", "python/Lib/cookies.txt",
            "python/Lib/site-packages/lib/private.pem", "python/Lib/.git/config",
            "python/Lib/site-packages/lib/.sicherung/x",
            "python/Lib/site-packages/chromadb-1.0.dist-info/METADATA",
            "python/Lib/site-packages/sentence_transformers/__init__.py",
            "python/Lib/site-packages/transformers/__init__.py",
            "python/Lib/site-packages/torch/__init__.py",
            "python/Lib/site-packages/torchgen/__init__.py",
        )
        for name in verboten:
            with self.subTest(name=name):
                self.assertIn(f"Verbotener Eintrag: {name}", self.zip_pruefen(ERWARTET, (name,)))

    def test_installationspfadlaenge(self):
        prefix = "python/Lib/site-packages/"
        name = prefix + "x" * (259 - len(paket_pruefen.MSI_ZIEL + prefix))
        self.assertEqual(self.zip_pruefen(ERWARTET | {name}), [])
        self.assertIn(
            f"Installationspfad zu lang: {name}x", self.zip_pruefen(ERWARTET | {name + "x"}),
        )

    def test_unsichere_zip_pfade(self):
        link = ZipInfo("python/link")
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        for eintrag, name in (
            ("../core/fenster.py", "../core/fenster.py"),
            ("python\\pythonw.exe", "python/pythonw.exe"),
            ("python\\zusatz.txt", "python/zusatz.txt"),
            ("README.MD", "README.MD"),
            (link, "python/link"),
        ):
            with self.subTest(eintrag=eintrag):
                if isinstance(eintrag, str):
                    originalname = eintrag
                    eintrag = ZipInfo(originalname)
                    # Den rohen ZIP-Namen auch unter Windows schreiben.
                    eintrag.filename = originalname
                self.assertIn(
                    f"Unsicherer oder doppelter Pfad: {name}",
                    self.zip_pruefen(ERWARTET, (eintrag,)),
                )

    def test_ordnerinhalt(self):
        paket = Path("CWB-Test")
        with (
            patch.object(Path, "is_dir", return_value=True),
            patch.object(Path, "rglob", return_value=[paket / name for name in ERWARTET]),
            patch.object(Path, "is_file", return_value=True),
            patch.object(Path, "is_symlink", return_value=False),
        ):
            self.assertEqual(pruefe(paket), [])


if __name__ == "__main__":
    unittest.main()

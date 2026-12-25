"""Gemeinsame Testeinstellungen: die Merkliste der Fertig-Meldungen
(core/fenster.py) darf in Tests nie im echten Datenordner landen."""

import pytest


@pytest.fixture(autouse=True)
def _gemeldet_in_tmp(monkeypatch, tmp_path):
    monkeypatch.setenv("CWB_GEMELDET_DATEI", str(tmp_path / "gemeldet_test.json"))


@pytest.fixture(autouse=True)
def _rollen_in_tmp(monkeypatch, tmp_path):
    import sys

    for modulname in ("core.rollen", "rollen"):
        modul = sys.modules.get(modulname)
        if modul is None:
            continue
        def testordner(projekt, modul=modul):
            kennung = modul.hashlib.sha256(str(projekt).encode()).hexdigest()
            return tmp_path / "rollendaten" / kennung
        monkeypatch.setattr(modul, "ordner", testordner)


@pytest.fixture(autouse=True)
def _stammwissen_in_tmp(monkeypatch, tmp_path):
    """Tests schreiben nie ins echte Stammwissen und lesen keine echte Hub-Datenbank."""
    import sys

    for modulname in ("core.stammwissen", "stammwissen"):
        try:
            __import__(modulname)
        except ImportError:
            continue
        modul = sys.modules[modulname]
        monkeypatch.setattr(modul, "ordner", lambda: tmp_path / "stammwissen")
        monkeypatch.setattr(modul, "_hub_zeilen", lambda projekt: [])


@pytest.fixture(autouse=True)
def _eingabetaste_wie_im_programm():
    """Wie main(): die zentrale Eingabetaste gilt in jeder Testanwendung."""
    from PySide6.QtWidgets import QApplication

    from core import eingabetaste

    eingabetaste.einrichten(QApplication.instance() or QApplication([]))

import json

import pytest

from core import grundlagen, pfade


@pytest.fixture
def suchverlauf(tmp_path, monkeypatch):
    datei = tmp_path / "einstellungen.json"
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", datei)

    def schreiben(verlauf):
        datei.write_text(
            json.dumps({"suche_gespart": {"grundwert": 8.49, "verlauf": verlauf}}),
            encoding="utf-8",
        )

    return schreiben


def test_nullwerte_zaehlen_nicht(suchverlauf):
    suchverlauf([0, 1, 0, 2, 3, 4, 5])
    details = grundlagen.such_effizienz_details()

    assert details["auftraege"] == 5
    assert details["grundwert"] == 8.49
    assert details["schnitt"] == 3
    assert details["gespart_zugriffe"] == 27
    assert details["text_kurz"] == "Such-Effizienz: gespart ca. 27 Zugriffe"
    assert details["gespart_tokens"] == 27 * grundlagen.TOKEN_PRO_LESEZUGRIFF


def test_unter_fuenf_gezaehlten_auftraegen_steht_ein_strich(suchverlauf):
    suchverlauf([0, 1, 2, 3, 4, 0])

    assert grundlagen.such_effizienz_details()["text_kurz"] == "Such-Effizienz: –"


def test_ersparnis_ist_nie_negativ(suchverlauf):
    suchverlauf([10] * 5)
    details = grundlagen.such_effizienz_details()

    assert details["gespart_zugriffe"] == 0
    assert details["gespart_tokens"] == 0

"""Band "Projekt X fehlt": nur bei wartender Datei fuer fremden Namen."""
import json
import logging

from core import eingangsordner

log = logging.getLogger(__name__)


def _datei(ordner, name, projekt):
    pfad = ordner / name
    pfad.write_text(json.dumps({"projekt": projekt, "text": "x"}), encoding="utf-8")
    return pfad


def test_ohne_eintrag_cwb_kein_fremdes_projekt(tmp_path, monkeypatch):
    dateien = [_datei(tmp_path, "a.json", "CWB"), _datei(tmp_path, "b.json", "")]
    monkeypatch.setattr(eingangsordner, "wartende_dateien", lambda: dateien)
    assert eingangsordner.naechste_fremde_projekt_datei("CWB") is None
    assert eingangsordner.fremde_projekte("CWB") == {}


def test_wartende_datei_fuer_cwb_nennt_den_namen(tmp_path, monkeypatch):
    dateien = [_datei(tmp_path, "a.json", "cwb")]
    monkeypatch.setattr(eingangsordner, "wartende_dateien", lambda: dateien)
    assert eingangsordner.naechste_fremde_projekt_datei("CWB") == "cwb"
    assert eingangsordner.fremde_projekte("CWB") == {"cwb": 1}

"""Auftragseingang, Abfluss und Neustart bei manueller Pause."""

from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

try:
    from . import bruecke, fenster, pfade
    from .test_absenden import _AbsendenTraeger
except ImportError:
    import bruecke
    import fenster
    import pfade
    from test_absenden import _AbsendenTraeger


class WerkbankProbe(_AbsendenTraeger):
    _pause_umschalten = fenster.Werkbank._pause_umschalten
    _pauseknopf_anzeigen = fenster.Werkbank._pauseknopf_anzeigen
    _naechsten_starten = fenster.Werkbank._naechsten_starten
    _gespeicherte_warteschlange_laden = fenster.Werkbank._gespeicherte_warteschlange_laden
    _gespeicherte_eingangsdateien = fenster.Werkbank._gespeicherte_eingangsdateien
    _pausenstand_schreiben = fenster.Werkbank._pausenstand_schreiben
    _kontingent_fortsetzung_faellig = False

    def __init__(self, projekt):
        super().__init__("Neuer Auftrag")
        self.projekt.pfad = projekt
        self.pauseknopf = Mock()
        self._warteschlange_zeigen = Mock()
        self._gespeicherte_warteschlange_laden()


@pytest.fixture
def projekt(tmp_path, monkeypatch):
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(fenster, "OFFENE_FENSTER", [])
    return tmp_path


def test_pause_haelt_wartende_auftraege_bei_neustart(projekt):
    bank = WerkbankProbe(projekt)
    bank._auftrag_laeuft = True
    bank._absenden(art="code", inhalt="Wartet schon")
    bank._pause_umschalten()
    assert bank._auftrag_laeuft
    assert "Weitermachen" in bank.pauseknopf.setAccessibleName.call_args.args[0]
    bank.sprecher.sprich.assert_called_with("Warteschlange pausiert.", art="immer")

    bank._auftrag_laeuft = False
    bank._naechsten_starten()
    bank._absenden(art="code", inhalt="Kommt während der Pause")
    bank._auftrag_starten.assert_not_called()

    neu = WerkbankProbe(projekt)
    assert neu._warteschlange_pausiert
    neu._naechsten_starten()
    neu._auftrag_starten.assert_not_called()
    neu._pause_umschalten()
    assert neu._auftrag_starten.call_args.args[0] == "Wartet schon"
    neu._naechsten_starten()
    assert neu._auftrag_starten.call_args.args[0] == "Kommt während der Pause"
    assert not WerkbankProbe(projekt)._warteschlange
    assert not WerkbankProbe(projekt)._warteschlange_pausiert


def test_weitermachen_wartet_auf_den_laufenden_auftrag(projekt):
    bank = WerkbankProbe(projekt)
    bank._pause_umschalten()
    bank._absenden(art="code", inhalt="Wartet")
    bank._auftrag_laeuft = True
    bank._pause_umschalten()
    bank._auftrag_starten.assert_not_called()
    bank._auftrag_laeuft = False
    bank._naechsten_starten()
    bank._auftrag_starten.assert_called_once()


def test_brueckenauftrag_wartet_auf_platte_und_status_antwortet(projekt, monkeypatch):
    monkeypatch.setattr(bruecke.eingangsordner, "EINGANG_ORDNER", projekt / "eingang")
    bank = WerkbankProbe(projekt)
    bank._pause_umschalten()
    faden = bruecke.BrueckenFaden(fenster.markierung_erkennen)
    zugang = Mock()
    auftraege = [
        {"nummer": 1, "text": "#RUN#\nls", "projekt": bank.projekt.name},
        {"nummer": 2, "text": "status"},
    ]
    with (patch.object(bruecke, "zugangsdaten_lesen", return_value=zugang),
          patch.object(bruecke, "abholen", side_effect=auftraege),
          patch.object(bruecke, "quittieren") as quittieren,
          patch.object(bruecke, "bericht_hochladen") as bericht):
        faden._einen_durchlauf()
        faden._einen_durchlauf()

    assert len(bruecke.eingangsordner.wartende_dateien()) == 1
    assert WerkbankProbe(projekt)._warteschlange_pausiert
    bericht.assert_called_once_with(zugang, 2, "pausiert")
    assert quittieren.call_count == 2


def test_dateigebundener_auftrag_wird_beim_neustart_nur_einmal_eingereiht(projekt):
    bank = WerkbankProbe(projekt)
    datei = projekt / "in-arbeit.json"
    datei.touch()
    bank._warteschlange.append(("Wartet", [Path("bild.png")], 1, 2, datei, None, None,
                                "Brücke", datetime.now(), None, ""))
    bank._pause_umschalten()
    neu = WerkbankProbe(projekt)
    assert neu._warteschlange == bank._warteschlange
    assert neu._gespeicherte_eingangsdateien(datei)

"""Die Brücke darf nie still ausgehen: Standard EIN, sicheres Schreiben der
Einstellungen, Log jeder Umschaltung, Rückfrage vor dem Ausschalten, Warnung
bei "aus" mit wartenden Aufträgen. Alles mit Attrappen, kein echter Server."""

import json
import logging
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow

from core import bruecke, fenster, pfade
from core.bruecke import BrueckenWarnung, WarteZaehler, warnsatz


# ---------------------------------------------------------------------------
# Einstellungsdatei
# ---------------------------------------------------------------------------

@pytest.fixture
def datei(tmp_path, monkeypatch):
    pfad = tmp_path / "einstellungen.json"
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", pfad)
    return pfad


def test_standard_ist_aus_bei_fehlender_datei(datei):
    assert not datei.exists()
    assert pfade.bruecke_aktiv_lesen() is False


def test_standard_ist_aus_bei_leerer_datei(datei):
    datei.write_text("", encoding="utf-8")
    assert pfade.bruecke_aktiv_lesen() is False


def test_standard_ist_aus_bei_fehlendem_schluessel_und_kaputter_datei(datei):
    datei.write_text(json.dumps({"anderes": 1}), encoding="utf-8")
    assert pfade.bruecke_aktiv_lesen() is False
    datei.write_text("{kaputt", encoding="utf-8")
    assert pfade.bruecke_aktiv_lesen() is False


def test_nur_bewusstes_ausschalten_setzt_aus(datei):
    datei.write_text(json.dumps({"bruecke_aktiv": False}), encoding="utf-8")
    assert pfade.bruecke_aktiv_lesen() is False


def test_schreiben_fuehrt_zusammen_und_ueberschreibt_keine_fremden_schluessel(datei):
    datei.write_text(json.dumps({"a": 1, "b": 2}), encoding="utf-8")
    meins = pfade.einstellungen_lesen()
    # Ein anderer Lauf ändert b und legt c an, während "meins" im Speicher liegt.
    datei.write_text(json.dumps({"a": 1, "b": 99, "c": 3}), encoding="utf-8")
    meins["a"] = 10
    assert pfade.einstellungen_schreiben(meins) is True
    ergebnis = json.loads(datei.read_text(encoding="utf-8"))
    assert ergebnis == {"a": 10, "b": 99, "c": 3}
    # Keine Temp-Reste neben der Datei.
    assert [p.name for p in datei.parent.iterdir()] == ["einstellungen.json"]


def test_geloeschter_schluessel_wird_entfernt_andere_bleiben(datei):
    datei.write_text(json.dumps({"a": 1, "b": 2}), encoding="utf-8")
    meins = pfade.einstellungen_lesen()
    del meins["a"]
    pfade.einstellungen_schreiben(meins)
    assert json.loads(datei.read_text(encoding="utf-8")) == {"b": 2}


def test_selbstgebautes_woerterbuch_loescht_nichts(datei):
    datei.write_text(json.dumps({"a": 1, "b": 2}), encoding="utf-8")
    pfade.einstellungen_schreiben({"a": 5})
    assert json.loads(datei.read_text(encoding="utf-8")) == {"a": 5, "b": 2}


def test_kaputte_datei_wird_nicht_ueberschrieben(datei, caplog):
    datei.write_text("{kaputt", encoding="utf-8")
    meins = pfade.einstellungen_lesen()
    assert meins == {}
    meins["bruecke_aktiv"] = False
    with caplog.at_level(logging.ERROR, logger="cwb.pfade"):
        assert pfade.einstellungen_schreiben(meins) is False
    assert datei.read_text(encoding="utf-8") == "{kaputt"
    assert any("NICHT geschrieben" in satz for satz in caplog.messages)


def test_schreiben_in_neue_datei_geht(datei):
    assert pfade.einstellungen_schreiben({"x": 1}) is True
    assert json.loads(datei.read_text(encoding="utf-8")) == {"x": 1}


# ---------------------------------------------------------------------------
# Warnlogik ohne Oberfläche
# ---------------------------------------------------------------------------

def test_warnsatz_wortlaut():
    assert warnsatz(3) == "Die Brücke ist aus, 3 Aufträge warten."
    assert warnsatz(1) == "Die Brücke ist aus, ein Auftrag wartet."


def test_warnung_sofort_dann_alle_zwei_minuten():
    w = BrueckenWarnung()
    assert w.pruefen(False, False, 3, 0.0) == "Die Brücke ist aus, 3 Aufträge warten."
    assert w.pruefen(False, False, 3, 60.0) is None
    assert w.pruefen(False, False, 3, 119.0) is None
    assert w.pruefen(False, False, 3, 120.0) is not None


def test_keine_warnung_bei_null_not_aus_oder_an():
    w = BrueckenWarnung()
    assert w.pruefen(False, False, 0, 0.0) is None
    assert w.pruefen(False, True, 5, 1.0) is None
    assert w.pruefen(True, False, 5, 2.0) is None
    # Nach Wegfall der Ruhe kommt die Warnung wieder sofort.
    assert w.pruefen(False, False, 2, 3.0) is not None


def test_zaehler_haelt_gesehene_auftraege_bis_zum_ablauf():
    z = WarteZaehler(gedaechtnis=75)
    z.melden(7, 0.0)
    z.melden(8, 30.0)
    z.melden(None, 31.0)
    assert z.anzahl(40.0) == 2
    assert z.anzahl(80.0) == 1
    assert z.anzahl(200.0) == 0


def test_zaehlen_holt_nichts_ab_und_quittiert_nicht(monkeypatch):
    quittiert = Mock()
    abgelegt = Mock()
    monkeypatch.setattr(bruecke, "quittieren", quittiert)
    monkeypatch.setattr(bruecke.eingangsordner, "ablegen", abgelegt)
    monkeypatch.setattr(bruecke, "abholen", lambda zugang: {"nummer": 41, "text": "x"})
    assert bruecke.zaehl_abfrage(bruecke.Zugangsdaten("http://x/y", "t")) == 41
    monkeypatch.setattr(bruecke, "abholen", lambda zugang: None)
    assert bruecke.zaehl_abfrage(bruecke.Zugangsdaten("http://x/y", "t")) is None
    quittiert.assert_not_called()
    abgelegt.assert_not_called()


# ---------------------------------------------------------------------------
# Fenster (nur Oberfläche, ohne Dienste)
# ---------------------------------------------------------------------------

@pytest.fixture
def werkbank(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    werte = {"bruecke_aktiv": True}
    monkeypatch.setattr(fenster, "einstellungen_lesen", werte.copy)
    monkeypatch.setattr(fenster, "einstellungen_schreiben", werte.update)
    monkeypatch.setattr(fenster, "stil_verzoegert", Mock())
    monkeypatch.setattr(fenster.Werkbank, "_bruecke_zaehlen_starten", lambda self: None)
    monkeypatch.setattr(fenster.Werkbank, "_bruecke_uhr_sicherstellen", lambda self: None)
    bank = fenster.Werkbank.__new__(fenster.Werkbank)
    QMainWindow.__init__(bank)
    bank._schrift_ausgang = []
    bank.sprecher = Mock()
    bank._bericht_nachlegen = Mock()
    bank._bruecke_starten = Mock()
    bank._bruecke_stoppen = Mock()
    bank._aufbauen()
    bank._vormerkung_zeigen(False)
    bank.werte = werte
    yield bank
    bank.hide()
    bank.deleteLater()


def _fragen(monkeypatch, antwort: bool) -> Mock:
    mock = Mock(return_value=antwort)
    monkeypatch.setattr(fenster.Werkbank, "_bruecke_ausschalten_fragen", mock)
    return mock


def test_start_bei_fehlendem_schluessel_ist_aus(werkbank, caplog):
    werkbank.werte.clear()
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_zustand_anwenden()
    werkbank._bruecke_starten.assert_not_called()
    assert werkbank.ausgabekopf.bruecke_anzeige.text() == "Brücke: aus"
    assert any("unbekannt -> aus, Quelle Start" in m for m in caplog.messages)


def test_ausschalten_fragt_nach_und_nein_laesst_die_bruecke_an(werkbank, monkeypatch, caplog):
    frage = _fragen(monkeypatch, False)
    werkbank._bruecke_zustand_anwenden()
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_umschalten()
    frage.assert_called_once()
    assert werkbank.werte["bruecke_aktiv"] is True
    assert werkbank.ausgabekopf.bruecke_anzeige.text() == "Brücke: an"
    werkbank._bruecke_stoppen.assert_not_called()
    assert any("nicht bestätigt" in m for m in caplog.messages)


def test_ja_schaltet_aus_und_protokolliert_alt_neu_quelle(werkbank, monkeypatch, caplog):
    _fragen(monkeypatch, True)
    werkbank._bruecke_zustand_anwenden()
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_umschalten()
    assert werkbank.werte["bruecke_aktiv"] is False
    assert werkbank.ausgabekopf.bruecke_anzeige.text() == "Brücke: aus"
    assert any("an -> aus, Quelle Umschalt+F8" in m for m in caplog.messages)
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_umschalten()  # Einschalten ohne Rückfrage
    assert any("aus -> an, Quelle Umschalt+F8" in m for m in caplog.messages)


def test_chip_nennt_chip_als_quelle(werkbank, monkeypatch, caplog):
    _fragen(monkeypatch, True)
    werkbank._bruecke_zustand_anwenden()
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank.ausgabekopf.bruecke_anzeige.click()
    assert any("an -> aus, Quelle Chip" in m for m in caplog.messages)


def test_f12_ausschalten_fragt_nachtraeglich_und_nimmt_bei_nein_zurueck(
        werkbank, monkeypatch, caplog):
    frage = _fragen(monkeypatch, False)
    werkbank._bruecke_zustand_anwenden()
    werkbank.werte["bruecke_aktiv"] = False  # F12 hat es ausgeschaltet
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_nach_einstellungen(True)
    frage.assert_called_once()
    assert werkbank.werte["bruecke_aktiv"] is True
    assert werkbank.ausgabekopf.bruecke_anzeige.text() == "Brücke: an"


def test_f12_ausschalten_mit_ja_wird_protokolliert(werkbank, monkeypatch, caplog):
    _fragen(monkeypatch, True)
    werkbank._bruecke_zustand_anwenden()
    werkbank.werte["bruecke_aktiv"] = False
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_nach_einstellungen(True)
    assert any("an -> aus, Quelle F12" in m for m in caplog.messages)


def test_datei_aenderung_von_aussen_steht_mit_quelle_datei_im_log(werkbank, caplog):
    werkbank._bruecke_zustand_anwenden()
    werkbank.werte["bruecke_aktiv"] = False
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_zustand_anwenden()
    assert any("an -> aus, Quelle Datei" in m for m in caplog.messages)


def test_not_aus_ist_im_log_und_in_der_anzeige_sichtbar(werkbank, caplog):
    werkbank._bruecke_zustand_anwenden()
    werkbank.werte["bruecke_aktiv"] = False
    werkbank._bruecke_not_aus = True
    with caplog.at_level(logging.INFO, logger="cwb.fenster"):
        werkbank._bruecke_zustand_anwenden("Not-Aus")
    assert any("an -> aus, Quelle Not-Aus" in m for m in caplog.messages)
    chip = werkbank.ausgabekopf.bruecke_anzeige
    assert chip.text() == "Brücke: Not-Aus"
    assert chip.property("bruecke_zustand") == "not_aus"


def test_warnung_bei_aus_mit_wartenden_sichtbar_und_hoerbar(werkbank):
    werkbank.werte["bruecke_aktiv"] = False
    werkbank._bruecke_zustand_anwenden("Start")
    werkbank._bruecke_zaehler().melden(11, 100.0)
    werkbank._bruecke_zaehler().melden(12, 100.0)
    werkbank._bruecke_warnung_auswerten(100.0)
    chip = werkbank.ausgabekopf.bruecke_anzeige
    assert chip.text() == "Brücke aus – 2 warten"
    assert chip.property("bruecke_zustand") == "warnung"
    werkbank.sprecher.sprich.assert_called_once_with(
        "Die Brücke ist aus, 2 Aufträge warten.", art="fehler")
    werkbank.sprecher.sprich.reset_mock()
    werkbank._bruecke_warnung_auswerten(130.0)
    werkbank.sprecher.sprich.assert_not_called()
    werkbank._bruecke_zaehler().melden(11, 200.0)  # Server liefert erneut aus
    werkbank._bruecke_warnung_auswerten(220.0)  # 120 s nach der ersten Ansage
    werkbank.sprecher.sprich.assert_called_once()


def test_keine_warnung_bei_null_wartenden(werkbank):
    werkbank.werte["bruecke_aktiv"] = False
    werkbank._bruecke_zustand_anwenden("Start")
    werkbank._bruecke_warnung_auswerten(100.0)
    assert werkbank.ausgabekopf.bruecke_anzeige.text() == "Brücke: aus"
    werkbank.sprecher.sprich.assert_not_called()


def test_keine_warnung_bei_not_aus(werkbank):
    werkbank._bruecke_zustand_anwenden()
    werkbank.werte["bruecke_aktiv"] = False
    werkbank._bruecke_not_aus = True
    werkbank._bruecke_zustand_anwenden("Not-Aus")
    werkbank._bruecke_zaehler().melden(5, 100.0)
    werkbank._bruecke_warnung_auswerten(100.0)
    werkbank.sprecher.sprich.assert_not_called()
    assert werkbank.ausgabekopf.bruecke_anzeige.text() == "Brücke: Not-Aus"


def test_einschalten_beendet_die_warnung(werkbank):
    werkbank.werte["bruecke_aktiv"] = False
    werkbank._bruecke_zustand_anwenden("Start")
    werkbank._bruecke_zaehler().melden(5, 100.0)
    werkbank._bruecke_warnung_auswerten(100.0)
    werkbank.werte["bruecke_aktiv"] = True
    werkbank._bruecke_zustand_anwenden("Umschalt+F8")
    assert werkbank.ausgabekopf.bruecke_anzeige.text() == "Brücke: an"
    assert werkbank.ausgabekopf.bruecke_anzeige.property("bruecke_zustand") == "an"


def test_zustand_hat_symbol_und_farbe(werkbank):
    chip = werkbank.ausgabekopf.bruecke_anzeige
    werkbank.ausgabekopf.bruecke_zeigen(True)
    assert not chip.icon().isNull() and chip.property("bruecke_zustand") == "an"
    werkbank.ausgabekopf.bruecke_zeigen(False)
    assert not chip.icon().isNull() and chip.property("bruecke_zustand") == "aus"


# ---------------------------------------------------------------------------
# Rückfrage-Dialog
# ---------------------------------------------------------------------------

def test_rueckfrage_nein_ist_vorbelegt_und_per_tastatur_bedienbar(werkbank):
    from PySide6.QtTest import QTest
    dialog = fenster.BrueckeAusFrage()
    dialog.show()
    assert dialog.nein.isDefault()
    assert dialog.nein.hasFocus() or dialog.focusWidget() is dialog.nein
    assert dialog.nein.minimumHeight() >= dialog.nein.fontMetrics().height() * 3
    QTest.keyClick(dialog, Qt.Key_Return)  # Enter auf dem Vorbelegten = Nein
    assert dialog.result() == QDialog.Rejected
    dialog2 = fenster.BrueckeAusFrage()
    dialog2.show()
    QTest.keyClick(dialog2, Qt.Key_J)
    assert dialog2.result() != QDialog.Accepted  # keine Einzeltaste
    QTest.keyClick(dialog2, Qt.Key_J, Qt.AltModifier)
    assert dialog2.result() == QDialog.Accepted
    dialog3 = fenster.BrueckeAusFrage()
    dialog3.show()
    QTest.keyClick(dialog3, Qt.Key_Escape)
    assert dialog3.result() == QDialog.Rejected

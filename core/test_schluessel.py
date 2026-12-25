"""Tests fuer core/schluessel.py und das Schluesselfeld in F12.

Nur Attrappen: kein Netz, keine echte Schluesseldatei. Der Testschluessel ist
erfunden und steht nirgends ausser in diesen Tests."""

import io
import logging
import stat
import time
import urllib.error
from unittest.mock import Mock

import pytest

from core import schluessel

TESTSCHLUESSEL = "sk-or-v1-NUR-FUER-TESTS-0123456789"


class _Antwort:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _oeffnen(status=200, fehler=None, gemerkt=None):
    def oeffnen(anfrage, zeitgrenze):
        if gemerkt is not None:
            gemerkt.append((anfrage.full_url, anfrage.get_header("Authorization"), zeitgrenze))
        if fehler is not None:
            raise fehler
        return _Antwort(status)
    return oeffnen


def test_status_fehlt_und_gespeichert(tmp_path):
    datei = tmp_path / "ordner" / "openrouter.key"
    assert schluessel.status(datei) == "Schlüssel fehlt"
    datei.parent.mkdir()
    datei.write_text("")
    assert schluessel.status(datei) == "Schlüssel fehlt"
    datei.write_text("x\n")
    assert schluessel.status(datei) == "Schlüssel gespeichert"


def test_speichern_legt_datei_mit_rechten_600_an(tmp_path):
    datei = tmp_path / "neu" / "openrouter.key"
    ok, meldung = schluessel.speichern(f"  {TESTSCHLUESSEL}\n", datei)
    assert ok and meldung == "Schlüssel gespeichert"
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    assert stat.S_IMODE(datei.parent.stat().st_mode) == 0o700
    assert datei.read_text().strip() == TESTSCHLUESSEL
    assert not list(datei.parent.glob("*.neu"))
    assert schluessel.rechte_in_ordnung(datei)


def test_speichern_ueberschreibt_und_haelt_rechte(tmp_path):
    datei = tmp_path / "openrouter.key"
    datei.write_text("alt\n")
    datei.chmod(0o644)
    assert not schluessel.rechte_in_ordnung(datei)
    assert schluessel.speichern(TESTSCHLUESSEL, datei)[0]
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    assert datei.read_text().strip() == TESTSCHLUESSEL


@pytest.mark.parametrize("eingabe", ["", "   ", "zwei Teile", "mit\nUmbruch", None])
def test_speichern_lehnt_unbrauchbares_ab_und_laesst_datei_unberuehrt(tmp_path, eingabe):
    datei = tmp_path / "openrouter.key"
    datei.write_text("vorher\n")
    ok, meldung = schluessel.speichern(eingabe, datei)
    assert not ok
    assert datei.read_text() == "vorher\n"
    assert "vorher" not in meldung


def test_speichern_fehler_meldet_ohne_schluessel(tmp_path, caplog):
    sperre = tmp_path / "datei"
    sperre.write_text("ich bin eine Datei, kein Ordner")
    with caplog.at_level(logging.DEBUG):
        ok, meldung = schluessel.speichern(TESTSCHLUESSEL, sperre / "openrouter.key")
    assert not ok
    assert TESTSCHLUESSEL not in meldung + caplog.text


@pytest.mark.parametrize(("status", "erwartet"), [(200, "ok"), (401, "abgelehnt"),
                                                  (403, "abgelehnt"), (500, "unklar")])
def test_testen_nach_statuscode(tmp_path, status, erwartet):
    datei = tmp_path / "openrouter.key"
    schluessel.speichern(TESTSCHLUESSEL, datei)
    aufrufe = []
    if status == 200:
        oeffnen = _oeffnen(200, gemerkt=aufrufe)
    else:
        oeffnen = _oeffnen(fehler=urllib.error.HTTPError(
            schluessel.PRUEF_URL, status, "x", {}, io.BytesIO(b"")), gemerkt=aufrufe)
    assert schluessel.testen(datei, oeffnen) == erwartet
    url, kopf, zeit = aufrufe[0]
    assert url == "https://openrouter.ai/api/v1/auth/key"
    assert kopf == f"Bearer {TESTSCHLUESSEL}"
    assert zeit == schluessel.ZEITGRENZE_SEKUNDEN


@pytest.mark.parametrize("fehler", [urllib.error.URLError("weg"), TimeoutError(),
                                    ConnectionResetError()])
def test_testen_ohne_netz(tmp_path, fehler):
    datei = tmp_path / "openrouter.key"
    schluessel.speichern(TESTSCHLUESSEL, datei)
    assert schluessel.testen(datei, _oeffnen(fehler=fehler)) == "kein Netz"


def test_testen_ohne_schluessel_fragt_gar_nicht_erst(tmp_path):
    aufrufe = []
    assert schluessel.testen(tmp_path / "gibtsnicht", _oeffnen(gemerkt=aufrufe)) == "Schlüssel fehlt"
    assert not aufrufe


def test_schluessel_steht_nie_im_log(tmp_path, caplog):
    datei = tmp_path / "openrouter.key"
    with caplog.at_level(logging.DEBUG):
        schluessel.speichern(TESTSCHLUESSEL, datei)
        schluessel.testen(datei, _oeffnen(200))
        schluessel.testen(datei, _oeffnen(fehler=urllib.error.URLError(TESTSCHLUESSEL)))
    assert TESTSCHLUESSEL not in caplog.text
    assert TESTSCHLUESSEL[:12] not in caplog.text


# --- F12-Feld -----------------------------------------------------------------

@pytest.fixture
def dialog(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication
    from core import einstellungen
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    sprecher = Mock(tempo=0)
    fenster = einstellungen.EinstellungenFenster(None, sprecher, lambda: {}, lambda w: None)
    fenster._schluessel_datei = tmp_path / "openrouter.key"
    fenster.sprecher = sprecher
    yield fenster, sprecher, tmp_path / "openrouter.key", app
    fenster.close()
    app.processEvents()


def test_feld_ist_maskiert_und_hat_namen(dialog):
    fenster, _sprecher, _datei, _app = dialog
    from PySide6.QtWidgets import QLineEdit
    assert fenster.schluessel_feld.echoMode() == QLineEdit.Password
    assert fenster.schluessel_feld.accessibleName()


def test_eingabe_speichert_leert_feld_und_sagt_nur_den_zustand(dialog):
    fenster, sprecher, datei, _app = dialog
    assert fenster.schluessel_status.text() in ("Schlüssel gespeichert", "Schlüssel fehlt")
    fenster.schluessel_feld.setText(TESTSCHLUESSEL)
    fenster.schluessel_feld.returnPressed.emit()
    assert fenster.schluessel_feld.text() == ""
    assert datei.read_text().strip() == TESTSCHLUESSEL
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    assert fenster.schluessel_status.text() == "Schlüssel gespeichert"
    gesagt = " ".join(str(a) for a in sprecher.sprich.call_args_list)
    assert TESTSCHLUESSEL not in gesagt
    assert "Schlüssel gespeichert." in gesagt


def test_leere_eingabe_laesst_vorhandenen_schluessel_stehen(dialog):
    fenster, _sprecher, datei, _app = dialog
    schluessel.speichern(TESTSCHLUESSEL, datei)
    fenster.schluessel_speichern.click()
    assert datei.read_text().strip() == TESTSCHLUESSEL
    assert "Nichts gespeichert" in fenster.schluessel_status.text()


def test_screenreader_bekommt_den_schluessel_nie(dialog):
    fenster, _sprecher, _datei, _app = dialog
    fenster.schluessel_feld.setText(TESTSCHLUESSEL)
    text = (fenster.schluessel_feld.accessibleName()
            + fenster.schluessel_feld.accessibleDescription())
    assert TESTSCHLUESSEL not in text


def _warten(app, bedingung):
    ende = time.monotonic() + 3
    while not bedingung():
        assert time.monotonic() < ende
        app.processEvents()
        time.sleep(0.005)


@pytest.mark.parametrize(("oeffnen", "erwartet"), [
    (_oeffnen(200), "Verbindung: ok"),
    (_oeffnen(fehler=urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(b""))),
     "Verbindung: abgelehnt"),
    (_oeffnen(fehler=urllib.error.URLError("weg")), "Verbindung: kein Netz"),
])
def test_verbindung_testen_zeigt_nur_kurzergebnis(dialog, oeffnen, erwartet):
    fenster, sprecher, datei, app = dialog
    schluessel.speichern(TESTSCHLUESSEL, datei)
    fenster._schluessel_oeffnen = oeffnen
    fenster.schluessel_testen.click()
    _warten(app, lambda: fenster.schluessel_status.text() == erwartet)
    assert fenster.schluessel_testen.isEnabled()
    assert erwartet + "." in " ".join(str(a) for a in sprecher.sprich.call_args_list)


def test_verbindung_testen_ohne_schluessel(dialog):
    fenster, _sprecher, _datei, _app = dialog
    fenster._schluessel_oeffnen = _oeffnen(200)
    fenster.schluessel_testen.click()
    assert fenster.schluessel_status.text() == "Schlüssel fehlt"


def test_standardoeffner_uebergibt_zeitgrenze_benannt(tmp_path, monkeypatch):
    """Regression: urlopen(anfrage, 15) nahm 15 als `data` -> TypeError -> 'unklar'."""
    datei = tmp_path / "k.key"
    schluessel.speichern(TESTSCHLUESSEL, datei)
    gesehen = {}

    def falsches_urlopen(anfrage, data=None, timeout=None):
        gesehen["data"], gesehen["timeout"] = data, timeout
        return _Antwort(200)

    monkeypatch.setattr(schluessel.urllib.request, "urlopen", falsches_urlopen)
    assert schluessel.testen(datei) == "ok"
    assert gesehen == {"data": None, "timeout": schluessel.ZEITGRENZE_SEKUNDEN}


def test_unerwarteter_fehler_zeigt_klasse_ohne_schluessel(dialog):
    fenster, sprecher, datei, app = dialog
    schluessel.speichern(TESTSCHLUESSEL, datei)

    def kaputt(anfrage, zeit):
        raise TypeError(TESTSCHLUESSEL)

    fenster._schluessel_oeffnen = kaputt
    fenster.schluessel_testen.click()
    _warten(app, lambda: fenster.schluessel_status.text() == "Verbindung: unklar (TypeError)")
    assert fenster.schluessel_testen.isEnabled()
    assert TESTSCHLUESSEL not in fenster.schluessel_status.text()
    assert "Verbindung: unklar (TypeError)." in " ".join(str(a) for a in sprecher.sprich.call_args_list)

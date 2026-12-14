"""Qt-Zwischenablage ohne Netzwerk, echte Datenmigration oder Wartezeiten."""

import importlib
import logging
import sys
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from PySide6.QtCore import QMimeData
from PySide6.QtGui import QGuiApplication

log = logging.getLogger("cwb.test_ablagewaechter_linux")
linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux-Zweig")
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows-Zweig")


@pytest.fixture(scope="module")
def modul(tmp_path_factory):
    from core import datenordner

    daten = tmp_path_factory.mktemp("ablagedaten")
    # Ein Modultest soll weder echte Daten verschieben noch den Heimordner lesen.
    with patch.object(datenordner, "daten_umziehen"), patch.object(
        datenordner, "datenordner", return_value=daten
    ):
        return importlib.import_module("core.ablagewaechter")


@pytest.fixture(scope="module")
def anwendung():
    anwendung = QGuiApplication.instance() or QGuiApplication([])
    yield anwendung


@pytest.fixture
def waechter(modul, anwendung):
    abl = anwendung.clipboard()
    abl.clear()
    erkennen = Mock(return_value=("code", "Auftrag"))
    aktiv = Mock(return_value=True)
    ausfuehren = Mock()
    waechter = modul.Zwischenablagewaechter(erkennen, aktiv, ausfuehren)
    yield waechter, erkennen, aktiv, ausfuehren
    waechter.anhalten()
    abl.clear()


@linux
def test_textsignal_uebernimmt_und_leert(modul, anwendung, waechter):
    blick, erkennen, _, ausfuehren = waechter
    with patch.object(modul.ctypes, "windll", create=True) as windows_api:
        blick.starten()
        assert blick._uhr is None
        anwendung.clipboard().setText("#code#\nAuftrag")
        anwendung.processEvents()
        erkennen.assert_called_once_with("#code#\nAuftrag")
        ausfuehren.assert_called_once_with("code", "Auftrag")
        assert anwendung.clipboard().text() == ""
        windows_api.user32.IsClipboardFormatAvailable.assert_not_called()


@linux
def test_start_stop_und_neustart(anwendung, waechter):
    blick, erkennen, _, ausfuehren = waechter
    blick.starten()
    blick.starten()
    anwendung.clipboard().setText("#code#\nAuftrag")
    ausfuehren.assert_called_once()
    blick.anhalten()
    blick.anhalten()
    anwendung.clipboard().setText("#code#\nPause")
    assert ausfuehren.call_count == 1
    blick.starten()
    assert ausfuehren.call_count == 2
    assert erkennen.call_count == 2


@linux
@pytest.mark.parametrize("eingabe", ["", "unmarkierter Text"])
def test_leer_und_unmarkiert(anwendung, waechter, eingabe):
    blick, erkennen, _, ausfuehren = waechter
    erkennen.return_value = (None, "")
    blick.starten()
    anwendung.clipboard().setText(eingabe)
    ausfuehren.assert_not_called()
    assert anwendung.clipboard().text() == eingabe


@linux
def test_mime_ohne_text(anwendung, waechter):
    blick, erkennen, _, ausfuehren = waechter
    blick.starten()
    formate = QMimeData()
    formate.setData("application/octet-stream", b"bilddaten")
    anwendung.clipboard().setMimeData(formate)
    erkennen.assert_not_called()
    ausfuehren.assert_not_called()
    assert anwendung.clipboard().mimeData().hasFormat("application/octet-stream")
    # Qt besitzt formate ab setMimeData; vor dem Prozessende sicher freigeben.
    anwendung.clipboard().clear()


@linux
@pytest.mark.parametrize("art", ["code", "run", "admin", "bild"])
def test_leerer_inhalt_nur_bei_bild(anwendung, waechter, art):
    blick, erkennen, _, ausfuehren = waechter
    erkennen.return_value = (art, "")
    blick.starten()
    anwendung.clipboard().setText(f"#{art}#")
    if art == "bild":
        ausfuehren.assert_called_once_with("bild", "")
    else:
        ausfuehren.assert_not_called()
        assert anwendung.clipboard().text() == f"#{art}#"


@linux
def test_ausgeschaltet_und_aktiv_fehler(anwendung, waechter, caplog):
    blick, erkennen, aktiv, ausfuehren = waechter
    blick.starten()
    aktiv.return_value = False
    anwendung.clipboard().setText("#code#\nausgeschaltet")
    aktiv.side_effect = RuntimeError("Einstellung gesperrt")
    anwendung.clipboard().setText("#code#\nFehler")
    erkennen.assert_not_called()
    ausfuehren.assert_not_called()
    assert "Einstellung des Wächters nicht lesbar" in caplog.text


@linux
@pytest.mark.parametrize("stelle", ["erkennen", "ausfuehren"])
def test_auftragsfehler_abgefangen(anwendung, waechter, caplog, stelle):
    blick, erkennen, _, ausfuehren = waechter
    blick.starten()
    ziel = erkennen if stelle == "erkennen" else ausfuehren
    ziel.side_effect = RuntimeError("nicht erreichbar")
    anwendung.clipboard().setText("#code#\nAuftrag")
    assert "nicht erreichbar" in caplog.text
    if stelle == "erkennen":
        ausfuehren.assert_not_called()
        assert anwendung.clipboard().text() != ""
    else:
        ausfuehren.assert_called_once()


@linux
def test_zwischenablage_none_und_startfehler(modul, waechter, caplog):
    blick, _, _, ausfuehren = waechter
    abruf = Mock(return_value=None)
    with patch.object(modul, "QGuiApplication", SimpleNamespace(clipboard=abruf)):
        assert not modul._text_liegt_an()
        blick.starten()
        assert blick._zwischenablage is None
        assert "Zwischenablage nicht erreichbar" in caplog.text
        abruf.side_effect = RuntimeError("Gegenstelle nicht erreichbar")
        blick.starten()
        assert "Beobachtung nicht startbar" in caplog.text
        blick._nachsehen()
        assert "Zwischenablage nicht lesbar" in caplog.text
    ausfuehren.assert_not_called()


@linux
def test_mimedaten_none_und_lesefehler(modul, waechter, caplog):
    blick, _, _, ausfuehren = waechter
    abl = Mock()
    abl.mimeData.return_value = None
    with patch.object(modul, "QGuiApplication", SimpleNamespace(clipboard=lambda: abl)):
        assert not modul._text_liegt_an()
        abl.mimeData.side_effect = RuntimeError("Ablage gesperrt")
        blick._nachsehen()
        blick._nachsehen()
        assert caplog.text.count("Zwischenablage nicht lesbar") == 1
    ausfuehren.assert_not_called()


@windows
def test_windows_formatliste_und_zeitgeber(modul, waechter):
    blick, _, _, _ = waechter
    with patch.object(modul.ctypes.windll.user32, "IsClipboardFormatAvailable", return_value=0) as pruefen:
        assert not modul._text_liegt_an()
        assert [aufruf.args[0] for aufruf in pruefen.call_args_list] == [13, 1]
        pruefen.return_value = 1
        assert modul._text_liegt_an()
        pruefen.side_effect = OSError("Ablage gesperrt")
        assert not modul._text_liegt_an()
    blick.starten()
    assert blick._uhr.isActive()
    assert blick._uhr.interval() == 2000
    blick.anhalten()
    assert not blick._uhr.isActive()


@linux
@pytest.mark.parametrize("stelle", ["text", "clear"])
def test_lese_und_leerungsfehler(modul, waechter, caplog, stelle):
    blick, _, _, ausfuehren = waechter
    abl = Mock()
    abl.mimeData.return_value.hasText.return_value = True
    abl.text.return_value = "#code#\nAuftrag"
    getattr(abl, stelle).side_effect = RuntimeError("Ablage nicht erreichbar")
    with patch.object(modul, "QGuiApplication", SimpleNamespace(clipboard=lambda: abl)):
        blick._nachsehen()
    if stelle == "text":
        ausfuehren.assert_not_called()
        assert "Zwischenablage nicht lesbar" in caplog.text
    else:
        # Wie unter Windows bleibt die Ausfuehrung bei einem Leerungsfehler erhalten.
        ausfuehren.assert_called_once_with("code", "Auftrag")
        assert "Zwischenablage nicht leerbar" in caplog.text

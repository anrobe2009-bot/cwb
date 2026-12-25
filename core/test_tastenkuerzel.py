"""Tests fuer die Kuerzel nach Haus-Standard, Hilfefenster und Systemdarstellung.

Aufruf: python -m pytest core/test_tastenkuerzel.py
"""

import os
import re
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QShortcut
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow

from core import barrierefrei, einstellungen, fenster, grundlagen, hilfe, systemdarstellung

WURZEL = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _weg(widget):
    widget.hide()
    widget.deleteLater()
    QApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
    QApplication.processEvents()


@pytest.fixture
def bank(app):
    bank = fenster.Werkbank.__new__(fenster.Werkbank)
    QMainWindow.__init__(bank)
    bank._schrift_ausgang = []
    bank.sprecher = mock.Mock()
    bank._bericht_nachlegen = mock.Mock()
    bank._verlauf_waechst = False
    bank.frage_offen = False
    bank._warteschlange_pausiert = False
    with mock.patch.object(fenster.Werkbank, "_hintergrund_aktualisieren"), \
            mock.patch.object(fenster, "einstellungen_lesen", return_value={}), \
            mock.patch.object(fenster, "stil_verzoegert"):
        bank._aufbauen()
        bank._sanduhr_uhr.stop()
        bank._hintergrund_uhr.stop()
        bank._tasten()
        bank._pauseknopf_anzeigen()
        bank.resize(1200, 850)
        bank.show()
        bank.activateWindow()
        app.processEvents()
        yield bank
    _weg(bank)


def _folgen(widget):
    return [k.key().toString() for k in widget.findChildren(QShortcut)
            if k.parent() is widget]


def test_standardkuerzel_vorhanden_und_eindeutig(bank):
    folgen = _folgen(bank)
    for erwartet in ("F1", "F6", "F12", "Esc", "Ctrl+Q", "Ctrl+Shift+K",
                     "Alt+E", "Alt+A", "Alt+V", "Alt+S", "Alt+K"):
        assert erwartet in folgen
    assert len(folgen) == len(set(folgen))


def test_vorhandene_befehle_behalten_eine_taste(bank):
    folgen = _folgen(bank)
    for alt in ("F2", "F3", "F4", "F5", "F7", "F8", "F9", "F10", "F11", "Shift+F4",
                "Shift+F6", "Shift+F8", "Shift+F9", "Ctrl+F4", "Ctrl+F6", "Ctrl+F7",
                "Ctrl+F12", "Ctrl+Z", "Ctrl+B", "Ctrl+L", "Ctrl+K", "Ctrl+0", "Ctrl+Return"):
        assert alt in folgen
    taste = dict((b, t) for t, b, _ in bank._leisten_eintraege())
    assert taste["Bericht-Text kopieren"] == "Strg+Umschalt+K"


def test_kein_kuerzel_aus_einem_zeichen(bank):
    assert not [f for f in _folgen(bank) if len(f) == 1]


@pytest.mark.parametrize("taste, ergebnis", [(Qt.Key_J, QDialog.Accepted),
                                             (Qt.Key_N, QDialog.Rejected)])
def test_rueckfrage_nur_mit_alt(app, taste, ergebnis):
    dialog = fenster.BrueckeAusFrage()
    dialog.show()
    QTest.keyClick(dialog, taste)
    assert dialog.isVisible()
    QTest.keyClick(dialog, taste, Qt.AltModifier)
    assert not dialog.isVisible() and dialog.result() == ergebnis
    _weg(dialog)


def test_hilfe_nennt_jedes_kuerzel(bank):
    text = "\n".join(bank.hilfe_zeilen())
    deutsch = {"Ctrl": "Strg", "Shift": "Umschalt", "Return": "Eingabe", "Enter": "Eingabe",
               "Esc": "Escape"}
    for folge in _folgen(bank):
        if folge in ("Return", "Enter", "Ctrl+Shift+F4"):
            continue
        name = "+".join(deutsch.get(t, t) for t in folge.split("+"))
        assert re.search(re.escape(name) + r"\b", text), folge


def test_hilfefenster_lesbar_und_escape(app):
    dialog = hilfe.HilfeFenster(["F1: Hilfe."])
    dialog.show()
    app.processEvents()
    assert dialog.text.isReadOnly() and dialog.text.tabChangesFocus()
    assert dialog.text.accessibleName() and dialog.schliessen.accessibleName()
    QTest.keyClick(dialog.text, Qt.Key_Escape)
    assert not dialog.isVisible()
    _weg(dialog)


def test_f6_durchlaeuft_bereiche_und_kehrt_zurueck(app, bank):
    bank.eingabe.setFocus()
    ziele = []
    for _ in range(5):
        QTest.keyClick(bank.focusWidget(), Qt.Key_F6)
        app.processEvents()
        ziele.append(bank.focusWidget())
        if ziele[-1] is bank.eingabe:
            break
    assert ziele[-1] is bank.eingabe
    assert bank.verlauf in ziele and any(z in bank.kacheln.kacheln for z in ziele)


@pytest.mark.parametrize("taste, ziel", [(Qt.Key_E, "eingabe"), (Qt.Key_V, "verlauf")])
def test_alt_buchstabe_setzt_fokus(app, bank, taste, ziel):
    bank.senden.setFocus()
    QTest.keyClick(bank.senden, taste, Qt.AltModifier)
    assert bank.focusWidget() is getattr(bank, ziel)


def test_beenden_fragt_nur_bei_laufendem_auftrag(bank):
    with mock.patch.object(bank, "close") as zu, \
            mock.patch.object(bank, "_auftrag_aktiv", return_value=False):
        bank._beenden()
        zu.assert_called_once()
    with mock.patch.object(bank, "close") as zu, \
            mock.patch.object(bank, "_auftrag_aktiv", return_value=True), \
            mock.patch.object(fenster.BrueckeAusFrage, "exec", return_value=QDialog.Rejected):
        bank._beenden()
        zu.assert_not_called()


def test_einstellungen_reiter_bereiche_und_hilfe(app):
    dialog = einstellungen.EinstellungenFenster(
        None, mock.MagicMock(screenreader_stand=mock.Mock(return_value=(False, False)),
                             stufe=1, weg="edge", stimme="", tempo=0, modus="automatisch"),
        lambda: {}, lambda werte: True)
    dialog.show()
    dialog.activateWindow()
    app.processEvents()
    folgen = _folgen(dialog)
    assert {"F1", "F6", "Ctrl+Tab"} <= set(folgen)
    assert len(folgen) == len(set(folgen))
    QTest.keyClick(dialog.focusWidget(), Qt.Key_S, Qt.AltModifier)
    assert dialog.reiter.tabText(dialog.reiter.currentIndex()) == "Sicherheit"
    leiste = dialog.reiter.tabBar()
    QTest.keyClick(leiste, Qt.Key_F6)
    assert dialog.reiter.currentWidget().isAncestorOf(dialog.focusWidget())
    QTest.keyClick(dialog.focusWidget(), Qt.Key_F6)
    assert dialog.focusWidget() is dialog.schliessen
    QTest.keyClick(dialog.schliessen, Qt.Key_F6)
    assert dialog.focusWidget() is leiste
    _weg(dialog)


def test_keine_inline_stile_an_den_bedienelementen(bank):
    for w in (bank.balken, bank.kopieren, bank.verlauf, bank.eingabe, bank.senden,
              bank.hintergrundanzeige, bank.ausgabekopf.bruecke_anzeige):
        assert not w.styleSheet(), w.objectName()


def _paare(stil):
    for rumpf in re.findall(r"\{([^{}]*)\}", stil):
        werte = dict((n.strip(), w.strip()) for n, _, w in
                     (z.partition(":") for z in rumpf.split(";")) if w)
        if "color" in werte and "background-color" in werte:
            yield werte["color"], werte["background-color"]


@pytest.mark.parametrize("datei, hell", [("stil.qss", False), ("einstellungen.qss", True),
                                         ("verlauf.css", False)])
def test_hochkontrast_nur_schwarz_weiss_und_lesbar(datei, hell):
    stil = systemdarstellung.hochkontrast((WURZEL / datei).read_text(encoding="utf-8"), hell)
    erlaubt = {"#000000", "#ffffff", "#767676", "#0000cd" if hell else "#ffff00"}
    assert set(re.findall(r"#[0-9a-fA-F]{6}\b", stil)) <= erlaubt
    for vorne, hinten in _paare(stil):
        if vorne.startswith("#") and hinten.startswith("#"):
            assert vorne != hinten


def test_systemschrift_vergroessert_alle_masse(monkeypatch):
    monkeypatch.setattr(grundlagen, "_system_faktor", 1.5)
    assert "15.0pt" in grundlagen._stil_skaliert("a { font-size: 10pt; }", 1.0)


@pytest.mark.parametrize("schrift, skala, faktor", [
    ("'Inter 11'", "1.0", 1.0), ("'Inter 22'", "1.0", 2.0), ("'Inter 10'", "1.5", 1.5),
    ("", "", 1.0)])
def test_schriftfaktor_linux(monkeypatch, schrift, skala, faktor):
    monkeypatch.setattr(systemdarstellung.sys, "platform", "linux")
    monkeypatch.setattr(systemdarstellung, "_BASIS_PUNKT", 11.0)
    monkeypatch.setattr(systemdarstellung, "_gsettings",
                        lambda schema, s: schrift if s == "font-name" else skala)
    anwendung = mock.Mock()
    anwendung.primaryScreen.return_value.logicalDotsPerInch.return_value = 96
    assert systemdarstellung.schriftfaktor(anwendung) == pytest.approx(faktor)


def test_hoher_kontrast_linux(monkeypatch):
    monkeypatch.setattr(systemdarstellung.sys, "platform", "linux")
    monkeypatch.setattr(systemdarstellung, "_gsettings", lambda schema, s: "true")
    assert systemdarstellung.hoher_kontrast()
    monkeypatch.setattr(systemdarstellung, "_gsettings", lambda schema, s: "")
    assert not systemdarstellung.hoher_kontrast()


def test_aktive_kacheln_sind_nicht_ausgegraut(app, bank):
    alt = app.styleSheet()
    try:
        app.setStyleSheet(grundlagen._stil_skaliert(
            (WURZEL / "stil.qss").read_text(encoding="utf-8"), 1.0))
        app.processEvents()
        for kachel in bank.kacheln.kacheln:
            if kachel.isEnabled():
                kachel.text_feld.ensurePolished()
                assert kachel.text_feld.palette().windowText().color().name() != "#6c7484"
    finally:
        app.setStyleSheet(alt)

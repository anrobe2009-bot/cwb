"""Test: Zusatzprojekte ergaenzen die Projektordner, sie ersetzen sie nicht."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import pytest

from core import sicherheit


class ProjekteFindenTest(unittest.TestCase):
    def _lauf(self, zusatz, ordner=("a", "b", "c")):
        with tempfile.TemporaryDirectory() as t:
            wurzel = Path(t) / "wurzel"
            wurzel.mkdir()
            for n in ordner:
                (wurzel / n).mkdir()
            extern = Path(t) / "extern"
            extern.mkdir()
            eintraege = [{"name": n, "pfad": str(extern if p is None else p)}
                         for n, p in zusatz(wurzel, extern)]
            with mock.patch.object(sicherheit, "zusatzprojekte_lesen",
                                   return_value=eintraege):
                ergebnis = sicherheit.projekte_finden(wurzel)
            return [(p.name, p.pfad) for p in ergebnis], extern.resolve()

    def test_ordner_plus_zusatz(self):
        r, _ = self._lauf(lambda w, e: [("beispielprojekt", None)])
        self.assertEqual([n for n, _ in r], ["a", "b", "c", "beispielprojekt"])

    def test_gleicher_name_keine_dublette(self):
        r, extern = self._lauf(lambda w, e: [("b", None)])
        self.assertEqual([n for n, _ in r], ["a", "b", "c"])
        self.assertEqual(dict(r)["b"], extern)

    def test_ohne_zusatz_wie_bisher(self):
        r, _ = self._lauf(lambda w, e: [])
        self.assertEqual([n for n, _ in r], ["a", "b", "c"])

    def test_fehlender_pfad(self):
        r, _ = self._lauf(lambda w, e: [("weg", w / "gibtsnicht")])
        self.assertEqual([n for n, _ in r], ["a", "b", "c"])

    def test_chat_neben_schlank_bei_anderer_projektwurzel(self):
        with tempfile.TemporaryDirectory() as t:
            basis = Path(t)
            wurzel = basis / "andere_projekte"
            wurzel.mkdir()
            chat = basis / "cwb_chat"
            (chat / "core").mkdir(parents=True)
            (chat / "core" / "fenster.py").touch()
            with mock.patch.object(sicherheit, "CWB_WURZEL", basis / "CWB"), \
                    mock.patch.object(sicherheit, "projektwurzel", return_value=wurzel), \
                    mock.patch.object(sicherheit, "zusatzprojekte_lesen", return_value=[]):
                gefunden = sicherheit.projekte_finden()
                self.assertIn(("cwb_chat", chat.resolve()), [(p.name, p.pfad) for p in gefunden])


if __name__ == "__main__":
    unittest.main()


@pytest.fixture
def qt_app(monkeypatch):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    from core import projektwahl

    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(projektwahl, "stil_verzoegert", mock.Mock())
    yield app
    # processEvents allein führt DeferredDelete ohne exec() nicht zuverlässig aus.
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def test_erstes_projekt_und_escape(qt_app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QPushButton
    from core import projektwahl

    app = qt_app
    dialog = mock.Mock()
    monkeypatch.setattr(projektwahl, "EinstellungenFenster", dialog)
    monkeypatch.setattr(projektwahl, "einstellungen_lesen", lambda: {})
    monkeypatch.setattr(projektwahl, "projekte_finden", lambda: [])
    monkeypatch.setattr(projektwahl, "projektwurzel", lambda: None)
    merken = mock.Mock()
    monkeypatch.setattr(projektwahl, "projektwurzel_merken", merken)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    start = projektwahl.Start(mock.Mock(), type("Werkbank", (), {}))
    start._oeffnen = mock.Mock()
    start.show()
    try:
        app.processEvents()
        assert start.focusWidget() is start.vorhanden
        assert start.vorhanden.size() == start.neu.size()
        QTest.keyClick(start.vorhanden, Qt.Key_Space)
        assert start.focusWidget() is start.anderer
        QTest.keyClick(start.anderer, Qt.Key_Escape)
        assert start.focusWidget() is start.vorhanden
        QTest.keyClick(start.neu, Qt.Key_Space)
        assert start.name.isVisible() and start.focusWidget() is start.name
        assert start.name.accessibleName() == "Name für dein erstes Projekt"
        assert {k.accessibleName() for k in start.findChildren(QPushButton)} >= {
            "Anlegen", "Vorhandenes Projekt öffnen", "Neues Projekt anlegen", "Überspringen / Einstellungen öffnen"}
        QTest.keyClick(start.name, Qt.Key_Escape)
        assert start.focusWidget() is start.neu
        dialog.return_value.exec.assert_not_called()
        QTest.keyClick(start.neu, Qt.Key_Escape)
        dialog.return_value.exec.assert_called_once()
        start.neu.click()
        start.name.setText("Mein Projekt")
        QTest.keyClick(start.name, Qt.Key_Return)
        ziel = tmp_path / "CWB-Projekte" / "Mein Projekt"
        assert ziel.is_dir()
        merken.assert_called_once_with(ziel.parent)
        start._oeffnen.assert_called_once_with(sicherheit.Projekt(ziel.name, ziel))
    finally:
        start.close()
        start.deleteLater()


def test_startreihenfolge_und_abschluss(tmp_path, monkeypatch):
    from core import pfade, projektwahl

    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    aufrufe = mock.Mock()
    monkeypatch.setattr(projektwahl, "ClaudeAnmeldung", aufrufe.dialog)
    monkeypatch.setattr(projektwahl, "Start", aufrufe.auswahl)
    dialog = aufrufe.dialog.return_value
    def abschliessen():
        pfade.einstellungen_schreiben({"ersteinrichtung_fertig": True, "claude_anmeldung": "abo"})
        return 1

    dialog.exec.side_effect = lambda: 0 if dialog.exec.call_count == 1 else abschliessen()
    sprecher = mock.Mock()
    werkbank = type("Werkbank", (), {})

    _, erstmals = projektwahl.programmstart(sprecher, werkbank, True)
    assert erstmals
    assert aufrufe.mock_calls == [
        mock.call.dialog(sprecher, projektwahl.einstellungen_schreiben, True),
        mock.call.dialog().exec(),
        mock.call.dialog().deleteLater(),
        mock.call.auswahl(sprecher, werkbank, automatisch=False),
    ]
    assert pfade.einstellungen_lesen()["ersteinrichtung_fertig"] is False
    pfade.einstellungen_schreiben({"letztes_projekt": "Beispiel"})
    assert projektwahl.programmstart(sprecher, werkbank, False)[1]
    assert pfade.einstellungen_lesen()["ersteinrichtung_fertig"] is True
    assert not projektwahl.programmstart(sprecher, werkbank, False)[1]
    assert dialog.exec.call_count == 2
    assert aufrufe.auswahl.call_count == 3

    pfade.EINSTELLUNGEN_DATEI.write_text('{"letztes_projekt": "Alt"}', encoding="utf-8")
    assert not projektwahl.programmstart(sprecher, werkbank, False)[1]
    assert dialog.exec.call_count == 2


def test_erststart_escape_und_fokus(qt_app, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from core import pfade, projektwahl, einstellungen, sprache

    app = qt_app
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(projektwahl, "projekte_finden", lambda: [])
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    sprecher = SimpleNamespace(
        sprich=mock.Mock(),
    )
    beobachtet = []

    class ErststartDialog(einstellungen.ClaudeAnmeldung):
        def exec(self):
            # Erst nach dem Aufbau planen, damit kein Timer in den Folgetest gerät.
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self.escape)
            timer.start(0)
            try:
                return super().exec()
            finally:
                timer.stop()

        def escape(self):
            try:
                if self.isVisible():
                    daten = (self.focusWidget() is self.form.abo,
                             self.form.api.accessibleName(),
                             self.form.abo.accessibleDescription())
                    QTest.keyClick(self.form.abo, Qt.Key_Escape)
                    beobachtet.append((daten, self.isVisible()))
            finally:
                if self.isVisible():
                    self.reject()

    monkeypatch.setattr(projektwahl, "ClaudeAnmeldung", ErststartDialog)
    start, erstmals = projektwahl.programmstart(sprecher, type("Werkbank", (), {}), True)
    start.show()
    try:
        app.processEvents()
        assert erstmals and start.vorhanden.isVisible() and start.neu.isVisible()
        assert beobachtet, "Erststartdialog war für Escape nicht sichtbar"
        daten, noch_offen = beobachtet[0]
        assert not noch_offen, "Escape hat den Erststartdialog nicht geschlossen"
        assert daten[:2] == (True, "Mit API-Schlüssel anmelden")
        assert "Claude Code wurde nicht gefunden" in daten[2]
        assert pfade.einstellungen_lesen()["claude_anmeldung"] == "keine"
        assert pfade.einstellungen_lesen()["ersteinrichtung_fertig"] is False
    finally:
        start.close()
        start.deleteLater()


def test_ordner_waehlen_und_wiederfinden(tmp_path, monkeypatch):
    from core import pfade, projektwahl

    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(projektwahl, "projekte_finden", lambda: [])
    monkeypatch.setattr(projektwahl, "OFFENE_FENSTER", [])
    monkeypatch.setattr(projektwahl, "fenster_geometrie_anwenden", mock.Mock())
    monkeypatch.setattr(projektwahl, "QTimer", mock.Mock())
    intern = tmp_path / "CWB-Projekte" / "Beispiel"
    extern = tmp_path / "extern" / "Beispiel"
    intern.mkdir(parents=True)
    extern.mkdir(parents=True)
    datei = extern / "Text"
    datei.write_bytes(b"Original")
    dialog = mock.Mock()
    dialog.getExistingDirectory.side_effect = ["", str(extern)]
    monkeypatch.setattr(projektwahl, "QFileDialog", dialog)
    start = mock.Mock()
    start._oeffnen.side_effect = lambda p: projektwahl.Start._werkbank_starten(start, p)
    projektwahl.Start._ordner_waehlen(start)
    start._oeffnen.assert_not_called()
    projektwahl.Start._ordner_waehlen(start)
    start.werkbank_klasse.assert_called_once_with(sicherheit.Projekt("Beispiel", extern), start.sprecher)
    assert [p.pfad for p in projektwahl._bekannte_projekte()] == [intern, extern]
    assert list(extern.iterdir()) == [datei] and datei.read_bytes() == b"Original"


def test_anlegen_und_namenskonflikte(tmp_path, monkeypatch):
    from core import projektwahl

    meldung = mock.Mock(Yes=1, No=2)
    monkeypatch.setattr(projektwahl, "QMessageBox", meldung)
    monkeypatch.setattr(projektwahl, "projektwurzel", lambda: tmp_path)
    start = mock.Mock()
    start.ort.text.return_value = str(tmp_path)
    for name in ("", "..", "a/b", "a\\b", "AUX.txt", "a:", "a*", "a?", "a.", "a ", "a\n"):
        start.name.text.return_value = name
        projektwahl.Start._anlegen(start)
        meldung.warning.assert_called_once()
        meldung.warning.reset_mock()
    assert not list(tmp_path.iterdir())
    start._oeffnen.assert_not_called()
    start.name.text.return_value = "Neu"
    projektwahl.Start._anlegen(start)
    ziel = tmp_path / "Neu"
    start._oeffnen.assert_called_once_with(sicherheit.Projekt("Neu", ziel))
    for teil in ("wissen", ".cwb/bericht", ".cwb/protokoll", ".cwb/bilder"):
        assert (ziel / teil).is_dir()

    alt = tmp_path / "Alt"
    alt.mkdir()
    datei = alt / "Inhalt"
    datei.write_bytes(b"Original")
    start.name.text.return_value = "Alt"
    start._oeffnen.reset_mock()
    meldung.question.side_effect = [meldung.No, meldung.Yes]
    projektwahl.Start._anlegen(start)
    start._oeffnen.assert_not_called()
    projektwahl.Start._anlegen(start)
    start._oeffnen.assert_called_once_with(sicherheit.Projekt("Alt", alt))
    assert list(alt.iterdir()) == [datei] and datei.read_bytes() == b"Original"


def test_beide_wege_mit_projekten(qt_app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from core import projektwahl

    app = qt_app
    monkeypatch.setattr(projektwahl, "_bekannte_projekte",
                        lambda: [sicherheit.Projekt("Test", tmp_path)])
    start = projektwahl.Start(mock.Mock(), type("Werkbank", (), {}))
    start.show()
    try:
        app.processEvents()
        assert start.vorhanden.isVisible() and start.neu.isVisible()
        assert start.vorhanden.size() == start.neu.size()
        start.vorhanden.click()
        assert start.focusWidget() is start.liste
        QTest.keyClick(start.liste, Qt.Key_Escape)
        assert start.focusWidget() is start.vorhanden
        start.neu.click()
        assert start.focusWidget() is start.name
    finally:
        start.close()
        start.deleteLater()


def _pruefung_abwarten(form):
    from PySide6.QtTest import QTest

    ende = time.monotonic() + 2
    while form._abholung.isActive() and time.monotonic() < ende:
        QTest.qWait(10)
    assert not form._abholung.isActive(), "Antwort der Testprüfung fehlt"


def test_anmeldung_statuswechsel(qt_app, monkeypatch):
    from PySide6.QtWidgets import QDialog
    from core import claude_zugang, einstellungen

    app = qt_app
    schreiben = mock.Mock(return_value=True)
    dialog = einstellungen.ClaudeAnmeldung(mock.Mock(), schreiben, False)
    form = dialog.form
    terminal = mock.Mock()
    monkeypatch.setattr(claude_zugang, "programm", lambda: "attrappe")
    monkeypatch.setattr(claude_zugang, "terminal_starten", terminal)
    monkeypatch.setattr(claude_zugang, "status_pruefen", mock.Mock(side_effect=["nein", "nein", "ja"]))
    dialog.show()
    try:
        app.processEvents()
        form.abo.click()
        _pruefung_abwarten(form)
        assert form.uhr.isActive()
        form.uhr.stop()
        form.uhr.timeout.emit()
        _pruefung_abwarten(form)
        schreiben.assert_not_called()
        assert form.uhr.isActive()
        form.uhr.stop()
        form.uhr.timeout.emit()
        _pruefung_abwarten(form)
        terminal.assert_called_once_with("attrappe")
        schreiben.assert_called_once_with({"ersteinrichtung_fertig": True, "claude_anmeldung": "abo"})
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert not form.uhr.isActive()
    finally:
        dialog.close()
        dialog.deleteLater()


def test_api_mit_tastatur(qt_app, tmp_path, monkeypatch, caplog):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QLineEdit
    from core import claude_zugang, einstellungen, leitstand

    app = qt_app
    schreiben = mock.Mock(return_value=True)
    dialog = einstellungen.ClaudeAnmeldung(mock.Mock(), schreiben, True)
    form = dialog.form
    monkeypatch.setattr(leitstand, "LEITSTAND_ZUGANG_DATEI", tmp_path / "zugang.txt")
    monkeypatch.setattr(claude_zugang, "api_pruefen", lambda wert: "")
    dialog.show()
    try:
        app.processEvents()
        QTest.keyClick(form.abo, Qt.Key_Tab)
        QTest.keyClick(form.api, Qt.Key_Space)
        assert form.feld.hasFocus() and form.feld.echoMode() == QLineEdit.Password
        wert = "testwert-vertraulich"
        QTest.keyClicks(form.feld, wert)
        QTest.keyClick(form.feld, Qt.Key_Return)
        _pruefung_abwarten(form)
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert leitstand.anthropic_api_schluessel_lesen() == wert
        schreiben.assert_called_once_with({"ersteinrichtung_fertig": True, "claude_anmeldung": "api"})
        assert wert not in caplog.text and not form.feld.text()
    finally:
        dialog.close()
        dialog.deleteLater()


@pytest.mark.parametrize("abschluss", ["close", "reject"])
def test_anmeldung_abbrechen(qt_app, abschluss):
    from core import einstellungen

    schreiben = mock.Mock()
    dialog = einstellungen.ClaudeAnmeldung(mock.Mock(), schreiben, False)
    try:
        dialog.show()
        qt_app.processEvents()
        form = dialog.form
        form.modus = "warten"
        nummer = form.nummer
        abbruch = form._abbruch
        form.uhr.start(3000)
        form._abholung.start(50)
        getattr(dialog, abschluss)()
        assert abbruch.is_set()
        assert not form.uhr.isActive() and not form._abholung.isActive()
        form._auswerten(nummer, "ja")
        schreiben.assert_not_called()
    finally:
        dialog.close()
        dialog.deleteLater()

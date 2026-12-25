"""Tests fuer die Revolver-Gruppe in F12 (Reihenfolge, An/Aus, Sprachausgabe).

Offscreen, ohne echte Einstellungsdatei und ohne Netz."""

import logging
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from core import einstellungen, pfade

log = logging.getLogger("cwb.test_einstellungen_revolver")


@pytest.fixture(autouse=True)
def stimmen_und_schluessel_attrappen(monkeypatch):
    monkeypatch.setattr(einstellungen.schluesselmodul, "status", lambda: "Schlüssel fehlt")


@pytest.fixture
def fenster(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    speicher = {}
    sprecher = Mock(tempo=0)
    dialog = einstellungen.EinstellungenFenster(
        None, sprecher, lambda: dict(speicher), lambda w: speicher.update(w))
    yield dialog, speicher, sprecher
    dialog.close()
    app.processEvents()


def _namen(dialog):
    return [dialog.revolver_liste.item(i).text()
            for i in range(dialog.revolver_liste.count())]


def test_hintergrundfelder_speichern_zeilen_und_haben_screenreadernamen(fenster):
    dialog, speicher, sprecher = fenster
    behalten = dialog.findChild(QPlainTextEdit, "hintergrund_behalten")
    egal = dialog.findChild(QPlainTextEdit, "hintergrund_egal")
    assert behalten.accessibleName() == "Hintergrundprozesse behalten"
    assert egal.accessibleName() == "Hintergrundprozesse ohne Meldung beenden"
    assert behalten.toPlainText() == egal.toPlainText() == ""
    behalten.setPlainText(" Server[dev]\n\nworker ")
    egal.setPlainText("GradleDaemon\ntimeout")
    assert speicher["hintergrund_behalten"] == ["Server[dev]", "worker"]
    assert speicher["hintergrund_egal"] == ["GradleDaemon", "timeout"]
    erneut = einstellungen.EinstellungenFenster(
        None, sprecher, lambda: dict(speicher), lambda w: speicher.update(w))
    try:
        assert erneut.findChild(QPlainTextEdit, "hintergrund_behalten").toPlainText() == "Server[dev]\nworker"
        assert erneut.findChild(QPlainTextEdit, "hintergrund_egal").toPlainText() == "GradleDaemon\ntimeout"
    finally:
        erneut.close()
    behalten.clear()
    assert speicher["hintergrund_behalten"] == []


def test_liste_zeigt_standardreihenfolge(fenster):
    dialog, _speicher, _sprecher = fenster
    assert _namen(dialog) == ["Claude", "Codex", "Ergo", "Kimi", "DeepSeek"]
    assert all(dialog.revolver_liste.item(i).checkState() == Qt.Checked
               for i in range(dialog.revolver_liste.count()))


def test_verschieben_sichert_und_sagt_an(fenster):
    dialog, speicher, sprecher = fenster
    dialog.revolver_liste.setCurrentRow(1)
    dialog.revolver_hoch.click()
    assert _namen(dialog)[:2] == ["Codex", "Claude"]
    assert speicher["revolver_reihenfolge"][:2] == ["Codex", "Claude"]
    sprecher.sprich.assert_called_with("Codex: Platz 1 von 5.")


def test_bewusst_gewaehlter_alter_standard_bleibt_gespeichert(fenster):
    dialog, speicher, _sprecher = fenster
    for zeile in (1, 3):
        dialog.revolver_liste.setCurrentRow(zeile)
        dialog.revolver_hoch.click()
    erneut = einstellungen.EinstellungenFenster(
        None, Mock(tempo=0), speicher.copy, speicher.update)
    assert _namen(erneut) == ["Codex", "Claude", "Kimi", "Ergo", "DeepSeek"]
    erneut.close()


def test_ganz_oben_und_unten_bleiben_stehen(fenster):
    dialog, speicher, sprecher = fenster
    dialog.revolver_liste.setCurrentRow(0)
    dialog.revolver_hoch.click()
    sprecher.sprich.assert_called_with("Ganz oben.")
    dialog.revolver_liste.setCurrentRow(4)
    dialog.revolver_runter.click()
    sprecher.sprich.assert_called_with("Ganz unten.")
    assert "revolver_reihenfolge" not in speicher


def test_ausschalten_sichert_und_sagt_an(fenster):
    dialog, speicher, sprecher = fenster
    dialog.revolver_liste.setCurrentRow(3)
    dialog.revolver_an_aus.click()
    assert speicher["revolver_aus"] == ["Kimi"]
    sprecher.sprich.assert_called_with("Kimi: aus.")
    dialog.revolver_an_aus.click()
    assert speicher["revolver_aus"] == []
    sprecher.sprich.assert_called_with("Kimi: an.")


def test_gespeicherte_reihenfolge_wird_angezeigt(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    speicher = {"revolver_reihenfolge": ["DeepSeek", "Claude"], "revolver_aus": ["Codex"]}
    dialog = einstellungen.EinstellungenFenster(
        None, Mock(tempo=0), lambda: dict(speicher), lambda w: speicher.update(w))
    assert _namen(dialog) == ["DeepSeek", "Claude", "Codex", "Ergo", "Kimi"]
    assert dialog.revolver_liste.item(2).checkState() == Qt.Unchecked
    dialog.close()


@pytest.mark.parametrize("alt", [
    ["MiniMax", "Claude", "Codex", "Kimi", "DeepSeek", "OpenRouter"],
    ["Codex", "Claude", "Kimi", "Ergo", "DeepSeek"],
])
def test_alte_reihe_wird_migriert(monkeypatch, alt):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    QApplication.instance() or QApplication([])
    speicher = {
        "revolver_reihenfolge": alt,
        "revolver_aus": ["MiniMax", "Kimi"],
    }
    dialog = einstellungen.EinstellungenFenster(
        None, Mock(tempo=0), lambda: dict(speicher), lambda w: speicher.update(w))
    assert _namen(dialog) == ["Claude", "Codex", "Ergo", "Kimi", "DeepSeek"]
    assert dialog.revolver_liste.item(3).checkState() == Qt.Unchecked
    assert dialog.revolver_liste.item(2).checkState() == Qt.Checked
    dialog.close()


def test_schalter_ausweichen_extern(fenster):
    dialog, speicher, _sprecher = fenster
    assert dialog.kontingent_ausweichen_extern.isChecked()
    dialog.kontingent_ausweichen_extern.setChecked(False)
    assert speicher["kontingent_ausweichen_extern"] is False


def test_router_patronen_werden_in_datei_gespeichert(monkeypatch, fenster, tmp_path):
    dialog, _, _ = fenster
    monkeypatch.setattr(pfade, "EINSTELLUNGEN_DATEI", tmp_path / "einstellungen.json")
    monkeypatch.setattr(dialog, "_lesen", pfade.einstellungen_lesen)
    monkeypatch.setattr(dialog, "_schreiben", pfade.einstellungen_schreiben)
    for zeile in (2, 4):
        dialog.revolver_liste.setCurrentRow(zeile)
        dialog.revolver_an_aus.click()
    werte = pfade.einstellungen_lesen()
    assert werte["revolver_aus"] == ["Ergo", "DeepSeek"]
    assert werte["revolver_reihenfolge"] == _namen(dialog)


def test_schreibfehler_stellt_schalter_zurueck(fenster, monkeypatch):
    dialog, speicher, sprecher = fenster
    monkeypatch.setattr(dialog, "_schreiben", lambda werte: False)
    dialog.revolver_an_aus.click()
    assert dialog.revolver_liste.currentItem().checkState() == Qt.Checked
    assert "revolver_aus" not in speicher
    sprecher.sprich.assert_called_with("Revolver-Einstellung konnte nicht gespeichert werden.")


def test_ausfallwechsel_schalter_in_freigaben(fenster):
    dialog, speicher, _sprecher = fenster
    assert dialog.ausfallwechsel.isChecked()
    dialog.ausfallwechsel.setChecked(False)
    assert speicher[pfade.AUSFALLWECHSEL_SCHLUESSEL] is False


def test_vertrauensstufe_festhalten_per_tastatur(fenster):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QCheckBox

    dialog, speicher, sprecher = fenster
    schalter = {modell: dialog.findChild(QCheckBox, f"vertrauen_{modell.casefold()}_fest")
                for modell in einstellungen.aw.MODELLE}
    for modell, feld in schalter.items():
        assert not feld.isChecked()
        assert feld.focusPolicy() == Qt.StrongFocus
        assert feld.accessibleName() == f"{modell}: Stufe festhalten (nicht automatisch senken)"
        assert feld.accessibleDescription()

    QTest.keyClick(schalter["Claude"], Qt.Key_Space)
    QTest.keyClick(schalter["Codex"], Qt.Key_Space)
    assert speicher["vertrauen_fest"] == ["claude", "codex"]
    QTest.keyClick(schalter["Claude"], Qt.Key_Space)
    assert speicher["vertrauen_fest"] == ["codex"]

    erneut = einstellungen.EinstellungenFenster(
        None, sprecher, speicher.copy, speicher.update)
    assert erneut.findChild(QCheckBox, "vertrauen_codex_fest").isChecked()
    assert not erneut.findChild(QCheckBox, "vertrauen_claude_fest").isChecked()
    erneut.close()
